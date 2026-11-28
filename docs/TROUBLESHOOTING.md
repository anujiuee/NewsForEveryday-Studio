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
- MuseTalk import, weights or memory failure: use `python tools/musetalk.py check`; resolve the external runtime integration and test a short clip. The wrapper may require adaptation for your upstream revision.
- No script approval: watch the preview, inspect the stories and follow the emitted approval command yourself. Approval is invalid after input edits.
- Human QA remains pending: actually perform the checks before recording them. An automated pass cannot supply listening or phone-playback evidence.
