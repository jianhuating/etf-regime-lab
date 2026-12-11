# ETF Regime Lab — R04 Stage A Implementation Assignment

**Specification:** R04-Stage-A-v1.0  
**Parent milestone:** R04 Multi-horizon Research  
**Owner approval:** Stage A APPROVED  
**Stage B authorization:** NOT APPROVED  
**Date:** 2026-12-09

## 0. Authorization and Scope

The Owner has approved:

- Stage A / Stage B separation.
- Mandatory interim Owner Gate.
- PITA / PITB / PITC evidence routes.
- Strict PIT validation.
- Historical market-rule, availability and version-risk qualification.
- Qualified historical subsets with Legacy Core controls.
- Economic Return priority, with Price Return evaluated separately.
- H20 primary, H5 reference and H60 conditional research direction.
- L5 / L20 / L60 comparison at fixed H20.
- Return OLS and Risk NNLS research direction.
- Strong control models.
- Maximum seven primary comparisons.
- Descriptive sample support and paired statistical inference.
- Horizon-specific bootstrap and multiple-comparison control.
- Information Value acceptance and Decision Relevance diagnostics.
- Work-only implementation and independent verification.

Only Stage A implementation is authorized.

Stage B remains pending a separate interim Owner approval.

The submitted Owner approval contains an undefined value for the Decision Cutoff selection. Do not interpret it as approval of any new cutoff.

Investigate DC1, 18:00 Asia/Taipei, as the preferred candidate. Assess DC0–DC3 feasibility. Do not freeze a new cutoff without interim Owner approval.

Do not create R03B.

Maintain Free-first acquisition.

Do not modify protected mainline.

Do not activate prospective collection.

Do not start R05.

## 1. Protected Research Assets

Preserve unchanged:

- Model-v0.
- Original price-feature semantics.
- Prediction Contract v1.0.
- Conditionally adopted Prediction Contract v2.0, including A1–A4.
- P2 AUDIT_ONLY status.
- S01–S05 historical evidence.
- R02–R03A historical evidence.
- R02 Evidence Addendum BLOCKED disposition.
- MB3 and MB4.
- SP exploratory evidence.
- Original S01–S11 roadmap.
- Revised R01–R10 roadmap.
- Mandatory paired evidence contract.
- Formal E09 reservation.

Do not promote Model-v2.

Do not read formal E09 observations.

Only reservation metadata and authorized synthetic engineering fixtures may be inspected.

## 2. Repository Reconciliation

Before implementation inspect:

- Actual canonical repository.
- Protected mainline HEAD.
- AGENTS.md and STATUS.md.
- Existing approved ADRs.
- Research branches and worktrees.
- Dataset and source registries.
- R03A source implementation.
- R03A sealed evidence.
- Existing archive and restoration mechanisms.
- Existing prediction and execution contracts.
- Formal E09 reservation metadata.

Reconcile discrepancies against actual repository state and Owner decisions.

Do not assume previously reported commits or branch names remain current.

Use a dedicated R04 research branch or worktree consistent with canonical conventions.

Record the approved R03A conditional closure without modifying its original evidence.

## 3. R03A Preservation — Mandatory First Gate

Archive and restore-verify R03A before performing new R04 source investigation or implementation.

Preserve:

- Source implementation.
- Configurations.
- Independent oracle tests.
- Regression tests.
- Raw source snapshots.
- Official and FinMind reconciliation.
- Calendar evidence.
- Corporate-action qualification.
- Dataset admission matrix.
- Target eligibility evidence.
- Extension and Combined dataset manifests.
- Sample-sufficiency reports.
- Data Exposure Registry.
- Paired evidence contract.
- Research assignment and handoff.
- Owner closure decision.
- Verification results.
- Manifest and checksums.

Verify source and evidence recoverability using the established archive mechanism.

Verify all applicable protected references remain unchanged.

If manual Owner Git actions are required, provide exact commands under existing authorization policies.

Do not claim a successful commit or archive without verification.

Stop before subsequent Stage A work if R03A preservation cannot be established.

## 4. R03A Baseline Reconciliation

Use the following reported values as references to verify, not hard-coded results:

