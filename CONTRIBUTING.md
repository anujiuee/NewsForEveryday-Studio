# Contributing

Open an issue describing the problem and reproduction steps, then submit a focused pull request. Include the command used to validate your change. Keep generated videos, provider replies, credentials and account data out of issues and commits. Use synthetic test fixtures.

Maintain factual provenance, independent creator/reviewer separation, immutable script/text checks and publication safeguards. A failed hard gate cannot be replaced by a high aggregate score. Describe GPU/model-dependent checks that were unavailable. Avoid automatic paid-provider fallback.

Run the checks in the README before submitting. Never use real upload endpoints in a test.

Documentation and diagram changes should pass `python scripts/check_repository.py`. Regenerate images with `python scripts/render_diagrams.py`; inspect the PNGs and keep `docs/workflow.mmd` synchronized with the embedded diagram.
