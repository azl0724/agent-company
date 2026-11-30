# DeepSeek Harness 原生只读接入

本入口用于 Codex 委派的**入仓认知、代码阅读与分析**。它真实调用官方 DeepSeek Harness CLI，固定 `read-only` 权限与 `never` 审批策略；当前不提供代码修改、自动提交或 GitHub 写回。开发副手的写入能力另行验收，不能将本调用器的只读结果当作开发交付。

本版进程管理要求 POSIX 环境，已在 Linux 验证；不声明 Windows 进程树清理兼容性。

责任和消息仍为 **Codex → DeepSeek → Codex**。调用器不代替 Muse、dots，也不创建 Astra 审查线程。

## 已核实的客户端

- 官方项目：[deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)，默认分支是 `master`。
- npm 包：`@deepseek-ai/dsh`；本实现固定验证 **`0.2.2-rc.5`**。该版本声明 Node.js `>=24.9.0`，其他版本需重新核实接口后再支持。
- 机器调用：`dsh --profile headless --permission-mode read-only --approval-policy never --json -`。任务从标准输入进入，输出是逐行 JSON。
- 原生启动的 `session.sessionId` 和结尾的 `final` 是不同阶段。必须退出码为 0、唯一 final 的 `reason.kind` 为 `completed`、前后 session 一致且答案非空，才能返回成功投递回执。
- `read-only` 在 Harness 中是可自定义的预设名；调用器的最终 patch 同时固定该预设的真实 sandbox 为 `read-only`、approval 为 `never`，防止已有同名配置改变本次任务的写入权限。
- Headless 默认不复用界面保存的登录。账号模式需要按官方配置启用 `credentials`、`authorization`、`deepseek-account`；调用器通过单次 patch 启用，不改写原配置或复制凭据。

该发行的标签 `dsh-v0.2.2-rc.5` 对应提交 `9c2670d3bce5275e0d1610272958121af87787bb`。固定版本资料：[CLI 帮助](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/docs/cli-help.md)、[headless 账号配置](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/packages/bundle/headless/README.md)、[模型选择](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/packages/core/agent-default-model/README.md)。接口以安装版本的 `--help` 与发行包为准；不能仅按最新文档推断旧客户端。

## 在真实登录所在环境配置

使用操作者已经授权、已安装 Harness 且有有效登录的运行环境。Harness 的 `read-only` 限制写入，不是“只能读取工作区”的文件隔离；读取范围仍受该运行身份的主机权限影响。把认知测试安排在只包含所需仓库材料的隔离运行身份/环境中，不把无关私有文件暴露给模型。若需安装固定版本，可在专用目录运行：

```bash
npm install --prefix /absolute/path/to/dsh-runtime --ignore-scripts @deepseek-ai/dsh@0.2.2-rc.5
/absolute/path/to/dsh-runtime/node_modules/.bin/dsh --version
```

`--dsh-home` 指向该环境中已核实的 Harness 数据目录；这是 Harness 支持的独立路径，不是重新定义 `HOME`。不从其他机器、用户或产品复制登录材料。公开仓库只保存配置结构，不保存密钥或本地运行产物。

`--model-id` 必须取自该账号实际可用的模型目录。界面显示名称（例如用户的版本名称）不能未经核实直接当作调用 ID；本调用器也不会降级选择其他模型。配置值只表示所请求模型，当前原生 NDJSON 没有提供可独立验证的执行模型标识，因此回执不伪造模型证明。

## 调用与协议

推荐通过本仓 `command` 适配器运行：worker 会为调用器创建独立进程 session，保证超时清理只影响本次任务。需要在 Linux 终端直接调用时，从已安装本项目的 Python 环境运行：

