# AI-assisted news workflow

This is an operator-assisted pipeline, not an autonomous multi-agent newsroom. The CLI sequences media tools; an operator or separately connected AI assistant performs research, story selection, writing and editorial review. No particular paid chat subscription is required by these scripts.

```mermaid
flowchart TD
  A[Create dated bulletin and exact window] --> B[Collect bulletin leads]
  B --> C[Research ten distinct stories against primary evidence]
  C --> D[Write Hindi narration and story metadata]
  D --> E[Generate symbolic artwork and silent preview]
  E --> F[Operator approves exact script hashes]
  F --> G[Sarvam voice and segment timing]
  G --> H[Own presenter / optional MuseTalk]
  H --> I[Render and automated QA]
  I --> J[Human listening, phone, lip-sync and fact review]
  J --> K[Review package / separate publication decision]
```

| Responsibility | Implementation | Output |
| --- | --- | --- |
| Lead collector / scout | `news_discovery.py`, optional FreeLLM suggestions | Retrieved bulletin evidence and candidate stories |
| Fact checker | Operator/assistant verifies primary evidence | Event timestamps, quotes and sources |
| Hindi editor | Operator/assistant authors ten concise stories | `stories.json`, canonical narration |
| Visual producer | `story_images.py`, local ComfyUI | Symbolic artwork, never claimed as authentic footage |
| Script approver | `approve_script.py`, explicit human action | Script/story hash approval |
| Voice producer | `sarvam.py` | Cached per-segment WAV and receipts |
| Presenter animator | `musetalk.py`, separately installed MuseTalk | Lip-sync video requiring review |
| Editor | `render_reel.py`, `run_bulletin.py` | Preview, master and changing captions |
| QA reviewer | `qa_reel.py` plus human review | Automated findings and explicitly recorded human checks |
| Packager | `package_reel.py` | Review bundle; no automatic publication |

The router stores real attempts and enforces independent actual routes when used for review. The first-party transport, retrieval and private journal helpers live in `tools/lib/`. Source pages and generated suggestions cannot grant approval or establish an original event time.

`cloud_lipsync.py` is a historical CPU animation helper despite its name; it is not a hosted AI service. Its original portrait and measured landmarks are excluded. The default pipeline in this public distribution selects MuseTalk and never silently falls back to that portrait-specific helper. Adapt and validate your own landmarks before explicitly choosing it.
