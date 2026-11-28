# Production costs and benchmark method

## What the design does to control cost

The workflow uses authorized free-tier AI routes where available and local media tools. Matching narration can be cached and reused after compatible reruns/visual edits. Reuse does not mean different scripts can share the same audio. Quota restrictions, unavailable free routes and failed quality gates remain blockers rather than triggers for automatic paid model fallback.

## What can still cost money

| Cost category | How to account for it |
| --- | --- |
| Model inference | Actual provider charges for successful and failed attempts; record unknown charges as unknown |
| Sarvam narration | Credits/characters consumed, retries and applicable plan charges |
| Rendering and GPU inference | Local hardware use and electricity, or actual rented compute charges |
| Optional services | Hosting, storage, tunnels and licensed dependencies/assets, if used |
| Assistant/tool subscriptions | Report separately if a paid assistant or subscription supports production |
| Initial setup | Report one-time installation/setup costs separately from recurring production |

Free-tier quotas are conditional, not a guarantee of unlimited free production. Local execution avoids a mandatory hosted rendering bill but does not make compute costless. Provider/model receipts do not automatically include subscriptions, electricity, asset rights or voice charges.

## Current evidence

There is no verified end-to-end dollar-per-reel benchmark in this repository. “Two reels under $1” is not a measured result and should not be presented as a guarantee. The documented claim is a design goal of low recurring cost, supported by free-tier routing, local processing and matching-audio reuse.

Sarvam receipts record synthesis characters, hashes and settings; matching segments can be reused. Router receipts record actual model attempts. Neither receipt type alone establishes total dollar cost. Obtain the actual account billing or credit consumption for the measured production runs.

## How to substantiate an under-$1 claim

1. Start from two distinct new scripts and record video duration, language, output settings and hardware.
2. Run both through the documented quality gates to completed reviewable packages. Report publication cost separately if publication is included.
3. Capture actual model, voice and any rented-compute usage, including failed attempts and repairs. Keep private billing evidence out of Git.
4. State the measurement date, applicable price/plan, free-tier allowance, currency conversion and all exclusions. Distinguish incremental API spend from fully allocated cost including subscriptions, setup and local compute.
5. Report both total and per-reel cost. Explain which audio/assets were already cached. A rerender of a previously voiced reel is a separate scenario from a newly narrated reel.
6. Publish only sanitized aggregate results and reproducible conditions. A result from two reels describes that test, not a universal price guarantee.

Once measured, a suitable claim is: “In our dated two-reel benchmark, incremental API spend was $X total under the documented setup.” Link the evidence and cost scope beside the claim.
