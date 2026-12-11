# Agent Government · Governing AI Agents with the Chinese Imperial Bureaucracy

> Run your several AI tools under the ancient Chinese civil service system (Three Departments + Grand Secretariat + Censorate): triage before ceremony; drafting, review, execution, audit and the final call each stay in their own hands — and the final call stays yours; every step leaves a trace, and memory across sessions lives in files. It is a layer of institution (contract files + memory formats + a task workflow), not a framework, battle-tested in a real multi-tool environment; four reference implementations come along.

**[中文 README](./README.md)**

---

## Why a "Government" for Agents

If you maintain projects with multiple AI coding tools (Claude Code / Codex / ZCode / DSH...) over months, you've probably hit these six walls:

1. **Volatile context** — every session starts fresh; last week's judgments and lessons are gone
2. **Unreliable self-review** — the same model drafting and reviewing equals signing its own homework
3. **No coordination across tools** — three tools editing in parallel, overwriting each other, memories forking
4. **No routing for requests** — writing, coding, and research all crammed into one pipeline (or no pipeline at all)
5. **Scope creep by AI** — quietly editing global configs, auto-approving its own plans, making the calls that were yours to make
6. **Ceremony creep** — once the rules exist, even a throwaway question runs the full pipeline, and background processes pile up

This repo's answer is not another agent framework, but a layer of **institution**: split "who drafts, who reviews, who executes, who audits, who decides" apart, then fix them in place with contract files, memory formats, and a task workflow. **The government is additive, not a framework** — it replaces none of your existing tools; it just issues them official seals.

## How a Task Flows

Day to day, the institution is one road that every task travels: triage, then scale, then the stages that scale calls for. Full text: [Task Workflow](docs/任务承载流程.md) (Chinese).

**The first step is always triage.** Chitchat and simple questions get direct answers — no task, no pipeline. Only real tasks go further, and they start by fixing two things: a **type** (research / new build / fix / material organization / writing / recurring chore / general — pick one) and a **scale**. Scale is judged on five hard signals, and only two of them lead to "heavy":

| Scale | How it is judged | How it runs |
|---|---|---|
| Light | None of the five signals applies | Just do it; at most one ledger line |
| Medium | The conclusion will be cited, it is a finished deliverable, it touches 3+ files or needs formal registration | Done in one pass, with at most one helper |
| Heavy | It changes shared programs and ships, touches permissions or other workspaces, or involves company material or sensitive data | The full eight stages, with independent verification and independent review |

When in doubt, go lighter; call something heavy only with the signal written down. Turning every conversation into a court ceremony is the number-one way this kind of system dies — so the institution carries load-shedding terms of its own: a heavy task gets at most 3 subagents in total and 2 at a time, and before spawning one you ask "what goes wrong without it?"; no new resident processes, services or scheduled jobs for the sake of traceability; ledger lines stay under 500 characters.

**Heavy tasks run eight stages, with the ballot and your approval in the middle.** Each stage records what was actually done, the result, and the evidence files:

| Stage | What happens | What must be handed over |
|---|---|---|
| 1 Requirements (Zhongshu Ling) | Fix the factual baseline, failing samples, acceptance criteria, red lines | Requirements file |
| 2 Retrieval audit (Revenue) | Re-check source documents; list what is missing or doubtful | Retrieval file |
| 3 Solution design (Zhongshu Sheren) | Decide the approach, the split of work, how to verify, how to roll back | Design file |
| **Ballot & approval (Grand Secretariat → you)** | The Secretariat drafts the ballot: decision, level, lead and cosigners, actions, file list | Ballot record bound to your authorizing words; no work starts before it is ready |
| 4 Experience design (Rites) | Only when there is a UI | Design file (record "not applicable" otherwise) |
| 5 Implementation (ministries by function) | Do the work as designed | Implementation record |
| 6 Regression (Jishizhong) | Run the project's own checks | Quality report whose recorded version matches what is on site |
| 7 Independent review (Shizhong) | Someone who did none of the drafting looks for problems | Review record, marked independent or same-tool |
| 8 Release (Department of State) | Publish, deploy | Release report from a live run, with no change to the tested version since regression |

Six hard rules:

