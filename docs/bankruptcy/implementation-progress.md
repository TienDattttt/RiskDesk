# Implementation ledger — 2026-11-30-bankruptcy-prediction

Plan approved by user: thực hiện kế hoạch.

Ruling: Work on codex/bankruptcy-prediction in the existing checkout to keep the supplied untracked audit and plan available. No merge/push requested. This leaves feature changes visible in the user's checkout.

Ruling: Dataset currency/scale is not independently verified. Release is a research interface using explicit dataset_native units, with a visible restriction against entering VND/USD directly. No currency conversion or claim of verified money-input applicability. Costs: users need compatible dataset-scale figures until units are established.

Pre-flight: updated manual-only specification overrides CSV/batch tasks. Temporal reconstructed labels override company-constant labels. Model state and artifact are independent of distress registry.

Task 1: complete. Label tests first failed on missing module then passed (3). Source hash verified by trainer; unknown follow-up excluded. Primary train/validation/test 48032/6431/8627 rows, 378/54/83 positives.

Task 2: complete. Full three-model CV/grid and evaluated RF release produced. Threshold 0.05893188081035449; test AP .22664, AUC .92922, recall .42169, precision .16509. No estimator refit after test. Training-only min/max added to contract afterward with manifest recalculated; no model/threshold changes. Equivalent vectorized threshold helper tested against sklearn exhaustive selection.

Task 3: complete, pending full-stack regression. Runtime/API tests cover no auth, viewer dependency, unavailable model, malformed payload, unverified currency rejection, huge int, checksum tampering, offline parity and SHAP additivity. Nine research/runtime tests passed without skips after release generated.

Task 4: complete, pending browser QA. Frontend tests 16/16 passed; TypeScript/Vite build passed after resolving schema-name collision by renaming bankruptcy Contribution to BankruptcyContribution. Existing schema names preserved. Full-stack build and browser QA follow latest additions.

Review: fresh source reviewer found score marker clamping changed true coordinate near thresholds below .01. Fixed by preserving raw score position; card padding handles marker endpoints.

Task 5: complete. Disposable full HTTP E2E passed, including legacy workflows and MLflow; fresh research/runtime tests 9/9, backend regression 150/150, no skips. Frontend 16/16; latest TypeScript/Vite Docker build passed. App API/web updated locally and healthy at 8080. Browser visual verification remains unavailable due CUA URL-confidence safety stop; no workaround used.

Ruling: Longer warm-up only in disposable E2E health probes and wait timeout — measured cold SQL/MLflow starts exceeded the original probes — cost is slower reporting of a true startup failure; production probes remain unchanged.

Ruling: Legacy fixtures explicitly disable the optional bankruptcy release and count only distress deserialization — prevent unrelated real-release loading and outdated single-model assumptions — cost is that bankruptcy coverage relies on its dedicated real-artifact tests, which passed separately.

Local HTTP smoke created one viewer test account, immediately deactivated afterward; audit retained. Standalone temporary regression database and helper containers removed. Final E2E stack cleans its own volumes. No merge, push or external publish requested.

Packaging fix: normalize release JSON to LF and force trainer JSON writes to LF. Verified SHA256 of all six staged Git blobs against manifest, then loaded/predicted/explained the canonical release. This avoids Windows Git line-ending conversion breaking cloned artifacts; no model or threshold change.
