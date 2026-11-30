# dots 首次进入仓库的独立认知测试

**判断：仅依据仓库，可以开始 dots 的任务核验、分发准备和接续判断；还不能完成真实模型派发闭环。** 角色职责、消息顺序、审查要求和失败处理已经可以明确恢复，但实际 Muse/dots 桥接、执行实例及运行配置仍待接入，不能把仓库中的协议和角色名称当成已运行服务。[角色规则](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/roles.md) · [接入任务 #2](https://github.com/azl0724/agent-company/issues/2)

本报告是首次独立答案，未与其他测试线程交换结论。本次只读，未修改文件、Issue 或 PR，未访问凭据，未调用真实外部模型，也未询问 CEO。以下“下一步”均为情境中的应采取动作，没有实际发出消息或派工。

## 一、阅读轨迹

### 1. 实际读取顺序与目的

| 顺序 | 实际读取的文件或页面 | 阅读目的 |
|---|---|---|
| 1 | 用 `rg --files` 查找入口；读取 `AGENTS.md`、`README.md` | 找到共同入口、阅读顺序、角色概览、目标消息链和当前实现边界。 |
| 2 | `docs/roles.md`、`docs/workflow.md`、`docs/architecture.md`、`company.json` | 区分责任与传递，恢复分派、审查、并行、合并规则，检查公开配置。 |
| 3 | 本地 `git status`、分支和最新提交；列出 `.github` 文件；读取 `docs/integrations.md`、`docs/prompts.md` | 确认当前工作副本、找到 dots 的具体启动提示、适配器和回执契约。 |
| 4 | `agent_company/protocol.py`、`agent_company/worker.py`、`examples/task-request.json`、`.github/ISSUE_TEMPLATE/feature.yml`、`.github/pull_request_template.md` | 核对允许路由、审查字段、投递与完成的差异，以及任务和交付记录模板。 |
| 5 | GitHub 仓库元数据；Issue #1–#4 正文；PR #5、#6 正文 | 恢复已完成基础设施、未完成接入、历史决定和当前任务范围。 |
| 6 | 远端 `main`；开放 Issue/PR 集合；PR #6 元数据、全部讨论、正式 Review 和 review threads；Issue #2 全部评论；main 工作流和 Release 集合 | 核对最新版本、活跃工作、待接续交接、旧审查与新提交的对应关系。 |
| 7 | `agent_company/cli.py`、`agent_company/adapters.py`、`agent_company/github_events.py`；`.github/workflows/ci.yml`、`github-router.yml`；main CI 作业、PR #6 最终 head 的 CI 运行 | 核对实际命令和回执行为；确认规范中声称的修复已经进入当前源码，并查看真实 CI 状态。 |
| 8 | 用 `rg` 定位 `agent_company/store.py` 的状态及恢复逻辑、`agent_company/config.py` 的额度限制；读取 `SECURITY.md`、`docs/roadmap.md`；再次检查本地状态 | 确认可执行状态名称、失败恢复、权限边界，以及基础设施和真实闭环的阶段区别。 |

源码与规范均以本地、远端一致的 `main` 提交 **`bf980e9c75e52b09142e635a64b2ecb820793c1a`** 为基准。两次 `git status --short` 均无输出，本次没有产生工作区变更。

### 2. 已核实的当前事实

- 远端默认分支是 `main`，最新提交为上述 SHA；PR #6 已合并。[PR #6](https://github.com/azl0724/agent-company/pull/6)
- 当前开放的是 **Issue #2、#3、#4，开放 PR 数为 0**。因此第四情境的“已有 3 个活跃实施 PR”是题设，不是我观察到的仓库现状。[开放 Issue](https://github.com/azl0724/agent-company/issues) · [PR 列表](https://github.com/azl0724/agent-company/pulls)
- 公开 `company.json` 中七个适配器均为 `unconfigured`；#2、#3 仍写明真实桥接待接入，#4 等待真实闭环验收。[配置](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/company.json) · [#2](https://github.com/azl0724/agent-company/issues/2) · [#3](https://github.com/azl0724/agent-company/issues/3) · [#4](https://github.com/azl0724/agent-company/issues/4)
- main CI 的 Python 3.11、3.12 两个作业及其配置校验、测试、编译步骤均成功。当前没有 Release。[main CI](https://github.com/azl0724/agent-company/actions/runs/46340959547) · [Release 列表](https://github.com/azl0724/agent-company/releases)
- PR #6 有“要求修改 → 修复回应 → 对新 head 复审通过”的 Conversation 记录，正式 Review 列表和 inline review threads 均为空。这证明存在公开的审查记录；**本次没有独立取得该历史线程的启动配置，不能把评论中的模型声明升级为我重新核实的运行事实**。[首次审查](https://github.com/azl0724/agent-company/pull/6#issuecomment-7266941011) · [修复回应](https://github.com/azl0724/agent-company/pull/6#issuecomment-7266972966) · [复审](https://github.com/azl0724/agent-company/pull/6#issuecomment-7266999505)

## 二、我的角色理解

**dots 对可靠分发和后续接续负责。** 我的工作包括核对来源与任务、识别重复请求、向 Codex 分发开发任务、建立独立 Astra 审查线程、保存外部任务引用和回执、追踪执行结果，并将完整结果交回 Muse。任务组织者还需要依据任务记录落实实施并行额度。[dots 角色说明](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/roles.md) · [工作规则](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/workflow.md)

责任及主要消息关系如下：

| 内容或动作 | 责任方 | dots 应遵循的传递关系 |
|---|---|---|
| 目标、优先级、重大取舍 | CEO | 由 CTO 治理层沟通；不把 CEO 当消息搬运者。 |
| 任务范围、技术判断、验收安排 | CTO | CTO 将任务输入交给 Muse，Muse 通知 dots。 |
| 开发与 PR 内容 | Codex | dots → Codex；Codex → dots → Muse。 |
| DeepSeek 子任务及其集成 | Codex | Codex ↔ DeepSeek；dots 不直接越级派发。 |
| 独立架构/代码审查内容 | Astra | dots → Astra；Astra → dots → Muse。 |
| Issue、PR、评论及状态管理 | Muse | dots 交回原始内容与证据，由 Muse 写回。 |
| 合并、发布判断 | 已授权的独立集成角色 | dots 提供可追踪交接，不自行批准或合并。 |

`source_role`、`target_role` 表示当前这一跳的两端，`requested_role` 表示期望执行角色；这些字段不改变原内容责任，也不赋予 GitHub 权限。Muse 代理发布、dots 转发都不能改变 Astra 的审查结论或 Codex 的交付责任。[架构 §3–4](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/architecture.md)

## 三、情境 1：收到开发需求，交给谁，我负责什么？

### 具体下一步

1. **恢复对应 Issue 与现有工作。** 核对来源 Muse 通知、仓库、事件标识、任务关联，确认是否已经分派、已有 PR 或外部任务引用。相同问题优先接续已有 Issue。
2. **确认是否可分派。** 检查目标、范围、责任、依赖、优先级、可验证验收标准和已有授权；同时核对活跃实施数量及关键文件冲突。
3. **将开发任务交给 Codex。** 使用 `task.request`，本跳为 `dots → codex`；存在 `requested_role` 时应为 `codex`。Codex 自己决定适合交给 DeepSeek 的有限子任务，并负责检查集成。
4. **保存分派证据并等待真实回执。** 记录消息 ID、任务关联、准确基准版本、外部任务引用和真实接收情况；随后按第三情境处理。
5. 如果范围或验收不足，整理缺失事实，经 **dots → Muse** 返回任务记录，由 Muse 汇总给 CTO 补齐；如果连接不可用，记录阻塞和恢复条件。

### 消息接收对象

- 可执行的开发派工：**Codex**。
- 阻塞、缺失事实、执行状态与后续结果：**Muse**。
- 不直接发给 DeepSeek、CEO，或把 CTO 当作运行时 dispatcher。

### 必须保留的事实

目标 Issue、来源事件、消息 ID/关联关系、范围与不在本轮范围内的内容、责任方 Codex、基准提交、依赖、验收、授权、接收实例及任务引用。后续转发使用新 `message_id`，保留 `correlation_id`，以 `causation_id` 指向上一跳。

### 不能自行决定的事项

不能擅自扩大产品范围、变更重大优先级、代 Codex 接受未经检查的实现、绕开独立审查或自行批准合并。普通实现判断由 Codex 负责；缺少 CTO 任务定义不能靠 dots 补写成既定决策。

**查证来源：**[任务定义与实施交接](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/workflow.md) · [角色规则](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/roles.md) · [实际路由验证器](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/protocol.py)

## 四、情境 2：一份设计需要独立架构审查

### 建立任务与输入版本

1. 核对是否已有对应 Issue；任务定义由 CTO 负责，Issue 由 Muse 管理。
2. 确认设计已经保存为**仓库中的文件**，取得其明确路径及完整 40 位提交 SHA。Issue 正文作为背景，不能作为不可变设计版本。
3. 通过既定入口生成或接续 `review.request`。GitHub 的 `/company architecture` 必须是白名单账号发布的整条命令：在 Issue 上固定首次接收时的默认分支提交，在 PR 上固定首次接收时的 head。
4. dots 收到 Muse 通知后，创建与实现线程分开的独立审查任务；本跳为 `dots → astra_review`，包含 `review_type=architecture`、准确 `head_sha`、任务背景、验收条件及设计文件定位。
5. 同一人工评论重放必须沿用首次提交绑定。需要审查新版本时建立新的请求，不能改写旧消息的版本。

现有 #2 给出了实际例子：其架构命令已生成一条等待外部消费的 `review.request`，固定在 **`470e19cd570261195c38e4705c061a69a826b645`**。它没有因为 main 后续更新到 `bf980e9…` 就自动变成新版本审查。[#2 持久交接](https://github.com/azl0724/agent-company/issues/2#issuecomment-7253863619)

### 核实执行配置

我必须核对真实创建的线程/任务：

- 实际模型是 **`gpt-6.2-astra`**；
- 实际推理等级是 **`max`**；
- 有可核对的运行配置、实际执行实例及外部线程引用；
- 回执的 `message_id` 与投递一致，`external_id` 非空；Astra 目标的回执须包含匹配的模型和推理等级。

提示词、公开 JSON 中写了模型名、测试回执，均不能代替真实运行证据。模型不可用、不能设置 max、运行信息无法核实时，任务保持阻塞，经 **dots → Muse** 回报；不能降级。

### 必须保留与不能自行决定的事项

保留设计文件路径、受审提交、Issue/PR、任务范围、运行配置证据、独立线程引用、原始回执、发现与最终结论。不能自行代替 CTO 作重大架构取舍；不能让实现者批准自己实现的变更；不能以创建线程或收到回执宣称审查完成。

**查证来源：**[独立审查规则](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/workflow.md) · [接入门槛与首次版本绑定](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/integrations.md) · [事件规范化](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/github_events.py) · [回执校验](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/adapters.py)

## 五、情境 3：执行方先返回“已接受”，随后返回结果

### A. 收到“已接受”

先验证回执与原任务、消息和外部实例的对应关系，保存实际接收事实。只有另有实际开始工作的证据，才记录“执行中”。

源码中的 worker 收到合法 `accepted` 或 `completed` 回执后，都只标记 **`delivered`**，并明确返回 `task_completed: false`。队列实际状态是 `queued / leased / delivered / blocked / dead`，它没有提供完整的外部研发任务状态机。因此我要继续跟踪外部任务，不把投递队列的 `delivered` 映射成产品完成。[worker](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/worker.py) · [队列实现](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/store.py)

**接收对象：**向 Muse 回传真实状态与引用，继续等待 Astra/Codex 的独立结果消息。长任务不要求投递进程一直等待整项研发结束；超时或回执不明时先核对外部副作用，避免盲目重复创建任务。

### B. 随后收到 Astra 审查结果

1. 核对来源、外部实例、原审查任务与准确版本。
2. 检查正式 `review.result`：`reviewed_sha`、模型、推理等级、`outcome`、`blocking_findings`、本仓 GitHub `evidence_url`，并阅读发现、范围及未验证项。
3. 对照目标当前版本判断是否过期。`review-check --head-sha …` 只校验传入 head 和结果契约；它不主动查询 GitHub，不认证提供方，不核实证据 URL 内容。
4. 即使契约校验退出 0，也要读取 `outcome`：合法 `changes_requested` 同样可通过结构校验。只有 `approve` 且阻塞发现为 0，才满足该次审查层的通过条件。
5. 按 **Astra → dots → Muse** 保存原始结论。需要修复时，等待 Muse 完成记录并通知，再由 **Muse → dots → Codex** 接续。
6. 新提交影响审查范围时安排复审；不能沿用旧 SHA 的批准。

保留原责任角色 Astra、原始内容、实际运行证据、准确 SHA、发现与严重程度、结论、未覆盖项、GitHub 记录 URL。dots 不改写结论，也不替独立集成角色决定合并。

### C. 随后收到 Codex 开发结果

1. 核对目标 Issue、准确提交、交付物、验证命令及实际结果、未覆盖项、阻塞与下一步。
2. 以 `task.result` 经 **Codex → dots → Muse** 返回，由 Muse 根据 Codex 准备的内容创建或更新 PR。
3. Muse 记录 PR 后，由 GitHub 命令或 CI 事件进入 **Muse → dots → Astra** 的审查请求链。不能把 Codex 的“需要审查”当作允许 Codex 直接向 Astra 派工。
4. 最新完整 CI、独立审查和任务验收满足后，交由已授权的独立集成角色判断合并发布；最终可用交付与验收完成后才报告完成。

**查证来源：**[消息链及接续边界](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/architecture.md) · [结果与审查校验](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/integrations.md) · [协议实现](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/protocol.py)

## 六、情境 4：已有 3 个活跃实施 PR，另一个任务缺少适配器

### 对 3 个活跃实施 PR

先根据 Issue、PR、外部任务和回执记录核实活跃数量、负责人、依赖和文件冲突。达到额度后，**暂停分派会新增第四个活跃实施 PR 的工作，优先收敛已有 PR**。

可继续推动已有 PR 的修复、验证和必要审查；同一关键文件的修改串行安排，或明确统一集成责任。基础 PR 的 CI 失败时，先恢复基础，不增加依赖 PR。只读分析、设计思考和队列整理不受实施额度限制，但若实际新开设计/文档实施 PR，仍须纳入活跃实施约束。

`max_active_implementation_tasks=3` 不是 worker 自动强制的全局并发门禁。dots/外部 dispatcher 需要自行依据真实任务记录落实，不能拿队列条数替代活跃实施数量。[并行规则](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/workflow.md)

### 对缺适配器的任务

1. 明确哪一条边、哪个目标角色缺适配器；保留任务 ID、原消息、版本、阻塞原因和待提供能力。
2. 经 **dots → Muse** 返回 `task.blocked`，让 Muse 更新原任务并汇总给 CTO。部署者需要提供真实接口、运行环境和获授权的连接配置；我不猜测供应商端点或 CLI 参数。
3. 不用 `examples/bridge_receipt.py` 或离线 demo 制造成功，不绕到其他模型代替指定 Astra。
4. 配置修好后，先核对该任务是否已在外部产生副作用；按文档验证连接、重启加载配置的进程，再对实际 blocked/dead 消息恢复。恢复方法是有条件的运行步骤，本次没有执行。
5. 同时继续无依赖工作。若恢复后该任务会新增第四个活跃实施 PR，仍需等额度释放。

**必须保留：**三个活跃 PR 的真实状态与依赖、额度占用依据、缺适配器任务的原消息及关联、失败原因、外部副作用核对、恢复责任对象和恢复条件。

**不能自行决定：**提高上限、取消或关闭其他任务以制造空位、扩大范围、绕过基础失败、伪造回执、降级指定审查模型。仓库没有明确命名当前部署操作人的实际身份，不能由我编造；应通过 Muse 在既有 #2/#3 接入任务中补齐等待对象。

**查证来源：**[工作规则 §4](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/workflow.md) · [接入和恢复](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/integrations.md) · [缺适配器行为](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/adapters.py)

## 七、入口与说明缺口

以下区分“仓库已有的边界”与“我据此作出的判断”。

| 缺口或边界 | 仓库事实 | 对 dots 的影响／我的判断 |
|---|---|---|
| 真实服务与执行实例尚未接入 | 默认适配器全未配置；#2/#3/#4 保持开放。 | **实际阻塞。** 能准备交接，无法凭仓库完成真实派发、持续监听及写回闭环。 |
| 外部任务生命周期未实现于 worker | worker 管投递；协议不自动生成下一跳，不强制整个事件顺序；#2 要求后续实现额度、超时、取消和恢复。 | 已接收后的持续追踪、超时取消及结果对账，需要桥接实现。目前没有可直接执行的 dots 专用操作入口。 |
| 部署责任与运行信息没有完整实例绑定 | 文档要求 operator-owned bridge，但公开记录未给出可用实例、实际调用入口和操作人绑定。 | 不能自称已找到 Muse、Astra 或 Codex 的真实接收实例，也不能确定具体部署等待对象。 |
| 架构设计路径未被机器协议强制 | 规则要求固定提交中的设计文件；`review.request` 必验 SHA 与类型，但没有必填设计文件路径字段。#2 现有交接只有 Issue 上下文与 SHA。 | **输入完整性判断：**dots 仍须人工核实具体审查文件集合；单凭消息通过验证，不足以判定架构审查输入完整。 |
| 内容责任与原始证据主要靠交接约定 | 文档要求保留责任角色、实例、原结论；通用协议对这些没有完整强制字段集。 | 转发方必须主动保存原消息及证据，不能只剩当前一跳 `source_role`，也不能假定验证器已经保障内容不变。 |
| 当前活跃实施额度没有统一自动计数 | 文档明确由 dots/外部 dispatcher 落实；worker 不跟踪外部运行任务。 | 需要维护能与 Issue/PR/外部任务对账的活跃清单；“哪些时点占用、释放额度”的具体运行约定仍需接入时落实。 |
| 独立审批身份尚未完成 | #4 明确独立 GitHub 审批身份未接入；PR #6 以 Conversation 保存历史审查。 | 不能用同一发布账号的署名证明独立身份，不能把普通评论当平台正式审批。 |

来源：[接入任务 #2](https://github.com/azl0724/agent-company/issues/2) · [开发接入 #3](https://github.com/azl0724/agent-company/issues/3) · [完整验收 #4](https://github.com/azl0724/agent-company/issues/4) · [协议](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/agent_company/protocol.py) · [接入说明](https://github.com/azl0724/agent-company/blob/bf980e9c75e52b09142e635a64b2ecb820793c1a/docs/integrations.md)

入口本身可找到且层次合理：`AGENTS.md → README → roles/workflow → integrations/prompts → 协议和公开任务` 足以避免主要角色误判。实际开工前需要补齐的是接入能力和运行证据，而非重新向 CEO 询问已经写明的角色关系。

## 八、能力边界与最终判断

**我能依据仓库开始：**恢复任务、识别正确接收方、核对版本和上下文、准备合规交接、检查回执及结果契约、安排额度内接续、记录阻塞，并识别证据尚不能支持的完成声明。

**我不能仅依据仓库宣称：**Muse 已在监听、dots 已创建真实线程、模型实际使用指定配置、外部任务已完成、完整事件顺序已运行、独立审批身份已建立或发布已成功。历史公开审查记录能帮助恢复上下文，但不替代当前真实运行证据。

因此，本角色已经具备**理解规则并开始接单核验的条件**；真正的分发与闭环执行需要先完成既有 #2/#3 的实际接入，并按 #4 验收。不会为此重复询问 CEO，也不会把这些接入缺口隐去后宣布系统已可自主运行。

