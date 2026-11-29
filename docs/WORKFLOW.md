# Complete bulletin workflow

![Workflow overview](images/workflow.png)

## Inputs and prerequisites

Supply your own authorized presenter, licensed fonts and assets, private Sarvam/router configuration and a compatible MuseTalk and SyncNet environment for the daily master. See [SETUP.md](SETUP.md). This is an operator-assisted pipeline: source verification, Hindi writing and final editorial decisions are not automatically completed by the collector.

## Stage-by-stage handoffs

| Stage | Responsible component | Evidence / output |
| --- | --- | --- |
| Initialize | `run_bulletin.py new DATE` | Dated `stories.json` and frozen `research/window.json` |
| Discover leads | `news_collect.py` or `news_discovery.py` | Lead cards, retrieved pages and candidate suggestions |
| Verify and author | Operator / separately connected assistant | Ten distinct stories, original event evidence, primary sources and Hindi narration |
| Images and preview | `story_images.py`, `render_reel.py` | Per-story posters, moving clips and an optional silent preview |
| Exact script approval | Operator, `approve_script.py` | Approval bound to narration and stories hashes |
| Preflight, voice and timing | `run_bulletin.py preflight`, `sarvam.py` | Layout, assets and duration checks. Matching takes and an optional shared closing take |
| Lip-sync calibration | `run_bulletin.py calibrate`, MuseTalk and SyncNet | Short speech clip, measured offset and review bound to the exact clip |
| Full render | `run_bulletin.py run`, `render_reel.py` | 1080 × 1920 master at 30 fps, 55/45 news/presenter layout and optional shared closing art |
| Automated QA | `qa_reel.py` | Full decode, native portrait geometry, caption order and full-length lip-sync evidence |
| Review package | `package_reel.py` | Master, local crop proofs, optional cover, platform copy and QA status |
| Human QA | Operator | Actual listening, phone readability, facts and lip-sync assessment |
| Final package | Re-run QA/packaging with actual results | Reviewable bundle; no automatic uploader or scheduler |

## Research handoff and approval limits

Treat discovery cards as leads. Verify each selected development with primary evidence and independent corroboration before adding it to the edition. See the evidence schema in [SETUP.md](SETUP.md).

Run `validate` to write the canonical narration. Review it and use `tools/approve_script.py reels/YYYY-MM-DD` to record approval. Changes to story data or narration require a new approval. Preflight lists missing takes and visuals and reports the measured duration when all takes are available. The daily master must run from 110 seconds inclusive to 120 seconds exclusive, including transitions.

## Calibration and final review

Use `calibrate YYYY-MM-DD` with saved takes, `--voice-dir` for imports or `--voice-api` for new API requests. Watch the resulting clip with sound before using `calibrate YYYY-MM-DD --reviewed`. The gate combines the SyncNet measurement and the operator’s review of that exact clip. Changes to the audio or portrait invalidate the previous calibration selection. Run `run YYYY-MM-DD` after review to render and audit the full master.

Inspect the packaged master and proof frames. Record the four human checks using `tools/qa_reel.py reels/YYYY-MM-DD --human listening=pass phone=pass lipsync=pass facts=pass` only when all four checks pass. Re-run `tools/package_reel.py reels/YYYY-MM-DD` to refresh the final package. Attach a reviewed JPEG with `--thumbnail PATH` if needed, then re-run the proof tool on the packaged files. See the [platform review guide](PLATFORM-REVIEW.md).

## Failures and completion

Report a verified count if the frozen window yields fewer than ten stories. Add the required visuals and resolve calibration failures before attempting a final render.

An automated pass creates a review package with human checks pending. A completed package can be supplied to a separate manual publishing workflow.

## Editable flow diagram

```mermaid
flowchart TD
    A["Initialize today’s edition and freeze the 24-hour window"] --> B["Collect and group news leads"]
    B --> C{"Ten original events verified?"}
    C -->|Shortfall| STOP["Report the verified count"]
    C -->|Yes| D["Save primary and independent evidence, write Hindi narration"]
    D --> E["Validate the edition and prepare posters and motion clips"]
    E --> F{"Operator approves the exact script and stories?"}
    F -->|Revise| D
    F -->|Approve| G["Preflight; reuse, import or synthesize matching takes"]
    G --> H["Create the short MuseTalk clip and measure sync"]
    H --> I{"Calibration passes and the exact clip is reviewed?"}
    I -->|Repair and retry| H
    I -->|Yes| J["Render the 1080 × 1920 master and audit full-length sync"]
    J --> K{"Automated QA passes?"}
    K -->|Repair affected inputs| J
    K -->|Yes| L["Create review package and portrait / cover proofs"]
    L --> M{"Human listening, phone, lip-sync and fact checks pass?"}
    M -->|Repair and re-review| J
    M -->|Yes| N["Refresh the final review package"]
    N --> O["Separate manual platform review and publication decision"]
```

## Architecture image and regeneration

![Architecture and artifacts](images/architecture.png)

Open the [workflow SVG](images/workflow.svg), [architecture SVG](images/architecture.svg) or [Mermaid source](workflow.mmd) for editable versions. Run `python scripts/render_diagrams.py` to regenerate the PNG/SVG pairs with Pillow after changing the diagram labels.