- Official OHLCV months: 89/96.
- Official market-calendar months: 88/96.
- FinMind extension: 1,976 observations.
- Official overlapping observations: 1,836.
- Matching OHLCV fields: 9,180/9,180.
- Vendor-only observations: 140.
- Known market-open sessions: 1,812.
- Official OHLCV observations on those sessions: 1,772.
- Unknown calendar dates: 245.
- Combined candidate observations: 3,541.
- Corporate-action C1/C2: 9/9.
- Corporate-action C3: 4/9.
- Corporate-action C4: 0/9.
- Newly PIT-qualified feature observations: zero.
- Descriptive sample matrix: 243 combinations.
- Regression and oracle test result: reported 160 PASS.

Retain existing READY, RESTRICTED, BLOCKED and NOT EVALUATED dispositions.

Do not promote existing candidate datasets merely because they have been archived or reconstructed.

## 5. Bounded Research Scope

Stage A investigates:

- Historical market-rule applicability.
- Market observation semantics.
- Field-specific publication and availability.
- Historical data-version integrity.
- Candidate decision cutoffs.
- Existing dataset and target eligibility.
- Descriptive sample availability.
- Candidate experimental partitions.

Use existing frozen data wherever possible.

New source acquisition is limited to official documents, historical rules and targeted evidence required for temporal qualification.

Do not launch a new full historical OHLCV acquisition campaign.

Do not automatically retry all previously missing months.

Preserve known historical gaps for separately approved future work.

No paid data purchases or subscriptions.

Do not bypass access restrictions or rate limits.

## 6. PITA / PITB / PITC / PITX Evidence Framework

Implement or extend explicit evidence-route classification.

PITA — Archived Vintage:

- Historical original snapshots.
- Verified release or availability time.
- Applicable historical versions.
- Source provenance and integrity.

PITB — Market Observation and Rule-based Availability:

- Evidence of historically applicable market rules.
- Instrument-specific applicability.
- Correct field and observation semantics.
- Defensible conservative availability bound.
- Sufficient historical-version and correction-risk control.
- Compatibility with the applicable decision cutoff.
- Complete dependency qualification.

PITC — Retrospective Only:

- Historical values may be numerically credible.
- Required availability or version evidence remains insufficient.
- No formal PIT model-training qualification.

PITX — Blocked:

- Missing observations.
- Unresolved numerical conflicts.
- Unknown critical semantics.
- Ineligible source or access restrictions.

Evidence-route classification alone does not grant dataset admission.

PITB is an alternative evidence method, not a relaxation of Strict PIT.

Retain R03 timestamp classes T0–T4 and verification-depth classes V0–V2.

Do not conflate evidence route, timestamp precision, numerical quality and research-access class.

## 7. Historical Market Rule Registry

Investigate authoritative historical sources applicable to 2010–2024.

Include, where relevant:

- Market trading hours.
- Opening and closing auction mechanisms.
- Continuous and periodic matching regimes.
- Historical market-rule changes.
- Delayed matching.
- Exceptional closing procedures.
- Trading suspensions.
- After-hours trading.
- Daily quotation production.
- Field-specific publication rules.
- Historical correction and republication practices.

Required registry fields:

- rule_id.
- effective_from.
- effective_to.
- instrument_scope.
- exchange_scope.
- session_type.
- field_scope.
- observation_rule.
- publication_rule.
- availability_bound.
- timestamp_precision.
- revision_policy.
- source_reference.
- original_document_hash.
- applicability_status.
- unresolved_limitations.

Distinguish current rules from historically applicable rules.

Do not infer historical applicability from current documentation alone.

If a rule's historical effective interval cannot be established, retain the affected limitation.

## 8. Field-specific Availability

Evaluate separately:

- Open.
- High.
- Low.
- Close.
- Volume.
- Trading eligibility.
- Calendar status.
- Corporate-action information.

Distinguish:

1. Market observation formation.
2. Statistical observation period completion.
3. Data production.
4. Data publication.
5. Investor or system availability.
6. Historical version integrity.

A production timestamp is not automatically a publication timestamp.

A publication timestamp is not automatically proof of availability to the research process.

A trading date is not automatically an information-availability timestamp.

Do not infer full OHLCV availability solely from the final Close.

For date-only historical publication evidence, retain the previously approved conservative next-eligible-decision convention unless stronger evidence supports earlier availability.

Do not fabricate exact timestamps.

## 9. Historical Version Integrity

Investigate:

- Raw versus retrospectively adjusted prices.
- Source transformations.
- Corporate-action adjustment practices.
- Historical quote corrections.
- Exchange republication mechanisms.
- Source-version retention.
- Provider provenance.
- Shared upstream data sources.
- Evidence of historical reporting conventions.

