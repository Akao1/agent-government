/* zcode-workflow
description: 官制下属·无专属 SOP 时的通用兜底办差流（开工分诊三问合一 → 按角度勘察取证 → 关键论断事实回核（重任务）→ 主办按类型执行 → 独立盲审（重任务）→ 修订定稿交付）
whenToUse: 仅当任务未命中任何专属 SOP 时调用（用户 2026-12-17 拍板）。先逐级查：1 级受控公共程序或规则改造走开发与验收规程的八阶段；2 级周期事务走各自的专规；3 级业务技能规程（做原型、画思维导图、写小说这类）。都没命中才用本工作流兜底，命中专属 SOP 的任务不得再叠套本工作流。适用于无专属 SOP 覆盖的开放性中或重任务（如外部文档审读、跨资料深度评估、未定型选型调研）；小任务与明确动作指令直接执行。入参 task 为任务原文（必填），focus 为侧重或补充指示（可选），approvedPlan 为已批准方案续跑（可选，2026-12-05 增）。会话未注册工作流工具时，由主会话按本文件拓扑用子智能体执行同一流程。
args:
  task:
    type: string
    required: true
    description: 任务原文或完整描述
  focus:
    type: string
    required: false
    default: ""
    description: 本次侧重/补充指示；留空按任务原文
  approvedPlan:
    type: string
    required: false
    default: ""
    description: 用户已批准的方案文件路径或批准摘要；非空时表示方案已获批，主办直接进入实施与自测，不再停在 pendingApproval
*/

// 通用兜底办差流 standard-protocol（2026-11-16 立；用户 2026-12-17 拍板：降为官制下属，只在无专属 SOP 时兜底，不再称「全局任务总纲」）
// 工位对应官制：内阁分拣（问环节、问授权、问规模，三问合一）→ 户部/探查司勘察 → 给事中事实回核（重任务强制）→ 牵头部主办 → 门下省独立盲审（重任务强制）→ 定稿
// 拓扑：开工分诊 → 按角度勘察取证 → 关键论断事实核对（重任务强制）→ 主办按类型执行 → 独立盲审（重任务强制）→ 修订定稿交付
// 评估类分支 2026-11-16 已实测跑通（一次评估调研任务）；其余类型分支已定义、待首例实测后修订
// 注：工作流不代写台账与释放占用；本区若有自己的收尾链（占用登记与任务收尾），由主会话按区规则收尾

interface Claim {
  /** 一句话事实论断，可被独立核对 */
  claim: string;
  /** 证据位置：文件路径（可带 :行号），相对路径基于当前工作区 */
  evidence: string;
  /** 原文关键句摘录，须与原文一致 */
  quote: string;
  /** true 表示该论断直接影响任务结论，需独立核对 */
  loadBearing: boolean;
}

interface Survey {
  /** 本角度盘点总结，3-6 句 */
  summary: string;
  /** 关键事实论断清单（5-12 条） */
  claims: Claim[];
  /** 本角度未能核实或资料中没有的内容 */
  notCovered: string[];
}

interface Confirmation {
  /** verified=独立复核证实；unconfirmed=未证实或存疑 */
  holds: "verified" | "unconfirmed";
  /** 复核说明：实际读了什么、看到了什么 */
  note: string;
}

interface GroupConfirmation {
  /** 逐条论断的复核结果，顺序与输入 claims 一致 */
  results: Confirmation[];
}

