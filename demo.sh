#!/usr/bin/env bash
# StaveGrain scripted demo.
#
#   bash demo.sh
#
# Runs every screen once against a throwaway store, records the terminal
# transcript into demo_output.txt and finishes with the exit-code matrix.
# Nothing here needs the network, a config file or a TTY.
set -euo pipefail
cd "$(dirname "$0")"

PY=python3
command -v "$PY" >/dev/null 2>&1 || PY=python

DEMO_DIR="$PWD/.demo_run"
STORE="$DEMO_DIR/stavegrain_data.json"
TRANSCRIPT="$DEMO_DIR/demo_output.txt"
rm -rf "$DEMO_DIR"
mkdir -p "$DEMO_DIR"
trap 'rm -rf "$DEMO_DIR"' EXIT

export NO_COLOR=1
export STAVEGRAIN_DATA="$STORE"

day() {
  "$PY" -c 'import datetime, sys; print((datetime.date.today() + datetime.timedelta(days=int(sys.argv[1]))).isoformat())' "$1"
}

run() {
  printf '\n$ stavegrain %s\n' "$*"
  "$PY" stavegrain.py "$@"
}

expect_exit() {
  local want="$1"
  local store="$2"
  shift 2
  local got=0
  set +e
  STAVEGRAIN_DATA="$store" "$PY" stavegrain.py "$@" >/dev/null 2>&1
  got=$?
  set -e
  if [ "$got" -ne "$want" ]; then
    printf 'FAIL: expected exit %s, got %s for: stavegrain %s\n' "$want" "$got" "$*" >&2
    return 1
  fi
  printf '  exit %s  %s\n' "$got" "$*"
}

script_demo() {
  echo "StaveGrain demo transcript"
  echo "generated $(date -u '+%Y-%m-%d %H:%M UTC') by demo.sh"
  echo "store: a throwaway file inside $DEMO_DIR (removed when the demo ends)"

  echo
  echo "== 1. home: fresh store, created on first use =========================="
  run home

  echo
  echo "== 2. moisture log: five dated readings across three staves ==========="
  run moisture add --pct 17.6 --date "$(day -12)" --stave S-012 --note "stack top, outside face wet"
  run moisture add --pct 15.8 --date "$(day -9)" --stave S-014 --note "end grain, fresh cut"
  run moisture add --pct 14.6 --date "$(day -5)" --stave S-014 --note "second check after re-stacking"
  run moisture add --pct 12.9 --date "$(day -2)" --stave S-021 --note "kiln-adjacent bay"
  run moisture add --pct 13.4 --date "$(day -1)" --stave S-012 --note "top stave, dry side"
  run moisture list
  run moisture summary
  run moisture list --stave S-014

  echo
  echo "== 3. grain orientation: one favourable lot, one rejected lot =========="
  run grain check --ring-angle 72 --deviation 1.5
  run grain check --ring-angle 24 --deviation 7.5
  run grain reference

  echo
  echo "== 4. toasting: build, override, list and inspect ======================"
  run toast new --level medium
  run toast new --level heavy --temp 130 --hold 40
  run toast list
  run toast show 1

  echo
  echo "== 5. home again: the store now has content ============================"
  run home

  echo
  echo "== 6. exit-code matrix ================================================"
  echo "documented: 0 success, 1 store/IO failure, 2 invalid input, 3 record not found"
  expect_exit 0 "$STORE" home
  expect_exit 2 "$STORE" moisture add --pct 55
  expect_exit 2 "$STORE" moisture add --pct 14.5 --date 2024-13-40
  expect_exit 2 "$STORE" grain check --ring-angle 95 --deviation 2
  expect_exit 2 "$STORE" toast new --level hard
  expect_exit 3 "$STORE" toast show 99

  local corrupt="$DEMO_DIR/corrupt_store.json"
  printf '{not json' > "$corrupt"
  echo
  echo "corrupt store is backed up and the command exits 1:"
  printf '\n$ stavegrain moisture list   (store file holds "{not json")\n'
  set +e
  STAVEGRAIN_DATA="$corrupt" "$PY" stavegrain.py moisture list 2>&1 | sed 's/^/  /'
  local corrupt_code=${PIPESTATUS[0]}
  set -e
  printf '  exit %s\n' "$corrupt_code"
  if [ "$corrupt_code" -ne 1 ]; then
    printf 'FAIL: corrupt store should exit 1, got %s\n' "$corrupt_code" >&2
    return 1
  fi

  echo
  echo "demo complete - every screen rendered seeded content, no network used"
}

if ! script_demo > "$TRANSCRIPT" 2>&1; then
  echo "demo failed - transcript follows" >&2
  cat "$TRANSCRIPT" >&2
  exit 1
fi

cat "$TRANSCRIPT"
cp "$TRANSCRIPT" demo_output.txt
printf '\ntranscript saved to demo_output.txt\n'