Official and vendor agreement supports numerical reconciliation but does not independently establish the historical vintage.

Report separately:

- Verified historical-version evidence.
- Evidence-backed rule-based version qualification.
- Unresolved correction or revision risk.
- Known discrepancies.
- Restrictions on historical use.

Do not declare a historical observation PIT-qualified solely because the value was likely observable at the time.

PITB requires sufficient evidence for both historical availability and applicable version integrity.

## 10. Decision Contract Candidates

Preserve DC0:

- Existing frozen decision semantics.
- Existing execution semantics.
- No modifications to Model-v0 or Prediction Contract v1.0.

Assess candidates:

DC1:

- 18:00 on trading day t.
- Next eligible open execution.
- Preferred investigation candidate only.

DC2:

- 22:00 on trading day t.
- Next eligible open execution.

DC3:

- 08:30 on the next eligible decision/trading day.
- Subsequent eligible open execution, subject to order and execution feasibility.

Use Asia/Taipei local time and canonical UTC timestamps.

For every candidate report:

- Information cutoff.
- Permitted observation set.
- Calendar handling.
- Historical availability evidence.
- Corporate-action announcement eligibility.
- Execution-time relationship.
- Missing-data treatment.
- Source-version requirements.
- Operational limitations.

Do not introduce additional overseas features merely because DC3 could permit them.

Do not select a cutoff using model predictions or performance.

No new decision contract may be finalized before the interim Owner Gate.

## 11. Strict PIT Qualification Gates

For each relevant field, interval, dataset and intended usage evaluate:

Q1: Historical applicability.

Q2: Observation semantics.

Q3: Evidence-backed availability bound.

Q4: Historical version integrity.

Q5: Decision-cutoff and execution compatibility.

Q6: Required dependency integrity.

All applicable gates must pass before granting PITA/PITB qualification for the stated use.

Do not average gate scores.

Do not waive failed gates because overall coverage is high.

Report each failed or unresolved requirement explicitly.

Keep Feature PIT, Target Maturity and Execution Eligibility separate.

## 12. Preserve Accounting and Price Domains

Retain:

P0 — Raw tradable price.

P1 — Original split-consistent research price semantics.

P2 — Economic index, AUDIT_ONLY.

P3 — Economic portfolio NAV.

Do not adopt P2 as a formal research feature.

Maintain the entitlement-adjusted economic return contract within verified usage scopes.

Preserve:

- Gross earned distribution entitlements.
- Actual holding-unit adjustments.
- Cash and receivables separation.
- Non-reinvestment target semantics.
- Label maturity.
- Payment-date close-credit proxy limitations.

Do not silently redefine v1.0 targets.

Use new identifiers for proposed future targets and decision contracts.

## 13. Dataset Admission

Evaluate existing datasets:

- Legacy 2018–2024 core.
- R03A 2010–2017 extension.
- R03A 2010–2024 Combined candidate.

Create new qualified views only where evidence supports them.

Preserve all original data versions.

Admission dimensions:

- Dataset and version.
- Instrument.
- Field.
- Historical interval.
- Evidence route.
- Verification depth.
- Feature or target dependency.
- Horizon.
- Decision contract.
- Research usage.
- Research access class.

Do not globally qualify a dataset based on its best-verified field or period.

Apply existing thresholds:

- Calendar classification: 100%.
- Core eligible-session coverage: at least 99.5%.
- Structural validity of admitted observations: 100%.
- PIT compliance of admitted decision inputs: 100%.
- Required label maturity compliance: 100%.
- Unresolved conflicts admitted: zero.

Report original full-period coverage and any separately qualified subinterval coverage.

Define subintervals using outcome-independent data-quality rules.

Do not delete unknown sessions and compress the calendar.

## 14. Target-specific Eligibility

Assess data requirements for:

- Close Price Return.
- Executable Price Return.
- Entitlement Economic Return.
- Original price Momentum.
- Historical squared-return risk proxies.
- Existing volatility features.
- Close-based downside risk.
- Executable holding-period risk.
- Economic downside risk.
- Stateful market-context dependencies.

Preserve existing five-session target semantics.

For H20 and H60, evaluate data requirements and candidate window semantics without executing model experiments.

Do not invent new downside thresholds.

