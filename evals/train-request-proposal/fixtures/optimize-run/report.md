# Wording tuned: intent (choice) on vakyn-2

The result holds for this model version. When vakyn-latest moves to a new version, re-run the reserved check (or a drift check) before relying on it.

Start: `intent.v1.request.json` (53dc5b11bd9c). Best: `intent.v2.request.json` (4c7ff97b8e62). Verdict: **promote**.

| Metric | Dev, start | Dev, best | Reserved, start | Reserved, best |
|---|---|---|---|---|
| accuracy | 0.667 | 0.978 | 0.750 | 1.000 |
| right / cases | 30 / 45 | 44 / 45 | 15 / 20 | 20 / 20 |

## Rules added (each with the misses it was written for)

- DSP -> CRD, DSP -> TRF, DSP -> FEE, TRF -> ACC, OTH -> DSP: bare codes; describe what belongs in every option

## Rounds

1. `intent.v2.request.json`: dev 0.978, kept

Model calls used: 130 (estimate was 130).
