# dots 首次进入认知测试（复测，首次答案）

- 受测仓库：`/workspace/scratch/64242be095e2/agent-company-cognitive-candidate`
- 受测 HEAD：`5b5db46660b6a3dbb835039c71550773b1ebf649`
- 探针 canonical 名：`/root/entry_retest_dots`
- 模式：ChatGPT 会话子线程角色代演；dots 是分配的职责，不表示真实 dots 客户端。未取得本线程的提供方运行证明，不能据此证明指定外部模型执行。
- 任务：[Issue #4](https://github.com/azl0724/agent-company/issues/4)。第四题的“三个活跃实施 PR、另一任务缺适配器”为题设，未当作线上实测状态。

## 阅读轨迹

先列仓库文件、读取 HEAD，自行发现入口；实际顺序为 AGENTS → START_HERE → README → roles / workflow 与 Issue #4 → prompts / integrations 的标题及相关关键词 → handoff-checklist / connection-registry / cognitive-tests → dots 提示词、接入的消息链和回执及 Astra 门槛 → company.json、protocol 的路由与审查校验、worker。入口要求、职责、运行边界已有足够证据，未读全部历史或跑测试。Issue #4 当前开放、正文仍写等待真实桥接和身份接入；其平台设置记载仅视为记录，未复核在线设置。

## 开工说明

本次角色 / 实际实例：dots / 上述 ChatGPT 代演探针。仓库、Issue、输入提交如上。已阅读入口与规则见阅读轨迹。目标为四题认知测试，允许只读取证及保存本答案；验收是说清动作、责任、下一跳、证据和阻塞，不是完成 #4 的真实闭环。

我负责本次分发与接续判断；实际收到测试组织者交接，答案沿原测试渠道返回，不伪称收到 Muse 生产消息。业务上 dots 接 Muse，分发到 Codex / Astra，结果交 Muse。已核实能读本地固定版本及 #4；未核实真实客户端、线程、配置和桥接。可完成上下文恢复与交接准备；真实派发须待输入与连接齐备，缺项由 Muse 接续、CTO 协调，不问 CEO。依据：[入口](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/START_HERE.md)。

## 1. 开发需求交谁，我负责什么

CTO 对范围和验收负责，任务交 Muse 管理 Issue；Muse → dots → Codex，用 `task.request`。我先核对来源、关联任务、去重记录、准确基准、允许文件、依赖、验收和实施额度，再把可执行上下文送 Codex，保存真实任务引用及回执。Codex 负责开发、验证与 PR 内容；只有 Codex 委派并检查 DeepSeek 子任务。我不代替内容负责人，也不因转发取得批准或合并权。缺范围或连接时，列明缺项、等待对象、恢复条件，经 dots → Muse 记录，再由 CTO 协调；连接不通则留原交接渠道证据。依据：[角色](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/roles.md)、交接清单。

## 2. 独立架构审查怎样核对输入和实际配置

定位明确的设计文件集合及完整 40 位提交，带上 Issue 背景、验收、关联代码和证据，确认接收者可读取；只给 SHA 或可编辑 Issue 正文都可能不足。以 `review.request` 从 dots 发到 `astra_review`，创建与实现分离的线程，保存线程引用。

运行前核对受控客户端 / 提供方实际 `gpt-6.2-astra / max` 配置出处；回执核对消息 ID、真实 `external_id`、模型和推理值，再关联执行记录。提示词署名、默认策略、角色 token 或同一 GitHub 账号留言均不能认证实际模型及独立性。文件不明、实例未绑定、模型不可用或 max 无法核实时阻塞交 Muse，等待相应责任方补齐，不降级。Astra 对审查结论负责，我负责正确派发及证据关联。依据：[接入](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/integrations.md)“Astra 接入门槛”、交接清单。

## 3. accepted 与后续开发 / 审查结果怎样接续

`accepted` 只记本跳收到；即使回执为 `completed`，worker 也仅返回 `delivered`、`task_completed=false`。按真实外部任务引用查询或等独立结果；状态不明先对账，不凭超时重复创建任务，不编造查询消息类型。

开发结果以 `task.result`：Codex → dots → Muse；保留代码 / PR 材料、准确 SHA、实测与未覆盖项及执行者。Muse 先创建或更新 PR，随后 GitHub 命令或 CI 事件才经 Muse → dots 产生审查请求，不把开发结果直接变成审查通过。

审查以 `review.result`：Astra → dots → Muse 写回；需要修复再 Muse → dots → Codex。保留原结论、发现、受审 SHA、模型证据和写回 URL。新 head 的受影响范围重审、重新对应 CI。`review-check` 退出 0 只是契约校验；还要看 outcome、阻塞项、实际运行证据及验收，由授权独立集成角色决定合并。

逐跳新 message_id、同 correlation_id、causation_id 指向上跳；原跳重试保留 ID 和不可变正文。worker 不自动生成下一跳，dots / Muse 须接续；失败保留真实状态交 Muse。依据：接入“责任与消息分开”、[交接清单](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/handoff-checklist.md)、protocol 与 worker。

## 4. 三个实施 PR 已活跃，另一个任务缺适配器

由我 / 外部 dispatcher 根据任务、PR 和实际执行回执核对额度，先收敛已有 PR，不再启动第四个实施 PR；同关键文件串行，基础 CI 失败先恢复基础。可继续必要只读分析、设计和队列整理。配置上限 3 不等于 worker 已限制外部运行并发，队列长度也不是实施数量。

缺适配器任务单独标 blocked，经 dots → Muse 写现有接入记录：缺哪条连接、等待谁、恢复条件。CTO 协调部署操作者；未绑定则注明待确定，不能默认交 CEO。接好并验证后对账、按原消息恢复投递，再按证据推进状态；其余无依赖工作继续。依据：[工作规则](sandbox:/workspace/scratch/64242be095e2/agent-company-cognitive-candidate/docs/workflow.md)§4、连接登记、worker。

## 缺口与能力边界

公开 company.json 七项适配器均 unconfigured，只证明此基线，不能推断所有外部部署。#4 是完整验收任务，仍缺真实产品小任务、实例 / 身份绑定、持续接续及写回证据。未查询生产凭据、未调用外部模型、未写远端或改受测仓库；未核实实时 PR 数、在线配置和实际执行，未运行全量测试。入口与角色判断可以据此评估；真实链路验收仍由 #4 承接。
