# AI-assisted news workflow

This is an operator-assisted pipeline, not an autonomous multi-agent newsroom. The CLI sequences media tools; an operator or separately connected AI assistant performs research, story selection, writing and editorial review. No particular paid chat subscription is required by these scripts.

```mermaid
flowchart TD
  A["Freeze the edition window and collect leads"] --> B["Editor verifies ten events and writes the Hindi script"]
  B --> C["Prepare story posters and motion clips"]
  C --> D["Operator approves the exact script and stories"]
  D --> E["Reuse or acquire narration and check duration"]
  E --> F["Measure and review the short lip-sync clip"]
  F --> G["Render portrait master and run automated QA"]
  G --> H["Package media and create crop proofs"]
  H --> I["Human review and final package"]
```

| Responsibility | Implementation | Output |
| --- | --- | --- |
| Lead collector / scout | `news_collect.py`, optional `news_discovery.py` router suggestions | Retrieved bulletin evidence and candidate stories |
| Fact checker | Operator/assistant verifies primary evidence | Event timestamps, quotes and sources |
| Hindi editor | Operator/assistant authors ten concise stories | `stories.json`, canonical narration |
| Visual producer | `story_images.py`, local ComfyUI | Symbolic artwork, never claimed as authentic footage |
| Script approver | `approve_script.py`, explicit human action | Script/story hash approval |
| Voice producer | `sarvam.py` | Cached per-segment WAV and receipts |
| Presenter animator | `tools/face/`, separately installed MuseTalk and SyncNet | Lip-sync video requiring review |
| Editor | `render_reel.py`, `run_bulletin.py` | Preview, master and changing captions |
| QA reviewer | `qa_reel.py` plus human review | Automated findings and explicitly recorded human checks |
| Packager | `package_reel.py` | Review bundle; no automatic publication |

The router stores real attempts and enforces independent actual routes when used for review. The first-party transport, retrieval and private journal helpers live in `tools/lib/`. Source pages and generated suggestions cannot grant approval or establish an original event time.

`cloud_lipsync.py` is a historical CPU animation helper despite its name; it is not a hosted AI service. Its original portrait and measured landmarks are excluded. The daily runner calibrates with MuseTalk and SyncNet. The standalone historical helper requires custom landmarks for your portrait.
