# Start a track

Open only your assigned clone. In ChatGPT Work, open a local project or chat rooted at `work/`. In Antigravity IDE, choose **File → Open Folder…** and select `antigravity/`. Paths and the Terminal launch command are in the owner’s workspace-level SETUP.md.

The owner confirms both clean clones are at the same baseline before giving either agent an assignment. Paste the same prompt below into both tools.

> Read AGENTS.md, STATUS.md, specs/00-m0.5-dual-agent.md and specs/06-benchmark-protocol.md in the assigned folder. Verify that HEAD equals the m0.5-baseline tag and run ./scripts/check. Use only this clone, its runtime and output, the shared project toolchain, and the declared synthetic development fixture. Keep all work in the assigned branch. Keep your submission private until the owner confirms both tracks are frozen. Report the commit, fixture hash, locked environment, checks, and smoke result path. Stop after reporting the M0.5 verification. Wait for my explicit approval and an identical written assignment before starting a later milestone.

## Transfer checklist
- Save the entire working tree (excluding restricted data and secrets), including dependency lock, tests, configs, source code, ADRs, evidence manifests, results and notes.
- Record Git commit/hash or snapshot ID, current milestone, pending approvals, actual commands and run paths in STATUS.md.
- Rehydrate data only via documented authorized sources; verify checksums and schema before reproducing results.
- Open the same snapshot in the next tool and use the resume prompt. Verify local runtime/network availability. Do not assume either application has read the previous chat or can access the other's workspace.