interface Triage {
  /** 任务类型，决定主办执行段的路由 */
  taskType: "评估调研" | "开发新建" | "修复" | "资料整理" | "创作写作" | "周期事务" | "通用";
  /** 规模（三档并入官制内阁分拣，口径见《官制总纲》第十四节）：重=只有改受控公共程序并发布上线、动权限、跨工作区，或涉公司区、敏感数据；只满足其余硬信号=中；都不满足=轻。重任务强制事实回核与独立盲审，中只派 1 名勘察员，轻不派 */
  scale: "轻" | "中" | "重";
  /** 当前工作区必须遵守的关键规则（含文件与位置） */
  workspaceRules: string[];
  /** 结论会被当作事实依据时为 true（供分诊说明与主办参考，不单独触发核对员）；核对员只在重任务时派，中、轻任务不派 */
  needsVerification: boolean;
  /** 成稿交付给用户时为 true（供分诊说明与报告引用，不单独触发审读员）；审读员只在重任务时派，中、轻任务不派 */
  needsIndependentReview: boolean;
  /** 本区规则要求方案先经用户批准再实施时为 true（开发/修复类关注） */
  needsApproval: boolean;
  /** 勘察/盘点角度（名额按轻重缓急给——用户 2026-12-18：重任务的错误后果严重，复核给足，2-4 个；中任务 1 个；轻任务 0 个；每角度派一名勘察员；评估类=各利益相关侧，开发/修复类=需求现状/代码根因/自测手段等） */
  surveyAngles: string[];
  /** 分诊说明：为什么这样路由，两三句 */
  plan: string;
  /** 用量预估（2026-12-05 起，用户批复，试行两期）：一句话写预计派几个子代理、各做什么、合计 token 量级；主会话收尾时在台账完成行写实际用量作对照 */
  usageEstimate: string;
  /** 牵头部（2026-12-17 起按六部环节标注）：交付物所在环节的部，对结果负责。吏=分工记档与典章，户=库内数据素材与核源，礼=文书表达，兵=推进攻坚，刑=审查验证，工=制作建造维护；库外时效查证归探查司 */
  leadDepartment: string;
  /** 介入部：除牵头部外，其余按自己的环节介入把关的部；没有就给空数组 */
  involvedDepartments: string[];
  /** 命中专属 SOP 时填其名称（如「开发与验收规程的八阶段」「周报专规」「原型制作规程」）；确认无专属 SOP 覆盖、应由本兜底办差流承载时写空串 */
  dedicatedSop: string;
}

interface Deliverable {
  /** 交付物类型，如 评估报告/开发方案/已实施改动/修复补丁/文稿/资料整理结果 */
  kind: string;
  /** 完整交付物正文（markdown，中文，先结论后依据） */
  draft: string;
  /** 两三句话摘要 */
  summary: string;
  /** 自测证据：实际运行的检查命令与退出码（无则为空数组） */
  selfCheck: string[];
  /** 是否停在待用户批准状态（如本区要求方案先批而未批） */
  pendingApproval: boolean;
}

interface Critique {
  /** 交付物中站不住、缺支撑或前后矛盾的点 */
  problems: string[];
  /** 用户读完会追问但没回答的问题 */
  missing: string[];
}

interface Finding {
  /** 证据位置 */
  where: string;
  /** 论断内容 */
  what: string;
  /** 原文摘录与复核说明 */
  evidence: string;
  /** 独立复核结果 */
  status: "verified" | "unconfirmed";
  /** high=已独立复核的关键论断；low=背景性论断未逐条复核 */
  severity: "low" | "medium" | "high";
}

interface WorkflowReport {
  /** 两三句话回答任务的结果 */
  conclusion: string;
  findings: Finding[];
  /** 本次实际检查了什么、怎么查的 */
  verified: string[];
  /** 没查什么、为什么；含收尾义务提示 */
  notCovered: string[];
}

const task = typeof args.task === "string" ? args.task : "";
const focus = typeof args.focus === "string" ? args.focus : "";
// 2026-12-05（用户批复）：方案获批后的续跑入参。非空＝方案已获批，主办直接实施并自测，不再停在待批。
const approvedPlan = typeof args.approvedPlan === "string" ? args.approvedPlan.trim() : "";

/** 取证据位置中的文件路径（去掉可能存在的 :行号 后缀；容忍 Windows 盘符冒号） */
function evidenceFile(evidence: string): string {
  const idx = evidence.lastIndexOf(":");
  if (idx <= 2) {
    return evidence;
  }
  const tail = evidence.slice(idx + 1);
  const asNum = Number(tail);
  const isLineNumber = tail.length > 0 && !Number.isNaN(asNum) && Number.isInteger(asNum) && asNum > 0 && !tail.includes(" ");
  return isLineNumber ? evidence.slice(0, idx) : evidence;
}

