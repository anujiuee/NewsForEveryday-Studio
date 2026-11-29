# Troubleshooting

| Symptom | Check and next step |
| --- | --- |
| Python imports fail | Activate the checkout's venv and install `python -m pip install -e .`. Run commands from the repository root. |
| Router key/config missing | Follow [SETUP.md](SETUP.md). Keep client JSON private and mode 600. Empty example inventories authorize no models. |
| Router responds but review fails | Verify actual-route metadata, exact provider/model identifiers, quota and modality support. Generic compatible endpoints may lack this contract. |
| ComfyUI checkpoint missing | Set `COMFYUI_DIR`, install an authorized compatible checkpoint, and match the helper's `MODEL` filename. |
| Media executable not found | Install FFmpeg/ffprobe and put them on PATH. Confirm your GPU/runtime separately. |
| QA or approval becomes stale | Preserve the previous files; review the changed inputs and produce new hash-bound evidence. Do not edit receipts to claim approval. |
| GitHub Actions does not run | The CI file is an optional template in `ci/`. Follow [activation instructions](../ci/README.md); publishing credentials need workflow permission. |

## News-specific checks

- Run `python tools/check_setup.py` before authoring. Presence checks are not successful GPU inference.
- Broken Hindi text: verify Pillow RAQM support and a real Devanagari font.
- Missing sounds: run `python tools/make_sfx.py`; it generates local procedural SFX without overwriting existing files.
- Presenter missing: add your authorized image at the documented private path and explicitly approve its identity in policy.
- GPU runtime, weights or import failure: check the MuseTalk, SyncNet and face model locations in [SETUP.md](SETUP.md), then re-run calibration on the saved narration.
- Calibration fails its sync check: inspect the short clip and try a different verified speech passage with `calibrate --at SECONDS` or a one-frame timing adjustment with `--shift FRAMES`. Watch any changed clip with sound before recording review.
- No script approval: run `validate`, review the canonical narration and story evidence, then record approval with `approve_script.py`.
- Human QA remains pending: actually perform the checks before recording them. An automated pass cannot supply listening or phone-playback evidence.
