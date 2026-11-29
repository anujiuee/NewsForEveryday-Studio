# Complete bulletin workflow

![Workflow overview](images/workflow.png)

## Inputs and prerequisites

Supply your own authorized presenter, licensed fonts and assets, private Sarvam/router configuration and a compatible MuseTalk and SyncNet environment. See [SETUP.md](SETUP.md). This is an operator-assisted pipeline: source verification, Hindi writing and final editorial decisions are not automatically completed by the collector.

## Stage-by-stage handoffs

| Stage | Responsible component | Evidence / output |
| --- | --- | --- |
| Initialize | `run_bulletin.py new DATE` | Dated `stories.json`, empty story list and fixed research window |
| Discover leads | `news_collect.py` or `news_discovery.py` | Lead cards, retrieved pages and candidate suggestions |
| Verify and author | Operator / separately connected assistant | Ten distinct stories, original event evidence, primary sources and Hindi narration |
| Images and preview | `story_images.py`, `render_reel.py` | Per-story posters, moving clips and an optional silent preview |
| Exact script approval | Operator, `approve_script.py` | Approval bound to narration and stories hashes |
| Voice and timing | `sarvam.py`, segment metadata | Cached per-segment WAV, narration track and caption timing |
| Presenter calibration and final render | `tools/face/`, `render_reel.py` | Reviewable calibration clip, full presenter video and 55/45 portrait composition |
| Automated QA | `qa_reel.py` | Decode, media properties, caption checks and actual automated findings |
| Review package | `package_reel.py` | Master, local crop proofs, optional cover, platform copy and QA status |
| Human QA | Operator | Actual listening, phone readability, facts and lip-sync assessment |
| Final package | Re-run QA/packaging with actual results | Reviewable bundle; no automatic uploader or scheduler |

## Research handoff and approval limits

Treat discovery cards as leads. Verify each selected development with primary evidence and independent corroboration before adding it to the edition. See the evidence schema in [SETUP.md](SETUP.md).

The runner generates canonical narration after evidence validation. If you edit the narration or story data, approve the new script before importing, generating or rendering its audio. Exact matches reuse prior takes. Preflight reports timing, input and layout issues before a calibration or render run.

## Failures and completion

Report a verified count if the frozen window yields fewer than ten stories. Add the required visuals and resolve calibration failures before attempting a final render.

The pipeline can create a package with pending human review. That is a review artifact, not release approval. Record human checks only after actually performing them. Re-run packaging after resolving failures. Publication remains a separate manual decision outside these tools.

## Editable flow diagram

```mermaid
flowchart TD
    A[Own assets / private config / dated bulletin] --> B[Collect bulletin leads]
    B --> C[Operator verifies ten original events]
    C --> D[Hindi stories and canonical narration]
    D --> E[Symbolic images and silent preview]
    E --> F{Human approves exact script and story hashes}
    F -->|Revise| D
    F -->|Approve| G[Sarvam segment audio and timing]
    G --> H[Own presenter / trained MuseTalk lip-sync]
    H --> I[FFmpeg render and Devanagari captions]
    I --> J{Automated QA}
    J -->|Fail| D
    J -->|Pass / pending human review| K[Review package]
    K --> L{Actual listening / phone / facts / lip-sync review}
    L -->|Issues| D
    L -->|Pass| M[Final reviewable package]
    M --> N[Separate publication decision; no uploader bundled]
    C -->|Story shortfall| O[Stop; do not backfill older news]
    H -->|Missing runtime / failed inference| P[Stop and record integration failure]
```

## Architecture image and regeneration

![Architecture and artifacts](images/architecture.png)

Editable originals: [workflow SVG](images/workflow.svg), [architecture SVG](images/architecture.svg), and [Mermaid](workflow.mmd). Run `python scripts/render_diagrams.py` to regenerate both PNG/SVG pairs using Pillow. These diagrams describe intended tool flow and gates; they do not certify a completed production bulletin.