phase("开工：读当前工作区规则并分诊");
const ruleCandidates = ["AGENTS.md", "PROGRESS.md", "MEMORY.md"];
const presentRules: string[] = [];
for (const f of ruleCandidates) {
  const hit = await files.glob(f);
  if (hit.length > 0) {
    presentRules.push(f);
  }
}
const triage = await agent("开工分诊员", {
  system:
    "你是开工分诊员，先定位规则再分诊任务。只写实际读到的内容，没读到的规则不要编。本工作流是无专属 SOP 时的通用兜底办差流：先核任务有没有命中专属 SOP（受控公共程序或规则改造走开发与验收规程的八阶段；周期事务走各自的专规；业务产线走业务技能规程），命中了就把 dedicatedSop 写成该 SOP 的名称，由工作流直接改道，不往下勘察起草；确认没命中才继续分诊。分诊拿不准时按官制的规模三档宁可判轻，并把拿不准的地方写进 plan。遇到任务描述矛盾或无法理解时直接说明并给出最可能的两种理解，不硬猜。",
}).ask<Triage>(
  `你做两件事：开工定位 + 任务分诊。
【第一步 开工定位】当前工作区存在以下规则/记忆文件：${presentRules.join("、") || "（均不存在，按通用规范处理）"}。用你的文件工具读它们（PROGRESS.md 只读末尾约 40 行；AGENTS.md 与 MEMORY.md 全读），提取：本区对这类任务必须遵守的关键规则（写进 workspaceRules，注明文件与位置）、当前在办/占用情况、与任务相关的历史决定。需要补充定位时可用本工作区配置的知识库检索入口（命令行写法见本区规则；没有就跳过检索这一步）。
【第二步 分诊（内阁三问合一）】任务原文：${task}${focus === "" ? "" : `\n侧重：${focus}`}${approvedPlan === "" ? "" : `\n已批准方案（用户已批准；needsApproval 仍按本区规则如实判定，主办会按该方案直接实施，不再重出方案）：${approvedPlan}`}
先答「有没有专属 SOP」：逐级查 1 级受控公共程序或规则改造（开发与验收规程）、2 级周期事务专规、3 级业务技能规程；命中则 dedicatedSop 写其名称，未命中写空串。命中时其余各项从简：leadDepartment 仍按环节写（改走专属 SOP 同样要定牵头部），involvedDepartments 给空数组，taskType 与 scale 照实填，surveyAngles 给空数组，plan 首句写明应改走哪条 SOP。
再答「问环节」：leadDepartment 按六部环节写牵头部——交付物落在哪一环，那一环的部牵头并对结果负责（吏=分工记档与典章，户=库内数据素材与核源，礼=文书表达，兵=推进攻坚，刑=审查验证，工=制作建造维护；库外时效查证归探查司）；involvedDepartments 列其余按环节介入的部，没有给空数组。
再答「问授权」：只作提示写进 plan——单部常规事＝密揭、跨部常规协同＝阁议，直达办理；凡触必批红线（改全局规则、不可逆操作、对外发布、付费/开通资源）＝会签，须 用户 朱批，未批不动手。
最后答「问规模」：scale 按五条硬信号判定（①结论会被记录/引用/当作事实依据；②成稿交付用户；③改受控公共程序、发布、权限或跨工作区；④预计改动≥3个文件或需正式台账登记；⑤涉公司区或敏感数据）——满足③或⑤为重；只满足①②④为中；全不满足为轻。宁可判轻，判重要在 plan 里写明凭哪一条。
一并给出：taskType 七选一（评估调研/开发新建/修复/资料整理/创作写作/周期事务/通用）；surveyAngles 按轻重缓急给名额：重任务的错误后果严重、复核要给足，给 2-4 个；中任务 1 个；轻任务 0 个（评估类=各利益相关侧；开发/修复类=需求与现状/相关代码与根因/仓库自测手段等；每个角度一句话）；needsVerification（结论会被当作事实依据→true）；needsIndependentReview（成稿交付给用户→true）；这两项只作说明，派不派核对员与审读员只看规模（重任务恒派，中、轻任务不派）；needsApproval（本区规则要求方案先经用户批准→true）。plan 两三句说明路由理由。usageEstimate 写一行用量预估：预计派几个子代理、各做什么、合计 token 量级（示例「1 个审读员，约 100 万 token」）；不派子代理就写「0 个子代理，主会话单遍」。`,
);
// 专属 SOP 优先、兜底流殿后（2026-12-17）：分诊认定命中专属 SOP 就改道，不勘察、不起草，留痕归那条 SOP。
if (triage.dedicatedSop !== "") {
  log(`本任务命中专属 SOP「${triage.dedicatedSop}」，不走兜底办差流，请主会话改走该专属 SOP。`);
  const routed: WorkflowReport = {
    conclusion: `本任务命中专属 SOP「${triage.dedicatedSop}」，未走兜底办差流：应由${triage.leadDepartment === "" ? "牵头部" : triage.leadDepartment}牵头改走该专属 SOP，按它的唯一留痕位置登记，不落 protocol-runs/ 分诊摘要。`,
    findings: [],
    verified: [`开工分诊已读当前工作区规则文件（${presentRules.join("、") || "均不存在，按通用规范"}）`],
    notCovered: ["命中专属 SOP，本工作流未勘察、未起草；改走该专属 SOP 承载"],
  };
  return routed;
}
// 2026-11-30 减负（2026-12-17 并入官制内阁分拣）：只有重任务才派独立核对员与独立审读员；中任务只带 1 名勘察员。名额按轻重缓急给（用户 2026-12-18）：重任务的错误后果严重，勘察与核对给足，不按「3 个名额」压缩；轻任务不派。
const heavy = triage.scale === "重";
// 重任务的两道复核是强制的（2026-12-17 并入官制的口径）；中、轻任务不派核对员与审读员（中任务至多 1 名只读勘察子代理、主办自查），所以门控只认规模，不看「结论作事实依据」「成稿交付」两个开关。
const factCheck = heavy;
const blindReview = heavy;
log(`分诊：${triage.taskType}·${triage.scale}，牵头 ${triage.leadDepartment}，介入 ${(triage.involvedDepartments.length > 0 ? triage.involvedDepartments : ["无"]).join("、")}；${triage.surveyAngles.length} 个勘察角度；事实回核=${factCheck ? "要" : "否"}，独立盲审=${blindReview ? "要" : "否"}；已批准方案=${approvedPlan === "" ? "无" : "有（主办直接实施）"}。${triage.plan} 用量预估：${triage.usageEstimate}（实际用量由主会话在台账完成行对照填写）。`);

