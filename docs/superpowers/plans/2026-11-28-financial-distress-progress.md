# SDD ledger — plan: docs/superpowers/plans/2026-11-28-financial-distress-notebook.md

User approved design and requested implementation with visible notebook outputs for Claude Code review.
Execution: inline in original project path. No Git repository exists; use byte-identical backup, retain ledger instead of Git-dependent worktree/commit/cleanup scripts.
Pre-flight: Task 1 source schema feeds Task 2 mapping; Task 2 explicit feature names and reset-index train feed Task 3; Task 3 locked bundle/predictions feed Task 4. Interfaces consistent.

Task 1: Backup SHA-256 matches original: 7d23c4713b17ded0982d5c8d5381fe2f86071160c077a3b648f290fbc283fc4e. All six source files downloaded and match published SHA-256.
Ruling: Use actual `is_ebit`, discovered in item-level inspection, instead of reconstructing PBT+interest; user-selected EBIT criterion unchanged. Cost if source's EBIT semantics are wrong: accounting proxy interpretation changes, so publish source item names, examples and lack of PDF-level verification.
Ruling: Normalize ordinary-schema signed interest by negation only for reported <=0; 12 positive exceptions become unknown, never abs. Negative COGS in 8,977/9,009 rows supports signed-expense convention. Cost if an excluded positive value is a valid exception: sample shrinks; expose excluded rows for review.

Task 1: complete — isolated venv installed, requirements-lock.txt frozen; Zenodo full index (13,982 records) accessible and verified by published MD5; all six financial files verified by SHA-256.
Task 2: complete — 8 hand-checked logic tests first failed on missing implementations (tests-red.log), then 8/8 passed (tests-green.log), and passed inside clean notebook kernel.
Task 3: complete — first full run 20261128T125934111074Z completed, 13/13 code cells. Train=4115, validation=1264, test=1261; embargo=1256. CV selected HistGradientBoosting (AP=0.6449236653). Validation threshold=0.1410714902387389. Test AP=0.7374758790, F2=0.8542039356 vs prior_bad baseline F2=0.8927000880. No model/threshold retuning after test.
Task 4: in progress — artifact reload and CSV metric checks pass; final clean rerun requested solely for notebook Markdown newline display and Windows joblib process cleanup noise (serial execution, unchanged statistical procedure).

Final review: independent fresh-context reviewer (gpt-6.2-astra) found two Important accounting/data-quality bugs, no Critical. Full results and disposition retained in review/review_findings.md.
Final: fixed minority-interest balance reconciliation — test_consolidated_balance_uses_published_total RED (missing helper) → GREEN; 10/10 logic suite. Published total financing is now compared with assets; component reconciliation retained separately and reported-equity scope disclosed.
Final: fixed quality-invalid lag provenance — test_bad_quality_year_cannot_supply_lag_but_can_supply_label RED (invalid lag retained) → GREEN; 10/10 logic suite. Mask lag from invalid schema/quality years before exact-calendar join; do not discard valid label evidence.
Final: minor (deferred): Missingness percentages do not separately attribute missing numerator vs missing/zero/negative denominator. safe_ratio rejects invalid denominators correctly and has passing regression coverage; detailed cause breakdown remains future reporting improvement.
Earlier runs 20261128T125934111074Z and 20261128T130059465669Z are superseded by the accounting correction rerun. Grid, split years, label criterion, selection metrics and threshold rule stay fixed; do not reuse the earlier winner or threshold.

Task 4: complete — final corrected run 20261128T130545288046Z, 13/13 code cells, 0 error outputs, 6 embedded figures, 10/10 logic tests. Fresh-process artifact reload and metrics/hash checks PASS. Final train=4546, validation=1264, test=1261, eligible company-years=8327. Winner=hist_gradient_boosting; threshold=0.1981257097891893. Test AP=0.757550352475316, F2=0.8448117539026629. Superseded runs excluded from review ZIP. No Git repository, so no branch/merge/push action applies; original and ledger retained.
