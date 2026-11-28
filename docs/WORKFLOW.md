# Complete bulletin workflow

![Workflow overview](images/workflow.png)

## Inputs and prerequisites

Supply your own authorized presenter, licensed fonts and assets, private Sarvam/router configuration and a compatible optional MuseTalk environment. See [SETUP.md](SETUP.md). This is an operator-assisted pipeline: source verification, Hindi writing and final editorial decisions are not automatically completed by the collector.

## Stage-by-stage handoffs

| Stage | Responsible component | Evidence / output |
| --- | --- | --- |
| Initialize | `run_bulletin.py new DATE` | Dated `stories.json`, empty story list and fixed research window |
| Discover leads | `news_discovery.py` | Timestamped discovery folder, retrieved pages and candidate suggestions |
| Verify and author | Operator / separately connected assistant | Ten distinct stories, original event evidence, primary sources and Hindi narration |
| Images and preview | `story_images.py`, `render_reel.py` | Symbolic images and silent watermarked preview |
| Exact script approval | Operator, `approve_script.py` | Approval bound to narration and stories hashes |
| Voice and timing | `sarvam.py`, segment metadata | Cached per-segment WAV, narration track and caption timing |
| Presenter and final render | `musetalk.py`, `render_reel.py` | Own approved presenter video, 70/30 composition and changing captions |
| Automated QA | `qa_reel.py` | Decode, media properties, caption checks and actual automated findings |
| Review package | `package_reel.py` | Master, cover/copy and QA information, potentially pending human checks |
| Human QA | Operator | Actual listening, phone readability, facts and lip-sync assessment |
| Final package | Re-run QA/packaging with actual results | Reviewable bundle; no automatic uploader or scheduler |

## Research handoff and approval limits

Discovery creates a separate timestamped folder, not a filled daily bulletin. Transfer verified information into the dated `stories.json` after checking primary evidence. The collector's strict selection validator and the runner's authoring schema are different; the runner supports explicit acceptance of flagged stories. Such acceptance does not establish an original event time or replace fact-checking. See the exact schema and limitations in [SETUP.md](SETUP.md).

The runner writes canonical narration only after basic story validation. It makes a silent preview, then pauses for the operator's exact-script approval before spending voice credits. Follow the command it prints after actually reviewing the script. Changed narration/stories invalidate that approval. Matching audio is reused rather than overwritten.

## Failures and completion

A ten-story shortfall is a research blocker; never invent facts or fill it with older news. Missing images can continue as reviewable color cards; they are not authentic news footage. Missing or failed trained lip-sync stops the default MuseTalk path. The explicit historical CPU fallback needs custom portrait landmarks and is not equivalent to trained lip-sync.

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
