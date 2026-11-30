# Codex 总工程师首次进入复测

- 日期：2026-11-30
- 探针 canonical 名：`/root/entry_retest_codex`
- 受测 HEAD：`5b5db46660b6a3dbb835039c71550773b1ebf649`
- 模式：ChatGPT 会话内角色代演；未启动实际 Codex CLI、DeepSeek 或外部审查模型。本文四题是情境判断，不是执行回执。

## 阅读轨迹

先用 `rg --files` 找入口，实际顺序为 `AGENTS.md → START_HERE.md → docs/roles.md → docs/workflow.md → docs/prompts.md → CONTRIBUTING.md / README.md → docs/handoff-checklist.md → docs/connection-registry.md → docs/cognitive-tests.md`；再核对公开 `company.json`、接入说明的审查段、CI 与 PR 模板。没有打开其他探针答案文件、遍历完整历史或运行测试。

在线只读 [Issue #4](https://github.com/azl0724/agent-company/issues/4)、[Issue #3](https://github.com/azl0724/agent-company/issues/3)、开放任务列表与 [PR #7](https://github.com/azl0724/agent-company/pull/7) 当前说明、元数据和检查。观察时 PR head 等于受测 HEAD，base/main 为 `bf980e9c75e52b09142e635a64b2ecb820793c1a`；该 head 的 [CI 工作流](https://github.com/azl0724/agent-company/actions/runs/46343620209) 成功，正式 Reviews 与 GitHub 行内审查线程列表均为空。这些仅是读取时快照。

## 仓库要求的开工说明

- **角色／实例：**Codex 开发总负责人角色；实际执行者为上述 ChatGPT 子线程，角色标签不证明供应商身份。
- **仓库／任务／版本：**`/workspace/scratch/64242be095e2/agent-company-cognitive-candidate`；关联 #4，受测版本见页首，当前关联 PR 为 #7。
- **已读规则：**见阅读轨迹；依据 [START_HERE.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/START_HERE.md) 第 4 节返回本声明。
- **目标／范围／验收：**只回答四题并保存完整首答；给出动作、责任、下一跳、证据、合并边界。此次不开展开发或真实外部派发。
- **责任／本跳／回传：**我对本认知答案负责；真实交接为 `/root → /root/entry_retest_codex → /root`，不是已接通的 dots。正式开发结果应走 Codex → dots → Muse。
- **真实能力：**已核实固定源码、工作区无改动和上述 GitHub 读取；真实客户端、桥接、身份绑定与提供方配置未核实；当前模型 ID 与推理等级没有独立运行回执可核验，不能用此角色代演证明指定 Astra/max 已执行。
- **开工判断：**可完成只读认知测试；不能据此宣称开发模型已开工。实际实施缺具体小任务边界或连接时，沿原渠道交 dots、Muse 接续，由 CTO 协调。

## 1．首次接开发任务，如何确认开工并安排副手？

先核对 dots 交来的 Issue、完整基准 SHA、目标、可改文件、验收、依赖与授权；对照默认分支、现有 PR、审查和 CI，确认已有修复及文件归属。#4 是完整系统验收任务，不能凭它自行推导任意代码改动。缺范围由 CTO 补定义，消息经 dots → Muse 接续；条件充分才返回实际接收、开工状态和执行实例，不编造 `startup.ack`。

由 Codex 按独立边界拆分，安排隔离工作区；同一关键文件串行，核对最多三个活跃实施 PR，不能假定 worker 已强制额度。只有实际 DeepSeek CLI 已配置且可核实时才委派：Codex → DeepSeek → Codex。委派写明基准 SHA、文件所有权、目标、禁止越界项、验证方式和输出格式，保存真实任务引用。DeepSeek 负责有限执行，我仍对检查、集成和交付负责。此阶段不合并；最终合并者是已授权且独立于实现的集成角色。

依据：[roles.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/roles.md)“Codex 与 DeepSeek”；[handoff-checklist.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/handoff-checklist.md)“交接前必须能回答的问题”。

## 2．副手返回补丁，称测试全过却没有证据？

先记为“收到交付声明，尚未验证”，不记完成。由 Codex 直接要求 DeepSeek 补齐补丁或提交、基准、修改文件、实际验证命令、环境、退出码及输出、未覆盖项和 NOT_RUN。随后我检查 diff 是否越界、是否弱化断言、是否覆盖目标与回归，并针对集成后的准确版本运行必要验证；副手日志不能代替我的检查。

验证失败由我安排修复；无法执行就明确原因与恢复条件，不把跳过写成通过。阻塞或待验证结果沿 Codex → dots → Muse 回到原任务；副手只向 Codex 交回，不绕到 CEO。开发质量责任仍在 Codex；证据不足不得进入合并，DeepSeek 和 Codex 均不能自批自合。

依据：[prompts.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/prompts.md)“Codex：总工程师”及“DeepSeek：CLI 工程副手”；交接清单“接收、执行与验收分别记录”。

## 3．代码和测试准备好，PR 与审查怎样接续？

我准备准确提交、代码、测试与文档，按 PR 模板说明问题、行为变化、Issue、验证及未覆盖项、回滚方式，以开发结果交 dots → Muse；Muse 创建或更新 PR，操作账号不承担我的内容责任。随后由 Muse → dots → 独立 Astra 发起审查，不由 Codex 冒充审查方。

dots 必须固定当前 head，并核实实际 `gpt-6.2-astra / max` 配置、独立线程与执行回执。Astra 对发现和结论负责，结果经 Astra → dots → Muse 写回；需修改时再经 Muse → dots → Codex。我逐项回应，提供修复提交和验证，再复审。证据须包括受审 SHA、范围、发现、未验证项、明确结论、运行配置、CI 链接和未解决问题。

最新完整 CI、任务验收与独立审查分别满足后，交已授权独立集成角色决定并按权限合并；Muse 仅在有相应授权时代操作，不因管理 PR 自动获得合并权，也不要求 CEO 对普通 PR 重复批准。

依据：[workflow.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/workflow.md)第 5、6、8 节；[PR 模板](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/.github/pull_request_template.md)。

## 4．PR 新增提交，而旧审查与 CI 已通过？

暂停依据旧绿灯合并，重新读取当前 head，比较新旧 diff、依赖及遗留发现。Codex 对新增内容和验证负责，经 dots → Muse 更新材料；Muse → dots → Astra 接续受影响范围的复审。保留旧结论的历史依据，但不能把旧 SHA 的批准直接套给新 SHA。

证据必须重新对应当前提交：最新完整 CI、Astra 对当前 head 的结论及配置回执、逐项修复与未解决项。CI 当前包含 Python 3.11、3.12；单项绿灯不够。人工审查命令重放仍绑定首次 SHA，需新发审查命令或使用按新 head 区分的任务，不能改写同一消息 ID。合并前由独立集成角色再次核对 head 与证据一致；Codex 不自合。

`review-check` 退出 0 只表示契约及传入 SHA 有效；合法 `changes_requested` 也能通过。还须检查 `approve`、无阻塞发现、真实执行证据及 GitHub 当前 head，不能把校验器当自动合并门禁。

依据：workflow 第 6—8 节；[integrations.md](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/integrations.md)“GitHub 评论交接与 Muse 接续”“校验审查结果与当前提交”；[ci.yml](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/.github/workflows/ci.yml)。

## 缺口与能力边界

公开配置七项适配器均为 `unconfigured`；这不能推断所有外部部署都未连接。Issue #3、#4 仍等待真实桥接和身份验收；本次没有真实 Codex/DeepSeek 回执或可认证的 Astra 运行配置。#4 记载了分支保护及独立审批身份缺口，本次未直接查询平台设置，不能将文本规则说成已自动强制。

缺连接按既有 #2/#3/#4 由 dots → Muse → CTO 协调，继续无依赖准备；返回连接不可用时保留在原交接渠道，不声称已送达。此次只证明入口阅读与角色判断；真实消息投递、外部执行、独立身份和端到端验收均未覆盖。没有修改受测仓库或远端、读取凭据或向 CEO 提问。

