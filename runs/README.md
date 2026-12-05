# M1A synthetic baseline runs

From this clone's root, verify the approved shared fixture and use the
existing locked environment.

```sh
(cd ../datasets/dev/m1a-v1 && shasum -a 256 -c SHA256SUMS)
UV_OFFLINE=1 ./scripts/check
.venv/bin/python -m scripts.m1a --input-dir ../datasets/dev/m1a-v1 \
  --config config/m1a/initial.json --output .output/m1a/initial
```

Use `alternate.json`, `cost.json` or `corporate.json` from `config/m1a/`
and a corresponding output directory to run the other frozen cases.
In an owner evaluation clone, pass the shared fixture location to
`--input-dir` and set `ETF_LAB_ROOT` to the lab root for `scripts/check`
if the clone is outside the default layout.

Each run emits `manifest.json`, `daily-nav.csv`, `fills.csv`, and
`data-quality.json`. The manifest records exact argument tokens, input
and lock hashes, instrument roles, assumptions, and output hashes.
Rerun the same command from the same commit and compare all four files
byte for byte. Copy the first run to a separate local directory before
repeating the original command.

## Input and ledger conventions

- Use `sessions.csv` for the unique, ordered calendar, with optional
  `sessions_end` in config. Supply raw OHLCV ordered by date within
  each symbol. An optional bar column `open_available` accepts `0`
  or `1`; the default is `1`. Marking an open unavailable retains its close.
- B0 holds TWD cash. B1 buys the comparison instrument at its first
  eligible open. B2 uses the signal instrument's split-restated closes
  and buys or sells the traded instrument at an eligible open after
  the target changes. A fresh close target supersedes a pending order.
- Missing signal closes reset the SMA warm-up and cancel pending entries.
  A pending exit remains eligible on the next available open. A held
  position with a missing close is marked using its last split-adjusted
  close and flagged as stale. Final positions are marked at the close.
- Slippage is a fraction of raw open, applied adversely by direction.
  Commission is a flat TWD charge per fill. Buys reserve this fee
  before sizing whole shares. Fractional split shares and a sell fee
  exceeding available cash plus sale proceeds before fees
  are outside the supported contract.
- Splits apply before the open. Dividend entitlement uses shares at
  the prior close and cash is credited before the open on the supplied
  payment date. Unpaid entitlements stay outside cash and NAV. The
  daily ledger records split share changes, entitlements and payments.

## Run registry

| ID | Config | Evidence directory | Purpose |
|---|---|---|---|
| M1A-initial | `initial.json` | `.output/m1a/initial/` | Same-symbol B0/B1/B2 and zero-cost arithmetic |
| M1A-alternate | `alternate.json` | `.output/m1a/alternate/` | Independent trading-instrument mapping |
| M1A-cost | `cost.json` | `.output/m1a/cost/` | TWD 1 commission per fill |
| M1A-corporate | `corporate.json` | `.output/m1a/corporate/` | Split continuity and dividend entitlement/payment |

The acceptance tests also derive unavailable or missing execution
sessions from the shared inputs. These runs establish synthetic accounting
and timing behavior only.

## Integrated verification

From a writable evaluation clone, set `ETF_LAB_ROOT` to the project root
and run `./scripts/check_m1a`. The command verifies the shared checksums,
recreates the locked environment offline, runs Ruff, pytest and the M0.5
smoke check, and writes all five M1A cases. It repeats the initial case at
the same output path and compares the manifest and data artifacts.

## M1B offline FinMind adapter

Run `UV_OFFLINE=1 ./scripts/check_m1b` to verify both frozen fixtures,
run the integrated M1A checks and the M1B oracle tests, and repeat the
M1B command byte for byte. In evaluation clones, set `ETF_LAB_ROOT` to
the shared lab directory. To run only the adapter in the locked environment:

```sh
fixture=../datasets/dev/m1b-adapter-v1
.venv/bin/python -m scripts.m1b --data-class synthetic \
  --input-dir "$fixture" \
  --config config/m1b/synthetic.json --output .output/m1b-synthetic
```

The input directory must contain `source.json`, `sessions.csv`,
`actions.csv` and `suspensions.csv`. Alternatively, pass all four paths
with `--source`, `--sessions`, `--actions` and `--suspensions`.
Use a run subdirectory under `.output/`. The command leaves the saved
provider response in place. It emits validated OHLCV under `normalized/`
alongside the supplied sessions, actions and suspensions. The remaining
outputs are `daily-nav.csv`, `fills.csv`, `data-quality.json` and
`manifest.json`. The manifest records the provider and dataset, exact
arguments, input, config, lock and output SHA-256 hashes, commit, row
counts, and ledger reconciliation.

- Use one symbol across all three roles. Provide an ordered session
  calendar with `date` and a suspension CSV with `symbol,date`. An
  empty suspension or actions file still requires its header. A
  suspension retains the session, prevents fills and resets SMA
  warm-up through the missing signal bar. A missing bar with no
  suspension, or a bar on a documented suspension, fails validation.
- The actions CSV uses the M1A fields and accepts optional
  `payment_available_at` for a dividend. Supply a timezone-aware ISO 8601
  timestamp on the payment date when supported by evidence. A timestamp
  strictly before 09:00 Asia/Taipei permits credit before the open.
  Otherwise the adapter credits at the payment session close.
  Entitlement uses the pre-ex-date close shares, including when a
  split shares the ex date. Raw bar prices are unchanged.
- The owner can use `--data-class historical` locally with the authorized
  saved response and an owner-supplied config and input files. The
  execution convention is identical to the synthetic adapter run.
  Coverage and source completeness depend on the supplied calendar,
  action and suspension records. The shared fixture is fabricated
  and demonstrates ledger behavior only.
