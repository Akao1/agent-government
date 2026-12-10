# Agent Government · Governing AI Agents with the Chinese Imperial Bureaucracy

> Govern your AI agents with the ancient Chinese civil service system (Three Departments + Six Ministries + Grand Secretariat + Censorate) — a set of role contracts, functional routing, and memory institutions, battle-tested in a real multi-tool environment — with a runnable reference implementation (pure-standard-library Python, zero dependencies).

**[中文 README](./README.md)**

---

## Why a "Government" for Agents

If you maintain projects with multiple AI coding tools (Claude Code / Codex / ZCode / DSH...) over months, you've probably hit these five walls:

1. **Volatile context** — every session starts fresh; last week's judgments and lessons are gone
2. **Unreliable self-review** — the same model drafting and reviewing equals signing its own homework
3. **No coordination across tools** — three tools editing in parallel, overwriting each other, memories forking
4. **No routing for requests** — writing, coding, and research all crammed into one pipeline (or no pipeline at all)
5. **Scope creep by AI** — quietly editing global configs, auto-approving its own plans, making the calls that were yours to make

This repo's answer is not another agent framework, but a layer of **institution**: split "who drafts, who reviews, who executes, who audits, who decides" apart, then fix them in place with role contracts (files), official memory (archives), and functional routing (ministries). **The government is additive, not a framework** — it replaces none of your existing tools; it just issues them official seals.

## Core Principles

| Principle | One-liner | Institutional design |
|---|---|---|
| **Officials flow like water, clerks stand like rock** | Agents with judgment serve only for the duration of a task; judgment-free programs run persistently | Scheduler scripts ("clerks") run 24/7 with zero discretion; officials materialize on demand, retire when done, leave archives behind |
| **The drafter never approves** | AI may draft the proposal (piaoni); the choice always stays human (pihong) | The Grand Secretariat only produces paper; edicts touching global rules / irreversible ops / publishing / payment require human approval |
| **Three Departments are workflow, Six Ministries are functions** | The decision flow (draft → veto → execute) is orthogonal to functional partitions | Requests route to a ministry first, then run the pipeline |
| **Institutional memory crosses projects; case files never do** | An official's craft travels with the office; a project's secrets stay home | Rules, fixes and shared skills live globally; facts from project A are structurally unable to leak into project B |
| **The reviewer must not be the drafter** | Same-executor review must be labeled as such, never faked as independent | The same_tool principle: three blind-drafted ballots per deliberation, provenance honestly labeled |
| **Censors patrol, never garrison** | Auditing is periodic and mobile — never resident, never colluding, never a bottleneck | One censor patrols all six ministries by checklist: post-release spot check + weekly patrol + anomaly-triggered impeachment |
| **Ancestral canon (risk rules)** | Law-making belongs to the user alone; external vs internal risks governed differently — external can only be defended, internal must be cured | Risk canon splits four powers (make/store/apply/audit); corrections leave a trace; violations always escalate, never silently patched |
| **Triage before ceremony** | Decide up front whether a request deserves the full pipeline; when in doubt, go lighter | Three scale tiers (light/medium/heavy); subagent quotas; no new resident processes |

## The Full Chart

```
Emperor (You) —— Approval (major matters need your red ink; no proxy, no default, no auto-approve)
  │
  │ Every incoming message is triaged first (the "Crown Prince" channel; no office is created)
  ↓ Chitchat and simple questions are answered directly — no task, no pipeline; real tasks get a type and a scale tier (light / medium / heavy) first
Grand Secretariat (cross-project · 3 Secretaries · draft only, never execute)
  │  Outputs an "Edict": decision + routing + whether approval is required
  │  Three tiers: Memorandum / Deliberation / Countersign
  │  Ballots drafted mutually blind · dissent preserved verbatim
  │      ↑Formal veto: Chancellery (Shizhong)    ↑Veto petition: Censorate (Chayuan)
  ↓Edict (minor matters execute directly; major ones await approval)
Three Departments + Six Ministries (outside the Secretariat · the administration)
  Secretariat (zhongshu): turn edicts into "memorials" (task contracts/design/acceptance)
  Chancellery (menxia): veto edicts + subordinates review deliverables
  Department of State (shangshu): Puye = the current session model
    (Shangshu Ling = your scheduler script — permanently vacant)
    └─ Six Ministries (per-workspace functional partitions):
       Personnel / Revenue / Rites / War / Justice / Works
Censorate (cross-project · independent, four powers split)
  Chayuan investigating censors: patrol the six ministries · report gaps, overreach, evidence problems
  Taiyuan censors: post-release spot checks · archive audits · case closure after independent re-verification
Court of Judicial Review (per-case): verify reported facts · confirmed cases go to the Secretariat
Hanlin Academy (cross-project · independent · sole keeper of history):
  ledgers as the diary · wiki & pitfalls as the annals · national-history nominations (triple admission)
Investigation Office (cross-project · direct · external fact-checking):
  time-sensitive online verification · multi-source cross-checks · inquiry memoranda
```

