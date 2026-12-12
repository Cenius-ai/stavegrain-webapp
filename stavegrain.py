#!/usr/bin/env python3
"""StaveGrain - barrel stave moisture log, grain orientation checker, toasting planner.

A single-file, standard-library-only command line tool for coopers and stave
specialists.  Everything lives in one human-readable JSON document
(``stavegrain_data.json``, ``schema_version`` 1) created on first use.

Design tokens - the one source of truth for this terminal surface:
surface     terminal dark, monospace, no chrome, ASCII box rules
accent      oklch(0.58 0.12 192) == #00908d (ANSI truecolor 0,144,141, TTY only)
type ramp   one size; lowercase labels; uppercase reserved for the verdict
density     compact, aligned columns, fixed column order
signal rule the accent marks the primary status word only, and every status
            also carries its own words - nothing depends on colour alone.

Exit codes: 0 success, 1 store/IO failure, 2 invalid input, 3 record not found.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

__version__ = "0.1.0"

SCHEMA_VERSION = 1
DATA_FILENAME = "stavegrain_data.json"
DATA_ENV_VAR = "STAVEGRAIN_DATA"

EXIT_OK = 0
EXIT_STORE = 1
EXIT_INPUT = 2
EXIT_NOT_FOUND = 3

MOISTURE_MIN = 4.0
MOISTURE_MAX = 40.0
BAND_MIN = 12.0
BAND_MAX = 16.0
BAND_TEXT = "12.0-16.0 %"
STAVE_MAX_CHARS = 32
NOTE_MAX_CHARS = 140

RING_MIN, RING_MAX = 0.0, 90.0
DEVIATION_MIN, DEVIATION_MAX = 0.0, 45.0
STAVE_LENGTH_MM = 300.0

TOAST_TEMP_MIN, TOAST_TEMP_MAX = 40.0, 260.0
TOAST_HOLD_MIN, TOAST_HOLD_MAX = 1, 600

LIST_LIMIT_DEFAULT = 50
LIST_LIMIT_MIN, LIST_LIMIT_MAX = 1, 500

ACCENT_HEX = "#00908d"
_ACCENT = "\x1b[38;2;0;144;141m"
_RESET = "\x1b[0m"


# errors mapped onto the documented exit-code contract


class StaveGrainError(Exception):
    """Base class for failures that map onto a documented exit code."""

    exit_code = EXIT_STORE


class StoreError(StaveGrainError):
    """The store file could not be read, parsed or written."""

    exit_code = EXIT_STORE


class InputError(StaveGrainError):
    """A supplied value was out of range or malformed."""

    exit_code = EXIT_INPUT


class NotFoundError(StaveGrainError):
    """The requested record does not exist."""

    exit_code = EXIT_NOT_FOUND


# grading tables (F2): one definition feeds both the check and the reference


@dataclass(frozen=True)
class Band:
    """One published class boundary."""

    name: str
    span: str
    grade: str
    low: float
    high: float | None  # None means unbounded above


GRADE_RANK = {"favourable": 0, "acceptable": 1, "reject": 2}

DEVIATION_BANDS = (
    Band("straight", "0-2.0", "favourable", 0.0, 2.0),
    Band("slight", ">2.0-6.0", "acceptable", 2.0, 6.0),
    Band("severe", ">6.0", "reject", 6.0, None),
)

RING_BANDS = (
    Band("quarter-sawn", "60-90", "favourable", 60.0, 90.0),
    Band("semi-rift", "30-59", "acceptable", 30.0, 59.0),
    Band("flat", "0-29", "reject", 0.0, 29.0),
)

RUNOUT_BANDS = (
    Band("favourable", "<= 10.5", "favourable", 0.0, 10.5),
    Band("acceptable", "10.5 < r <= 31.5", "acceptable", 10.5, 31.5),
    Band("reject", "> 31.5", "reject", 31.5, None),
)

RUNOUT_BAND_TEXT = "favourable <= 10.5, acceptable <= 31.5, reject > 31.5"

# ties between checks of equal severity are broken in this fixed order
CHECK_PRECEDENCE = ("runout", "ring angle", "deviation")


def _classify_ascending(value: float, bands: Sequence[Band]) -> Band:
    """Pick a band whose upper bound the value does not exceed."""
    for band in bands:
        if band.high is None or value <= band.high:
            return band
    return bands[-1]


def _classify_descending(value: float, bands: Sequence[Band]) -> Band:
    """Pick a band whose lower bound the value reaches (bands ordered high->low)."""
    for band in bands:
        if value >= band.low:
            return band
    return bands[-1]


def classify_deviation(degrees: float) -> Band:
    return _classify_ascending(degrees, DEVIATION_BANDS)


def classify_ring_angle(degrees: float) -> Band:
    return _classify_descending(degrees, RING_BANDS)


def classify_runout(millimetres: float) -> Band:
    return _classify_ascending(millimetres, RUNOUT_BANDS)


def runout_mm(deviation_deg: float) -> float:
    """Millimetre runout over a 300 mm stave for a grain deviation angle."""
    return round(STAVE_LENGTH_MM * math.tan(math.radians(abs(deviation_deg))), 1)


# toasting templates (F3)


@dataclass(frozen=True)
class ToastTemplate:
    """Fixed four-step ramp/hold template: (kind, target_temp_c, duration_min)."""

    level: str
    steps: tuple[tuple[str, float, int], ...]


TOAST_TEMPLATES = {
    "light": ToastTemplate("light", (("ramp", 50.0, 15), ("hold", 50.0, 10), ("ramp", 80.0, 10), ("hold", 80.0, 15))),
    "medium": ToastTemplate("medium", (("ramp", 60.0, 15), ("hold", 60.0, 10), ("ramp", 100.0, 20), ("hold", 100.0, 20))),
    "medium-plus": ToastTemplate("medium-plus", (("ramp", 65.0, 15), ("hold", 65.0, 10), ("ramp", 110.0, 20), ("hold", 110.0, 25))),
    "heavy": ToastTemplate("heavy", (("ramp", 75.0, 15), ("hold", 75.0, 15), ("ramp", 125.0, 25), ("hold", 125.0, 35))),
}

TOAST_LEVELS = tuple(TOAST_TEMPLATES)


# records


@dataclass(frozen=True)
class Reading:
    id: int
    measured_on: str
    moisture_pct: float
    stave_label: str
    note: str
    created_at: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Reading":
        return cls(
            id=int(raw["id"]),
            measured_on=str(raw["measured_on"]),
            moisture_pct=round(float(raw["moisture_pct"]), 1),
            stave_label=str(raw.get("stave_label") or ""),
            note=str(raw.get("note") or ""),
            created_at=str(raw["created_at"]),
        )


@dataclass(frozen=True)
class ToastStep:
    seq: int
    kind: str
    target_temp_c: float
    duration_min: int
    start_min: int
    end_min: int
    overridden: bool

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ToastStep":
        return cls(
            seq=int(raw["seq"]),
            kind=str(raw["kind"]),
            target_temp_c=round(float(raw["target_temp_c"]), 1),
            duration_min=int(raw["duration_min"]),
            start_min=int(raw["start_min"]),
            end_min=int(raw["end_min"]),
            overridden=bool(raw.get("overridden", False)),
        )


@dataclass(frozen=True)
class ToastSchedule:
    id: int
    level: str
    steps: tuple[ToastStep, ...]
    total_min: int
    final_hold_temp_c: float
    temp_overridden: bool
    hold_overridden: bool
    created_at: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ToastSchedule":
        steps = tuple(ToastStep.from_dict(step) for step in raw["steps"])
        if not steps:
            raise ValueError("schedule has no steps")
        return cls(
            id=int(raw["id"]),
            level=str(raw["level"]),
            steps=steps,
            total_min=int(raw["total_min"]),
            final_hold_temp_c=round(float(raw["final_hold_temp_c"]), 1),
            temp_overridden=bool(raw.get("temp_overridden", False)),
            hold_overridden=bool(raw.get("hold_overridden", False)),
            created_at=str(raw["created_at"]),
        )


@dataclass
class Store:
    """The whole document: readings, schedules and the id counters."""

    readings: list[Reading] = field(default_factory=list)
    schedules: list[ToastSchedule] = field(default_factory=list)
    reading_seq: int = 0
    schedule_seq: int = 0

    def next_reading_id(self) -> int:
        self.reading_seq += 1
        return self.reading_seq

    def next_schedule_id(self) -> int:
        self.schedule_seq += 1
        return self.schedule_seq

    def to_document(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "counters": {"reading": self.reading_seq, "schedule": self.schedule_seq},
            "readings": [asdict(reading) for reading in self.readings],
            "schedules": [asdict(schedule) for schedule in self.schedules],
        }

    @classmethod
    def from_document(cls, doc: dict[str, Any]) -> "Store":
        readings = [Reading.from_dict(raw) for raw in doc.get("readings") or []]
        schedules = [ToastSchedule.from_dict(raw) for raw in doc.get("schedules") or []]
        counters = doc.get("counters") or {}
        store = cls(readings=readings, schedules=schedules)
        # counters hold the highest id handed out; never reuse an id even if a
        # hand-edited file lost its counters block.
        store.reading_seq = max(
            int(counters.get("reading") or 0),
            max((reading.id for reading in readings), default=0),
        )
        store.schedule_seq = max(
            int(counters.get("schedule") or 0),
            max((schedule.id for schedule in schedules), default=0),
        )
        return store


# rendering helpers


class Style:
    """ANSI decoration that is off unless stdout is a colour terminal."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def accent(self, text: str) -> str:
        if not self.enabled:
            return text
        return f"{_ACCENT}{text}{_RESET}"


