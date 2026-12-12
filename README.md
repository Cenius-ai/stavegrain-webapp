# StaveGrain — complete Full-stack app command-line tool example app

Clone it. Run it. Own it. **StaveGrain** is a complete, Apache-2.0-licensed command-line tool in Full-stack app — full source, demo data included. StaveGrain is a single-file, standard-library-only Python command-line tool for coopers and barrel-repair woodworkers. Self-host StaveGrain on your own infrastructure, or open it on [cenius.ai](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp) to request changes and get a StaveGrain fresh build.


[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) ![Stack](https://img.shields.io/badge/Stack-Full--stack%20app-3b82f6) [![Built with cenius.ai](https://img.shields.io/badge/Built%20with-cenius.ai-8b5cf6)](https://cenius.ai)

[![Open in cenius.ai](https://img.shields.io/badge/▶%20Open%20%26%20edit%20in-cenius.ai-8b5cf6?style=for-the-badge)](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp)

> **▶ [Open & edit in cenius.ai](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp)** — one click to an editable workspace: describe changes in plain English, get an instant preview, one-click deploy and host. Modifications made on the platform come with full rebrand & relicense rights.

_Local clone? See [Quick start](#quick-start) below. cenius.ai is the zero-setup path._

## Demo

![StaveGrain demo — command-line tool built with Full-stack app](.github/media/hero.gif)

▶ **[See it in action](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp)** — full demo on the project page · [MP4](.github/media/demo.mp4)

## Screenshots

<img src=".github/media/shot-1.png" width="32%" alt="StaveGrain command-line tool screenshot 1"/> <img src=".github/media/shot-2.png" width="32%" alt="StaveGrain command-line tool screenshot 2"/>

## Features

- Moisture reading log
- Grain orientation checker reference
- Toasting schedule planner
- Session-persistent local store

## Quick start

```bash
./install.sh   # installs dependencies + seeds demo data
```

See [`INSTALL.md`](INSTALL.md) for full setup and usage instructions.

## Usage guide

### Overview

Barrel stave moisture log, grain orientation checker and toasting schedule planner.

### Quickstart

```bash
stavegrain --help
## or, if installed from source without symlink:
python -m stavegrain --help
```

### Commands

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

#### Per-command help

```bash
stavegrain --help                # top-level help
stavegrain add --help    # help for `add`
```

### Worked example

1. Verify the CLI is on your PATH: `which stavegrain` (or run via `cargo run --`/`python -m`).
2. Show all subcommands: `stavegrain --help`.
3. Try the first detected subcommand:

```bash
stavegrain add --help
```

### Reference

#### Entry points

| Kind | Name | Source |
|------|------|--------|
| Console script | `stavegrain` | `stavegrain:main` (pyproject.toml) |

#### Surface index (auto-extracted)

_Full guide: [`USAGE.md`](USAGE.md)_

## Architecture

Full-stack app project, delivered as a complete runnable codebase (23 files). Top-level layout: `tests/`. Starting up is just `./install.sh`: it installs what is needed and pre-fills the database so you have data to work with straight away. Step-by-step setup guide: [`INSTALL.md`](INSTALL.md).

## FAQ

### Can I deploy StaveGrain on my own infrastructure?

Everything you need ships in this repo: clone it, run `./install.sh` to install dependencies and seed demo data, then follow [`INSTALL.md`](INSTALL.md) to start it. No external services required.

### Is it possible to white-label StaveGrain for a client?

Yes. You can edit the source directly under the MIT license, or [remix it on cenius.ai](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp) — the platform route grants full rebrand and relicense rights over your derivative.

### Can I build a business on StaveGrain?

Confirmed free for commercial use — MIT terms let you incorporate, resell, or ship it in any product. [LICENSE](LICENSE).

### How is StaveGrain built technically?

The app is built with Full-stack app. What you see in this repo is the full production source, demo data included. Highlights include session-persistent local store.

### What if I want to add features to StaveGrain without coding?

[cenius.ai](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp) handles the implementation. Tell it what you want in everyday words, pick up the updated build. No coding needed.

## License & rebranding

Released under the [Apache License 2.0](LICENSE) (© 2026 Cenius AI) — free for personal and commercial use. The Cenius name/logo are trademarks (see NOTICE).

**Need a customized version?** [Remix this app on cenius.ai](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp) — modifications made on the platform come with **full rebrand & relicense rights** over your derivative.

## Built with cenius.ai

This entire application — code, design, seeded demo data — was generated on **[cenius.ai](https://cenius.ai)** from a plain-English description.

- 🚀 [Build your own app on cenius.ai](https://cenius.ai)
- 🎛️ [Remix StaveGrain on the marketplace](https://cenius.ai/marketplace/p/stavegrain?ref=gh&utm_campaign=stavegrain-webapp) — open it in a workspace, prompt for changes, and ship your own version.

More open-source apps: [the Cenius-ai catalog](https://github.com/Cenius-ai) · [showcase index](https://github.com/Cenius-ai/showcase)