Distinguish market-price risk from economic wealth risk and executable holding-period risk.

Retain C1–C4 corporate-action qualification.

A C3 amount-time qualification is not sufficient to waive other required PIT or corporate-action completeness conditions.

## 15. Per-observation Evidence

Maintain sufficient observation-level evidence to reproduce all qualification decisions.

Required fields include:

- dataset_id.
- instrument_id.
- field_scope.
- decision_contract_id.
- decision_timestamp.
- evidence_route.
- source_version.
- calendar_valid.
- numerical_valid.
- availability_valid.
- version_integrity_valid.
- feature_pit_valid.
- dependency_valid.
- execution_eligible.
- target_window_complete.
- corporate_action_valid.
- observation_end.
- label_maturity_at.
- research_access_class.
- eligibility_status.
- exclusion_reasons.
- evidence_reference.

Preserve overlapping exclusion reasons and a deterministic exclusion waterfall.

Where no training cutoff has been approved, record maturity timestamps and conditional requirements instead of asserting unconditional training eligibility.

## 16. Descriptive Multi-horizon Sample Sufficiency

Evaluate 5-, 20- and 60-session candidate windows.

Preserve the approved 27-, 60- and 120-session descriptive warm-up conditions.

Report by dataset, candidate decision contract, target family and horizon:

- Expected sessions.
- Validated observations.
- PIT-qualified observations.
- Missing-data exclusions.
- Warm-up exclusions.
- Feature-dependency exclusions.
- Corporate-action exclusions.
- Execution exclusions.
- Maturity exclusions.
- Outcome-window completeness.
- Eligible decision dates.
- Non-overlapping windows.
- Adjacent-window overlap.
- Candidate fold coverage.
- Candidate fold-boundary exclusions.

Use actual calendar intervals.

Retain the existing closed-interval earliest-ending counting convention.

Do not equate non-overlapping windows with independent observations or effective sample size.

No formal Power/MDE analysis is authorized in Stage A.

## 17. Candidate Experimental Partitions

Prepare outcome-independent candidate development partitions.

Do not freeze actual Stage B folds without Owner approval.

For each candidate partition report:

- Initial training interval.
- Validation intervals.
- Number of folds.
- Eligible observations by target and horizon.
- Common comparison-mask capacity.
- Label maturity and boundary-purge requirements.
- Calendar gaps.
- Potential block-bootstrap support.
- Known research exposure.
- Limitations.

Consider expanding walk-forward validation.

Do not inspect new candidate-model results to select fold dates.

Preserve existing holdout and prospective restrictions.

Do not activate new historical holdout intervals.

Do not read formal E09 observations.

## 18. Bootstrap Feasibility — Design Only

Preserve candidate planning values:

H5: primary 20 sessions; sensitivity 10/40.

H20: primary 60 sessions; sensitivity 40/80.

H60: primary 180 sessions; sensitivity 120/240.

Assess candidate fold length and calendar continuity.

Report potential lack of block support.

No candidate-model bootstrap may be executed in Stage A.

Do not estimate formal effective sample size, Power or MDE.

Do not optimize block length using statistical significance.

Where H60 support is insufficient, propose exploratory or deferred status.

## 19. Predeclared Fallback Hierarchy

If extended price and economic data qualify:

Propose a multi-horizon economic and price research design.

If only price data qualify:

Propose price-primary research and separately qualified economic diagnostics.

If only particular historical intervals qualify:

Restrict the proposed experiment to those intervals under predeclared data-quality rules.

If only Legacy Core qualifies:

Propose a reduced study using the Legacy Core, subject to new-target and new-horizon qualification.

If no suitable data qualify:

Return a BLOCKED recommendation for the affected experiment.

Do not relax PIT standards to force Stage B to proceed.

## 20. Stage B Research Direction — DO NOT EXECUTE

Record the following as approved direction but not executable specification.

### Return Features

Original P1 price semantics.

M_L(t) = P_t / P_(t-L) - 1.

L = 5, 20, 60.

### Risk Features

Daily return r_t = P_t / P_(t-1) - 1.

V_L(t) = average of the last L squared daily returns.

Use only observations available by the decision cutoff.

Create separate feature identifiers; do not overwrite E03.

### Return Models

RB0 — Zero return.

RB1 — Historical mean using matured training targets.

RM5 — OLS with intercept and M5.

RM20 — OLS with intercept and M20.