phase("按角度勘察与取证");
// 合流点：主办执行与结论合成需要全部角度的盘点结果
const surveys = await Promise.all(
  triage.surveyAngles.map((a, i) =>
    agent(`勘察员-${i + 1}`).ask<Survey>(
      `你是只读勘察员，负责角度「${a}」，为任务「${task}」盘点取证。禁止修改任何文件；回答与摘录全部用中文。
须遵守的工作区规则：${JSON.stringify(triage.workspaceRules)}${focus === "" ? "" : `\n本次侧重：${focus}`}
用你的文件工具读当前工作区的相关资料；需要补充定位时用本工作区配置的知识库检索入口（写法见本区规则；没有就只用文件工具）。
产出：summary（本角度 3-6 句总结）+ claims 5-12 条（每条 claim=一句话事实论断、evidence=实际读到的原文位置（路径可带 :行号）、quote=与原文一致的摘录、loadBearing=该论断直接影响任务结论时 true）+ notCovered（未能核实的内容）。只写实际读到的内容。`,
    ),
  ),
);

phase("独立核对关键论断");
// 工位：给事中（刑部环节）事实回核——重任务强制，逐条回读关键论断的原文与行号。
const allClaims = surveys.flatMap((s) => s.claims);
const loadBearing = factCheck ? allClaims.filter((c) => c.loadBearing) : [];
// 同一证据文件的论断由一名核对员一次性回读复核；不同文件互相独立、并行核对
const groups: Array<{ file: string; claims: Claim[] }> = [];
for (const c of loadBearing) {
  const file = evidenceFile(c.evidence);
  const existing = groups.find((g) => g.file === file);
  if (existing) {
    existing.claims.push(c);
  } else {
    groups.push({ file, claims: [c] });
  }
}
log(
  factCheck
    ? `共 ${allClaims.length} 条论断，${loadBearing.length} 条关键论断按 ${groups.length} 个证据文件分组独立核对`
    : `共 ${allClaims.length} 条论断；非重任务，按并入官制的减负分级不派独立核对`,
);
const checkedGroups = await Promise.all(
  groups.map(async (g, gi) => {
    const confirmation = await agent(`核对员-${gi + 1}`).ask<GroupConfirmation>(
      `你是独立核对员，没有看过任何盘点过程。逐条复核下面 ${g.claims.length} 条论断（证据文件：${g.file}）是否被其证据原文支持：
- 亲自打开每条 evidence 指向的文件与行号（行号可能漂移，在附近±30行内找），找到 quote 对应原文；
- holds 取 verified（原文存在且支持论断）或 unconfirmed（文件打不开、摘录找不到、或原文含义与论断不符——note 里说明具体差异）；
- results 数组与输入论断顺序一一对应，每条一个结果；
- 不要参考其他人的结论，禁止修改任何文件，全部用中文。
论断清单（JSON）：
${JSON.stringify(g.claims)}`,
    );
    report({
      file: g.file,
      claims: g.claims.length,
      verified: confirmation.results.filter((r) => r.holds === "verified").length,
    });
    return { group: g, confirmation };
  }),
);
const checkedClaims: Array<{ claim: Claim; confirmation: Confirmation }> = [];
for (const cg of checkedGroups) {
  for (let i = 0; i < cg.group.claims.length; i += 1) {
    const conf = cg.confirmation.results[i];
    if (conf) {
      checkedClaims.push({ claim: cg.group.claims[i], confirmation: conf });
    }
  }
}

