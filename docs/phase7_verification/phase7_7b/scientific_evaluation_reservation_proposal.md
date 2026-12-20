# Scientific Evaluation Reservation Proposal (82 New Monitoring Villages)

## 1. Non-Overlap Verification
- All `82` proposed new administrative villages (`7` RJ, `10` MP, `10` PB, `10` MH, `10` GJ, `10` OR, `10` KA, `10` BR, `5` AS) have `0` geometric overlap with the existing `100`-site ML dataset (`86` dev, `4` holdout, `10` independent eval).

## 2. Recommended Evaluation Reservation Policy
- Do **not** automatically label all `82` new villages as a new independent test set before human reference validation or cloud/sensor screening.
- Reserve a **geographically stratified 20-village subset** (e.g., `2` villages per new state across distinct agro-climatic zones + `2` RJ replacements) as a **sealed Phase 8 Monitoring Validation Cohort** once `320 m` buffered satellite acquisition is completed, keeping the remaining `62` new villages available for operational monitoring and future active-learning QA.
- Preserve the original `86 / 4 / 10` ML dataset partitions untouched.
