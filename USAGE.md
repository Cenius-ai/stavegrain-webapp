# Using stavegrain

## Overview

Barrel stave moisture log, grain orientation checker and toasting schedule planner.

## Quickstart

```bash
stavegrain --help
# or, if installed from source without symlink:
python -m stavegrain --help
```

## Commands

This CLI exposes **11** subcommands. Each was extracted from the source.

| Command | Source file |
|---------|-------------|
| `stavegrain add` | `stavegrain.py` |
| `stavegrain check` | `stavegrain.py` |
| `stavegrain grain` | `stavegrain.py` |
| `stavegrain home` | `stavegrain.py` |
| `stavegrain list` | `stavegrain.py` |
| `stavegrain moisture` | `stavegrain.py` |
| `stavegrain new` | `stavegrain.py` |
| `stavegrain reference` | `stavegrain.py` |
| `stavegrain show` | `stavegrain.py` |
| `stavegrain summary` | `stavegrain.py` |
| `stavegrain toast` | `stavegrain.py` |

### Per-command help

```bash
stavegrain --help                # top-level help
stavegrain add --help    # help for `add`
```

## Worked example

1. Verify the CLI is on your PATH: `which stavegrain` (or run via `cargo run --`/`python -m`).
2. Show all subcommands: `stavegrain --help`.
3. Try the first detected subcommand:

```bash
stavegrain add --help
```

## Reference

### Entry points

| Kind | Name | Source |
|------|------|--------|
| Console script | `stavegrain` | `stavegrain:main` (pyproject.toml) |

### Surface index (auto-extracted)

| Kind | Title | Source file |
|------|-------|-------------|
| command | `add` | `stavegrain.py` |
| command | `check` | `stavegrain.py` |
| command | `grain` | `stavegrain.py` |
| command | `home` | `stavegrain.py` |
| command | `list` | `stavegrain.py` |
| command | `moisture` | `stavegrain.py` |
| command | `new` | `stavegrain.py` |
| command | `reference` | `stavegrain.py` |
| command | `show` | `stavegrain.py` |
| command | `summary` | `stavegrain.py` |
| command | `toast` | `stavegrain.py` |

## Next steps

- Read [INSTALL.md](./INSTALL.md) if anything in the Quickstart didn't work.
- Inspect `.env.example` for the full list of environment variables this project understands.
- See [README.md](./README.md) for the architecture diagram + feature list.
