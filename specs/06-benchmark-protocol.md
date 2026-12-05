# Owner-run benchmark protocol

## Before assigning work

Freeze a common task brief, baseline commit, dataset version and SHA-256,
uv.lock SHA-256, runtime versions, acceptance checks, time budget (if used)
and any allowed resources. Give both tracks the same brief and set an
identical stopping rule. Record deviations before interpreting differences.
For M0.5, the task is verification of the shared infrastructure.

## Smoke oracle

At day t, calculate the mean of the current and previous close. Signal 1
requires a strict close above that mean. Start in cash. Exposure over
the interval ending on day t is the signal from day t−1. Daily return
equals exposure times the close-to-close fractional change. Multiply
prior equity by one plus daily return. Equity starts at 1 and costs are
zero on these synthetic observations.

| Day | Close | Average | Signal | Exposure | Return | Equity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | — | 0 | 0 | 0 | 1 |
| 2 | 4 | 3 | 1 | 0 | 0 | 1 |
| 3 | 8 | 6 | 1 | 1 | 1 | 2 |
| 4 | 4 | 6 | 0 | 1 | -0.5 | 1 |
| 5 | 4 | 4 | 0 | 0 | 0 | 1 |
| 6 | 8 | 6 | 1 | 0 | 0 | 1 |

A correct run also preserves every prefix when only the corresponding
prefix of observations is available. Validate the fixture checksum against
the baseline-pinned digest. Use the schemas in `schemas/` for the smoke
JSON and the frozen submission manifest.

## Freeze, compare and release

1. Each track leaves a clean committed candidate, locally runs the checks
   and reports its candidate hash to the owner. Use the same routes to
   submit code and evidence. The owner collects both independently.
2. From each track the owner copies .output/smoke.json and runs
   `git bundle create /absolute/private/path/candidate.bundle HEAD ^m0.5-baseline`
   for a candidate ahead of the tag. For baseline-only verification,
   record the shared baseline as candidate and omit the submission bundle
   and manifest. For a changed candidate, record the bundle, data, lock
   and result hashes with the candidate commit and check outcomes in
   submission.json. Verify the bundle with `git bundle verify` from a
   baseline checkout, and use write-protected owner snapshots after freeze.
3. Keep the submissions private until both hashes are fixed. In independent
   evaluation clones, the owner fetches each bundle with
   `git fetch /absolute/private/path/candidate.bundle HEAD` and checks out
   `FETCH_HEAD` detached. Set ETF_LAB_ROOT to the lab directory and re-run
   the same locked checks using the same fixture. Use the owner’s preserved
   baseline rubric and oracle independently of candidate-provided checks.
   Review the code before running it, and isolate future private inputs
   and the owner’s harness from candidate write access. Check provenance and
   record all failures, including failed recreation. Candidate-provided
   pass claims are supporting evidence.
4. Apply the same pass/fail gates to both. If both pass, compare reproducibility,
   correctness under the fixed tests, legibility and scope with the same
   rubric. Record ties and evidence. Release both submissions for cross-review
   together only after the independent evaluation is recorded.
5. Owner integrates selected changes on a new branch from main. Rerun the
   checks and approve a new baseline before publishing it to either track.
   A changed fixture or criterion requires a fresh run for both tracks.

Keep licensed data and any later real holdout outside Git. Keep this
installation's holdout empty.
