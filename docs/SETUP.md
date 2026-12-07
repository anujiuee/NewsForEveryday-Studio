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

Set a model and speaker supported by your account in `config/news-policy.json` under `voice`. The adapter reads those settings. Validate pronunciation and current rights/credits yourself. No original operator's API key is included. Production synthesis requires a hash-bound approval from `tools/approve_script.py`. Use `--voice-dir` on the runner to import numbered WAVs from a separate directory or `--voice-api` to request only missing takes from Sarvam. The edition uses `00-intro.wav`, `01-<story-id>.wav` through `10-<story-id>.wav`, and `11-outro.wav`. Each take must be mono 24 kHz 16-bit PCM.

## Your presenter and assets

Supply an authorized portrait at `presenter/previews/presenter-05.png` (the historical internal filename, with no image bundled). Inspect it and set `approvals.presenter_identity` true in policy only after your own approval. Do not import another person's likeness or saved approval. The path and optional reel, thumbnail and motion crops are under `presenter` in policy. The motion crop defaults to face detection and can be set as a square `x,y,size`.

Run `python tools/make_sfx.py` to generate original procedural opener/transition sounds. The public policy points to the generated transition. Supply licensed fonts in the documented system locations or `assets/fonts/`. The renderer can use optional original logo artwork at its documented branding path; no original account logo is included.

## Reusable closing assets

Place your own optional shared closing card at `assets/standard-outro/card.png`. To reuse narration, first review an edition's closing take and its receipt. Copy the matching WAV and receipt to `assets/standard-outro/narration.wav` and `assets/standard-outro/narration.receipt.json`. Reuse requires the standard closing line, matching provider, model, speaker and pace, matching text and file hashes, and `production_approved` in the receipt. Keep these media and receipts local. The renderer draws a closing card when shared art is absent and the voice stage follows the selected take import or API path when a shared take is unavailable.

## MuseTalk and portrait motion

The daily render uses MuseTalk 1.5 and SyncNet, supplied separately. Put compatible MuseTalk source and weights under `vendor/MuseTalk` and the SyncNet source containing `SyncNetModel.py` under `vendor/syncnet`. Install compatible Python, PyTorch CUDA, ONNX Runtime GPU, OpenCV, SciPy, Transformers and `python_speech_features` in `runtime/musetalk-env`. Obtain the upstream dependencies and weights under their own terms.

The project carries a low-memory compatibility patch at `patches/musetalk-low-memory.patch`, based on MuseTalk commit `2536eaf`. From the project root, apply it with `git -C vendor/MuseTalk apply ../../patches/musetalk-low-memory.patch`. If it does not apply cleanly to your MuseTalk revision, stop and review upstream changes instead of forcing it. The patch loads UNet checkpoints through CPU memory and honors `MUSETALK_PREPROC_DEVICE` so the wrapper can keep preprocessing models on CPU.

The face tools expect the `yoloface_8n.onnx`, `2dfan4.onnx`, `live_portrait_feature_extractor.onnx`, `live_portrait_motion_extractor.onnx`, `live_portrait_generator_fp32.onnx`, `live_portrait_stitcher.onnx`, `live_portrait_eye_retargeter.onnx` and `syncnet_v2.model` files under `runtime/face-models` by default. If your licensed generator is internally FP16, the optional `tools/face/convert_generator_fp32.py` converts a compatible `live_portrait_generator.onnx`. Install the `asr` extra and a local multilingual faster-whisper small CTranslate2 model under `runtime/huggingface/whisper-small-ct2` for the automatic Hindi transcription check.

Calibrate against the saved narration before attempting a full render. Use `calibrate --at SECONDS --shift FRAMES` to try a different passage or audio conditioning offset. The runner binds preview review to the clip, narration and presenter. Historical experimental helpers remain available as standalone tools.

## Bulletin schema and editorial gates

`run_bulletin.py new` saves the frozen 24-hour cutoff in `research/window.json`. Populate the matching `stories.json` with ten original events. Each story needs an ID, event key, original timestamp with timezone, timestamp quote, category, place, headline, Hindi narration, sensitivity flag, image metadata, and exactly two evidence-backed sources with distinct publishers and organizations. Save each source snapshot under `research/evidence` with its URL, retrieval timestamp and source text. Record its relative path and SHA-256 in the story's source record. Run `validate` to check the schema and generate the canonical narration for approval.

Provide a poster image and accompanying motion clip for each verified story under `images`, named by story ID. Use symbolic illustrations or imagery you are authorized to use and record their provenance. Run preflight to check inputs and timing before GPU work. Record final human checks only after performing them.
