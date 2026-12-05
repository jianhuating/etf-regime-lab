# ETF Regime Lab

**Exploration and implementation specification · v0.1 · 2026-12-05**

Status: specification scaffold only. No strategy has been validated, no market data downloaded, no code implemented and no orders enabled.

## Objective
Build an ETF-agnostic research platform to test whether interpretable market-regime and turning-point signals add repeatable, cost-adjusted value over passive holding and simple timing baselines. Start with Taiwan 0050 as a reference instrument; keep the signal instrument, traded instruments and benchmark independently configurable. The Mirror Media AITPF article is a hypothesis source, not an independently validated trading strategy or a replication specification.

## Start here
1. Read `AGENTS.md`, `STATUS.md` and `specs/01-product.md`.
2. Review the architecture, research protocol and milestone gates in `specs/`.
3. Read `research/evidence.md` and `research/experiments.md`.
4. Begin only M1: inspect existing assets, present decision alternatives and request approval. No later milestone implementation until approved.

## Document map
| File | Purpose |
|---|---|
| AGENTS.md | Tool-independent working agreement and approval protocol |
| START_HERE.md | Copy/paste continuation prompt and migration workflow |
| STATUS.md | Authoritative current milestone and handoff state |
| specs/01-product.md | Problem, scope, requirements and acceptance criteria |
| specs/02-architecture.md | Module contracts, proposed stack and data flow |
| specs/03-research-protocol.md | Scientific design, leakage controls, costs and metrics |
| specs/04-roadmap.md | Milestones, options, artifacts and gates |
| specs/05-dashboard.md | Research workbench UX and reporting |
| research/evidence.md | Research digest, traceability, candidate references |
| research/experiments.md | Prioritized falsifiable hypothesis backlog |
| decisions/ADR-000.md | Unapproved technical defaults and open decisions |
| config/research.example.yaml | Non-operational candidate configuration |
| templates/ | Experiment, decision, gate and handoff templates |

Use Markdown, YAML, portable Python (if approved) and ordinary Git history; no agent-specific conversation memory is required. Keep the original Deep Research report alongside this folder if available. The digest is included, not the entire original report.

## Dual-agent setup

Start with [M0.5](specs/00-m0.5-dual-agent.md), [the benchmark protocol](specs/06-benchmark-protocol.md), and [START_HERE.md](START_HERE.md). The owner's workspace-level STATUS.md contains the completed setup record and verified baseline hash.
