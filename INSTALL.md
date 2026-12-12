# StaveGrain installation

StaveGrain is one Python file with no third-party runtime dependencies. There is
no server to start, no database to provision and no network access at any point.

## 1. Prerequisites

| requirement | detail |
| --- | --- |
| Python | CPython **3.9 or newer** (`python3 --version`), on Linux, macOS or Windows |
| third-party packages | **none** for the tool itself - only `argparse`, `json`, `datetime`, `math`, `os`, `pathlib`, `tempfile` from the standard library |
| system packages | none - no compiler, no `libsqlite3-dev`, no package manager needed |

Nothing has to be installed system-wide. Do not use `sudo`.

## 2. Install (optional, and quick)

```bash
bash install.sh
```

The installer only:

1. checks that the interpreter is Python 3.9 or newer,
2. best-effort installs the optional `stavegrain` console script from
   `pyproject.toml` (`pip install -e .`, skipped cleanly if pip is unavailable),
3. runs an import self-check so a broken checkout fails here and not later.

It installs **no** services, starts no background process and exits 0. Skipping
it is fine: `python3 stavegrain.py ...` works from a fresh clone.

## 3. Verify the checkout

```bash
python3 stavegrain.py --version     # stavegrain 0.1.0
python3 stavegrain.py home          # store overview, creates ./stavegrain_data.json
```

If you installed the console script you can drop the `python3 stavegrain.py`
prefix and simply run `stavegrain home`.

## 4. Seed / demo data

StaveGrain has no seed step and needs none: the store is created on first use and
the demo writes its own sample lot into a throwaway directory.

```bash
bash demo.sh        # exercises every screen, writes demo_output.txt
```

`demo.sh` covers an empty store, five dated moisture readings with a list and a
summary, a FAVOURABLE and a REJECT grain check with the reference card, and a
toast build/list/show run, then prints the exit-code matrix. It exits 0 and needs
no network, config file or TTY.

## 5. Run in "dev"

There is nothing to serve - StaveGrain *is* the command line tool:

```bash
python3 stavegrain.py moisture add --pct 14.5 --stave S-014
python3 stavegrain.py moisture list
python3 stavegrain.py grain check --ring-angle 72 --deviation 1.5
python3 stavegrain.py toast new --level medium
```

Store location: `./stavegrain_data.json` by default. Override per run with
`--data PATH` or globally with `STAVEGRAIN_DATA=/path/to/lot42.json`.

## 6. Tests

```bash
python3 -m pytest -q
```

The suite is the only thing that needs a third-party package (pytest, declared
and pinned under `[project.optional-dependencies] test` in `pyproject.toml`). If
it is missing:

```bash
python3 -m pip install -e ".[test]"
```

78 tests, no network, no fixtures to download: every test drives the real CLI in
a temporary directory.

## 7. Uninstall

Delete the checkout and, if you want the log gone too, `stavegrain_data.json`
plus any `stavegrain_data.json.bak-*` backups. If you installed the console
script, `python3 -m pip uninstall stavegrain`.