RM60 — OLS with intercept and M60.

RMX — OLS with intercept and M5/M20/M60.

### Risk Models

VB0 — Historical mean risk.

VB20 — Twenty-session risk persistence.

VM5 / VM20 / VM60 — Single-scale NNLS candidates.

VMX — Multi-scale NNLS candidate.

Freeze solver, scaling, intercept constraints and positive prediction floor in Stage B specification.

### Primary Comparison Family

P-R1: RM5 vs RB1.

P-R2: RM20 vs RB1.

P-R3: RM60 vs RB1.

P-R4: RMX vs RM20.

P-V1: VB20 vs VB0.

P-V2: VM20 vs VB20.

P-V3: VMX vs VM20.

Maximum seven primary comparisons.

Use common eligible training and validation observations for fair scale comparisons.

Keep model-specific availability diagnostics separate.

### Primary Loss

Return: MSE and Relative MSE Skill.

Risk: mean paired QLIKE improvement.

Do not calculate relative skill by dividing absolute QLIKE losses.

### Candidate Information Value Thresholds

Return MSE Skill: 2%.

Risk mean QLIKE improvement: 0.01.

Adjusted confidence-interval lower bound above zero.

At least 75% of folds positive.

All leave-one-fold-out estimates positive.

Separate point-estimate materiality from statistical evidence that the true effect exceeds the materiality threshold.

These thresholds require final Stage B freeze before candidate results are inspected.

### Statistical Governance

Paired calendar-aware block bootstrap.

Horizon-specific block candidates.

Family-wise multiple-comparison control.

For seven primary comparisons, candidate Bonferroni two-sided confidence level approximately 99.286%.

Nominal 95% intervals as supplementary evidence.

Do not select a favorable statistical method after seeing results.

### Decision Relevance

Return ranking and economic-return diagnostics.

Risk calibration and high-risk-group diagnostics.

No exposure-policy optimization.

No new portfolio strategy backtest.

### Evidence Preservation

Save candidate/control predictions, actual targets, individual losses, fold identity, date identity, masks and bootstrap configurations in all future model experiments.

No predictions or losses should be generated during Stage A.

## 21. Independent Engineering Oracle Suite

Add independent expected-value fixtures covering:

- Historical rule effective intervals.
- Incorrect backward application of current rules.
- Delayed closing auction.
- Market observation versus data production.
- Data production versus availability.
- Field-specific publication timing.
- Date-only publication evidence.
- Historical correction or revision.
- Unknown version integrity.
- PITA qualification.
- PITB qualification.
- PITB failure when one required evidence gate is missing.
- PITC exclusion from PIT training.
- DC0 preservation.
- DC1/DC2/DC3 cutoff behavior.
- Overnight date handling.
- Execution cutoff mismatch.
- Missing official calendar observations.
- Non-compressed trading calendar.
- Corporate-action maturity.
- Field-specific dependency qualification.
- Outcome-window boundary handling.
- Five/twenty/sixty-session window availability.
- Closed-interval non-overlapping counts.
- Common comparison-mask construction.
- Protected reference preservation.
- Deterministic reconstruction.

Use independently specified expected results.

Do not use production calculations as the only oracle.

Run applicable existing regressions.

Do not train models for oracle verification.

## 22. Stage A Acceptance Gates

A-G0 — Preservation:

R03A archived and restore-verified.

A-G1 — Historical methodology:

Historical market-rule registry and applicable evidence routes.

A-G2 — Availability and version integrity:

Field-specific availability bounds, version-risk evidence and unresolved limitations.

A-G3 — Decision contract assessment:

DC0–DC3 feasibility without new cutoff adoption.

A-G4 — Dataset and target admission:

Evidence-supported qualification matrix and observation-level masks.

A-G5 — Sample and partition feasibility:

Descriptive window reports and candidate folds.

A-G6 — Reproducibility:

Independent oracle results, regression evidence and deterministic reconstruction.

A-G7 — Interim Owner Gate:

Return to Research Chat and stop.

Stage A may complete with restricted or blocked data-usage outcomes.

Do not self-approve A-G7.

Do not declare Stage B authorized.

## 23. Required Deliverables

Reuse existing repository conventions.

Required logical artifacts:

