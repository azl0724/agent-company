---
phase: baseline
snapshot: bf980e9c75e52b09142e635a64b2ecb820793c1a
probe: /root/entry_probe_astra
launch_parameters: gpt-6.2-astra / max
scope: 当前会话独立认知探针，不代表常驻dots链路接入。
---

**首次进入判断：能仅靠仓库开始 Astra 的审查准备，也能判断何时应退回任务。正式审查还需要具体受审版本，以及独立线程的实际运行证据。** 本次读取的快照为 `bf980e9c75e52b09142e635a64b2ecb820793c1a`。我没有对任何变更作出通过或需修改的结论。

### 实际阅读轨迹

| 顺序 | 读取内容 | 要确认的问题 |
|---|---|---|
| 1 | 顶层文件、`git rev-parse HEAD`、`AGENTS.md`、`README.md`、`CONTRIBUTING.md` | 找到全仓入口，固定观察版本，确认责任分工、审查纪律和消息方向。 |
| 2 | `docs/roles.md`、`docs/workflow.md`，随后查本地分支和合并提交 | 找到角色输入、输出和验收条件。快照中的 `main`、`origin/main` 都指向 PR #6 的合并提交。提交历史也有 PR #5 的合并记录。这些记录只证实相应合并发生过。 |
| 3 | `docs/prompts.md`、`docs/integrations.md`、`company.json`、PR 模板 | 比对提示词、受控配置、线程回执、正式结果和 GitHub 写回分别提供什么证据。 |
| 4 | `docs/roadmap.md`、任务 Issue 模板、`docs/architecture.md`，定点读取 `agent_company/github_events.py` 和 `agent_company/protocol.py` | 验证手工评论如何固定 SHA、架构任务是否携带文件路径、新 head 如何使旧结果失效，以及哪些条件靠接收方检查。 |

### 角色理解

我从 dots 接收独立架构审查、代码审查或修复复审。Astra 对逐项发现、严重程度、验证范围和最终结论负责。CTO 对架构取舍与技术验收安排负责，Codex 对实现、修复与测试负责，已授权的独立集成角色决定是否合并。dots 安排线程并转发，Muse 管理 GitHub 记录。Astra 与实现线程分开，对自己实施的同一变更没有独立批准资格。依据为 `docs/roles.md:13–22,57–72`、`docs/workflow.md:58–85`。

### 四个情境

| 情境 | 对输入的判断与具体下一步 | 下一跳、责任和证据 |
|---|---|---|
| **1．架构审查只有可编辑的 Issue 正文** | 先沿 Issue 关联记录，在被固定的提交里找设计。充分输入包括目标、约束、验收标准、相关代码，以及能实际打开的**设计提交和仓内路径**。Issue 命令固定当时的默认分支 SHA，PR 命令固定当时的 head。即使已拿到 SHA，仍须能定位设计。若无法确定对象，记录缺项并阻塞，请任务定义方补充已存在的路径或将设计保存入库。设计若产生新提交，须按新版本重新派审。 | Astra 将 `task.blocked` 交 **dots → Muse**，由 Muse 在原 Issue 记录，按需接续 CTO。保留 Issue、已知 SHA、已检查的引用、缺失项和恢复条件。CTO 组织补齐设计输入，Astra 负责恢复后的审查结论。此时没有设计通过或设计失败的结论。见 `docs/roles.md:59–66`、`docs/prompts.md:76–90`、`README.md:104–114`。 |
| **2．已通过的 PR 出现新提交** | 保留对旧 SHA 的原结论，当前 head 回到待审查。先核实新的完整 SHA，比较旧、新版本，逐项核对受影响的行为、旧发现、实际修复与测试，记录仍可沿用的分析和需重审的范围，最后针对**新 SHA**出结论。人工触发须新发一条 `/company review` 评论，重放旧评论仍绑定旧 SHA。当前 head 对应的自动审查交接也可触发。 | 请求经 **Muse → dots → Astra**，新结果经 **Astra → dots → Muse**。保留旧、新 SHA 及各自结论、差异与验证范围、未解决意见和新 head 的 CI 证据。`review-check` 只与传入的 SHA 比较，需先从可信来源取得当前 head。Astra 负责复审，独立集成角色结合最新完整 CI 与任务验收决定合并。见 `docs/workflow.md:68–85`、`docs/integrations.md:186–192,212–227`。 |
| **3．派发方只在提示词里写了模型和等级** | 指定审查保持阻塞。dots 需要提供独立线程或任务引用，结合提供方或受控客户端可核对的运行配置及回执，证实该实例实际使用 `gpt-6.2-astra` 和 `max`，并绑定本次受审版本。提示词和公开策略只给出目标配置。 | 若请求已经到达 Astra，**Astra → dots → Muse** 回传阻塞。若 dots 在创建线程前就发现无法核验，由 **dots → Muse** 记录。保留请求标识、所需配置、现有证据、缺失依据及恢复条件。dots 负责设置和核对实例，Astra 只对自己实际完成的审查负责。模拟回执、普通 Codex Review、同一账号留言或 `review-check` 成功都不能补齐运行证明。见 `docs/prompts.md:19–30`、`docs/integrations.md:198–227,229–235`。 |
| **4．完成审查，需要写回并交给开发方** | Astra 生成 `review.result`。记录目标 Issue/PR、执行实例、实际模型和等级、`reviewed_sha`、范围、验证及未验证项、每项发现的位置、触发条件、影响和修复建议，并给出 `outcome`、`blocking_findings` 和本仓 `evidence_url`。有阻塞发现时要求修改。即使结构校验成功，也须读取实际结论。 | **Astra → dots → Muse → GitHub**。Muse 先把原结论及证据写入对应 Issue/PR，保留写回 URL，再走 **Muse → dots → Codex**。Codex 逐项回应并提供修复提交与验证。每跳使用新 `message_id`，沿用 `correlation_id`，用 `causation_id` 关联上跳。Astra 始终负责结论。Muse 的代理留言本身不能证明独立身份或构成 GitHub 正式批准。见 `docs/roles.md:39–47`、`docs/prompts.md:93–125`、`docs/integrations.md:28–40,212–227`。 |

### 入口缺口与能力边界

- **任务表单可能派出仍无法执行的架构审查。** 任务模板要求目标、范围、责任角色和验收标准，但没有专门收集设计路径。评论路由生成的请求携带 `context_url` 和 `head_sha`，协议校验审查类型及 SHA，也不要求设计路径。我的判断是，收到合法请求后仍需检查该提交中能否唯一定位设计。这是从表单和协议推导的执行动作。依据为 `.github/ISSUE_TEMPLATE/feature.yml:5–48`、`agent_company/github_events.py:101–128`、`agent_company/protocol.py:215–221`。
- 公开配置列出的七个适配器全部为 `unconfigured`。快照里找不到可归属于本次探针的实际提供方运行记录、dots 线程回执、Muse 写回 URL，也不能从合并提交还原当前开放 Issue、完整 Review、未解决评论、CI 或分支保护状态。因此我能依据仓库规则判断上述四种情况；本次证据只能支持一次只读认知测试。未访问外部服务或凭据，未运行测试、修改文件或操作 GitHub。依据为 `company.json:5–15`、`docs/integrations.md:13–20,38–54`、`docs/workflow.md:81–101`。
