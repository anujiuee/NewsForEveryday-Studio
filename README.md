# News for Everyday · Studio

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) ![Status: experimental](https://img.shields.io/badge/Status-experimental-orange.svg)

An AI-assisted Hindi news bulletin toolkit for ten-story vertical videos: evidence collection, script approval, Sarvam narration, optional presenter lip-sync, captions, rendering and review packaging.

**Status:** experimental, operator-assisted software. Story verification and editorial decisions need an operator or a separately connected assistant. GPU lip-sync and a complete end-to-end release require validation on your installation. Publication is disabled; no scheduler or automatic upload is provided.

## Highlights

- Fixed preceding 24-hour research window, ten distinct stories and primary-evidence checks.
- Hindi narration with script/story hash approval before voice generation.
- Reusable per-segment Sarvam audio and duration checks.
- 1080 × 1920 composition with 70% news area and 30% presenter area.
- RAQM-shaped Devanagari captions, transition sound tools and review packages.
- Optional locally installed MuseTalk; own presenter assets and approval required.
- Model suggestions remain evidence to review, never automatic fact approval.

## Cost-conscious by design

**Built for low-cost reel production: free-tier AI routes where available, local rendering, and cached narration on matching reruns.**

- Use authorized free-tier model routes subject to provider availability and quotas.
- Render on your own machine instead of requiring a hosted render service.
- Reuse matching voice audio after compatible edits instead of paying to synthesize the same narration again.
- Keep paid model fallback disabled; an unavailable required route remains a blocker.

Voice credits, local compute, electricity and optional services still contribute to cost. A paid assistant subscription, if used, is separate. Costs vary by narration length, retries, provider terms and hardware. An end-to-end “two reels under $1” result has not yet been measured. See [cost accounting and benchmark method](docs/COSTS.md).

## Start-to-finish workflow

![Complete production workflow](docs/images/workflow.png)

![System components and output artifacts](docs/images/architecture.png)

Read the [complete workflow walkthrough](docs/WORKFLOW.md) for every stage, review gate, output and failure path. Editable [Mermaid source](docs/workflow.mmd) and SVG versions are included; these are architecture diagrams, not screenshots or evidence of a completed production run.

## Documentation

| Guide | What you will find |
| --- | --- |
| [Setup](docs/SETUP.md) | Dependencies, private configuration and external integrations |
| [Workflow](docs/WORKFLOW.md) | Input-to-output sequence, failure paths and diagrams |
| [Agent roles](docs/AGENTS.md) | Responsibilities, tools and handoffs |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common setup failures and next steps |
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
python tools/run_bulletin.py new YYYY-MM-DD
```

Replace `YYYY-MM-DD` with your bulletin date. This creates `reels/<date>/stories.json` with the exact research window. Configure the private router before using discovery:

```bash
python tools/run_bulletin.py discover
```

The collector creates its own timestamped discovery folder. Review its retrieved evidence, verify ten original events against primary sources, and author the dated bulletin's `stories.json`. Discovery suggestions are not a completed bulletin. Configure assets and voice using [the setup guide](docs/SETUP.md), then:

```bash
python tools/run_bulletin.py run YYYY-MM-DD --lipsync musetalk
python tools/run_bulletin.py status YYYY-MM-DD
```

The pipeline stops at script approval and later human QA. Follow the emitted approval command only after checking the exact preview/script. Do not record listening, phone playback, lip-sync quality or fact review until actually performed. Sarvam synthesis can consume account credits.

## Your configuration

| Item | Required for | Configuration |
| --- | --- | --- |
| Sarvam key, supported model/speaker | Speech | `SARVAM_API_KEY`; voice settings in policy |
| Local FreeLLM router | Assisted discovery | Private client and authorized route inventory |
| ComfyUI installation/checkpoint | Symbolic story images | `COMFYUI_DIR` |
| Own presenter image and approval | Presenter composition/lip-sync | `presenter/previews/presenter-05.png`, policy approval |
| Fonts and generated SFX | Render | System fonts and `tools/make_sfx.py` |
| MuseTalk source, weights and environment | Optional trained lip-sync | `vendor/MuseTalk`, `runtime/musetalk-env` |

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