1. **Register every stage; skip none.** Each stage records what was actually done, the result, and the evidence files — and every evidence file must really exist in the workspace.
2. **The ballot comes before implementation.** It carries your authorizing words, their scope, and where they came from; when implementation starts, the program checks that the ballot is ready.
3. **Regression reports are bound to a version.** The report records the fingerprint of the files under test, which must equal what is on site — a stale report will not pass; after regression, those files may not change.
4. **Release accepts only a live run.** "Passes offline", "passes at the API", "passes in the UI" and "is running" are four different statements — report each separately, never one in place of another.
5. **Independence is reported honestly.** Review is labeled `independent` or `same_tool`; when there is no truly separate reviewer, it is `same_tool`. A different office name is not independence.
6. **Rejection and reopening.** Any stage can be reopened with a reason; once regression is recorded, changing the thing under test means reopening regression first — the old result does not carry over.

**Three things follow release.** Spot-check one actual delivery — no closure without it. The responsible ministry's self-check plus that spot check go to you, and acceptance stands only once you confirm. A program then scans every execution record for missing ballots and mismatched authorizations — zero alerts is the only clean state.

Every heavy task keeps its trace in one evidence directory: the original request, the authorization, each stage's documents, the ballot record, scripts and raw output. The ledger keeps a single line pointing to it.

## The Full Chart

Every office named above is on this chart. Full text: [Government Charter](docs/官制总纲.md) (Chinese).