@dataclass(frozen=True)
class Context:
    data_path: Path
    style: Style


def _clip(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3].rstrip() + "..."


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    aligns: Sequence[str] | None = None,
    limits: dict[int, int] | None = None,
) -> list[str]:
    """Fixed-column ASCII table - the signature surface of this tool."""
    align_by_col = list(aligns) if aligns else ["l"] * len(headers)
    limit_by_col = limits or {}
    cells = [
        [_clip(str(cell), limit_by_col.get(index, 0)) for index, cell in enumerate(row)]
        for row in rows
    ]
    widths = [len(header) for header in headers]
    for row in cells:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    border = "+" + "+".join("-" * (width + 2) for width in widths) + "+"

    def format_row(values: Sequence[str]) -> str:
        parts = [
            " "
            + (value.rjust(widths[index]) if align_by_col[index] == "r" else value.ljust(widths[index]))
            + " "
            for index, value in enumerate(values)
        ]
        return "|" + "|".join(parts) + "|"

    lines = [border, format_row(list(headers)), border]
    lines.extend(format_row(row) for row in cells)
    lines.append(border)
    return lines


def field_line(label: str, value: str, width: int = 16) -> str:
    return f"{label:<{width}}{value}"


def _display_timestamp(raw: str) -> str:
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return raw[:16]
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%d %H:%M")


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def band_verdict(moisture_pct: float) -> str:
    if moisture_pct < BAND_MIN:
        return "too dry"
    if moisture_pct > BAND_MAX:
        return "too wet"
    return "in band"