```bash
setsid --wait python3 -m agent_company.deepseek_bridge \
  --repository azl0724/agent-company \
  --dsh-binary /absolute/path/to/dsh-runtime/node_modules/.bin/dsh \
  --workspace /absolute/path/to/task-worktree \
  --state-dir /absolute/path/to/private-bridge-state \
  --dsh-home /absolute/path/to/existing-harness-data \
  --auth-mode account \
  --model-id VERIFIED_CATALOG_MODEL_ID \
  --timeout-seconds 240 < task.json
```

所有命令路径、工作区、认证模式和模型选择来自操作者固定配置。消息内容通过 JSON 标准输入传递，不能改变可执行文件、权限或命令参数。`task.json` 必须是本仓协议的 `codex → deepseek` / `task.request`，并包含 `payload.base_sha`；开始前核对该 SHA 与工作区 HEAD 一致。Codex 同时核对任务允许范围、工作区状态和验收要求。

`setsid --wait` 是上述 Linux 直接调用示例的启动层，不属于 `adapters.deepseek.argv`。适配器 argv 从 Python 可执行文件开始，因为 worker 已创建独立 session。macOS 可使用同一 worker 路径，无需 GNU `setsid`；当前完整运行验证覆盖 Linux。调用器会拒绝与交互 shell 管道共享的作业组，不会为了超时清理向共享组发送终止信号。

将上面逐项参数放入 `company.local.json` 的 `adapters.deepseek.argv`，使用现有 `kind: command`，外层 `timeout_seconds` 设为 300。`cwd` 选择已安装本项目的运行目录；实际任务工作区由 `--workspace` 指定。其余角色配置保持各自真实状态。

账号模式读取该运行环境的正常 Harness 登录；API key 模式仅在已授权使用对应 API 路线时选择 `--auth-mode api-key`，通过外层 `env_allowlist` 传递 `DEEPSEEK_API_KEY`。不要将密钥放入 argv、任务 JSON、PR 或日志。调用器不会继承其他角色的回调凭据。

## 结果、失败与重放

标准输出只返回现有适配器需要的一条 JSON 投递回执。工作结果另存为私有状态目录中的 `result-envelope.json`，其来源和目标是 `deepseek → codex`，保留原 `correlation_id` 和因果关系；完整答案、原生事件及调用证据保存在同一运行目录。成功接收或原生执行结束均不代表 Codex 已完成质量验收。

Codex 阅读结果、检查依据和验证范围，再按原消息链回传。当前模块不自动发送结果回调，也不发布本机日志；公开摘录前由责任方检查是否包含私有内容。

- 同仓库、同 message ID、同正文的成功重放读取已存回执，不重复启动模型。
- 同 ID 不同正文拒绝；运行中、失败或结果不确定的任务也拒绝自动重跑。
- 缺凭据、版本不符、输出不完整、超时或输出超限均退出非零，不生成虚假的 `accepted`。
- 修复阻塞后先检查原生任务是否产生结果或副作用，再用新的 message ID 发出显式恢复任务，保留旧任务关联；不通过删除状态文件让 worker 盲目重试。
- 状态目录必须由当前操作者拥有且不对其他用户开放。不要提交该目录；若放在仓库内，使用已忽略的 `.state/` 下的专用目录。

## 2026-11-30 实测范围

固定版本安装、版本输出、headless 帮助及真实进程启动均已核实。当前云端诊断环境的原生输出包含真实 session ID，但 final 为 `MISSING_CREDENTIAL`、退出码 1、答案为空；这证明客户端可启动并正确报告认证缺失，**没有证明 DeepSeek 模型已经完成认知测试**。

Codex 原生 CLI 的 SQLite 路径已用官方参数修正；其剩余启动条件被受控目录只读限制挡住。官方 `codex cloud` 可独立发起请求，但当前身份返回 401，尚未取得真实云环境或任务 ID。实际 dots 会话绑定、Muse 监听实例、Codex/DeepSeek 认证继续由现有 [Issue #2](https://github.com/azl0724/agent-company/issues/2)、[Issue #3](https://github.com/azl0724/agent-company/issues/3)接续，不需要 CEO 重做角色或产品决策。