**Mapping offices to tools** (key: programs never hold judgment):

| Office | Actual counterpart | Key constraint |
|---|---|---|
| Emperor | The user | Approval power is exclusive; no proxy |
| Crown Prince Triage (no office) | Up-front triage: task type and scale tier | Chitchat never enters the pipeline; real tasks only; when in doubt, go lighter |
| 3 Secretaries | Three independent drafting agents (or one agent, three perspectives) | Three prohibitions: never swallow dissent / never approve for the human / never execute while drafting |
| Zhongshu Ling | Requirements-analyst role | Drafts the "how"; never decides the routing |
| Shizhong | Independent-reviewer role | Vetoes edicts + reviews deliverables; never drafts |
| Shangshu Ling | Task scheduler script | **Permanently vacant** — the title goes to the program, the judgment stays with agents and the human |
| Puye | Current session model | Does the actual scheduling |
| Six Ministers | Lead contracts of each functional partition | Countersign power (review ballots from their domain); never join the Secretariat |
| Chayuan Investigating Censor | Patrol-audit role | Inspect & report only; discovers → reports, may petition a veto |
| Taiyuan Censor | Case-closure role | Post-release spot checks + archive audits + independent re-verification; recuses from all parties of the case |
| Court of Judicial Review | Per-case fact verification | Verifies reported facts; cases touching the Secretariat/Chancellery go straight to the user |
| Hanlin | Sole keeper of history | National-history nominations + lessons; censors audit but never edit; historians never write their own story |
| Investigation Commissioner | External fact-checker | Time-sensitive online verification with inquiry memoranda; facts only, never people |

## Quick Start

Three steps to adopt in your own multi-AI environment:

**Step 1: Define functional routing (Six Ministries)**

Copy [`docs/职能分区.md`](docs/职能分区.md) and adapt the table to your work types. Example mapping: Personnel=memory & rules, Revenue=knowledge retrieval, Rites=writing, War=development, Justice=testing & audit, Works=infrastructure. No need to fill all six — start with two or three.

**Step 2: Set up contracts and archives**

- Drop the contracts from [`templates/`](templates/) into your agents/ directory (most AI tools support "role files / subagent definitions")
- Set up five memory files — ledger, workspace card, preferences table, status table, pitfalls — using the line formats in [`templates/records-template.md`](templates/records-template.md)
- Add one line to your tool's entry file (AGENTS.md / CLAUDE.md / system prompt): triage first — answer chitchat directly; for real tasks, read the government charter to route and the task workflow charter to size

**Step 3: Wire up mechanisms you already have**

The government builds no new execution machinery — map it onto your existing tools:

| Government function | You can use |
|---|---|
| Department-of-State scheduling | Any task pipeline script, TODO tooling |
| Locks / occupancy | Any file lock (prevent two sessions writing one file) |
| Patrol triggers | Cron jobs running audit scripts |
| Drafting & approval | Your tool's plan-approval mode / confirmation prompts |
| Memory system | Plain files + on-demand retrieval; status & rules recorded on the spot (see [`docs/官员记忆规范.md`](docs/官员记忆规范.md)) |

**Step 4 (optional): use the reference implementation**

To avoid writing the pipeline program from scratch, take [`reference/`](reference/README.md): three reference implementations — the eight-stage registry with ballot checks, the LLM-Wiki engine, and the state-layer hooks — pure-standard-library Python with tests. Copy them into your workspace and edit one config file. Start with the contracts; once a workflow runs smoothly, freeze it in code.

## Comparison with Related Projects

The "organization for multi-agent" idea has several implementations. This project's position differs — **they are execution frameworks bound to specific platforms; this project is a tool-agnostic governance layer** (contract files plus a reference implementation, pluggable into any tooling):