# input parsing: every message names the value and the accepted range


def _parse_bounded(raw: str, flag: str, low, high, range_text: str, convert: Callable) -> Any:
    text = str(raw).strip()
    try:
        value = convert(text)
    except ValueError:
        raise InputError(f"invalid {flag} {text}: expected {range_text}") from None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        raise InputError(f"invalid {flag} {value:.1f}: expected {range_text}")
    if value < low or value > high:
        shown = f"{value:.1f}" if isinstance(value, float) else str(value)
        raise InputError(f"invalid {flag} {shown}: expected {range_text}")
    return value


def parse_number(raw: str, flag: str, low: float, high: float, range_text: str) -> float:
    return float(_parse_bounded(raw, flag, low, high, range_text, float))


def parse_int(raw: str, flag: str, low: int, high: int, range_text: str) -> int:
    return int(_parse_bounded(raw, flag, low, high, range_text, int))


def parse_iso_date(raw: str | None) -> str:
    if raw is None:
        return date.today().isoformat()
    text = str(raw).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise InputError(f"invalid --date {text}: expected YYYY-MM-DD") from None
    return parsed.isoformat()


def parse_label(raw: str | None, flag: str, limit: int) -> str:
    """Free text kept to one printable-ASCII line so every terminal agrees."""
    if raw is None:
        return ""
    cleaned = "".join(char if char.isprintable() and char.isascii() else "?" for char in str(raw))
    text = cleaned.strip()
    if len(text) > limit:
        raise InputError(f"invalid {flag} {text!r}: expected at most {limit} characters")
    return text


def normalise_level(raw: str) -> str:
    text = str(raw).strip().lower().replace("_", "-").replace(" ", "-")
    if text not in TOAST_TEMPLATES:
        accepted = ", ".join(TOAST_LEVELS)
        raise InputError(f"invalid --level {raw}: expected one of {accepted}")
    return text


# store lifecycle (F4): auto-create, atomic write, quarantine a broken file


def resolve_data_path(args: argparse.Namespace) -> Path:
    explicit = getattr(args, "data_local", None) or getattr(args, "data_global", None)
    from_env = os.environ.get(DATA_ENV_VAR, "").strip()
    raw = explicit or from_env or DATA_FILENAME
    return Path(raw).expanduser().resolve()


def _quarantine(path: Path, raw_bytes: bytes) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    try:
        backup.write_bytes(raw_bytes)
    except OSError as exc:
        raise StoreError(
            f"store file {path} is unusable and the backup {backup} could not be written: "
            f"{exc.strerror or exc}"
        ) from exc
    return backup


def _corrupt(path: Path, raw_bytes: bytes, detail: str) -> StoreError:
    backup = _quarantine(path, raw_bytes)
    return StoreError(
        f"store file {path} {detail}\n"
        f"backup written to {backup}\n"
        f"the original file was left untouched - fix or remove it and re-run"
    )


