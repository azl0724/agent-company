# 外部角色接入

## 接入原则

本仓库不假定存在通用的 Muse、dots 或 DeepSeek 私有 API。通过明确配置的适配入口连接可用客户端。具体能力应来自实际环境或接口文档，未知参数不猜测。

每个连接分别经历：**未配置 → 接入验证 → 可投递 → 真实任务验收**。投递可用和任务闭环完成需要不同证据。

## 角色接入清单

| 连接 | 要确认的能力 | 验收证据 |
|---|---|---|
| GitHub ↔ Muse | 监听事件，管理 Issue / PR、评论与任务状态，核对仓库和权限 | 真实事件标识、接收时间、写回 URL、重复投递处理 |
| Muse ↔ dots | 向 dots 通知任务，接收 dots 回传的结果与阻塞 | 同一消息的接收回执、因果关联与任务引用 |
| dots → Astra 线程 | 接续独立线程、按[现行模型配置](roles.md#现行模型配置)选择模型及持续模式、传入仓库上下文 | 线程引用、运行配置、绑定准确提交的审查结果 |
| dots → Codex | 接续开发任务，按[现行模型配置](roles.md#现行模型配置)选择模型和固定推理等级，定位仓库和工作分支 | 实际任务引用、配置回读、接收和开始记录 |
| Codex → DeepSeek CLI | 安装位置、非交互输入、退出码和结果格式 | 受限子任务的补丁、日志摘要与验证 |
| Astra / Codex → dots → Muse | 结果和原始执行证据经 dots 返回，由 Muse 写回 GitHub | 产出责任方、实际执行实例、受审提交、原始消息与最终记录 URL |

上述条目是接入验收要求，不能因为配置中列出名称就标记为已连接。

## 责任与消息分开

CEO 与 CTO 的产品讨论、决策和验收属于治理关系。CTO 对任务定义与技术判断负责，Codex 对开发和 PR 内容负责，Astra 对独立审查内容负责；这些责任不因消息经过 Muse 或 dots 而改变。Muse 管理 GitHub 记录与状态，dots 通知 Astra 和 Codex，并接收执行结果。DeepSeek 的 CLI 子任务仍由 Codex 委派和检查。

向外部桥接提供的消息中，`source_role` / `target_role` 只表示**本次传输**的两端；`payload.requested_role` 表示本次任务期望的执行角色，不表示总负责人，也不授予 GitHub 权限。实际责任和验收条件保存在 Issue 及[角色规则](roles.md)中。

| 消息类型 | 允许的传输路径 |
|---|---|
| `task.request` | CTO → Muse → dots → Codex → DeepSeek；DeepSeek 这一步仅用于 Codex 委派的工程子任务 |
| `review.request` | CTO → Muse → dots → Astra；GitHub 事件从 Muse → dots 开始 |
| `task.result` | DeepSeek → Codex → dots → Muse → CTO；Muse 可向 dots 通知已记录的任务结果 |
| `review.result` | Astra → dots → Muse → CTO；需要通知开发方时，由 Muse → dots → Codex 分发审查反馈 |
| `task.blocked` | DeepSeek → Codex → dots → Muse → CTO，或 Astra → dots → Muse → CTO；Muse 可向 dots 通知阻塞 |

表中的每个箭头是一条独立消息。CTO ↔ Muse 是任务输入和治理汇总的边界接口；CEO 与 CTO 的聊天不进入自动路由。Codex 以 `task.result` 返回交付及需要审查的信息，dots 转给 Muse 管理 PR，再由 GitHub 命令或 CI 事件产生经 Muse → dots 的审查请求。CTO → dots、Muse → Codex / Astra、Astra → CTO / Codex 等绕行会被协议拒绝。

结果沿原链返回，是本版为完成写回闭环采用的接续方式。每次转发使用新的 `message_id`，保留 `correlation_id`，用 `causation_id` 关联上一条消息；桥接必须保存原始产出、执行实例及审查版本。转发方使用自己的来源凭据，不冒用产出角色的 token。审查内容、结论、受审 SHA 和模型配置不得由转发方改写；Muse 发布记录时同时保留原始消息关联和发布后的 GitHub URL。

当前验证器约束单条消息的类型和允许路径，worker 只投递到该消息的目标适配器，**不会自动生成下一跳，也不自动强制整个任务的事件顺序**。dots / Muse 桥接负责接续、去重及先保存记录再分发；这仍须在真实接入中验收。Muse 代理发布的评论也不等同于独立 GitHub 身份的正式 Review，不能替代模型执行证据或独立集成判断。

## 本地配置和连接状态

仓库中的 `company.json` 是可公开的策略配置，七个角色适配条目默认均为 `unconfigured`。本地连接放入被 Git 忽略的 `company.local.json`：

```bash
cp company.json company.local.json
python3 -m agent_company validate --config company.local.json
python3 -m agent_company doctor --config company.local.json
```

`doctor` 只检查本地配置、可执行文件和所需环境变量，不联网认证。`configured_not_verified` 表示配置存在，不能解释成模型已连接。它保留七个角色的真实配置状态，并用 `has_incoming_route` 标明是否存在到该角色的投递路径；总退出码只计算这些接收角色。默认配置运行 `doctor` 会返回退出码 3，提示尚有待配置目标。

配置保留七个角色条目以兼容既有配置；CEO 是治理角色，没有自动投递路径，可以保持 `unconfigured`，不会单独导致 `doctor` 退出 3。CTO 适配器用于上述治理汇总接口；若只接入部分链路，未配置的其他可投递目标仍会令全局检查返回 3。退出码 0 只表示全部投递目标通过本地配置检查，仍不是服务已运行或模型已认证的证明。

服务和循环 worker 在启动时加载配置。修改连接后重启相关进程，再检查状态。队列数据库默认位于 `.state/company.sqlite3`，监听器和 worker 应使用同一个数据库。数据库永久绑定一个仓库；换仓时为整套入口与 worker 指定新的 `--db`，不要复用原队列。

`max_active_implementation_tasks` 允许 1–3，用于约定外部任务组织者的实施额度。当前 worker 不统计仍在执行的外部模型任务；dots / dispatcher 需要根据任务与回执记录落实该限制。

## 命令适配约定

命令适配器由部署者配置固定的 argv。框架通过 JSON 标准输入提供任务，读取结构化标准输出；命令参数来自受信任配置，不把 Issue 或 PR 正文作为 shell 片段执行。

例如，用你自己维护的 dots 桥接程序替换本地配置中的 `adapters.dots`，其余角色配置保留。下面路径是需要替换的示意路径，不是任何供应商的既有客户端命令：

```json
{
  "kind": "command",
  "argv": ["python3", "/absolute/path/to/your/dots_bridge.py"],
  "cwd": "/absolute/path/to/your/bridge",
  "env_allowlist": ["DOTS_PROVIDER_API_KEY", "AGENT_COMPANY_INGEST_TOKEN_DOTS"],
  "timeout_seconds": 60
}
```

适配器默认只继承必要 OS 环境，包含让 CLI 定位自身配置所需的 `HOME`。提供方密钥需在 `env_allowlist` 显式列出；示例中的 `DOTS_PROVIDER_API_KEY` 是你自己的桥接程序使用的变量名，并非假定存在的供应商配置。若桥接需要回调，只传它自身的角色 token。配置禁止传入其他角色的回调 token 或 GitHub webhook secret。

白名单控制环境变量继承，不构成 OS 沙箱。程序仍可访问运行用户可读的文件；需要角色间的真实隔离时，把桥接部署在受控的独立实例或容器中。

桥接程序通过 stdin 接收一条完整消息 JSON，并在 stdout 输出**一个 JSON 对象**。进程需要成功退出。基本回执字段如下：

| 字段 | 要求 |
|---|---|
| `message_id` | 必须与收到的消息完全相同 |
| `status` | `accepted` 或 `completed` |
| `external_id` | 实际外部任务或线程的非空引用 |
| `model` | `review.request` → `astra_review` 或 `task.request` → `codex` 的执行派工回执须符合[现行模型配置](roles.md#现行模型配置) |
| `reasoning_mode` | 上述执行派工回执必填，依目标角色核对持续或固定模式 |
| `reasoning_effort` | `task.request` → `codex` 的执行派工回执按现行固定等级填写；持续审查回执省略此字段 |

中转或结果投递的回执只验证送达信息。例如向 Codex 投递 DeepSeek 的 `task.result` 或转发 `review.result`，其接收回执只记录此次投递，实际模型执行由对应执行派工及运行证据核实。

示意回执如下；`external_id` 由桥接程序在真实接收后填入：

```json
{
  "message_id": "example:muse:dots:task:1",
  "status": "accepted",
  "external_id": "YOUR_REAL_TASK_OR_THREAD_ID"
}
```

**投递回执不是审查结果。** 即使合规回执为 `completed`，worker 仍只标记交接已送达；审查批准需要另外的 `review.result` 及准确提交校验。`examples/bridge_receipt.py` 只用于本地协议测试，不应配置为生产模型适配器或被用来声称真实审查完成。

若执行派工回执的 `message_id` 匹配、状态为 `accepted` 或 `completed` 且有有效 `external_id`，但模型或推理配置缺失或不符，worker 会将投递标为 `blocked` 并记录 `profile mismatch`。用 `status` 查看首次受理的消息 ID、状态、外部引用及符合长度限制的配置字符串。此时不会自动重发，`retry` 也会拒绝重排。先用原外部引用核对执行状态和副作用，确需继续时再沿原线程建立符合现行配置的关联交接。原回执不能证明配置合格或任务完成。

命令桥和 HTTP 桥仍限制原始响应最多 1 MiB。响应成功解码为单个 JSON 对象，且上述三项受理凭证可核对并安全保存时，即使其余字段违反回执 JSON 约束（例如附加整数超出有符号 64 位范围或单个字符串超过 65,536 字符），也会保留这三项凭证并进入 `blocked` 等待对账，禁止自动重发和显式 `retry`。桥接进程已经开始后，原始响应超限、无法解码或受理凭证无效均为**送达未知**，进入 `blocked` 并保留派发标识；不能推断外部未执行。即使桥接超时、非零退出或 stderr 超限，只要 stdout 完整、未超限且可解码出可核对的受理凭证，仍保存筛选后的首回执并保持 `blocked`，不把异常退出转为成功。stdout 自身超限时不把截断前缀认作完整回执。

命令桥的完整 stdout 必须实际读到正常 EOF，且没有读取异常或超限；读线程退出不等于 EOF。即使已读前缀能解析为 JSON，后续读取失败时仍不保存该前缀为受理凭证。stderr 读取失败或未读到 EOF 也不能记为投递成功，但独立完整的 stdout 受理凭证仍按上述规则保留为 `blocked`。

适配脚本还应保持以下语义：

- 保存消息和任务关联标识，支持查询或去重；
- 拒绝不属于自己职责的任务；
- 仅在实际接收后返回接收回执；
- 返回外部任务引用或执行实例引用；
- 失败、超时和配置缺失给出明确原因；
- 完成回执包含结果位置和验证证据；
- stderr 可放必要诊断，stdout 保持协议格式，不输出凭据。

真实 CLI 产品可能有不同参数和登录方式。先查看该安装版本的帮助和官方说明，再写包装脚本；不要假设所有名为 `deepseek` 或 `codex` 的命令具有相同接口。

当前命令桥的超时可配置为最多 300 秒。长时间模型工作应先返回真实外部任务引用，再通过独立结果消息回传，而不是让投递进程一直等待整项研发结束。

## HTTP 适配器

若已有自己的桥接服务，可以配置 HTTP 适配器。下面是部署者自己的服务地址占位，不是 dots 或 Muse 的官方端点：

```json
{
  "kind": "http",
  "url": "https://your-bridge.example.com/messages",
  "bearer_env": "DOTS_BRIDGE_TOKEN",
  "timeout_seconds": 60
}
```

适配器 POST 消息 JSON，并带 `Idempotency-Key`，值为消息 ID。认证值从命名环境变量读取；`bearer_env` 与命令适配器使用相同的凭据边界，拒绝其他角色的 `AGENT_COMPANY_INGEST_TOKEN_*` 和 `AGENT_COMPANY_WEBHOOK_SECRET`。远端服务要求 HTTPS 和 Bearer 配置；本机回环地址可用 HTTP。服务返回与命令适配器相同的 JSON 回执。代码不跟随 HTTP 重定向，避免将认证信息转发到其他地址。

HTTP 传输先确认消息完整，再把正文交给回执验证器：实际字节数须符合 `Content-Length`；分块正文逐项检查纯十六进制长度、合法扩展、长度行 CRLF、精确长度的数据及其 CRLF、零块和完整 trailer 结束空行。合法 token/quoted-string 扩展允许存在但不解释其业务含义。整个框架完成前不输出任何正文，缺字节或分隔符非法但仍能解析的 JSON 不构成回执。解码正文总量仍限 1 MiB，每条框架行最多 65,536 字节，trailer 最多 100 个字段。HTTP 503 等错误状态如果携带完整、未超限且匹配原消息的受理回执，只保存核验后的最小凭证并保持 `blocked`；不公开原始错误正文，也不把错误状态转为成功。不完整或不匹配的错误响应只保留原派发标识待对账。

`timeout_seconds` 是整次 HTTP 投递的总时限，最多 300 秒，涵盖连接与读取；超时后强制终止传输进程，不依赖每次 socket 读取分别计时。

## 启动本地事件入口与 worker

入口默认监听 `127.0.0.1:8787`。从受控环境加载 webhook secret 和已接入角色各自的回调密钥。以下以 dots 与 Astra 回调为例首次生成，其他角色只在实际接入时配置；不要在每次重启时无意轮换已配置的值：

```bash
export AGENT_COMPANY_WEBHOOK_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export AGENT_COMPANY_INGEST_TOKEN_DOTS="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export AGENT_COMPANY_INGEST_TOKEN_ASTRA_REVIEW="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
python3 -m agent_company serve --config company.local.json
```

Webhook secret 为必需且至少 24 字符。角色回调 token 必须是 24–256 位 ASCII 字母、数字、下划线或连字符；不同角色及 webhook secret 不得复用同一值。没有配置的来源角色不能向 `/messages` 回传。旧共享变量 `AGENT_COMPANY_INGEST_TOKEN` 不再受支持，迁移时应移除它。

变量后缀对应协议角色的大写名称：`CEO`、`CTO`、`MUSE`、`DOTS`、`CODEX`、`DEEPSEEK`、`ASTRA_REVIEW`。只将各角色自己的值交给相应桥接程序；监听器持有所接入角色的验证配置。密钥不提交到仓库或公开评论。

| 入口 | 作用 | 认证与边界 |
|---|---|---|
| `GET /healthz` | 查看监听器是否可响应 | 只证明服务存活，不证明模型连接 |
| `POST /webhooks/github` | 接收 GitHub 原始事件 | 验证 `X-Hub-Signature-256` 的 HMAC，以及仓库与事件约束 |
| `POST /messages` | 接收可信桥接程序的结构化消息或结果 | `X-Agent-Role` 加对应角色的 Bearer token，消息 `source_role` 必须一致 |

例如，Astra 回传给 dots 的消息使用 `X-Agent-Role: astra_review`、`Authorization: Bearer <Astra 自己的 token>`，且 JSON 的 `source_role` 为 `astra_review`、`target_role` 为 `dots`。dots 接着转给 Muse 时，创建新消息，使用 dots 自己的 token，并将本跳来源和目标设为 `dots` / `muse`。其他角色的有效 token 不能用于冒充 Astra 的来源身份。

Webhook 路径还需要 `X-GitHub-Event` 和 `X-GitHub-Delivery`。Webhook 和 CLI `ingest` 共享可信 GitHub 元数据读取逻辑：按需查询当前 PR head 或默认分支 SHA，不采信输入中自行附加的提交上下文。可选环境变量 `AGENT_COMPANY_GITHUB_TOKEN` 只用于读取仓库元数据；公开仓可不配置，私有仓或限流场景提供具有对应读取权限的凭据。无法核实元数据时不入队，Webhook 返回可重试的 503。

架构审查必须针对该提交中的设计文件；Issue 正文是需求背景，不能把可编辑正文当作已经固定的设计版本。[GitHub 元数据读取实现](../agent_company/github_api.py) · [事件规范化实现](../agent_company/github_events.py)

从外部 GitHub 投递时，需要部署者配置可达的 HTTPS 反向代理和 GitHub webhook secret；`127.0.0.1` 地址不能直接由 GitHub 访问。本地内置服务是集成入口，长期运行需要对监听器与 worker 做进程管理。

在另一个终端启动 worker：

```bash
python3 -m agent_company work --config company.local.json --execute --loop
```

如自定义数据库路径，`serve`、`work`、`status`、`retry` 和 `reconcile` 都传入相同的 `--db`。入口只入队，worker 才调用外部适配器。

未配置适配器会让消息进入 `blocked`。配置修好后，按 `status` 中的实际消息 ID 恢复：

```bash
python3 -m agent_company status --config company.local.json
python3 -m agent_company retry --config company.local.json --message-id example:muse:dots:task:1
python3 -m agent_company work --config company.local.json --execute
```

示例 ID 仅适用于 README 中加入的示例任务；真实事件使用其实际 ID。只有能证明尚未启动桥接的本地前置失败才可重试。未配置、缺凭据或 `Popen` 未能创建进程时，可在修复配置后使用 `retry`；其他明确未发送的前置错误按 worker 原有次数和退避规则重试。进程启动后发生的超时、HTTP 断连、非零退出、超限或无效响应都不能自动或直接显式重派。HTTP helper 的错误退出码也不能证明未发出请求。

### 送达未知的恢复与对账

worker 在调用适配器之前，用独立 SQLite 事务保存 `dispatch_id` 和 `dispatch_started_at`；事务失败时不会调用桥接。`message_id` 仍是完整消息中的接收方查询键，也是 HTTP 的 `Idempotency-Key`；`dispatch_id` 是本次本地租约对应的派发标识，用于对账时防止旧结论解锁新尝试。请求头存在不代表提供方已实现去重。

没有派发标记的租约过期可恢复排队；已有标记的租约过期只能转为 `blocked`。因此在外部副作用之后、SQLite 回执落盘之前中断，也不会重新调用桥接。`status` 展示原消息、派发标识和保留的回执；`retry` 拒绝仍有派发标记或受理回执的记录。`reconciliation` 是最近一次操作者对账记录，包含其对应的 `dispatch_id`。新尝试保留这份历史，但 `reconciliation_current=false`；不能将旧结论当作本次派发结果。

若可靠受理回执到达时租约已过期，或另一连接已将该租约回收，worker 会按原 `message_id` 与 `dispatch_id` 在独立事务中保存首回执，结果仍为 `blocked`。该路径不授予旧 worker 成功确认权，不覆盖已有首回执，也不会把旧回执写入新的派发尝试。实际 SQLite 落盘失败仍作为失败返回，不能宣称证据已经保存。

先沿原连接按 `message_id`、原任务/线程引用和运行记录核对接收方，不创建重复任务。有两种恢复路径，二者都只写本地记录，不调用桥接：

```bash
# 找到原接收方回执后，导入该回执及其可追踪证据引用。
python3 -m agent_company reconcile --config company.local.json \
  --message-id MESSAGE_ID --dispatch-id DISPATCH_ID \
  --evidence RECEIVER_RECORD_REFERENCE --receipt recovered-receipt.json

# 只有确认旧调用已经结束、没有受理/副作用且不会迟到送达，才允许解除重试保护。
python3 -m agent_company reconcile --config company.local.json \
  --message-id MESSAGE_ID --dispatch-id DISPATCH_ID \
  --evidence VERIFIED_NO_EFFECT_REFERENCE --not-sent --prior-call-ended
python3 -m agent_company retry --config company.local.json --message-id MESSAGE_ID
```

`reconcile` 只接受当前 `blocked` 的准确派发标识和非空证据引用。追回的回执仍经原 `validate_receipt` 核对消息、受理标识和执行配置；合格回执只证明交接送达，模型/附加字段不合格但可核的首回执保留为 `blocked`。已有首受理回执不允许被替换或改判为未发送。`--not-sent` 还要求 `--prior-call-ended`，只解除标记，后续重试须显式执行；单纯超时、查不到 run、pending 或没有返回结果都不足以作出该裁定。

这些证据及确认来自**受信部署操作者**，CLI 不会自动认证提供方，也不会证明操作者的裁定为真。确实无法排除原调用仍在运行、迟到请求或未记录的副作用时，保持待对账。这里提供的是 **at-most-safe-retry**：只允许有依据的安全重试，不承诺外部 exactly-once 执行。外部原任务执行状态、结果回收和产品验收仍由原 Dots/Codex/Muse 链负责。

### 队列版本升级

本变更将 SQLite schema 升为 v3。**先停止使用此数据库的所有旧 worker 和入口进程，核对并处置其在途桥接，再备份数据库后升级；禁止旧进程与新版本混用。** 已打开数据库的旧进程不会自动遵守新派发标记；升级后也不可用旧版本继续写入。

v1/v2 中曾尝试过、未交付且没有回执的记录无法证明没有副作用，迁移时保守转为 `blocked` 并生成 `legacy-` 派发标识，沿同一对账流程处理。原消息正文、digest 与已有 receipt 保持不变；从未尝试的新消息继续正常工作。迁移标记的时间是隔离登记时间，不冒充历史实际发送时间。此隔离可能包括历史未配置失败，操作者核实未发送后仍可恢复；不能为避免隔离而删除状态库或重建消息 ID。

### 从旧路由升级

本轮保留 JSON 的 `schema_version: 1`，收紧组织路由策略。已入队的旧 CTO → dots、Astra → CTO 等消息不会被静默改写成新来源或新目标；执行 worker 时，不符合当前协议的消息会进入 `blocked`，不会调用适配器或反复等待租约超时。

操作者应核对该任务是否仍需要执行、是否已在外部产生副作用，再按新路径建立新的消息 ID，保留原关联，并将旧 ID 记入 `causation_id`。原始消息继续作为历史记录保留。对同一旧消息反复运行 `retry` 不能改变它的路径，也不能解除协议阻塞；不要直接修改状态库中的消息正文来伪造历史。

## GitHub 评论交接与 Muse 接续

当前 Actions 路由器支持受信任账号的三条完整评论命令：`/company develop`、`/company architecture` 和 `/company review`。它查询必要的当前提交信息，把规范化消息持久写回原 Issue / PR。PR CI 完成事件也可生成与当前 head 对应的审查交接。

人工评论命令的消息 ID 固定由仓库、`comment.id` 和命令构成，不包含实时 head；`/company review` 与 `/company architecture` 在首次接收时把当时的 SHA 持久绑定到任务。同一评论重放时，即使分支已前进，仍沿用首个任务；需要审查新提交时，应新发一条命令评论。Webhook 和 CLI `ingest` 使用队列的 `put_github_event` 保留首次绑定，Actions 保留首次写回的交接评论。自动 PR 审查仍按 PR 编号与 head SHA 区分任务，新 head 会产生新任务。其他回调继续遵守消息不可变约束，不能用相同 ID 替换原消息内容。

模型策略变更后，Webhook 和 `ingest` 仍按现行配置和身份规则校验新输入。若同一事件已用上一版格式入队（开发未写模型配置，审查仅写 `gpt-6.2-astra` 和 `max`），仅在事件标识和其余内容一致时按重复处理，人工审查仍绑定首次 SHA。旧消息正文、摘要、状态和回执不变，批次内后续 PR 继续处理。该规则不允许直接投递旧配置，也不适用于 `/messages` 或 `enqueue`。

GitHub 批次先整体完成认证（Webhook）、元数据核验、规范化和协议校验。入队时若某个 ID 对应的内容确有冲突，保留原记录并继续处理其他独立消息。此时 `ingest` 退出 2，Webhook 返回 HTTP 400，响应的 `conflicts` 列出冲突消息 ID，`queued`（CLI）或 `added`（Webhook）给出实际新增数。

写回的交接记录表示“等待外部适配器”，不表示 Muse 已运行、dots 已建线程或 Codex 已开工。核心没有调用 ChatGPT dots 的私有接口。外部 Muse 或操作者自有桥接程序应读取这些记录，并按消息 ID 去重后投递。

Actions 路由器和 webhook 规范化器使用 `muse` 作为 GitHub → dots 交接的逻辑来源，代表 Muse 的 GitHub 入口边界；这个字段本身不证明真实 Muse 客户端已经参与。正式接入后，Muse 还应消费 dots 回传并管理对应 Issue / PR，不能只部署单向监听就宣称闭环完成。

使用 `GITHUB_TOKEN` 创建的 Issue 评论不会再触发另一次 `issue_comment` Actions 运行。因此，不要把机器人评论作为工作流递归执行机制；真实接续需要外部监听、轮询或已明确配置的其他入口。[GitHub 官方说明](https://docs.github.com/en/actions/concepts/security/github_token)

## 开发与独立审查的模型接入

目标模型、推理设置及原生接口映射统一见[现行模型配置](roles.md#现行模型配置)。提供方或客户端须能设置并回读对应配置。仓内 `reasoning_mode` 用于声明和校验模式；具体调用由适配器映射到客户端原生字段。

开发和审查均在原任务下一次实际启动时核对配置，并保存实际运行证据。在途旧运行由原控制面和原线程继续收集结果，按该次实际配置原样登记为历史证据。现行入队校验及 `review-check` 会拒绝旧模型的审查结果；该历史登记不承诺旧机器回调能通过现行校验，也不将旧结果标为新政策合格。旧队列消息保留原始正文与身份；不符合现行策略的待投递消息会被 worker 标为 `blocked`，不会调用外部适配器。恢复时先核对已有任务和运行，再沿原线程建立符合现行配置的新交接，用新的 `message_id` 并以 `causation_id` 关联旧记录。

真实审查验收需要：

1. dots 接续的独立审查线程或任务引用；
2. 实际模型及推理配置的可核对记录；
3. 受审 PR head SHA 或设计提交；
4. 审查发现、最终结论和未验证项；
5. 结果由 Astra → dots → Muse 回传，再由 Muse 写回对应 GitHub Issue 或 PR 的记录。

本地测试验证错误模型、错误模式、持续模式携带固定推理等级或开发等级不符时的拒绝行为。真实生效证据来自提供方或受控客户端的新运行记录。测试适配器和演示回执按其本地验证范围登记。

### 校验审查结果与当前提交

审查任务使用 `review.request`，正式审查结果使用 `review.result`。结果需要 `reviewed_sha`、`model`、`reasoning_mode`、`outcome`、`blocking_findings` 和本仓 GitHub `evidence_url`，持续审查省略 `reasoning_effort`；完整消息结构以 [协议验证器](../agent_company/protocol.py) 为准。

先从 GitHub 查询当前 PR head，将其完整 40 位 SHA 放入 `CURRENT_PR_HEAD_SHA`，把真实桥接返回的结果保存为 `.state/review-result.json`，再执行：

```bash
python3 -m agent_company review-check \
  --config company.local.json \
  --message .state/review-result.json \
  --head-sha "$CURRENT_PR_HEAD_SHA"
```

该命令验证结果结构、指定模型/推理模式，以及受审 SHA 是否与传入的当前 head 完全一致。它不会自行查询 GitHub，不核实证据 URL 的内容，不独立认证模型提供方，也不会合并 PR。

退出码 0 表示契约有效，仍需读取 `outcome`：合法的 `changes_requested` 也可通过结构校验。只有 `approve` 且没有阻塞发现，才构成审查层的通过结果；还需结合实际模型证据、CI 和任务验收判断是否可以合并。

## 凭据与身份

本地执行配置、队列状态、模型密钥和 webhook secret 保留在仓库外或被忽略的本地目录。GitHub Actions 使用适当的 Secrets；不把它们写进 Issue 或 PR。

把逻辑角色绑定到受控的账号、安装、连接或执行实例。同一个 GitHub 用户名可以承担多个入口，但需要额外记录以确认谁执行、谁审查。角色署名本身不提供访问权限或独立性证明。

逐角色回调密钥证明相应桥接凭据已被持有；模型与推理模式的生效情况仍需提供方或受控客户端的运行证据。

## 逐步验证

1. 本地测试协议、失败路径、重复消息和恢复。
2. 使用测试适配器验证输入输出，不调用真实模型。
3. 为一个真实连接完成认证、投递和回执检查。
4. 建立一个范围小的 GitHub 任务，记录完整流转。
5. 按现行模型配置让 Codex 完成实现、Astra 独立审查，处理发现后合并发布。
6. 核对准确提交、实际 CI 和发布结果，才把这条链路标为已验收。

接入被阻塞时，记录所需接口、环境、权限或资料；继续推进与其无依赖的测试、文档和实现。