| | [Edict](https://github.com/cft0808/edict) (17k★) | [Emperor](https://github.com/solonlab/Emperor) | [MetaGPT](https://github.com/foundationagents/metagpt) / [ChatDev](https://github.com/OpenBMB/ChatDev) / [CrewAI](https://github.com/crewAIInc/crewAI) | This project |
|---|---|---|---|---|
| Metaphor | Tang court | Three Departments | Modern company (software firm / crew) | Three Departments + Secretariat + Censorate + Hanlin |
| Form | OpenClaw platform | OpenCode plugin | Code framework | **Governance contracts (md) + reference implementation (pure-standard-library Python)** |
| Decision/execution split | Departmental separation | Departmental separation | Role SOP pipeline | Grand Secretariat ballots (edicts) vs Secretariat (memorials) as distinct documents |
| Independent audit | System audit logs | ✗ | ✗ | **Censorate, four powers split** (Chayuan reports / Court verifies / Chancellery vetoes / Taiyuan closes) |
| Cross-session memory | History office on roadmap | ✗ | ✗ | **Memory system 2.0** (live tables + state layer + LLM-Wiki; history editing merged, never whitewashed) |
| External time-sensitive fact-checking | ✗ | ✗ | ✗ | **Investigation Office** (online verification with dated, linked inquiry memoranda; facts vs judgments separated) |
| Task-carrying workflow | In-platform | In-platform | Role SOP pipeline | **Triage + three scale tiers + eight stages** (ballot before implementation, regression bound to version, post-release sampling) |
| Human approval | Imperial approval on roadmap | Keyword-triggered | ✗ | **Approval institution** (four must-approve categories; no proxy, no default, no auto-approve) |
| Honesty labeling | ✗ | ✗ | ✗ | **same_tool principle** (same-model ballots never fake independent opinions) |
| Official lifecycle | Resident agents | Resident agents | Resident roles | **Officials flow** (on-demand instantiation, archive-based memory) |
| Anti-degradation | ✗ | ✗ | ✗ | **Anti-degradation clauses** (no "Eastern Depot"; the historical system's decline is the firewall) |

In one line: Edict & co. built courts; this project wrote the charter. They are not mutually exclusive — an execution framework can adopt this governance layer via the contracts.

## Engineering Tips

- **Lightweight approval**: auto-escalate edicts to must-approve via keyword/operation detection (delete, production, secrets, publishing, payment) — Emperor's mixed mode works this way. Note: keyword detection is a guardrail, not judgment; "no keyword hit" never means "no approval needed".
- **Triage first**: route messages before anything else (chitchat gets direct answers, real requests enter the pipeline) so everyday conversation doesn't trigger the full court ceremony.
- **No need to write the pipeline program from scratch**: [`reference/governance/`](reference/governance/README.md) turns the eight stages, ballot checks, version-bound regression and post-release sampling into registry interfaces — wire them to your own tools.

## FAQ

**Q: Why not resident agents?**
Residency means: ever-dirtier context (cross-project contamination), anchor fixation (one early bias pollutes every later task), single point of failure, zero auditability. "Officials flow" means every awakening is freshly bound by contract, with a clean context, naturally parallel. Duties needing 24/7 presence go to "clerks" (judgment-free programs).

**Q: I only have one AI tool. Does it still work?**
Yes. The Three Departments become three phases of the same model (analyze → blind cross-review → execute); the three-ballot deliberation becomes multiple independent generations by the same model (label provenance honestly).

**Q: Why Chinese imperial naming?**
Not nostalgia — because the Tang dynasty already thought these problems through: the Chancellery's veto = independent review; imperial examination & rotating officials = judgment flows, preventing entrenchment; itinerant censors = auditors isolated from the audited; the avoidance rule = case files never cross regions. A millennium of institutional trial-and-error, compressed.

**Q: Didn't the Three Departments eventually decline?**
Yes — and its causes are exactly this system's firewalls: too many layers → everything bypassed via "slanted envelopes" → institutions hollowed out. Hence the red lines here: small tasks must take the fast lane (memorandum / direct answer), censors must never become release bottlenecks, and every proposed new office must first answer "what real gap? what executable check?"

**Q: Do I have to use the reference implementation?**
No. The contracts alone establish the institution; the reference implementation freezes workflows that already run smoothly so each workspace doesn't rewrite them. The three parts are independent, each with its own tests — use any subset.

## License

[MIT](./LICENSE)