```
Emperor (you) —— Approval (major matters need your red ink; no proxy, no default, no auto-approve)
  │
  │ Every incoming message is triaged first (the "Crown Prince" channel; no office is created)
  ↓ Chitchat and simple questions are answered directly — no task, no pipeline; real tasks get a type and a scale tier (light / medium / heavy) first
Grand Secretariat (cross-project · three Secretaries · drafts only, never executes)
  │  Outputs an "edict": the decision + routing + whether to ask for approval
  │  Three levels — memorandum / deliberation / countersign · ballots drafted mutually blind · dissent preserved verbatim
  │      ↑ Formal veto: Chancellery (Shizhong)    ↑ Veto petition: Chayuan (investigating censor)
  ↓ Edict (minor matters go straight to execution; major ones wait for approval)
Three Departments + Six Ministries (outside the Secretariat · the administration)
  Zhongshu: turns edicts into "memorials" (task contract / design / acceptance criteria)
  Menxia: vetoes edicts + its officers review deliverables
  Shangshu: Puye = the current workspace's session model (Shangshu Ling = the scheduler script, permanently vacant)
    └─ Six Ministries (each workspace's functional partitions): Personnel / Revenue / Rites / War / Justice / Works
Censorate (cross-project · independent)
  Chayuan investigating censors: patrol the six ministries · find missed work, overreach and evidence problems · report with evidence
  Taiyuan censors: post-release spot checks · archive audits · close cases after independent re-verification
Court of Judicial Review (activated per case): verifies reported facts · confirmed cases go to the Secretariat for a ballot · cases touching the Secretariat or Menxia go to the user
Hanlin Academy (cross-project · independent · sole keeper of history): ledgers are the diary · wiki and pitfalls are the annals · national-history nominations (triple admission: nomination → archive audit → red ink)
  Lessons and merit summaries feed the weekly report · signed, sourced citations · record, never whitewash · historians never write their own story · separated from the censors (Hanlin writes / censors verify)
Investigation Office (cross-project · direct · external fact-checking): time-sensitive facts verified online · multi-source cross-checks · inquiry notes
  Facts only, never people · never edits business files · separated from Revenue (Revenue works inside the archive / the Investigation Office outside) · censors spot-check its notes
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
| Investigation Commissioner | External fact-checker | Time-sensitive online verification with inquiry notes; facts only, never people |

## Core Principles

| Principle | One-liner | Institutional design |
|---|---|---|
| **Triage before ceremony** | Decide up front whether a request deserves the full pipeline; when in doubt, go lighter | Three scale tiers (light/medium/heavy); subagent quotas; no new resident processes |
| **The drafter never approves** | AI may draft the proposal (piaoni); the choice always stays human (pihong) | The Grand Secretariat only produces paper; edicts touching global rules / irreversible ops / publishing / payment require human approval |
| **The reviewer must not be the drafter** | Same-executor review must be labeled as such, never faked as independent | The same_tool principle: three blind-drafted ballots per deliberation, provenance honestly labeled |
| **Officials flow like water, clerks stand like rock** | Agents with judgment serve only for the duration of a task; judgment-free programs just follow the rules | Scheduler scripts ("clerks") are on call with zero discretion; officials materialize on demand, retire when done, leave archives behind |
| **Three Departments are workflow, Six Ministries are functions** | The decision flow (draft → veto → execute) is orthogonal to functional partitions | Requests route to a ministry first, then run the pipeline |
| **Institutional memory crosses projects; case files never do** | An official's craft travels with the office; a project's secrets stay home | Rules, fixes and shared skills live globally; facts from project A are structurally unable to leak into project B |
| **Censors patrol, never garrison** | Auditing is periodic and mobile — never resident, never colluding, never a bottleneck | One censor patrols all six ministries by checklist: post-release spot check + weekly patrol + anomaly-triggered impeachment |
| **Ancestral canon (risk rules)** | Law-making belongs to the user alone; external vs internal risks governed differently — external can only be defended, internal must be cured | Risk canon splits four powers (make/store/apply/audit); corrections leave a trace; violations always escalate, never silently patched |

## Quick Start

Three steps set the institution up; the fourth is optional. Start with files, and move a routine into code only once it runs smoothly.

**Step 1: Triage first.** Add one line to your tool's entry file (AGENTS.md / CLAUDE.md / system prompt): triage first — answer chitchat directly; for real tasks, read the [government charter](docs/官制总纲.md) to route and the [task workflow](docs/任务承载流程.md) to size.

**Step 2: Contracts and routing.** Copy [`docs/职能分区.md`](docs/职能分区.md) and adapt the table to your work types (example: Personnel = memory & rules, Revenue = knowledge retrieval, Rites = writing, War = development, Justice = testing & audit, Works = infrastructure; start with two or three — no need to fill all six). Then drop the contracts from [`templates/`](templates/) into your agents/ directory (most AI tools support "role files / subagent definitions").

**Step 3: Memory files.** Set up five files — ledger, workspace card, preferences table, status table, pitfalls — using the line formats in [`templates/records-template.md`](templates/records-template.md). What was done goes in the ledger; the workspace's current rules go in its card; rules and prohibitions go in the preferences table; current values such as plans and accounts go in the status table; mistakes and their fixes go in the pitfalls table. One kind of knowledge, one home.

**Step 4 (optional): freeze routines with the reference implementations.** [`reference/`](reference/README.md) holds four independent sets: three are pure-standard-library Python programs — copy one into your workspace, edit a single config, run; each has its own tests — and the fourth is a workflow definition you invoke by name in a tool that supports it.

| Directory | The routine it freezes |
|---|---|
| [`reference/governance/`](reference/governance/README.md) | Eight-stage registry, ballot checks, file locks, oversight case files, version-bound regression, post-release spot checks |
| [`reference/llm-wiki/`](reference/llm-wiki/README.md) | The LLM-Wiki engine: clip sources, compile topic pages, query threads, six checks |
| [`reference/state-hooks/`](reference/state-hooks/README.md) | State-layer hooks: catch the user's words, record on the spot, hot-refresh across windows |
| [`reference/workflows/`](reference/workflows/README.md) | The task-workflow definition (triage, three scale tiers, routing by task type) |

The government builds no new execution machinery. Everything in the first three steps maps onto something you already have:

| Government function | You can use |
|---|---|
| Department-of-State scheduling | Any task pipeline script, TODO tooling |
| Locks / occupancy | Any file lock (prevent two sessions writing one file) |
| Patrol triggers | Scheduled jobs (cron / task scheduler) running audit scripts |
| Drafting & approval | Your tool's plan-approval mode / confirmation prompts |
| Memory system | Plain files + on-demand retrieval; status & rules recorded on the spot (see [`docs/官员记忆规范.md`](docs/官员记忆规范.md)) |

## Comparison with Related Projects

Several projects already organize agents into a "government". Most are execution frameworks that encode roles and hand-offs in code; this project is a tool-agnostic layer of institution — contract files and memory formats first, code only once a routine is stable. The table follows what each project's own README states (checked in December 2026):

| | Execution frameworks | This project |
|---|---|---|
| Examples | [Edict](https://github.com/cft0808/edict): a multi-agent orchestration system on OpenClaw with a live dashboard; [Emperor](https://github.com/solonlab/Emperor): an OpenCode plugin; [MetaGPT](https://github.com/FoundationAgents/MetaGPT), [ChatDev](https://github.com/OpenBMB/ChatDev), [CrewAI](https://github.com/crewAIInc/crewAI): role-pipeline frameworks | Institution documents (contracts, workflow, memory formats) + four reference implementations |
| Getting started | Install and run; roles and hand-offs are fixed by the program | Read the charter, adapt the contracts, wire it into the tools you already use |
| Review vs. execution | Edict and Emperor both give the Chancellery a veto over plans | The Secretariat's ballot (whether to do it) and the Zhongshu's memorial (how) are separate documents; the reviewer is never the drafter, and non-independence is labeled `same_tool` |
| The human call | Emperor escalates on sensitive keywords; Edict's imperial-approval mode is on its roadmap | Approval belongs to the user alone: global rules, irreversible operations, publishing and payment always need it — no proxy, no default, no auto-approve |
| Audit | Edict writes every state change to an audit log, traceable afterwards | A Censorate with four separated powers — Chayuan reports, the Court verifies, the Chancellery vetoes, Taiyuan closes; it inspects and never edits |
| Cross-session memory | Edict's history office is on its roadmap; Emperor does not address it | Five files, one kind of knowledge each — live tables are overwritten in place, history is append-only; LLM-Wiki holds cross-document threads |

How to choose: if you want orchestration and a dashboard that run the moment they are installed, an execution framework is less work. If you want the tools you already use to follow one set of rules — and to keep those rules when you switch tools — use this project. The two are not mutually exclusive: an execution framework can adopt this layer via the contracts. In one line: **Edict & co. built courts; this project wrote the charter.**

## Engineering Tips

- **Lightweight approval**: auto-escalate edicts to must-approve via keyword/operation detection (delete, production, secrets, publishing, payment) — Emperor's mixed mode works this way. Note: keyword detection is a guardrail, not judgment; "no keyword hit" never means "no approval needed".
- **Triage first**: route messages before anything else (chitchat gets direct answers, real requests enter the pipeline) so everyday conversation doesn't trigger the full court ceremony.
- **No need to write the pipeline program from scratch**: [`reference/governance/`](reference/governance/README.md) turns the eight stages, ballot checks, version-bound regression and post-release sampling into registry interfaces — wire them to your own tools.

## Documentation

The full documents live in `docs/` and are currently Chinese-only.

**The institution**

- [Government Charter](docs/官制总纲.md) — the complete system: edicts vs. memorials, approval red lines, anti-degradation clauses, the office-name table
- [Functional Partition](docs/职能分区.md) — the Six Ministries routing table: duties, acceptance and red lines per ministry
- [Workspace Enrollment](docs/工作区官制接入.md) — how a workspace is enrolled, what each ministry's patrol checks, how to initialize and undo

**Running tasks**

- [Task Workflow](docs/任务承载流程.md) — triage and three scale tiers, load-shedding terms, the eight stages with trace reconciliation, locked test banks and gates
- [Development & Acceptance](docs/开发与验收流程.md) — stage responsibilities, the minimal loop, confidence boundaries for replies and retrieval
- [Execution Registry](docs/官制执行说明.md) — registry entries and record fields: ballots, intake, oversight case files, acceptance binding
- [Shared Execution Convention](docs/共用执行约定.md) — starting and handing off, automatic wrap-up, cross-workspace resources, permissions and memory sync

**Memory and traceability**

- [Memory Charter](docs/官员记忆规范.md) — Memory system 2.0: five files, one kind of knowledge each; history editing merged; LLM-Wiki in four steps; the state layer records on the spot
- [Memory File Formats](docs/记忆文件格式规范.md) — line limits and formats for ledgers, workspace cards, pitfalls, status and preferences tables

**Recurring chores**

- [Weekly Report](docs/每周综合总报.md), [Friday Self-Check](docs/周五自检.md) — delivery, claiming, de-duplication and reporting rules for both

**Contracts and reference implementations**

- [`templates/`](templates/) — seven contracts (Grand Secretariat, Chancellery, Censorate, Taiyuan, Court of Judicial Review, Hanlin, Investigation Office), plus the [memory line-format template](templates/records-template.md) and the [risk-canon template](templates/risk-canon.md)
- [`reference/`](reference/README.md) — four reference implementations; each directory's README covers how to use it, how it differs from the author's live version, and what was left out

## Changelog

- **2026-12-11**: README rewritten end to end, with the Chinese and English versions now sharing one structure. "How a Task Flows" leads the page — triage, three scale tiers, load-shedding terms and the eight stages; the full chart is now identical, character for character, to the Government Charter; the reference-implementation count is corrected from three to four (four have shipped since 2026-12-09); the comparison table is rebuilt without star counts or negative marks against unverified projects, citing other projects only as checked that day; the English README gains Documentation and Changelog sections.
- **2026-12-10**: The full chart and office-mapping table (both languages) gained the triage step at the very start; Quick Start begins with triage; Development & Acceptance synced the "test in a fresh clone before release" paragraph added on 2026-12-09; the reference README states which three kinds of content were not included.
- **2026-12-09 (v0.3)**: Added `reference/` (the eight-stage workflow program, the LLM-Wiki engine and the state-layer hooks — pure-standard-library Python, with tests); added the Task Workflow (triage and three scale tiers, load-shedding terms, the eight stages with trace reconciliation, locked test banks and gates); filled in six full documents (Execution Registry, Shared Execution Convention, Development & Acceptance, Workspace Enrollment, Weekly Report, Friday Self-Check) and the Memory File Formats; added the Court of Judicial Review and Taiyuan contracts; rewrote the Memory Charter for Memory system 2.0 (five files, one kind of knowledge each; history editing merged; LLM-Wiki in four steps; the state layer records on the spot); synced the charter (scale decided at triage, load-shedding terms, the Investigation Office's collision rulings and readiness checks, the memory section rewritten, two new sections on registry entry points and the task workflow); rewrote the Hanlin contract and the memory line-format template for merged history editing; corrected outdated wording in two templates to match the current charter (the risk canon's priority order and the sixth step of its operating loop; the chief secretary's authorization checks and where vetoes belong), added a sample-entry table to the risk-canon template and synced the charter's risk-canon section; READMEs synced in both languages.
- **2026-11-21**: Charter section 5.2 added — rejection paths and acceptance confirmation (approval has exactly two outcomes, approve or reject; a rejected item goes back to the Secretariat for a new ballot, and from the second rejection on with a dissent record; acceptance is reported for the user's confirmation); the censor's patrol list gained "charter-carried reconciliation" and "overreach and boundaries (with a monthly incremental scan)".
- **2026-11-13**: The Censorate split into four powers (Chayuan finds / the Court verifies / the Chancellery vetoes / Taiyuan closes); the Investigation Office added (external fact-checking, weekly trend calls, pain-point-driven probes); the charter gained the "court and provinces" workspace analogy; the same_tool honesty rule runs through every contract.
- **2026-11-03**: Hanlin history editing, Crown Prince triage, the dual record, triple admission to national history, the risk-canon template.
- **2026-11-02**: First open-source release.

## FAQ

**Q: Why not resident agents?**
Residency means: ever-dirtier context (cross-project contamination), anchor fixation (one early bias pollutes every later task), single point of failure, zero auditability. "Officials flow" means every awakening is freshly bound by contract, with a clean context, naturally parallel. Duties needing 24/7 presence go to "clerks" (judgment-free programs). See the [Government Charter](docs/官制总纲.md).

**Q: I only have one AI tool. Does it still work?**
Yes. The Three Departments become three phases of the same model (analyze → blind cross-review → execute); the three-ballot deliberation becomes multiple independent generations by the same model (label provenance honestly).

**Q: Does everything have to run the eight stages?**
No. Triage first: chitchat gets a direct answer, light tasks are simply done, medium tasks are done in one pass, and only heavy tasks run the eight stages. The institution carries its own load-shedding terms — subagent quotas, no new resident processes, a cap on ledger lines — because ceremony creep is exactly how systems like this die.

**Q: Is the reference implementation the whole of the author's live setup?**
No. The four sets come from one working environment; they are a runnable reference, not a general product. The author's retrieval program, locked test banks and gate program, and personal wiki pages are not included; each directory's README lists its differences from the live version by category.

**Q: Do I have to use the reference implementation?**
No. The contracts alone establish the institution; the reference implementations freeze workflows that already run smoothly so each workspace doesn't rewrite them. The four sets are independent — use any subset; the three program sets each carry their own tests.

**Q: Why Chinese imperial naming?**
Not nostalgia — because the Tang dynasty already thought these problems through: the Chancellery's veto = independent review; imperial examination & rotating officials = judgment flows, preventing entrenchment; itinerant censors = auditors isolated from the audited; the avoidance rule = case files never cross regions. A millennium of institutional trial-and-error, compressed.

**Q: Didn't the Three Departments eventually decline?**
Yes — and its causes are exactly this system's firewalls: too many layers → everything bypassed via "slanted envelopes" → institutions hollowed out. Hence the red lines here: small tasks must take the fast lane (memorandum / direct answer), censors must never become release bottlenecks, and every proposed new office must first answer "what real gap? what executable check?"

## License

[MIT](./LICENSE)