def load_store(path: Path) -> Store:
    """Read the store, creating an empty schema_version 1 document when absent."""
    if not path.exists():
        store = Store()
        save_store(path, store)
        return store
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise StoreError(f"cannot read store file {path}: {exc.strerror or exc}") from exc
    try:
        document = json.loads(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError:
        raise _corrupt(path, raw_bytes, "is not valid UTF-8 text") from None
    except json.JSONDecodeError as exc:
        raise _corrupt(path, raw_bytes, f"is not valid JSON ({exc.msg} at line {exc.lineno})") from None

    if not isinstance(document, dict):
        raise _corrupt(path, raw_bytes, "does not contain a JSON object")

    version = document.get("schema_version")
    if version != SCHEMA_VERSION:
        raise _corrupt(
            path,
            raw_bytes,
            f"has unsupported schema_version {version} (expected {SCHEMA_VERSION})",
        )

    try:
        return Store.from_document(document)
    except (KeyError, TypeError, ValueError) as exc:
        raise _corrupt(path, raw_bytes, f"is malformed ({exc})") from None


def save_store(path: Path, store: Store) -> None:
    """Write atomically: a temp file in the same directory, then os.replace."""
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StoreError(f"cannot create the store directory {parent}: {exc.strerror or exc}") from exc
    payload = json.dumps(store.to_document(), indent=2) + "\n"
    handle_fd = -1
    temp_name = ""
    try:
        handle_fd, temp_name = tempfile.mkstemp(dir=str(parent), prefix=f"{path.name}.", suffix=".tmp")
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle_fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        temp_name = ""
    except OSError as exc:
        raise StoreError(f"cannot write store file {path}: {exc.strerror or exc}") from exc
    finally:
        if handle_fd != -1:
            with contextlib.suppress(OSError):
                os.close(handle_fd)
        if temp_name:
            with contextlib.suppress(OSError):
                os.unlink(temp_name)


# moisture log (F1)


def _latest_reading(readings: Sequence[Reading]) -> Reading:
    return max(readings, key=lambda reading: (reading.measured_on, reading.created_at, reading.id))


def _latest_schedule(schedules: Sequence[ToastSchedule]) -> ToastSchedule:
    return max(schedules, key=lambda schedule: (schedule.created_at, schedule.id))


def _filter_readings(readings: Sequence[Reading], stave: str | None) -> list[Reading]:
    if stave is None:
        return list(readings)
    wanted = stave.lower()
    return [reading for reading in readings if reading.stave_label.lower() == wanted]


def _read_limit(raw: str | None) -> int:
    if raw is None:
        return LIST_LIMIT_DEFAULT
    return parse_int(raw, "--limit", LIST_LIMIT_MIN, LIST_LIMIT_MAX, "1-500")


def _stave_filter(raw: str | None) -> str | None:
    if raw is None:
        return None
    return parse_label(raw, "--stave", STAVE_MAX_CHARS)


def cmd_moisture_add(args: argparse.Namespace, ctx: Context) -> int:
    moisture_pct = round(parse_number(args.pct, "--pct", MOISTURE_MIN, MOISTURE_MAX, "4.0-40.0"), 1)
    measured_on = parse_iso_date(args.date)
    stave_label = parse_label(args.stave, "--stave", STAVE_MAX_CHARS)
    note = parse_label(args.note, "--note", NOTE_MAX_CHARS)

    store = load_store(ctx.data_path)
    reading = Reading(
        id=store.next_reading_id(),
        measured_on=measured_on,
        moisture_pct=moisture_pct,
        stave_label=stave_label,
        note=note,
        created_at=_utc_stamp(),
    )
    store.readings.append(reading)
    save_store(ctx.data_path, store)
    print(f"saved reading #{reading.id} {reading.measured_on} {reading.moisture_pct:.1f} %")
    return EXIT_OK


def cmd_moisture_list(args: argparse.Namespace, ctx: Context) -> int:
    limit = _read_limit(args.limit)
    stave = _stave_filter(args.stave)
    store = load_store(ctx.data_path)

    if not store.readings:
        print("no readings yet - add one with: stavegrain moisture add --pct 14.5")
        return EXIT_OK

    selected = _filter_readings(store.readings, stave)
    if not selected:
        print(
            f"no readings for stave {stave!r} - {len(store.readings)} saved in total; "
            "list them all with: stavegrain moisture list"
        )
        return EXIT_OK

    selected.sort(key=lambda reading: (reading.measured_on, reading.created_at, reading.id), reverse=True)
    shown = selected[:limit]
    rows = [
        [
            str(reading.id),
            reading.measured_on,
            f"{reading.moisture_pct:.1f}",
            reading.stave_label or "-",
            reading.note or "-",
        ]
        for reading in shown
    ]
    print(f"readings  {len(shown)} of {len(selected)}  (newest measured first, then newest saved)")
    for line in render_table(
        ["id", "date", "pct %", "stave", "note"],
        rows,
        aligns=["r", "l", "r", "l", "l"],
        limits={3: 16, 4: 44},
    ):
        print(line)
    return EXIT_OK


def cmd_moisture_summary(args: argparse.Namespace, ctx: Context) -> int:
    stave = _stave_filter(args.stave)
    store = load_store(ctx.data_path)

    if not store.readings:
        print("no readings yet - add one with: stavegrain moisture add --pct 14.5")
        return EXIT_OK

    selected = _filter_readings(store.readings, stave)
    if not selected:
        print(
            f"no readings for stave {stave!r} - {len(store.readings)} saved in total; "
            "list them all with: stavegrain moisture list"
        )
        return EXIT_OK

    values = [reading.moisture_pct for reading in selected]
    latest = _latest_reading(selected)
    mean = round(sum(values) / len(values), 1)

    print("moisture summary" + (f"  for stave {stave}" if stave else ""))
    print(field_line("count", str(len(values)), 10))
    print(field_line("min", f"{min(values):.1f} %", 10))
    print(field_line("max", f"{max(values):.1f} %", 10))
    print(field_line("mean", f"{mean:.1f} %", 10))
    print(
        field_line(
            "latest",
            f"{latest.measured_on} {latest.moisture_pct:.1f} % -> "
            f"{band_verdict(latest.moisture_pct)} (band {BAND_TEXT})",
            10,
        )
    )
    return EXIT_OK


# grain orientation checker (F2): pure calculation, never touches the store


def cmd_grain_check(args: argparse.Namespace, ctx: Context) -> int:
    ring_angle = parse_number(args.ring_angle, "--ring-angle", RING_MIN, RING_MAX, "0-90")
    deviation = parse_number(args.deviation, "--deviation", DEVIATION_MIN, DEVIATION_MAX, "0-45")
    runout = runout_mm(deviation)

    ring_band = classify_ring_angle(ring_angle)
    deviation_band = classify_deviation(deviation)
    runout_band = classify_runout(runout)

    check_grades = {"runout": runout_band.grade, "ring angle": ring_band.grade, "deviation": deviation_band.grade}
    check_lines = {
        "runout": f"runout {runout:.1f} mm -> {runout_band.grade} ({RUNOUT_BAND_TEXT})",
        "ring angle": f"ring angle {ring_angle:.1f} deg -> {ring_band.name} ({ring_band.span}) -> {ring_band.grade}",
        "deviation": f"deviation {deviation:.1f} deg -> {deviation_band.name} ({deviation_band.span}) -> {deviation_band.grade}",
    }
    reasons = {
        "runout": f"runout {runout:.1f} mm over 300 mm -> {runout_band.grade} ({RUNOUT_BAND_TEXT})",
        "ring angle": f"ring angle {ring_angle:.1f} deg -> {ring_band.grade} ({ring_band.name} {ring_band.span})",
        "deviation": f"deviation {deviation:.1f} deg -> {deviation_band.grade} ({deviation_band.name} {deviation_band.span})",
    }

    worst_rank = max(GRADE_RANK[grade] for grade in check_grades.values())
    verdict = next(grade for grade in ("reject", "acceptable", "favourable") if GRADE_RANK[grade] == worst_rank)
    deciding = next(name for name in CHECK_PRECEDENCE if GRADE_RANK[check_grades[name]] == worst_rank)

    print(f"grain orientation  -  {STAVE_LENGTH_MM:.0f} mm stave  -  most severe of three checks")
    for name in CHECK_PRECEDENCE:
        print(field_line(name, check_lines[name], 12))
    print("-" * 12)
    print(field_line("VERDICT", ctx.style.accent(verdict.upper()), 12))
    print(field_line("deciding", deciding, 12))
    print(field_line("reason", reasons[deciding], 12))
    return EXIT_OK


def cmd_grain_reference(args: argparse.Namespace, ctx: Context) -> int:
    print(f"grain reference  -  {STAVE_LENGTH_MM:.0f} mm stave  -  pin this next to the bench")
    named = (
        ("grain deviation (deg off the stave face)", DEVIATION_BANDS),
        ("annual ring angle (deg between ring and face)", RING_BANDS),
        ("runout over 300 mm (mm)", RUNOUT_BANDS),
    )
    for title, bands in named:
        print("")
        print(title)
        for line in render_table(["class", "range", "grade"],
                                 [[band.name, band.span, band.grade] for band in bands]):
            print(line)
    print("")
    print(field_line("formula", "runout_mm = round(300 * tan(radians(abs(deviation))), 1)", 12))
    print(field_line("precedence", "runout > ring angle > deviation", 12))
    print(
        field_line(
            "tie rule",
            "the worst grade wins; on a tie the deciding check is the first in the precedence line",
            12,
        )
    )
    return EXIT_OK


# toasting schedule planner (F3)


def build_steps(
    template: ToastTemplate,
    temp_override: float | None,
    hold_override: int | None,
) -> tuple[ToastStep, ...]:
    """Derive the cumulative clock from the step durations - never from input."""
    steps: list[ToastStep] = []
    clock = 0
    last_index = len(template.steps)
    for index, (kind, target_temp_c, duration_min) in enumerate(template.steps, start=1):
        target = round(target_temp_c, 1)
        duration = duration_min
        overridden = False
        if index == last_index:
            if temp_override is not None:
                target = round(temp_override, 1)
                overridden = True
            if hold_override is not None:
                duration = hold_override
                overridden = True
        steps.append(
            ToastStep(
                seq=index,
                kind=kind,
                target_temp_c=target,
                duration_min=duration,
                start_min=clock,
                end_min=clock + duration,
                overridden=overridden,
            )
        )
        clock += duration
    return tuple(steps)


def override_note(schedule: ToastSchedule) -> str:
    if not schedule.temp_overridden and not schedule.hold_overridden:
        return "none"
    template = TOAST_TEMPLATES[schedule.level]
    template_temp, template_hold = template.steps[-1][1], template.steps[-1][2]
    parts = []
    if schedule.temp_overridden:
        parts.append(
            f"temp overridden (final hold {template_temp:.1f} C -> {schedule.final_hold_temp_c:.1f} C)"
        )
    if schedule.hold_overridden:
        parts.append(
            f"hold overridden (final hold {template_hold} min -> {schedule.steps[-1].duration_min} min)"
        )
    return "; ".join(parts)


def schedule_lines(schedule: ToastSchedule, heading: str) -> list[str]:
    rows = []
    for step in schedule.steps:
        clock = f"{step.start_min}-{step.end_min}" + ("*" if step.overridden else "")
        rows.append([str(step.seq), step.kind, f"{step.target_temp_c:.1f}", str(step.duration_min), clock])
    lines = [heading, ""]
    lines.extend(render_table(["#", "kind", "temp C", "min", "clock"], rows, aligns=["r", "l", "r", "r", "l"]))
    lines.append("")
    lines.append(field_line("total", f"{schedule.total_min} min", 12))
    lines.append(field_line("final hold", f"{schedule.final_hold_temp_c:.1f} C", 12))
    lines.append(field_line("overrides", override_note(schedule), 12))
    if any(step.overridden for step in schedule.steps):
        lines.append("")
        lines.append("* step changed by --temp / --hold; the rest of the template is untouched")
    return lines


def cmd_toast_new(args: argparse.Namespace, ctx: Context) -> int:
    level = normalise_level(args.level)
    temp_override = (
        round(parse_number(args.temp, "--temp", TOAST_TEMP_MIN, TOAST_TEMP_MAX, "40-260"), 1)
        if args.temp is not None
        else None
    )
    hold_override = (
        parse_int(args.hold, "--hold", TOAST_HOLD_MIN, TOAST_HOLD_MAX, "1-600")
        if args.hold is not None
        else None
    )

    template = TOAST_TEMPLATES[level]
    final_ramp_target = template.steps[-2][1]
    if temp_override is not None and temp_override < final_ramp_target:
        raise InputError(
            f"temp {temp_override:.1f} is below the final ramp target {final_ramp_target:.1f} C"
        )

    steps = build_steps(template, temp_override, hold_override)
    store = load_store(ctx.data_path)
    schedule = ToastSchedule(
        id=store.next_schedule_id(),
        level=level,
        steps=steps,
        total_min=sum(step.duration_min for step in steps),
        final_hold_temp_c=steps[-1].target_temp_c,
        temp_overridden=temp_override is not None,
        hold_overridden=hold_override is not None,
        created_at=_utc_stamp(),
    )
    store.schedules.append(schedule)
    save_store(ctx.data_path, store)

    heading = f"saved schedule #{schedule.id}  level {schedule.level}  total {schedule.total_min} min"
    for line in schedule_lines(schedule, heading):
        print(line)
    return EXIT_OK


def _final_hold_cell(schedule: ToastSchedule) -> str:
    cell = f"{schedule.final_hold_temp_c:.1f} C"
    if schedule.temp_overridden:
        cell += "*"
    if schedule.hold_overridden:
        cell += " (hold*)"
    return cell


def cmd_toast_list(args: argparse.Namespace, ctx: Context) -> int:
    limit = _read_limit(args.limit)
    level_filter = normalise_level(args.level) if args.level is not None else None
    store = load_store(ctx.data_path)

    if not store.schedules:
        print("no schedules yet - try: stavegrain toast new --level medium")
        return EXIT_OK

    selected = [schedule for schedule in store.schedules if level_filter is None or schedule.level == level_filter]
    if not selected:
        print(
            f"no schedules for level {level_filter} - {len(store.schedules)} saved in total; "
            "list them all with: stavegrain toast list"
        )
        return EXIT_OK

    selected.sort(key=lambda schedule: (schedule.created_at, schedule.id), reverse=True)
    shown = selected[:limit]
    rows = [
        [
            str(schedule.id),
            schedule.level,
            f"{schedule.total_min} min",
            _final_hold_cell(schedule),
            _display_timestamp(schedule.created_at),
        ]
        for schedule in shown
    ]
    print(f"schedules  {len(shown)} of {len(selected)}  (newest first)")
    for line in render_table(
        ["id", "level", "total", "final hold", "created (UTC)"],
        rows,
        aligns=["r", "l", "r", "l", "l"],
    ):
        print(line)
    return EXIT_OK


def cmd_toast_show(args: argparse.Namespace, ctx: Context) -> int:
    schedule_id = parse_int(args.schedule_id, "schedule id", 1, 10**9, "a whole number of 1 or more")
    store = load_store(ctx.data_path)

    if not store.schedules:
        raise NotFoundError("no schedules saved yet")

    match = next((schedule for schedule in store.schedules if schedule.id == schedule_id), None)
    if match is None:
        saved_ids = ", ".join(str(schedule.id) for schedule in sorted(store.schedules, key=lambda s: s.id))
        raise NotFoundError(f"no schedule #{schedule_id}; saved ids: {saved_ids}")

    heading = (
        f"schedule #{match.id}  level {match.level}  "
        f"created {_display_timestamp(match.created_at)} UTC  total {match.total_min} min"
    )
    for line in schedule_lines(match, heading):
        print(line)
    return EXIT_OK


# home overview


def _count_phrase(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def cmd_home(args: argparse.Namespace, ctx: Context) -> int:
    store = load_store(ctx.data_path)
    lines = [
        f"StaveGrain {__version__}  -  stave moisture log, grain reference and toast planner",
        field_line("store", str(ctx.data_path)),
        field_line("schema", str(SCHEMA_VERSION)),
        f"{_count_phrase(len(store.readings), 'reading')}, {_count_phrase(len(store.schedules), 'schedule')}",
        "",
    ]
    if store.readings:
        latest_reading = _latest_reading(store.readings)
        lines.append(
            field_line(
                "latest reading",
                f"{latest_reading.measured_on}  {latest_reading.moisture_pct:.1f} %  -> "
                f"{band_verdict(latest_reading.moisture_pct)} (band {BAND_TEXT})",
            )
        )
    else:
        lines.append(field_line("latest reading", "none yet - stavegrain moisture add --pct 14.5"))

    if store.schedules:
        latest_schedule = _latest_schedule(store.schedules)
        lines.append(
            field_line(
                "latest schedule",
                f"#{latest_schedule.id} {latest_schedule.level}  total {latest_schedule.total_min} min  "
                f"final hold {latest_schedule.final_hold_temp_c:.1f} C",
            )
        )
    else:
        lines.append(field_line("latest schedule", "none yet - stavegrain toast new --level medium"))

    lines.append("")
    lines.append(field_line("commands", "moisture add|list|summary   grain check|reference   toast new|list|show"))
    for line in lines:
        print(line)
    return EXIT_OK


# command line surface

HELP_EPILOG = """\
commands
  home                  store overview: path, schema, counts, latest reading and schedule
  moisture add          log one dated moisture reading
  moisture list         readings newest-first (filter with --stave)
  moisture summary      count, min, max, mean and the 12.0-16.0 % band verdict
  grain check           deviation + ring angle -> runout and a graded verdict
  grain reference       printable class tables, formula and precedence rule
  toast new             build and save a four-step ramp/hold schedule
  toast list            saved schedules newest-first
  toast show ID         one schedule with the cumulative clock

examples
  stavegrain moisture add --pct 14.5 --stave S-014 --note "end grain, fresh cut"
  stavegrain moisture list --stave S-014
  stavegrain moisture summary
  stavegrain grain check --ring-angle 72 --deviation 1.5
  stavegrain grain reference
  stavegrain toast new --level medium --hold 30
  stavegrain toast show 1

store
  default ./stavegrain_data.json; override with --data PATH or STAVEGRAIN_DATA.
  the file is created on first use, every write is atomic (temp file + rename),
  and a corrupt or unknown-version file is copied to <store>.bak-<UTC stamp>
  and left untouched while the command exits 1.

exit codes
  0  success
  1  store or IO failure (the broken file is backed up first)
  2  invalid input (value, date, level or range rejected)
  3  record not found (toast show with an unknown id)
"""

NO_COLOR_FLAGS = argparse.ArgumentParser(add_help=False)
NO_COLOR_FLAGS.add_argument(
    "--no-color",
    action="store_true",
    help="plain ASCII output, no ANSI colour (NO_COLOR is honoured too)",
)

STORE_FLAGS = argparse.ArgumentParser(add_help=False)
STORE_FLAGS.add_argument(
    "--data",
    dest="data_local",
    metavar="PATH",
    default=None,
    help="store file (default: $STAVEGRAIN_DATA or ./stavegrain_data.json)",
)
STORE_FLAGS.add_argument(
    "--no-color",
    action="store_true",
    help="plain ASCII output, no ANSI colour (NO_COLOR is honoured too)",
)


def _group_help(group_parser: argparse.ArgumentParser) -> Callable[[argparse.Namespace, Context], int]:
    """A bare group command prints its own help and exits 0."""

    def handler(_args: argparse.Namespace, _ctx: Context) -> int:
        group_parser.print_help()
        return EXIT_OK

    return handler


def _add_home(subparsers: Any) -> None:
    home = subparsers.add_parser(
        "home",
        parents=[STORE_FLAGS],
        help="store overview: path, counts, latest reading and schedule",
        description=(
            "Print the resolved store path, the schema version, the record counts and the "
            "latest reading and schedule. Creates the store when it is absent."
        ),
    )
    home.set_defaults(handler=cmd_home)


def _add_moisture(subparsers: Any) -> None:
    moisture = subparsers.add_parser(
        "moisture",
        help="barrel stave moisture log",
        description="Log dated moisture readings and read them back with a band summary.",
    )
    moisture.set_defaults(group_handler=_group_help(moisture))
    actions = moisture.add_subparsers(dest="moisture_action", metavar="ACTION", title="actions")

    add = actions.add_parser(
        "add",
        parents=[STORE_FLAGS],
        help="log one dated moisture reading",
    )
    add.add_argument("--pct", required=True, metavar="FLOAT", help="moisture percentage, 4.0-40.0")
    add.add_argument("--date", default=None, metavar="YYYY-MM-DD", help="measured on (default: today)")
    add.add_argument("--stave", default=None, metavar="LABEL", help="stave label, up to 32 characters")
    add.add_argument("--note", default=None, metavar="TEXT", help="note, up to 140 characters")
    add.set_defaults(handler=cmd_moisture_add)

    listing = actions.add_parser(
        "list",
        parents=[STORE_FLAGS],
        help="readings newest-first",
    )
    listing.add_argument("--limit", default=None, metavar="N", help="rows to show, 1-500 (default 50)")
    listing.add_argument("--stave", default=None, metavar="LABEL", help="only this stave label")
    listing.set_defaults(handler=cmd_moisture_list)

    summary = actions.add_parser(
        "summary",
        parents=[STORE_FLAGS],
        help="count, min, max, mean and the band verdict",
    )
    summary.add_argument("--stave", default=None, metavar="LABEL", help="only this stave label")
    summary.set_defaults(handler=cmd_moisture_summary)


def _add_grain(subparsers: Any) -> None:
    grain = subparsers.add_parser(
        "grain",
        help="grain orientation checker and reference table",
        description="Turn two hand-measured angles into a repeatable, graded verdict.",
    )
    grain.set_defaults(group_handler=_group_help(grain))
    actions = grain.add_subparsers(dest="grain_action", metavar="ACTION", title="actions")

    check = actions.add_parser(
        "check",
        parents=[NO_COLOR_FLAGS],
        help="compute runout and grade deviation, ring angle and runout",
    )
    check.add_argument("--ring-angle", required=True, metavar="DEG", help="annual ring angle, 0-90")
    check.add_argument("--deviation", required=True, metavar="DEG", help="grain deviation, 0-45")
    check.set_defaults(handler=cmd_grain_check)

    reference = actions.add_parser(
        "reference",
        parents=[NO_COLOR_FLAGS],
        help="print the class tables, formula and precedence rule",
    )
    reference.set_defaults(handler=cmd_grain_reference)


def _add_toast(subparsers: Any) -> None:
    toast = subparsers.add_parser(
        "toast",
        help="toasting schedule planner",
        description="Build a four-step ramp/hold schedule from the fixed level templates and keep it.",
    )
    toast.set_defaults(group_handler=_group_help(toast))
    actions = toast.add_subparsers(dest="toast_action", metavar="ACTION", title="actions")

    new = actions.add_parser(
        "new",
        parents=[STORE_FLAGS],
        help="build and save a four-step schedule",
    )
    new.add_argument("--level", required=True, metavar="LEVEL", help="light | medium | medium-plus | heavy")
    new.add_argument("--temp", default=None, metavar="C", help="final hold temperature, 40-260")
    new.add_argument("--hold", default=None, metavar="MIN", help="final hold duration, 1-600")
    new.set_defaults(handler=cmd_toast_new)

    listing = actions.add_parser(
        "list",
        parents=[STORE_FLAGS],
        help="saved schedules newest-first",
    )
    listing.add_argument("--limit", default=None, metavar="N", help="rows to show, 1-500 (default 50)")
    listing.add_argument("--level", default=None, metavar="LEVEL", help="only this toast level")
    listing.set_defaults(handler=cmd_toast_list)

    show = actions.add_parser(
        "show",
        parents=[STORE_FLAGS],
        help="one schedule with its step table",
    )
    show.add_argument("schedule_id", metavar="ID", help="schedule id, e.g. 1")
    show.set_defaults(handler=cmd_toast_show)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stavegrain",
        description=(
            "Barrel stave moisture log, grain orientation checker and toasting schedule planner. "
            "Standard library only, no install step, one JSON file. Run with no command for the "
            "store overview."
        ),
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"stavegrain {__version__}")
    parser.add_argument(
        "--data",
        dest="data_global",
        metavar="PATH",
        default=None,
        help="store file (default: $STAVEGRAIN_DATA or ./stavegrain_data.json)",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="plain ASCII output, no ANSI colour (NO_COLOR is honoured too)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND", title="commands")
    _add_home(subparsers)
    _add_moisture(subparsers)
    _add_grain(subparsers)
    _add_toast(subparsers)
    return parser


# entry point


def configure_streams() -> None:
    """Keep a redirected terminal readable even if a label slipped past ASCII."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(ValueError, OSError):
            reconfigure(encoding="utf-8", errors="replace")


def _use_colour(args: argparse.Namespace) -> bool:
    if getattr(args, "no_color", False):
        return False
    if os.environ.get("NO_COLOR"):
        return False
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, ValueError):
        return False


def main(argv: Sequence[str] | None = None) -> int:
    configure_streams()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    handler = getattr(args, "handler", None) or getattr(args, "group_handler", None) or cmd_home
    ctx = Context(data_path=resolve_data_path(args), style=Style(_use_colour(args)))
    try:
        return handler(args, ctx)
    except StaveGrainError as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code
    except OSError as exc:
        print(f"i/o failure: {exc.strerror or exc}", file=sys.stderr)
        return EXIT_STORE


if __name__ == "__main__":
    sys.exit(main())
