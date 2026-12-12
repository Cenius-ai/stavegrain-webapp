#!/usr/bin/env bash
# StaveGrain installer.
#
#   bash install.sh
#
# Runs as an unprivileged user, installs nothing system-wide, starts no service
# and exits 0. StaveGrain itself is standard-library only; the only optional
# step here is the `stavegrain` console script from pyproject.toml.
set -euo pipefail
cd "$(dirname "$0")"

PY=python3
command -v "$PY" >/dev/null 2>&1 || PY=python
command -v "$PY" >/dev/null 2>&1 || {
  echo "error: no python3 interpreter on PATH; StaveGrain needs CPython 3.9+" >&2
  exit 1
}

# 1. interpreter floor
"$PY" -c 'import sys
if sys.version_info < (3, 9):
    sys.exit("error: StaveGrain needs Python 3.9 or newer, found %d.%d" % sys.version_info[:2])'
echo "python: $("$PY" --version 2>&1)"

# 2. project-level install of the optional console script (idempotent).
#    Nothing is required at runtime, so an offline box simply keeps using
#    `python3 stavegrain.py ...`.
if [ "${STAVEGRAIN_SKIP_PIP:-0}" != "1" ] && "$PY" -m pip --version >/dev/null 2>&1; then
  if "$PY" -m pip install --quiet --disable-pip-version-check --no-build-isolation -e . >/dev/null 2>&1; then
    echo "console script: installed (run 'stavegrain --help')"
  else
    echo "console script: skipped - run 'python3 stavegrain.py --help' instead"
  fi
else
  echo "console script: pip unavailable - run 'python3 stavegrain.py --help'"
fi

# 3. self-check: the module must import and expose main()
"$PY" -c 'import stavegrain
assert callable(stavegrain.main), "stavegrain.main is missing"'
echo "self-check: stavegrain imports cleanly"

echo
echo "StaveGrain is ready."
echo "  try:  python3 stavegrain.py home"
echo "  demo: bash demo.sh"
echo "  tests: python3 -m pytest -q"