phase("主办：按任务类型执行并起草交付物");
const director = agent("主办员", {
  system:
    "你是任务主办员，按开工分诊的类型执行并产出交付物。标准：事实性判断只可引用已核实论断（status=verified），未核实的须标明；证据不足处如实标注不确定；交付物先结论后依据；遇到指令矛盾、权限受阻或无法完成的判断时直接说明并停下，不绕过、不伪造。",
});
const deliverable = await director.ask<Deliverable>(
  `任务：${task}${focus === "" ? "" : `\n侧重：${focus}`}${approvedPlan === "" ? "" : `\n已批准方案（用户已批准，直接据此实施，不重新出方案）：${approvedPlan}`}
分诊结果：${JSON.stringify(triage)}
六部环节：牵头 ${triage.leadDepartment} 对结果负责，介入 ${(triage.involvedDepartments.length > 0 ? triage.involvedDepartments : ["无"]).join("、")} 在各自环节把关。本工作流是无专属 SOP 时的兜底办差流，不与任何专属 SOP 叠套。
勘察汇总：
${surveys.map((s, i) => `【角度${i + 1}·${triage.surveyAngles[i]}】${s.summary}`).join("\n")}
已核对论断（${checkedClaims.length} 条，注意区分 status）：${JSON.stringify(checkedClaims.map((c) => ({ claim: c.claim.claim, evidence: c.claim.evidence, status: c.confirmation.holds, note: c.confirmation.note })))}
未核对论断（仅背景参考）：${JSON.stringify(allClaims.filter((c) => !c.loadBearing).map((c) => c.claim))}
按 taskType=${triage.taskType} 执行对应工序，产出完整交付物（draft 为 markdown 全文，先结论后依据）：
- 评估调研：对照评估/调研报告，事实逐条引证据位置；
- 开发新建：${triage.needsApproval && approvedPlan === "" ? "本区要求方案先批——产出带验收编号的方案（产品设计→需求说明→按需可行性/原型），pendingApproval=true，不写正式代码" : triage.needsApproval ? "本区要求方案先批，而方案已获用户批准（见上方「已批准方案」）——approvedPlan 是文件路径就用文件工具读取全文；读不到、或内容与任务对不上，就在交付物里说明并停下，不自行重出方案也不凭印象实施；读得到就按已批方案直接实施，实施后运行仓库自带检查（自测），把实际命令与退出码写进 selfCheck，pendingApproval=false" : "先定方案再实施；实施后运行仓库自带检查（自测），把实际命令与退出码写进 selfCheck"};
- 修复：先复现与根因，再补丁与复现验证，验证命令与退出码写进 selfCheck；
- 资料整理：原件核对后整理，登记建议注明原件位置；
- 创作写作：按本区写作规则起草成稿；
- 周期事务/通用：按既有口径处理，说明依据。`,
);

