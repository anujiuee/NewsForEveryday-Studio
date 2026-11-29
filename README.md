# News for Everyday · Studio

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) ![Status: experimental](https://img.shields.io/badge/Status-experimental-orange.svg)

An AI-assisted Hindi news bulletin toolkit for ten-story vertical videos: evidence collection, script approval, Sarvam narration, presenter lip-sync, captions, rendering and review packaging.

**Status:** experimental, operator-assisted software. Story verification and editorial decisions need an operator or a separately connected assistant. GPU lip-sync and a complete end-to-end release require validation on your installation. Publication is disabled; no scheduler or automatic upload is provided.

## Highlights

- Fixed preceding 24-hour research window, ten distinct stories and primary-evidence checks.
- Hindi narration with script/story hash approval before voice generation.
- Reusable Sarvam takes and optional shared closing art and narration.
- Hash-bound lip-sync calibration, native portrait geometry checks, and local crop proofs.
- 1080 × 1920 composition with a 55% news area and a 45% presenter area.
- RAQM-shaped Devanagari captions, transition sound tools and review packages.
- Local MuseTalk for final renders, using your approved presenter assets.
- Model suggestions remain evidence to review, never automatic fact approval.

## Cost-conscious by design

**Built for low-cost reel production: free-tier AI routes where available, local rendering, and cached narration on matching reruns.**

- Use authorized free-tier model routes subject to provider availability and quotas.
- Render on your own machine instead of requiring a hosted render service.
- Reuse matching voice audio after compatible edits instead of paying to synthesize the same narration again.
- Keep paid model fallback disabled; an unavailable required route remains a blocker.

Voice credits, local compute, electricity and optional services still contribute to cost. A paid assistant subscription, if used, is separate. Costs vary by narration length, retries, provider terms and hardware. An end-to-end “two reels under $1” result has not yet been measured. See [cost accounting and benchmark method](docs/COSTS.md).

## Start-to-finish workflow

![Twelve-step bulletin workflow with script, sync and media reviews](docs/images/workflow.png)

![Bulletin inputs, editorial tools, media tools and review outputs](docs/images/architecture.png)

Read the [complete workflow walkthrough](docs/WORKFLOW.md) for every stage, review gate, output and failure path. The guide includes editable [Mermaid source](docs/workflow.mmd) and SVG diagrams.

## Documentation

| Guide | What you will find |
| --- | --- |
| [Setup](docs/SETUP.md) | Dependencies, private configuration and external integrations |
| [Workflow](docs/WORKFLOW.md) | Input-to-output sequence, failure paths and diagrams |
| [Agent roles](docs/AGENTS.md) | Responsibilities, tools and handoffs |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common setup failures and next steps |
| [Platform framing and review](docs/PLATFORM-REVIEW.md) | Cover crops, playback checks and review evidence |
| [Review and validation](docs/QUALITY_REVIEW.md) | What was checked and what still needs live validation |
| [Security](SECURITY.md) | Secret handling and private runtime state |
| [Contributing](CONTRIBUTING.md) | Development and offline checks |

## Quick start

Use Linux, Python 3.10+, FFmpeg/ffprobe and a Devanagari font such as Noto Sans Devanagari. Pillow must include RAQM shaping. MuseTalk requires a separately configured compatible GPU environment.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python tools/check_setup.py
python -m unittest discover -s tools -p 'test_*.py'
python tools/run_bulletin.py new
```

The runner initializes today's edition in India Standard Time and saves the cutoff in `research/window.json`. For lead collection, run `python tools/news_collect.py collect YYYY-MM-DD`. The older router-assisted collector remains available through `python tools/run_bulletin.py discover`.

Verify ten original events, save their source evidence, and author the dated `stories.json`. Prepare your visuals and presenter using the [setup guide](docs/SETUP.md). Use the edition date in these commands.

```bash
python tools/run_bulletin.py validate YYYY-MM-DD
python tools/approve_script.py reels/YYYY-MM-DD
python tools/run_bulletin.py preflight YYYY-MM-DD
python tools/run_bulletin.py calibrate YYYY-MM-DD --voice-dir /path/to/takes
python tools/run_bulletin.py calibrate YYYY-MM-DD --reviewed
python tools/run_bulletin.py run YYYY-MM-DD
```

Review the exact narration before approving it. Watch the calibration clip with sound before recording its review. Use `--voice-api` if you want to request new Sarvam takes with your own account. The runner reuses matching saved takes and creates a review package with crop proofs. Complete the final listening, phone, lip-sync and fact checks yourself.

## Your configuration

| Item | Required for | Configuration |
| --- | --- | --- |
| Sarvam key and supported model/speaker | API synthesis | `SARVAM_API_KEY`; voice settings in policy |
| Local FreeLLM router | Assisted discovery | Private client and authorized route inventory |
| ComfyUI installation/checkpoint | Symbolic story images | `COMFYUI_DIR` |
| Own presenter image and approval | Presenter composition/lip-sync | `presenter/previews/presenter-05.png`, policy approval |
| Fonts and generated SFX | Render | System fonts and `tools/make_sfx.py` |
| MuseTalk, SyncNet and compatible GPU environment | Calibration and final lip-sync audit | [Runtime setup and model files](docs/SETUP.md#musetalk-and-portrait-motion) |

See [agent responsibilities](docs/AGENTS.md), [setup and limitations](docs/SETUP.md), [security](SECURITY.md), [contributing](CONTRIBUTING.md) and [third-party terms](THIRD_PARTY_NOTICES.md).

## Repository map

- `tools/`: discovery, approvals, audio, presenter, rendering, QA and packaging.
- `tools/lib/`: first-party retrieval, model transport and signed private journal.
- `config/news-policy.json`: editorial rules and unapproved local configuration.
- `examples/`: placeholder router configuration.
- `docs/`: architecture, setup and known limits.

Private state, account/channel identifiers, original portrait/reference imagery, production stories, model weights and previously recorded approvals are excluded. MIT license covers original project code; provider, model and asset terms are separate.

## Continuous integration

The offline checks are available in [ci/checks.yml](ci/checks.yml). See [activation instructions](ci/README.md) to enable them in GitHub Actions.
