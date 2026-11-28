# Setup, configuration and limits

Install FFmpeg/ffprobe and Noto Sans Devanagari fonts using your OS package manager, then the README Python dependencies. Verify `python -c "from PIL import features; print(features.check('raqm'))"` prints `True` before rendering Hindi.

## Private router configuration

These tools integrate with a local FreeLLM router at `http://127.0.0.1:3001/v1`; the router server is a separate prerequisite and is not bundled. A generic OpenAI-compatible endpoint alone is insufficient: responses must include `_routed_via.platform` and `_routed_via.model`, usage and complete `finish_reason`, with authorized actual routes. Profiles such as `auto:reelstudio` must exist on that server. Configure free routes and provider credentials there privately. This repository does not provision provider accounts or guarantee free availability.

1. Create `~/.config/reelstudio/` with mode 700.
2. Copy `examples/router-client.example.json` there as `router-client.json`, replacing the placeholder with your local router key. Set mode 600.
3. Create `router-inventory.json` from the example and add only routes you have authorized, in the form `{"platform":"provider-name","model":"exact-provider-model-id"}` in its `routes` array. The example is intentionally empty; it cannot authorize inference until you configure it.
4. Export `REEL_ROUTER_CLIENT` and `REEL_ROUTER_INVENTORY` if you use other locations. The optional `REEL_ROUTER_CATALOG` is a read-only router SQLite catalog with `models(platform,model_id,enabled,supports_vision,context_window,tpm_limit)`. No database is distributed.
5. Route/model names in source are inherited candidates, not guarantees of availability. Update them to the exact names configured by your router; validate text, vision and full audio/video capability separately. News transport has a fixed `CANDIDATES` map; tech selects authorized inventory pins.

Copy `.env.example` to `.env` privately if useful, edit it, then export it in a trusted shell with `set -a; . ./.env; set +a`. Python does not load it automatically. Do not commit the result. Keep provider keys out of the inventory, prompts and receipts.

## Local artwork

Install ComfyUI separately, create its Python environment and place a checkpoint you are licensed to use in `models/checkpoints/`. Export `COMFYUI_DIR` to its installation directory. The inherited helper expects `DreamShaperXL_Lightning-SFW.safetensors`; edit its `MODEL` constant if your checkpoint differs. The helper uses loopback port 8188. Check model compatibility and GPU memory before a real run. No checkpoint or third-party artwork is bundled.

## Voice

Export `SARVAM_API_KEY` or run `python tools/sarvam.py configure` to enter it without echo. The private file is `state/secrets/sarvam.key` and is ignored by Git. `python tools/sarvam.py check` reports presence without exposing the value.

Set a model and speaker supported by your account in `config/news-policy.json` under `voice`. The adapter reads those settings. Validate pronunciation and current rights/credits yourself. No original operator's API key is included. Production synthesis requires a hash-bound approval from `tools/approve_script.py`.

## Your presenter and assets

Supply an authorized portrait at `presenter/previews/presenter-05.png` (the historical internal filename, with no image bundled). Inspect it and set `approvals.presenter_identity` true in policy only after your own approval. Do not import another person's likeness or saved approval. A still preview requires this asset even before lip-sync.

Run `python tools/make_sfx.py` to generate original procedural opener/transition sounds. The public policy points to the generated transition. Supply licensed fonts in the documented system locations or `assets/fonts/`. The renderer can use optional original logo artwork at its documented branding path; no original account logo is included.

## MuseTalk and portrait motion

MuseTalk is optional third-party software and weights, excluded here. Obtain it from its official repository, install its documented dependencies in `runtime/musetalk-env` (Python 3.10), and place source at `vendor/MuseTalk`. `python tools/download_musetalk_models.py --help` shows the weight helper; review downloads and license terms first. Then run `python tools/musetalk.py check`.

The wrapper was developed around MuseTalk 1.5 and memory-constrained FP32 operation. Its low-memory path assumes compatible saved-coordinate and CPU-preprocessing support in the installed upstream scripts; a stock upstream revision may require adaptation. The original machine's vendor modifications, environments and weights are not distributed. Treat GPU inference as an integration task, validate a short clip first, and preserve actual errors. `setup_liveportrait.sh` is omitted from this source distribution; install optional LivePortrait yourself if using `presenter_motion.py`.

Run `run_bulletin.py run DATE --lipsync musetalk` to stop if trained lip-sync fails. The default is also MuseTalk. Historical `cloud_lipsync.py` is a CPU-only portrait-specific animation helper, not a cloud service; its landmarks/hash match an excluded private portrait. Explicit `auto`/`cloud` requires adapting and validating your own portrait landmarks and exporting its `NEWS_PRESENTER_SHA256`. The motion helper uses this environment variable too. It is not a drop-in replacement.

## Bulletin schema and editorial gates

`run_bulletin.py new DATE` creates a dated `stories.json` skeleton with research window, intro/outro and an empty story list. Every story needs a unique `id`, `category`, `place`, `headline`, short Hindi `narration`, `sensitive`, `verification`, `event_time_evidence`, `image` metadata, and `sources` with `name`, `url`, `published` timezone-aware timestamps. Follow CLI validation messages. Use actual original event evidence, not a bulletin upload date.

The collector's strict `validate_selection` checks event timestamps and primary-retrieval receipts, while the operator-assisted bulletin runner additionally supports explicitly flagged stories at script approval. Those are different schemas/gates; a candidate or accepted flag does not establish truth. Validate all selected stories with primary evidence. Do not backfill an incomplete ten-story set with older news.

Review the preview, approve the exact script, rerun and inspect generated audio/video. Automated QA and human review remain separate. `--human` only records checks you have performed. Final packaging never grants publication permission. No complete production success or live upload is claimed by the public release.