phase("请没看过草稿的人挑毛病");
// 工位：门下省侍中独立盲审——重任务强制；同工具分阶段执行时如实视为 same_tool。
let critique: Critique | undefined;
if (blindReview) {
  critique = await agent("独立审读员").ask<Critique>(
    `只凭下面这份交付物草稿的文本挑毛病。不要核对事实（已有专人核对），不要修改任何文件，全部用中文；宁可挑剔不可客套：
1. 哪些结论或判断在文本内部缺支撑、前后矛盾或夸大？（problems）
2. 用户读完会追问但没回答的问题有哪些？（missing）
3. 结构上有没有看不懂、含糊或重复的地方？（并入 problems）
交付物草稿：
${deliverable.draft}`,
  );
}

phase("修订定稿并交付");
const finalDeliverable = critique
  ? await director.ask<Deliverable>(
      `独立审读员对交付物草稿提出以下问题，请修订并给出最终版 Deliverable（draft 为完整 markdown）。审读意见合理之处逐条吸收，不合理之处可在交付物中说明理由。
${JSON.stringify(critique)}`,
    )
  : deliverable;
await artifact.markdown("deliverable", finalDeliverable.draft, {
  title: "兜底办差流交付物",
  description: finalDeliverable.summary,
  primary: true,
});

const verifiedCount = checkedClaims.filter((c) => c.confirmation.holds === "verified").length;
const findings: Finding[] = [
  ...checkedClaims.map(
    (c): Finding => ({
      where: c.claim.evidence,
      what: c.claim.claim,
      evidence: `摘录：${c.claim.quote}｜复核：${c.confirmation.note}`,
      status: c.confirmation.holds,
      severity: "high",
    }),
  ),
  ...allClaims
    .filter((c) => !c.loadBearing)
    .map(
      (c): Finding => ({
        where: c.evidence,
        what: c.claim,
        evidence: c.quote,
        status: "unconfirmed",
        severity: "low",
      }),
    ),
];
const result: WorkflowReport = {
  conclusion: finalDeliverable.pendingApproval
    ? `交付物停在待批准状态（${finalDeliverable.kind}）：${finalDeliverable.summary}`
    : `${finalDeliverable.kind}已完成：${finalDeliverable.summary}`,
  findings,
  verified: [
    `开工分诊已读当前工作区规则文件（${presentRules.join("、") || "均不存在，按通用规范"}）`,
    `用量预估：${triage.usageEstimate}（实际用量由主会话在台账完成行对照填写）`,
    ...(factCheck
      ? [`${checkedClaims.length} 条关键论断由独立核对员按 ${groups.length} 个证据文件回读原文逐条复核，${verifiedCount} 条证实`]
      : ["非重任务，按并入官制的减负分级未派独立核对员（主办自查）"]),
    ...(blindReview
      ? ["交付物经未参与起草的独立审读员挑毛病后修订定稿"]
      : ["非重任务，按并入官制的减负分级未派独立审读员（主办自查）"]),
    ...finalDeliverable.selfCheck,
  ],
  notCovered: [
    ...surveys.flatMap((s) => s.notCovered),
    ...(finalDeliverable.pendingApproval ? ["方案待批准，未实施"] : []),
    "工作流不代写台账与释放占用：若当前工作区有自己的收尾链（占用登记与任务收尾），主会话需按本区规则完成登记与收尾，并在台账任务行标注 standard-protocol（兜底办差流）与分诊结论（类型·规模·牵头部/介入部）、在本区 .workspace-memory/protocol-runs/ 落一份分诊摘要（任务、分诊、交付物位置、用量预估及与实际用量的对照）（供御史巡按对账；命中专属 SOP 的任务不走本工作流、不落该摘要，也不叠套）",
  ],
};
return result;
