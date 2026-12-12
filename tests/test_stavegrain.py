"""Behaviour tests for the StaveGrain CLI.

Every test drives the real command line in a throwaway directory, so what is
asserted here is exactly what a user or the demo transcript sees.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "stavegrain.py"

sys.path.insert(0, str(ROOT))
import stavegrain  # noqa: E402  (import after the path fix)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def run_cli(cwd: Path, *args: str, expect: int | None = 0, env_extra: dict | None = None):
    """Run the CLI in ``cwd`` with a throwaway store and no inherited state."""
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "NO_COLOR": "1",
        "STAVEGRAIN_DATA": str(Path(cwd) / "store.json"),
        "PYTHONIOENCODING": "utf-8",
    }
    if env_extra:
        environment.update(env_extra)
    proc = subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(cwd),
        env=environment,
        capture_output=True,
        text=True,
    )
    if expect is not None:
        assert proc.returncode == expect, (
            f"exit {proc.returncode} != {expect}\n"
            f"command: stavegrain {' '.join(args)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def store_document(cwd: Path) -> dict:
    return json.loads((Path(cwd) / "store.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# T1 - store lifecycle, argparse surface
# --------------------------------------------------------------------------- #


def test_home_creates_schema_version_1_store(tmp_path):
    assert not (tmp_path / "store.json").exists()
    proc = run_cli(tmp_path, "home")
    document = store_document(tmp_path)
    assert document["schema_version"] == 1
    assert document["readings"] == []
    assert document["schedules"] == []
    assert document["counters"] == {"reading": 0, "schedule": 0}
    assert "0 readings, 0 schedules" in proc.stdout
    assert "stavegrain moisture add --pct 14.5" in proc.stdout
    assert "stavegrain toast new --level medium" in proc.stdout
    assert str(tmp_path / "store.json") in proc.stdout


def test_bare_invocation_prints_home_and_exits_zero(tmp_path):
    proc = run_cli(tmp_path)
    assert "0 readings, 0 schedules" in proc.stdout
    assert (tmp_path / "store.json").exists()


def test_stavegrain_data_env_var_overrides_the_default_path(tmp_path):
    target = tmp_path / "nested" / "lot42.json"
    proc = run_cli(tmp_path, "home", env_extra={"STAVEGRAIN_DATA": str(target)})
    assert target.exists()
    assert str(target) in proc.stdout


def test_data_flag_wins_over_the_environment(tmp_path):
    flagged = tmp_path / "flagged.json"
    proc = run_cli(tmp_path, "--data", str(flagged), "home")
    assert flagged.exists()
    assert str(flagged) in proc.stdout


def test_help_lists_every_command_and_the_exit_code_contract(tmp_path):
    proc = run_cli(tmp_path, "--help")
    for command in ("home", "moisture", "grain", "toast"):
        assert command in proc.stdout
    for code_line in ("0  success", "1  store or IO failure", "2  invalid input", "3  record not found"):
        assert code_line in proc.stdout


def test_version_flag(tmp_path):
    proc = run_cli(tmp_path, "--version")
    assert stavegrain.__version__ in proc.stdout


def test_group_command_without_action_prints_its_own_help(tmp_path):
    proc = run_cli(tmp_path, "moisture")
    assert "add" in proc.stdout and "list" in proc.stdout and "summary" in proc.stdout


# --------------------------------------------------------------------------- #
# T2 - moisture add
# --------------------------------------------------------------------------- #


def test_first_reading_creates_the_store_in_the_same_run(tmp_path):
    proc = run_cli(tmp_path, "moisture", "add", "--pct", "14.5")
    reading = store_document(tmp_path)["readings"][0]
    assert proc.stdout.strip().startswith("saved reading #1 ")
    assert reading["moisture_pct"] == 14.5
    assert reading["stave_label"] == ""
    assert reading["note"] == ""
    assert len(reading["measured_on"]) == 10


def test_add_keeps_date_and_stave_label_exactly(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "14.5", "--date", "2024-05-01", "--stave", "S-014",
            "--note", "end grain, fresh cut")
    reading = store_document(tmp_path)["readings"][0]
    assert reading["measured_on"] == "2024-05-01"
    assert reading["stave_label"] == "S-014"
    assert reading["note"] == "end grain, fresh cut"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--pct", "55"), "invalid --pct 55.0: expected 4.0-40.0"),
        (("--pct", "3.9"), "invalid --pct 3.9: expected 4.0-40.0"),
        (("--pct", "14.5", "--date", "2024-13-40"), "invalid --date 2024-13-40: expected YYYY-MM-DD"),
    ],
)
def test_add_rejects_bad_input_and_stores_nothing(tmp_path, args, message):
    proc = run_cli(tmp_path, "moisture", "add", *args, expect=2)
    assert message in proc.stderr
    if (tmp_path / "store.json").exists():
        assert store_document(tmp_path)["readings"] == []


def test_add_rejects_an_over_long_note(tmp_path):
    proc = run_cli(tmp_path, "moisture", "add", "--pct", "14.5", "--note", "x" * 141, expect=2)
    assert "expected at most 140 characters" in proc.stderr


# --------------------------------------------------------------------------- #
# T3 - moisture list
# --------------------------------------------------------------------------- #


def test_list_orders_newest_measured_first_with_created_at_tiebreak(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "10.0", "--date", "2024-05-01", "--stave", "A")
    run_cli(tmp_path, "moisture", "add", "--pct", "11.0", "--date", "2024-05-03", "--stave", "B")
    run_cli(tmp_path, "moisture", "add", "--pct", "12.0", "--date", "2024-05-02", "--stave", "C")
    run_cli(tmp_path, "moisture", "add", "--pct", "13.0", "--date", "2024-05-02", "--stave", "D")

    proc = run_cli(tmp_path, "moisture", "list")
    positions = {label: proc.stdout.index(f" {label} ") for label in ("A", "B", "C", "D")}
    assert positions["B"] < positions["D"] < positions["C"] < positions["A"]


def test_list_empty_state_invites_the_first_reading(tmp_path):
    proc = run_cli(tmp_path, "moisture", "list")
    assert "no readings yet - add one with: stavegrain moisture add --pct 14.5" in proc.stdout


def test_list_filters_by_stave_and_reports_a_no_match_state(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "14.0", "--stave", "S-014")
    run_cli(tmp_path, "moisture", "add", "--pct", "15.0", "--stave", "S-012")
    matching = run_cli(tmp_path, "moisture", "list", "--stave", "S-014")
    assert "S-014" in matching.stdout
    assert "S-012" not in matching.stdout

    missing = run_cli(tmp_path, "moisture", "list", "--stave", "S-999")
    assert "no readings for stave 'S-999'" in missing.stdout


def test_list_respects_limit(tmp_path):
    for value in ("12.0", "13.0", "14.0"):
        run_cli(tmp_path, "moisture", "add", "--pct", value)
    proc = run_cli(tmp_path, "moisture", "list", "--limit", "2")
    assert "2 of 3" in proc.stdout


# --------------------------------------------------------------------------- #
# T4 - moisture summary
# --------------------------------------------------------------------------- #


def test_summary_computes_stats_and_grades_the_latest_reading(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "12.0", "--date", "2024-05-01")
    run_cli(tmp_path, "moisture", "add", "--pct", "14.0", "--date", "2024-05-02")
    run_cli(tmp_path, "moisture", "add", "--pct", "17.5", "--date", "2024-05-03")

    out = run_cli(tmp_path, "moisture", "summary").stdout
    assert "count     3" in out
    assert "min       12.0 %" in out
    assert "max       17.5 %" in out
    assert "mean      14.5 %" in out
    assert "latest    2024-05-03 17.5 % -> too wet (band 12.0-16.0 %)" in out


def test_summary_bands_dry_and_in_band(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "9.4", "--date", "2024-05-01")
    assert "-> too dry (band 12.0-16.0 %)" in run_cli(tmp_path, "moisture", "summary").stdout
    run_cli(tmp_path, "moisture", "add", "--pct", "13.2", "--date", "2024-05-09")
    assert "-> in band (band 12.0-16.0 %)" in run_cli(tmp_path, "moisture", "summary").stdout


def test_summary_empty_state(tmp_path):
    proc = run_cli(tmp_path, "moisture", "summary")
    assert "no readings yet" in proc.stdout


# --------------------------------------------------------------------------- #
# T5 - grain check and the verdict precedence
# --------------------------------------------------------------------------- #


def test_grain_check_favourable_stave(tmp_path):
    out = run_cli(tmp_path, "grain", "check", "--ring-angle", "72", "--deviation", "1.5").stdout
    assert "runout 7.9 mm" in out
    assert "VERDICT     FAVOURABLE" in out
    assert "quarter-sawn (60-90)" in out
    assert "straight (0-2.0)" in out
    assert (
        "reason      runout 7.9 mm over 300 mm -> favourable "
        "(favourable <= 10.5, acceptable <= 31.5, reject > 31.5)"
    ) in out


def test_runout_outranks_deviation_on_a_tie(tmp_path):
    out = run_cli(tmp_path, "grain", "check", "--ring-angle", "75", "--deviation", "8").stdout
    assert "VERDICT     REJECT" in out
    assert "runout 42.2 mm" in out
    assert "deciding    runout" in out


def test_ring_angle_decides_when_runout_is_clean(tmp_path):
    out = run_cli(tmp_path, "grain", "check", "--ring-angle", "20", "--deviation", "1.0").stdout
    assert "VERDICT     REJECT" in out
    assert "deciding    ring angle" in out
    assert "flat 0-29" in out


def test_acceptable_verdict_names_the_runout_that_caused_it(tmp_path):
    out = run_cli(tmp_path, "grain", "check", "--ring-angle", "70", "--deviation", "4").stdout
    assert "VERDICT     ACCEPTABLE" in out
    assert "deciding    runout" in out
    assert "slight (>2.0-6.0)" in out


def test_all_three_checks_favourable_is_favourable(tmp_path):
    out = run_cli(tmp_path, "grain", "check", "--ring-angle", "90", "--deviation", "0").stdout
    assert "VERDICT     FAVOURABLE" in out
    assert "runout 0.0 mm" in out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--ring-angle", "95", "--deviation", "2"), "invalid --ring-angle 95.0: expected 0-90"),
        (("--ring-angle", "72", "--deviation", "50"), "invalid --deviation 50.0: expected 0-45"),
        (("--ring-angle", "-1", "--deviation", "2"), "invalid --ring-angle -1.0: expected 0-90"),
    ],
)
def test_grain_check_rejects_out_of_range_angles(tmp_path, args, message):
    proc = run_cli(tmp_path, "grain", "check", *args, expect=2)
    assert message in proc.stderr


def test_grain_check_never_creates_the_store(tmp_path):
    run_cli(tmp_path, "grain", "check", "--ring-angle", "72", "--deviation", "1.5")
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# T6 - grain reference
# --------------------------------------------------------------------------- #


def test_grain_reference_prints_every_boundary_formula_and_precedence(tmp_path):
    out = run_cli(tmp_path, "grain", "reference").stdout
    for boundary in ("straight", "0-2.0", "slight", ">2.0-6.0", "severe", ">6.0"):
        assert boundary in out
    for boundary in ("quarter-sawn", "60-90", "semi-rift", "30-59", "flat", "0-29"):
        assert boundary in out
    for boundary in ("<= 10.5", "10.5 < r <= 31.5", "> 31.5"):
        assert boundary in out
    assert "runout_mm = round(300 * tan(radians(abs(deviation))), 1)" in out
    assert "runout > ring angle > deviation" in out


def test_grain_reference_never_touches_the_store(tmp_path):
    run_cli(tmp_path, "grain", "reference")
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# T7 - toast templates, overrides and validation
# --------------------------------------------------------------------------- #


def test_toast_new_medium_clock_and_total(tmp_path):
    out = run_cli(tmp_path, "toast", "new", "--level", "medium").stdout
    for clock in ("0-15", "15-25", "25-45", "45-65"):
        assert clock in out
    assert "total       65 min" in out
    assert "final hold  100.0 C" in out
    assert "overrides   none" in out


def test_toast_new_hold_override_recomputes_the_clock(tmp_path):
    out = run_cli(tmp_path, "toast", "new", "--level", "medium", "--hold", "30").stdout
    assert "45-75" in out
    assert "total       75 min" in out
    assert "hold overridden" in out
    schedule = store_document(tmp_path)["schedules"][0]
    assert schedule["total_min"] == 75
    assert schedule["hold_overridden"] is True
    assert schedule["temp_overridden"] is False
    assert [step["duration_min"] for step in schedule["steps"]] == [15, 10, 20, 30]


def test_toast_new_temp_override_touches_only_the_final_hold(tmp_path):
    out = run_cli(tmp_path, "toast", "new", "--level", "light", "--temp", "95").stdout
    assert "total       50 min" in out
    assert "temp overridden" in out
    schedule = store_document(tmp_path)["schedules"][0]
    assert [step["target_temp_c"] for step in schedule["steps"]] == [50.0, 50.0, 80.0, 95.0]
    assert schedule["final_hold_temp_c"] == 95.0
    assert schedule["temp_overridden"] is True


def test_toast_new_accepts_mixed_case_and_underscore_levels(tmp_path):
    run_cli(tmp_path, "toast", "new", "--level", "Light")
    run_cli(tmp_path, "toast", "new", "--level", "MEDIUM_PLUS", "--hold", "30")
    levels = [schedule["level"] for schedule in store_document(tmp_path)["schedules"]]
    assert levels == ["light", "medium-plus"]


def test_toast_new_rejects_an_unknown_level_and_lists_the_accepted_ones(tmp_path):
    proc = run_cli(tmp_path, "toast", "new", "--level", "hard", expect=2)
    assert "light, medium, medium-plus, heavy" in proc.stderr


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--level", "medium", "--temp", "95"), "temp 95.0 is below the final ramp target 100.0 C"),
        (("--level", "medium", "--temp", "300"), "invalid --temp 300.0: expected 40-260"),
        (("--level", "medium", "--hold", "0"), "invalid --hold 0: expected 1-600"),
    ],
)
def test_toast_new_rejects_impossible_overrides(tmp_path, args, message):
    proc = run_cli(tmp_path, "toast", "new", *args, expect=2)
    assert message in proc.stderr
    if (tmp_path / "store.json").exists():
        assert store_document(tmp_path)["schedules"] == []


def test_every_level_template_totals_the_sum_of_its_steps(tmp_path):
    for level in ("light", "medium", "medium-plus", "heavy"):
        run_cli(tmp_path, "toast", "new", "--level", level)
    for schedule in store_document(tmp_path)["schedules"]:
        assert schedule["total_min"] == sum(step["duration_min"] for step in schedule["steps"])
        assert len(schedule["steps"]) == 4
        assert [step["kind"] for step in schedule["steps"]] == ["ramp", "hold", "ramp", "hold"]
        assert schedule["steps"][0]["start_min"] == 0
        assert schedule["steps"][-1]["end_min"] == schedule["total_min"]


# --------------------------------------------------------------------------- #
# T8 - toast list
# --------------------------------------------------------------------------- #


def test_toast_list_is_newest_first_with_override_markers(tmp_path):
    run_cli(tmp_path, "toast", "new", "--level", "light")
    run_cli(tmp_path, "toast", "new", "--level", "medium", "--hold", "30")
    out = run_cli(tmp_path, "toast", "list").stdout
    assert out.index("medium") < out.index("light")
    assert "75 min" in out
    assert "(hold*)" in out
    assert "50 min" in out


def test_toast_list_marks_a_temp_override(tmp_path):
    run_cli(tmp_path, "toast", "new", "--level", "light", "--temp", "95")
    out = run_cli(tmp_path, "toast", "list").stdout
    assert "95.0 C*" in out


def test_toast_list_empty_state(tmp_path):
    proc = run_cli(tmp_path, "toast", "list")
    assert "no schedules yet - try: stavegrain toast new --level medium" in proc.stdout


# --------------------------------------------------------------------------- #
# T9 - toast show
# --------------------------------------------------------------------------- #


def test_toast_show_prints_the_full_step_table(tmp_path):
    run_cli(tmp_path, "toast", "new", "--level", "medium")
    out = run_cli(tmp_path, "toast", "show", "1").stdout
    assert "level medium" in out
    assert "total 65 min" in out
    for clock in ("0-15", "15-25", "25-45", "45-65"):
        assert clock in out
    assert out.count("| ramp |") == 2 and out.count("| hold |") == 2


def test_toast_show_unknown_id_lists_saved_ids(tmp_path):
    run_cli(tmp_path, "toast", "new", "--level", "light")
    run_cli(tmp_path, "toast", "new", "--level", "heavy")
    proc = run_cli(tmp_path, "toast", "show", "99", expect=3)
    assert "no schedule #99; saved ids: 1, 2" in proc.stderr


def test_toast_show_with_no_schedules_saved(tmp_path):
    proc = run_cli(tmp_path, "toast", "show", "1", expect=3)
    assert "no schedules saved yet" in proc.stderr


# --------------------------------------------------------------------------- #
# T10 - store hardening
# --------------------------------------------------------------------------- #


def test_corrupt_store_is_backed_up_and_left_untouched(tmp_path):
    store = tmp_path / "store.json"
    store.write_text("{not json", encoding="utf-8")
    proc = run_cli(tmp_path, "moisture", "add", "--pct", "14", expect=1)
    backups = list(tmp_path.glob("store.json.bak-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{not json"
    assert store.read_text(encoding="utf-8") == "{not json"
    assert backups[0].name in proc.stderr


def test_unknown_schema_version_is_refused_with_a_backup(tmp_path):
    store = tmp_path / "store.json"
    store.write_text(json.dumps({"schema_version": 2, "readings": [], "schedules": [], "counters": {}}),
                     encoding="utf-8")
    proc = run_cli(tmp_path, "home", expect=1)
    assert "unsupported schema_version 2 (expected 1)" in proc.stderr
    assert len(list(tmp_path.glob("store.json.bak-*"))) == 1


def test_stray_temp_file_is_ignored_and_no_reading_is_lost(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "14.2", "--date", "2024-05-02")
    (tmp_path / "store.json.tmp").write_text("leftover from an interrupted run", encoding="utf-8")
    out = run_cli(tmp_path, "moisture", "list").stdout
    assert "14.2" in out
    assert len(store_document(tmp_path)["readings"]) == 1


def test_writes_are_atomic_and_leave_no_temp_files_behind(tmp_path):
    for value in ("12.5", "13.5", "14.5"):
        run_cli(tmp_path, "moisture", "add", "--pct", value)
    leftovers = [path.name for path in tmp_path.iterdir() if path.name.endswith(".tmp")]
    assert leftovers == []
    assert len(store_document(tmp_path)["readings"]) == 3


def test_store_survives_a_hand_edit_that_dropped_the_counters(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "14.0")
    document = store_document(tmp_path)
    document.pop("counters")
    (tmp_path / "store.json").write_text(json.dumps(document), encoding="utf-8")
    proc = run_cli(tmp_path, "moisture", "add", "--pct", "15.0")
    assert "saved reading #2" in proc.stdout


# --------------------------------------------------------------------------- #
# T11 - home overview
# --------------------------------------------------------------------------- #


def test_home_reports_counts_and_the_latest_records(tmp_path):
    run_cli(tmp_path, "moisture", "add", "--pct", "13.5", "--date", "2024-05-01", "--stave", "S-014")
    run_cli(tmp_path, "moisture", "add", "--pct", "15.5", "--date", "2024-05-04", "--stave", "S-012")
    run_cli(tmp_path, "toast", "new", "--level", "medium")
    out = run_cli(tmp_path, "home").stdout
    assert "schema          1" in out
    assert "2 readings, 1 schedule" in out
    assert "2024-05-04  15.5 %  -> in band (band 12.0-16.0 %)" in out
    assert "#1 medium  total 65 min  final hold 100.0 C" in out


# --------------------------------------------------------------------------- #
# unit-level checks on the grading engine and the store helpers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("deviation", "expected"),
    [(0.0, 0.0), (1.5, 7.9), (2.0, 10.5), (6.0, 31.5), (8.0, 42.2), (45.0, 300.0)],
)
def test_runout_formula(deviation, expected):
    assert stavegrain.runout_mm(deviation) == expected
    assert stavegrain.runout_mm(deviation) == round(300 * math.tan(math.radians(deviation)), 1)


@pytest.mark.parametrize(
    ("value", "name"),
    [(0.0, "straight"), (2.0, "straight"), (2.1, "slight"), (6.0, "slight"), (6.1, "severe"), (45.0, "severe")],
)
def test_deviation_class_boundaries(value, name):
    assert stavegrain.classify_deviation(value).name == name


@pytest.mark.parametrize(
    ("value", "name"),
    [(90.0, "quarter-sawn"), (60.0, "quarter-sawn"), (59.9, "semi-rift"), (30.0, "semi-rift"),
     (29.9, "flat"), (0.0, "flat")],
)
def test_ring_angle_class_boundaries(value, name):
    assert stavegrain.classify_ring_angle(value).name == name


@pytest.mark.parametrize(
    ("value", "grade"),
    [(0.0, "favourable"), (10.5, "favourable"), (10.6, "acceptable"), (31.5, "acceptable"), (31.6, "reject")],
)
def test_runout_band_boundaries(value, grade):
    assert stavegrain.classify_runout(value).grade == grade


def test_verdict_pick_prefers_the_most_severe_grade():
    assert stavegrain.GRADE_RANK["favourable"] < stavegrain.GRADE_RANK["acceptable"] < stavegrain.GRADE_RANK["reject"]


def test_render_table_keeps_columns_aligned():
    lines = stavegrain.render_table(["id", "date"], [["1", "2024-05-01"], ["22", "2024-05-02"]],
                                    aligns=["r", "l"])
    widths = {len(line) for line in lines}
    assert len(widths) == 1
    assert lines[3].startswith("|  1 |")


def test_store_round_trips_through_its_document():
    store = stavegrain.Store()
    store.readings.append(
        stavegrain.Reading(1, "2024-05-01", 14.5, "S-014", "end grain", "2024-05-01T09:00:00+00:00")
    )
    store.reading_seq = 1
    restored = stavegrain.Store.from_document(store.to_document())
    assert restored.readings == store.readings
    assert restored.next_reading_id() == 2
