# Agent Government · Governing AI Agents with the Chinese Imperial Bureaucracy

> Run your several AI tools under the ancient Chinese civil service system (Three Departments + Grand Secretariat + Censorate): triage first — which stage, whose approval, how heavy; each ministry owns one stage, and drafting, review, execution, audit and the final call each stay in their own hands — and the final call stays yours; every step leaves a trace, and memory across sessions lives in files. It is a layer of institution (contract files + memory formats + a task workflow), not a framework, battle-tested in a real multi-tool environment; four reference implementations come along.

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

Day to day, the institution is one road that every task travels: triage answers three questions up front, then the task runs under whichever procedure it hits. Full text: [Task Workflow](docs/任务承载流程.md) (Chinese).

**The first step is always triage, answering three questions in one pass.** Chitchat and simple questions get direct answers — no task, no pipeline. Only real tasks go further, and the Grand Secretariat first settles three things: **which stage** — where the deliverable lands; the ministry of that stage leads and owns the result, the other ministries involved step in at their own stages, and when no stage is recognised it asks you to pick one rather than guessing; **what approval** — whether your red ink is needed: routine single-ministry matters go by memorandum, routine cross-ministry work by deliberation, both straight to execution; anything touching a must-approve red line goes to countersign; **how heavy** — the scale. Scale is judged on five hard signals, and only two of them lead to "heavy":

| Scale | How it is judged | How it runs |
|---|---|---|
| Light | None of the five signals applies | Just do it; at most one ledger line |
| Medium | The conclusion will be cited, it is a finished deliverable, it touches 3+ files or needs formal registration | Done in one pass, with at most one helper |
| Heavy | It changes controlled shared programs and ships, touches permissions or other workspaces, or involves company material or sensitive data | The full procedure it hits, and it must pass fact verification and independent blind review at the end |

When in doubt, go lighter; call something heavy only with the signal written down. Turning every conversation into a court ceremony is the number-one way this kind of system dies — so the institution carries load-shedding terms of its own: subagent headcount follows urgency and consequence — a heavy task, where errors cost dearly, gets as much survey and review as it needs with no fixed cap; a medium task gets at most one read-only helper, a light task none; and before spawning one you ask "what goes wrong without it?"; no new resident processes, services or scheduled jobs for the sake of traceability; ledger lines stay under 500 characters.

**The second step runs under the procedure the task hits — one task, one tier.** A task with some weight looks for its own procedure first: changes to controlled shared programs and rules run the eight stages; recurring chores (trend sweeps, weekly reports, public releases) run their own recurring procedures; prototype work, novel writing and the like run the working steps that come with their skill procedures. Only open-ended tasks none of these cover — reading external documents, evaluating across sources, choosing between options — fall through to the general fallback procedure: gather evidence by angle → fact verification (mandatory for heavy tasks) → the lead office does the work → independent blind review (mandatory for heavy tasks) → finalize. Nothing gets a second procedure wrapped around it, and one task leaves its trace in one place.

**Program changes run eight stages, with the ballot and your approval in the middle.** Each stage records what was actually done, the result, and the evidence files:

| Stage | What happens | What must be handed over |
|---|---|---|
| 1 Requirements (Zhongshu Ling) | Fix the factual baseline, failing samples, acceptance criteria, red lines | Requirements file |
| 2 Retrieval audit (Revenue) | Re-check source documents; list what is missing or doubtful | Retrieval file |
| 3 Solution design (Zhongshu Sheren) | Decide the approach, the split of work, how to verify, how to roll back | Design file |
| **Ballot & approval (Grand Secretariat → you)** | The Secretariat drafts the ballot: decision, level, leading and joining ministries, actions, file list | Ballot record bound to your authorizing words; no work starts before it is ready |
| 4 Experience design (Rites) | Only when there is a UI | Design file (record "not applicable" otherwise) |
| 5 Implementation (the leading ministry) | Do the work as designed | Implementation record |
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

A heavy task on the eight stages keeps its trace in one evidence directory: the original request, the authorization, each stage's documents, the ballot record, scripts and raw output; one on the fallback procedure leaves a triage summary. Either way the ledger keeps a single line pointing to it.