- R03A-PRESERVATION.md.
- R04-STAGE-A-ASSIGNMENT.md.
- R04-STAGE-A-EVALUATION.md.
- market-data-pit-methodology.md.
- historical-market-rule-registry.csv.
- field-availability-evidence.csv.
- historical-version-evidence.csv.
- pit-route-qualification.csv.
- decision-contract-candidates.json.
- decision-contract-assessment.md.
- dataset-admission-matrix.csv.
- target-eligibility.csv.
- sample-sufficiency.csv.
- candidate-fold-plans.csv.
- bootstrap-feasibility.csv.
- data-exposure-registry.csv.
- stage-b-design-proposal.md.
- verification.json.
- manifest.json.
- SHA256SUMS.
- R04-STAGE-A-HANDOFF.md.

Preserve authorized source documents and immutable snapshots within applicable licensing restrictions.

Do not generate candidate predictions, paired model losses, fitted coefficients or strategy returns during Stage A.

## 24. Required Interim Research Handoff

R04-STAGE-A-HANDOFF.md must include:

1. Actual repository and protected-reference verification.
2. R03A archive and restoration evidence.
3. Historical market-rule sources.
4. Historical applicability intervals.
5. Field-specific observation and availability semantics.
6. Version-integrity findings.
7. PITA/PITB/PITC/PITX qualification results.
8. Evidence sufficient and insufficient for PITB.
9. DC0–DC3 assessment.
10. Recommended candidate cutoff and rationale.
11. Confirmation that no new cutoff was adopted.
12. Dataset qualification changes versus R03A.
13. Price and economic target eligibility.
14. Exact new PIT-qualified observation counts.
15. Remaining source, calendar and corporate-action restrictions.
16. Five/twenty/sixty-session descriptive sample reports.
17. Candidate fold plans.
18. Common-mask sample capacity.
19. Candidate bootstrap feasibility.
20. Proposed Stage B scope and comparison budget.
21. H60 primary/exploratory/deferred recommendation.
22. All gate-level results.
23. Independent oracle and regression outcomes.
24. Exact verification commands.
25. Dataset IDs, archive IDs, commits and evidence paths.
26. Manifest and checksum verification.
27. All blockers and unsupported assumptions.
28. Decisions required from the interim Owner Gate.

Explicitly state:

No prediction models were trained.

No new strategy backtests were run.

No model-result-based selection was performed.

No formal Power/MDE analysis was executed.

No prospective collection was activated.

Formal E09 was not accessed.

Stage B has not started.

## 25. Execution Sequence

1. Reconcile actual repository state.
2. Archive and restore-verify R03A.
3. Preserve prior Owner decisions.
4. Investigate historical market-rule evidence.
5. Establish field-specific observation and availability semantics.
6. Audit historical-version integrity.
7. Implement PITA/PITB/PITC/PITX qualification.
8. Assess DC0–DC3 without adopting a new cutoff.
9. Evaluate target-specific dataset qualification.
10. Generate observation-level masks.
11. Produce descriptive sample-sufficiency reports.
12. Prepare candidate walk-forward partitions.
13. Assess candidate bootstrap feasibility.
14. Prepare a bounded Stage B design proposal.
15. Run independent oracles and regressions.
16. Verify reproducibility and checksums.
17. Seal Stage A evidence.
18. Return the interim research handoff.
19. Stop for Research Chat and Owner review.

## 26. Stop Conditions

Do not:

- Modify protected mainline.
- Modify Model-v0.
- Promote Model-v2.
- Replace Prediction Contract v1.0.
- Remove v2.0 restrictions without evidence.
- Adopt P2 economic features.
- Reopen R02 paired bootstrap.
- Overwrite S01–S05 or R02–R03A evidence.
- Create R03B.
- Launch full historical data reacquisition.
- Purchase data.
- Relax Strict PIT.
- Adopt a new Decision Cutoff.
- Select data based on model performance.
- Train Return OLS models.
- Train Risk NNLS models.
- Execute candidate forecast comparisons.
- Run candidate-model bootstrap.
- Perform formal Power/MDE analysis.
- Optimize feature windows, models or thresholds.
- Execute portfolio strategy backtests.
- Activate new holdout intervals.
- Inspect formal E09 observations.
- Launch prospective collection.
- Start Stage B.
- Start R05.
- Request parallel Antigravity implementation.

Use Taiwan Traditional Chinese for research reports while retaining English technical identifiers.

Return the Stage A research handoff and supporting evidence. Stop at the interim Owner Gate.