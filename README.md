# Agent Company

**让 CEO 专注产品，让有明确责任的 AI 团队通过 GitHub 持续交付。**

**新 Agent 入口：[START_HERE.md](START_HERE.md)**。这里给出阅读顺序、各角色该去哪里接任务、开工声明和结果回传对象。先确认任务与真实连接，再开始派发。

Agent Company 是一个以 GitHub 为共同工作空间的多 Agent 研发协作项目。人类 CEO 与 CTO 助手讨论目标、产品设计和问题；Codex 对开发交付负责，DeepSeek 通过 CLI 承接其工程子任务，独立的 Astra 线程审查架构与代码。开发与审查使用[现行模型配置](docs/roles.md#现行模型配置)。消息由 Muse 通知 dots，再由 dots 通知 Astra 或 Codex；Muse 同时管理 GitHub 的 Issue、PR 和相关记录。

本仓库同时保存组织规则与可执行的协作基础设施。Issue 记录任务和决定，PR 承载交付，Review 给出独立审查，CI 提供验证证据，Release 标记可追溯的发布。

## 工作方式

**责任与消息传递分别约定。** CEO 与 CTO 确定目标、方案和验收，Codex 对开发负责，Astra 对独立审查负责；这些责任不因谁转发消息或操作 GitHub 而改变。

下面只展示目标消息链路。CTO 负责的任务说明由 Muse 管理和发布，再进入分发链。

```mermaid
flowchart TD
    GH["GitHub：Issue、PR 与记录"] -->|"任务与状态事件"| MUSE["Muse：监听与仓库管理"]
    MUSE -->|"创建、更新与写回"| GH
    MUSE -->|"通知"| DOTS["dots：任务分发与接续"]
    DOTS -->|"独立审查任务"| ASTRA["Astra 独立审查"]
    DOTS -->|"开发任务"| CODEX["Codex：总工程师"]
    ASTRA -->|"审查结果"| DOTS
    CODEX -->|"交付与状态"| DOTS
    DOTS -->|"回传结果"| MUSE
    CODEX -->|"CLI 子任务"| DS["DeepSeek：工程副手"]
    DS -->|"补丁与验证结果"| CODEX
```

结果沿 dots → Muse 返回，由 Muse 更新 GitHub，是本仓库采用的闭环实现方式。CEO 与 CTO 的沟通属于治理层，不作为模型投递路由；Muse 的汇总供 CTO 判断并向 CEO 解释。

图中是目标消息链。外部监听、仓库操作、任务线程和模型执行仍需实际适配器连接；仓库中的角色名本身不会启动对应服务。

## 角色与责任

| 角色 | 对什么负责 | 主要交付物 |
|---|---|---|
| CEO | 产品价值、目标、优先级和重大取舍 | 目标与决策 |
| CTO 助手 | 将目标转为可执行工作，承担技术判断与验收安排 | 任务范围、设计决策、验收标准、进展解释 |
| dots | 接收 Muse 通知，分发给 Astra / Codex，创建审查线程并跟踪接续 | 任务分派、线程引用与回传记录 |
| Muse | 监听 GitHub，管理 Issue / PR 等记录，并通知 dots | 仓库记录、状态更新与投递回执 |
| Codex | 开发总负责，组织 DeepSeek，检查并集成实现 | 代码、PR 内容、测试证据、修复与发布候选 |
| DeepSeek | 完成 Codex 委派的有限工程子任务 | 补丁、分析、验证结果和明确限制 |
| Astra 审查线程 | 独立审查架构与代码 | 绑定具体版本的审查发现和结论 |
| GitHub / CI | 保存共享事实并执行确定性检查 | Issue、PR、Review、检查结果和 Release |

Codex 对 PR 内容负责，Astra 对审查内容和结论负责；Muse 代为管理和写回 GitHub，不接管这些判断或验收责任。角色是责任身份，GitHub 登录名是访问身份，模型是执行资源。三者需要显式绑定；一个账号下的不同留言不能自动证明独立审查。[完整责任矩阵](docs/roles.md)

## 第一版交付范围

第一版聚焦于让协作过程可记录、可验证、可接入：

- 明确 CEO、CTO、执行方、传递方和独立审查方的职责。
- 为 GitHub 事件、任务消息和适配器建立统一入口。
- 为重复事件、投递状态、失败和恢复提供可检查的本地行为。
- 通过配置适配不同外部客户端，不猜测 Muse、dots 或 DeepSeek 的私有接口。
- 按[现行模型配置](docs/roles.md#现行模型配置)校验开发与审查的模型和推理模式。
- 提供 Issue / PR 约定、CI 和发布基础设施。

**连接状态必须按证据报告。** 本地演示、适配器测试、GitHub CI 和真实模型执行是不同验证层。未配置的外部连接应显示为待接入或阻塞；不能用演示回执代替真实任务完成。[接入与运行边界](docs/integrations.md)

## 本地开始

需要 Python 3.11 或更高版本，运行时只使用 Python 标准库。从仓库根目录运行：

```bash
python3 -m agent_company validate --config company.json
python3 -m unittest discover -s tests -v
python3 -m agent_company demo --config company.json
```

`validate` 检查配置及现行开发、审查模型策略，不调用模型。`demo` 使用合成消息验证本地交接，不创建真实 dots 线程或模型任务。

接着把示例任务加入本地持久队列并查看状态：

```bash
python3 -m agent_company enqueue --config company.json --message examples/task-request.json
python3 -m agent_company status --config company.json
python3 -m agent_company work --config company.json
```

默认数据库为 `.state/company.sqlite3`，创建后永久绑定一个仓库。更换 `repository` 时需使用新的 `--db` 路径，不复用旧队列。重复提交相同消息会识别为重复。`work` 默认仅预览，不领取消息、不运行外部程序。

仓库默认将所有外部适配器设置为 `unconfigured`。因此下面这个显式执行命令会将示例任务标记为 `blocked`，以退出码 **3** 返回；这是预期结果，不会伪造 dots 已接收任务：

```bash
python3 -m agent_company work --config company.json --execute
```

需要真实接入时，复制配置，在 `company.local.json` 中配置自己的桥接程序，再重试原消息：

```bash
cp company.json company.local.json
# 按 docs/integrations.md 配置所需适配器，再继续。
python3 -m agent_company validate --config company.local.json
python3 -m agent_company retry --config company.local.json --message-id example:muse:dots:task:1
python3 -m agent_company work --config company.local.json --execute
python3 -m agent_company status --config company.local.json
```

`retry` 用于没有受理回执、没有未对账派发标记且已阻塞或进入最终失败状态的投递。外部调用后的超时、失响应或非零退出保持 `blocked`，先用原消息/任务引用对账，再按[恢复说明](docs/integrations.md#送达未知的恢复与对账)导入回执或确认未发送；不能直接重派。已受理但模型配置不符的任务同样须核对原外部引用。如果尚未执行前面的阻塞示例，队列中的任务仍待处理，可直接运行 worker。`delivered` 表示桥接收到消息，不表示产品任务已完成。完整参数可查看 `python3 -m agent_company --help`。升级旧队列前须先停止旧进程，具体见[队列版本升级](docs/integrations.md#队列版本升级)。

## GitHub 任务入口

配置中允许的 GitHub 账号可以发布**整条正文只包含一条命令**的评论：

| 评论 | 发布位置 | 产生的交接 |
|---|---|---|
| `/company develop` | Issue 或 PR | Muse 通知 dots，由 dots 分发给 Codex |
| `/company architecture` | Issue 或 PR | Muse 通知 dots，由 dots 发起 Astra 架构审查；Issue 固定当前默认分支提交，PR 固定当前 head |
| `/company review` | PR | Muse 通知 dots，由 dots 发起 Astra 对当前 PR head 的代码审查 |

GitHub 路由工作流先将 Muse → dots 的结构化交接消息写回原 Issue / PR，并明确等待外部适配器；这只是仓库侧的交接记录，不代表外部 Muse 已经运行或完成仓库管理接入。PR 的 CI 完成后，路由器只为与当前 PR head 对应的运行生成审查交接。

架构审查针对固定提交中的设计文件；Issue 正文只提供需求背景和文件引用，可编辑正文不充当设计版本证据。Webhook 和 `ingest` 入口也会通过 GitHub 元数据读取必要的当前提交，无法核实则拒绝入队。

这些记录需要由外部 Muse 监听或桥接程序接续；仓库核心不会直接创建 ChatGPT dots 任务。`GITHUB_TOKEN` 写出的评论不会自动触发下一次 `issue_comment` 工作流，不能依靠评论递归形成模型执行循环。[GitHub 官方说明](https://docs.github.com/en/actions/concepts/security/github_token)

真实模型接入、Webhook 服务和审查结果验证见 [接入说明](docs/integrations.md)。

## 发布入口

源码发布由默认分支的 `Source release` 工作流显式启动，输入一个已经存在的版本 tag。建 tag 本身不会自动发布。工作流分为三个 job：只读 `prepare` 用可信脚本固定版本并打包，只读 `test` 在独立 runner 中测试该提交，写权限 `publish` 等待两者成功后按冻结的 artifact ID 核验三项产物并创建 Release；不自动合并 PR 或创建 tag。

操作步骤、产物和权限边界见 [发布说明](docs/releasing.md)。

## 一个任务的完整闭环

1. CEO 与 CTO 澄清目标和约束。
2. CTO 确定范围、依赖、验收标准和执行责任，交由 Muse 管理对应 Issue。
3. Muse 监听事件并通知 dots，由 dots 通知 Astra 或 Codex。
4. 架构有实质变化时，由 Astra 按现行模型配置先做独立设计审查。
5. Codex 组织开发，通过 CLI 委派适合 DeepSeek 的子任务，并负责集成验证。
6. Codex 准备代码、PR 内容、测试、文档和未覆盖项，经 dots 回传，由 Muse 创建或更新 PR；CI 执行检查。
7. Astra 审查当前 PR 提交，结论经 dots → Muse 写回；需要修复时，Muse 通知 dots，再由 dots 通知 Codex。
8. 授权的集成角色验收并合并；发布流程保存版本与产物证据。
9. CTO 向 CEO 解释交付结果、剩余限制和需要裁定的事项。

接收回执不等于完成，CI 成功不等于独立审查通过，旧提交的审查不自动覆盖新提交。[协作与验收规则](docs/workflow.md)

## 文档导航

| 文档 | 内容 |
|---|---|
| [新 Agent 入仓](START_HERE.md) | 阅读顺序、角色入口、当前任务导航与开工声明 |
| [AGENTS.md](AGENTS.md) | 所有 Agent 进入仓库后的工作入口 |
| [角色与责任](docs/roles.md) | 决策、开发、审查与传递职责 |
| [架构](docs/architecture.md) | 消息链、责任链和组件边界 |
| [工作规则](docs/workflow.md) | 任务、并行度、审查、合并与发布 |
| [外部接入](docs/integrations.md) | Muse、dots、Codex、DeepSeek 与审查线程的接入要求 |
| [开工与交接](docs/handoff-checklist.md) | 输入充分条件、逐跳保留事实、回执与完成的区别 |
| [连接登记](docs/connection-registry.md) | 真实实例、访问身份、连接配置与验收证据的查找入口 |
| [认知测试方法](docs/cognitive-tests.md) | 独立首次入仓测试与消息链路证据分层 |
| [发布说明](docs/releasing.md) | 既有 tag 的验证、源码打包与分离权限发布 |
| [角色提示词](docs/prompts.md) | 可复用的线程启动与交接提示词 |
| [路线图](docs/roadmap.md) | 第一版基础设施、真实链路、长期运营三个阶段 |
| [贡献指南](CONTRIBUTING.md) | 开发和验证方式 |
| [安全说明](SECURITY.md) | 身份、凭据、公开事件与安全报告 |

## 原则

- **仓库优先**：从仓库恢复上下文，将重要决定和证据写回仓库。
- **责任明确**：每项工作都有负责人和验收条件；委派、消息转发和 GitHub 代理操作不会转移交付或审查责任。
- **少量并行**：默认最多 3 个活跃实施 PR，同一关键文件的冲突工作串行处理。
- **审查独立**：架构与代码审查使用指定模型及推理模式，针对准确提交给结论。
- **状态可信**：区分待分派、已投递、执行中、待审查、阻塞和已完成。
- **用户低介入**：普通实施细节由负责角色推进，实质产品取舍与无法自行解除的阻塞才交回 CEO。

配置中的 `max_active_implementation_tasks` 上限为 3，是协作治理与外部任务组织者需要落实的额度。当前 worker 只管理消息投递，不统计外部模型仍在执行的任务，因此不能把该字段理解为已经实现全局任务并发控制。

## 许可证

[MIT](LICENSE) · Copyright 2026 Agent Company contributors.