## The Full Chart

Every office named above is on this chart. Full text: [Government Charter](docs/官制总纲.md) (Chinese).

```
Emperor (you) —— Approval (major matters need your red ink; no proxy, no default, no auto-approve)
  │
  │ Every incoming message is triaged first (the "Crown Prince" channel; no office is created)
  ↓ Chitchat and simple questions are answered directly — no task, no pipeline; real tasks answer three questions in one triage before entering: which stage, what approval, how heavy
Grand Secretariat (cross-project · three Secretaries · drafts only, never executes)
  │  Outputs an "edict": the decision + routing + whether to ask for approval
  │  Three levels — memorandum / deliberation / countersign · ballots drafted mutually blind · dissent preserved verbatim
  │      ↑ Formal veto: Chancellery (Shizhong)    ↑ Veto petition: Chayuan (investigating censor)
  ↓ Edict (minor matters go straight to execution; major ones wait for approval)
Three Departments + Six Ministries (outside the Secretariat · the administration)
  Zhongshu: turns edicts into "memorials" (task contract / design / acceptance criteria)
  Menxia: vetoes edicts + its officers review deliverables
  Shangshu: Puye = the current workspace's session model (Shangshu Ling = the scheduler script, permanently vacant)
    └─ Six Ministries (each leads and joins by processing stage): Personnel / Revenue / Rites / War / Justice / Works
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
| Crown Prince Triage (no office) | Up-front triage: which stage, what approval, how heavy — answered in one pass | Chitchat never enters the pipeline; real tasks only; when in doubt, go lighter |
| 3 Secretaries | Three independent drafting agents (or one agent, three perspectives) | Three prohibitions: never swallow dissent / never approve for the human / never execute while drafting |
| Zhongshu Ling | Requirements-analyst role | Drafts the "how"; never decides the routing |
| Shizhong | Independent-reviewer role | Vetoes edicts + reviews deliverables; never drafts |
| Shangshu Ling | Task scheduler script | **Permanently vacant** — the title goes to the program, the judgment stays with agents and the human |
| Puye | Current session model | Does the actual scheduling |
| Six Ministers | The contracts that lead by stage ([Functional Partition](docs/职能分区.md)) | Countersign power (review ballots from their stage); never join the Secretariat |
| Chayuan Investigating Censor | Patrol-audit role | Inspect & report only; discovers → reports, may petition a veto |
| Taiyuan Censor | Case-closure role | Post-release spot checks + archive audits + independent re-verification; recuses from all parties of the case |
| Court of Judicial Review | Per-case fact verification | Verifies reported facts; cases touching the Secretariat/Chancellery go straight to the user |
| Hanlin | Sole keeper of history | National-history nominations + lessons; censors audit but never edit; historians never write their own story |
| Investigation Commissioner | External fact-checker | Time-sensitive online verification with inquiry notes; facts only, never people |

## Core Principles

| Principle | One-liner | Institutional design |
|---|---|---|
| **Triage before ceremony** | Decide up front whether a request deserves a full campaign — three questions: which stage, whose approval, how heavy; when in doubt, go lighter | Three questions in one triage; three scale tiers (light/medium/heavy); subagent headcount by urgency and consequence; no new resident processes |
| **Dedicated procedures first, the fallback last** | A task with its own procedure takes that procedure; the fallback only catches what is left; one task, one tier, one trace | Four mutually exclusive tiers: eight stages, recurring procedures, skill procedures, the fallback |
| **Review follows consequence** | The more an error would cost, the more review it gets; a light task whose errors are obvious gets none | Heavy tasks must pass fact verification and independent blind review; medium tasks self-check; light tasks are simply done |
| **The drafter never approves** | AI may draft the proposal (piaoni); the choice always stays human (pihong) | The Grand Secretariat only produces paper; edicts touching global rules / irreversible ops / publishing / payment require human approval |
| **The reviewer must not be the drafter** | Same-executor review must be labeled as such, never faked as independent | The same_tool principle: three blind-drafted ballots per deliberation, provenance honestly labeled |
| **Officials flow like water, clerks stand like rock** | Agents with judgment serve only for the duration of a task; judgment-free programs just follow the rules | Scheduler scripts ("clerks") are on call with zero discretion; officials materialize on demand, retire when done, leave archives behind |
| **Three Departments are workflow, Six Ministries own stages** | The decision flow (draft → veto → execute) is orthogonal to the division by stage (each of the six ministries owns one) | Ask which stage the deliverable lands in, let that stage's ministry lead, then run the pipeline |
| **Institutional memory crosses projects; case files never do** | An official's craft travels with the office; a project's secrets stay home | Rules, fixes and shared skills live globally; facts from project A are structurally unable to leak into project B |
| **Censors patrol, never garrison** | Auditing is periodic and mobile — never resident, never colluding, never a bottleneck | One censor patrols all six ministries by checklist: post-release spot check + weekly patrol + anomaly-triggered impeachment |
| **Ancestral canon (risk rules)** | Law-making belongs to the user alone; external vs internal risks governed differently — external can only be defended, internal must be cured | Risk canon splits four powers (make/store/apply/audit); corrections leave a trace; violations always escalate, never silently patched |

## Quick Start

Three steps set the institution up; the fourth is optional. Start with files, and move a routine into code only once it runs smoothly.

**Step 1: Triage first.** Add one line to your tool's entry file (AGENTS.md / CLAUDE.md / system prompt): triage first, answering three questions — answer chitchat directly; for real tasks, use the [government charter](docs/官制总纲.md) for which stage (who leads, who joins) and what approval (whether your red ink is needed), and the [task workflow](docs/任务承载流程.md) for how heavy and which procedure it hits.

**Step 2: Contracts and stages.** Copy [`docs/职能分区.md`](docs/职能分区.md) and adapt the ministries' stage table to your work: first list the stages your work passes through from arrival to filing (record-keeping, looking things up, writing, building, pushing forward, acceptance), then name one ministry to lead each stage (example: Personnel = records & rules, Revenue = in-house material, Rites = writing & outward communication, War = long-haul pushes, Justice = verification, Works = building & maintenance; start with two or three — no need to fill all six). Then drop the contracts from [`templates/`](templates/) into your agents/ directory (most AI tools support "role files / subagent definitions").

**Step 3: Memory files.** Set up five files — ledger, workspace card, preferences table, status table, pitfalls — using the line formats in [`templates/records-template.md`](templates/records-template.md). What was done goes in the ledger; the workspace's current rules go in its card; rules and prohibitions go in the preferences table; current values such as plans and accounts go in the status table; mistakes and their fixes go in the pitfalls table. One kind of knowledge, one home.

**Step 4 (optional): freeze routines with the reference implementations.** [`reference/`](reference/README.md) holds four independent sets: three are pure-standard-library Python programs — copy one into your workspace, edit a single config, run; each has its own tests — and the fourth is a workflow definition you invoke by name in a tool that supports it.

| Directory | The routine it freezes |
|---|---|
| [`reference/governance/`](reference/governance/README.md) | Eight-stage registry, ballot checks, file locks, oversight case files, version-bound regression, post-release spot checks |
| [`reference/llm-wiki/`](reference/llm-wiki/README.md) | The LLM-Wiki engine: clip sources, compile topic pages, query threads, six checks |
| [`reference/state-hooks/`](reference/state-hooks/README.md) | State-layer hooks: catch the user's words, record on the spot, hot-refresh across windows |
| [`reference/workflows/`](reference/workflows/README.md) | The general fallback procedure's definition (three triage questions, three scale tiers, routing by task type; used only when no dedicated procedure applies) |

The government builds no new execution machinery. Everything in the first three steps maps onto something you already have:

| Government function | You can use |
|---|---|
| Department-of-State scheduling | Any task pipeline script, TODO tooling |
| Locks / occupancy | Any file lock (prevent two sessions writing one file) |
| Patrol triggers | Scheduled jobs (cron / task scheduler) running audit scripts |
| Drafting & approval | Your tool's plan-approval mode / confirmation prompts |
| Memory system | Plain files + on-demand retrieval; status & rules recorded on the spot (see [`docs/官员记忆规范.md`](docs/官员记忆规范.md)) |

## One-command Plugin Install (v0.5)

From v0.5 the institutional base ships as one plugin for three hosts, plus four optional official packs. Two ways to get it: clone and install with one command, or download a single package's zip from [Releases](https://github.com/Akao1/agent-government/releases), unzip it and drop it into your host's plugin directory.

```bash
python install.py install --core --target <claude|zcode|antigravity|cursor|dsh|codex>   # core only
python install.py install --core --pack all --target zcode                             # core + every pack
python install.py install --core --pack mindmap-sop --target claude                    # core + one pack
python install.py verify && python install.py uninstall --core --pack all --target zcode
```

`install.py` is a pure-standard-library script. The core package and every pack carry three manifests at once — Antigravity, ZCode and Claude Code — so on those three they install as native plugins (the core brings three hooks: session-start injection of the live tables, recording on the spot, end-of-turn reconciliation); Cursor, DSH and Codex get a downgraded delivery (rule files and skill directories, no hooks). The installer never touches a host's own configuration or plugin registry; existing files it overwrites are backed up first and restored byte for byte on uninstall; `--dry-run` shows what would be written.

**Core package** [`plugins/agent-government-core/`](plugins/agent-government-core/README.md): the resident thin rules (≤8KB) for triage with three questions, six ministries by stage, approval red lines and four-tier routing; five institutional skills; the runtime code of the four reference implementations and the hooks. Pure Python standard library (3.8+, tested on 3.11), zero third-party dependencies, no resident processes.

**Official packs** (optional — install only what you use; each is a standalone three-host plugin package with no resident rules or hooks):

| Pack | Leads / joins | What it covers | External dependencies | Install |
|---|---|---|---|---|
| [`gov-pack-agent-spec`](packs/gov-pack-agent-spec/README.md) | Personnel / Rites | The eight-part behavior spec for AI agents; System Prompt writing and P0–P2 review | None — Markdown only | `--pack agent-spec` |
| [`gov-pack-prose-craft`](packs/gov-pack-prose-craft/README.md) | Rites | Hard quotas for de-AI-flavored Chinese narrative; the seven-beat method for emotional short copy | None — Markdown only | `--pack prose-craft` |
| [`gov-pack-mindmap-sop`](packs/gov-pack-mindmap-sop/README.md) | Works / Rites | Requirement / PRD mind maps: outline-driven .xmind and preview generation, an in-XMind check, read-back to outline | Optional: Pillow, pywin32, the XMind desktop app, a Chinese font | `--pack mindmap-sop` |
| [`gov-pack-ui-prototype`](packs/gov-pack-ui-prototype/README.md) | Works / Rites | The six-stage high-fidelity prototype routine, aesthetic DNA and the AI-flavor negative list, screenshot verification by language × page × viewport | The check script needs Playwright and Chromium | `--pack ui-prototype` |

The packs carry only the author's own original content — no third-party skills or brand libraries; sources and de-identification are mapped in [`plugin-src/provenance.md`](plugin-src/provenance.md). Once a pack is installed, the core package's `bootstrap.py doctor` calls each pack's check script and merges one readiness table.

At release time every package also ships as a standalone zip (`agent-government-core-v0.5.zip`, `agent-government-pack-<name>-v0.5.zip` and `SHA256SUMS.txt`), generated locally by `python tools/build_plugin.py --release-zips --out-dir dist`. Plugin sources live in [`plugin-src/`](plugin-src/README.md); `plugins/` and `packs/` are build outputs — change the source, rebuild, and `--check` confirms a byte-for-byte match.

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
- **Triage first**: route messages before anything else, answering three questions (chitchat gets direct answers, real requests enter the pipeline) so everyday conversation doesn't trigger the full court ceremony.
- **Dedicated procedures first**: a task that already has its own procedure takes it — don't wrap a general procedure around it; the fallback only catches what is left, and one task leaves its trace in one place.
- **No need to write the pipeline program from scratch**: [`reference/governance/`](reference/governance/README.md) turns the eight stages, ballot checks, version-bound regression and post-release sampling into registry interfaces — wire them to your own tools.

## Documentation

The full documents live in `docs/` and are currently Chinese-only.

**The institution**

- [Government Charter](docs/官制总纲.md) — the complete system: edicts vs. memorials, approval red lines, anti-degradation clauses, the office-name table
- [Functional Partition](docs/职能分区.md) — the Six Ministries own stages: for each stage a task passes through, which ministry leads, which join, and what is accepted
- [Workspace Enrollment](docs/工作区官制接入.md) — how a workspace is enrolled, what each ministry's patrol checks, how to initialize and undo

**Running tasks**

- [Task Workflow](docs/任务承载流程.md) — the three triage questions (stage, approval, scale), dedicated procedures before the fallback, load-shedding terms, the eight stages with trace reconciliation, locked test banks and gates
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

- **2026-12-29 (v0.5)**: Plugin release. ① The institutional base is packaged as a core package, `plugins/agent-government-core/`: three manifests at once (Antigravity, ZCode, Claude Code), resident thin rules ≤8KB, five institutional skills, the runtime code of the four reference implementations and three hooks (session-start injection of the live tables, recording on the spot, end-of-turn reconciliation; interpreter self-bootstrap, fail-open when a hook cannot start); ② four optional packs of purely original content under `packs/gov-pack-*/` (agent-spec, prose-craft, mindmap-sop, ui-prototype), de-identified and generalized, no third-party skills; ③ `install.py` at the repository root installs, verifies and uninstalls with one command across six hosts, restoring byte for byte on uninstall; ④ the same-source builder `tools/build_plugin.py` (`--check` for byte-level verification, `--release-zips` for standalone zips and SHA256SUMS); ⑤ a new `tests/` suite covering GP-01 through GP-13; the README gains "One-command Plugin Install" in both languages.
- **2026-12-21 (v0.4)**: The government charter consolidated. ① The Government Charter is now the single top-level law, with a new section 14 recording the consolidation; ② the Six Ministries move from assignment by task type to leading and joining by processing stage — the Functional Partition is rewritten: wherever the deliverable lands, that stage's ministry leads and owns the result, and the Department of State only schedules; ③ up-front triage becomes three questions in one pass — which stage, what approval, how heavy — with the three scale tiers and the heavy task's mandatory review folded into the Grand Secretariat's triage: whatever procedure a heavy task runs, it must pass fact verification and independent blind review, and subagent headcount follows urgency and consequence; ④ the execution layer becomes four mutually exclusive tiers with dedicated procedures first and the fallback last — one task, one tier, one trace: the Task Workflow is rewritten with the four-tier routing table and a section on the fallback procedure, and `reference/workflows` is renamed the general fallback (triage checks for a dedicated procedure first and redirects when it finds one); ⑤ the Execution Registry, Workspace Enrollment, Shared Execution Convention, the Censorate and chief-secretary contracts, and the reference implementations' skeleton documents and READMEs are synced; "How a Task Flows", the full chart, the office-mapping table, Core Principles, Quick Start and the FAQ are synced in both languages.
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
No. Triage first answers three questions: chitchat gets a direct answer, light tasks are simply done, medium tasks are done in one pass, and only heavy tasks run the full procedure. A task with its own procedure takes it — only program changes run the eight stages, and only medium and heavy tasks with no dedicated procedure fall through to the fallback. The institution carries its own load-shedding terms — subagent headcount by urgency and consequence, no new resident processes, a cap on ledger lines — because ceremony creep is exactly how systems like this die.

**Q: Are the Six Ministries divided by kind of work?**
No — by the stage of handling it. A task passes through record-keeping, looking things up, writing, building and acceptance from arrival to filing; wherever the deliverable lands, that stage's ministry leads and owns the result, and the other ministries involved step in at their own stages. So building a tool belongs to Works (the deliverable is a tool) with Rites joining only at the writing stage; pushing a long-haul project belongs to War. Dividing by type fails because types cannot be enumerated — an unrecognised type has no ministry to go to; dividing by stage, an unrecognised stage simply goes to the user to pick one.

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
