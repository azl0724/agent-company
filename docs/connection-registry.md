# 连接与运行身份登记

本页告诉新 Agent 去哪里寻找**真实接收对象与运行证据**。公开规则和消息路径不等同于已配置的服务。当前仓库公开基线 [company.json](../company.json) 的七项适配器均为 `unconfigured`；这不代表我们已经检查了所有外部部署环境。

## 接入事实入口

| 角色 / 边界 | 仓库中的配置或入口 | 真实实例、运行入口和接入证据 | 跟踪记录 |
|---|---|---|---|
| GitHub → Muse 边界 | [Actions 路由器](../.github/workflows/github-router.yml)、[事件入口](integrations.md#github-评论交接与-muse-接续) | 仓库能保存交接评论；真实 Muse 监听实例仍需登记和验收 | [#2](https://github.com/azl0724/agent-company/issues/2) |
| Muse 接收回传、管理 GitHub | `adapters.muse`，已授权仓库访问身份 | 公开基线未配置；操作账号、受控实例及实际写回 URL 待绑定 | [#2](https://github.com/azl0724/agent-company/issues/2) |
| dots 分发与接续 | `adapters.dots` | 公开基线未配置；收件入口、任务查询和线程引用待绑定 | [#2](https://github.com/azl0724/agent-company/issues/2) |
| Astra 独立线程 | `adapters.astra_review`；`gpt-6.2-astra / max` | 常驻链路未接入；单次协作会话的审查记录不能替代持续派发验收 | [#2](https://github.com/azl0724/agent-company/issues/2)、[#4](https://github.com/azl0724/agent-company/issues/4) |
| Codex 开发执行 | `adapters.codex` | 公开基线未配置；实际客户端、接收实例及工作区待绑定 | [#3](https://github.com/azl0724/agent-company/issues/3) |
| DeepSeek CLI | `adapters.deepseek`，由 Codex 委派；[原生只读调用器](native-harness.md) | 已核实官方 Harness 0.2.2-rc.5 安装及真实启动；当前诊断环境返回 MISSING_CREDENTIAL，尚无模型成功回执；公开基线仍未配置 | [#3](https://github.com/azl0724/agent-company/issues/3) |
| CTO 治理汇总 | `adapters.cto`，或当前已授权沟通上下文 | 自动汇总适配器未配置；与 CEO 的已有对话不等同于该适配器 | [#4](https://github.com/azl0724/agent-company/issues/4) |
| 独立集成角色 | 任务授权、角色与 GitHub 访问身份绑定 | 逐次核对是否独立于实现及实际权限；不存在由角色署名自动获得的合并权 | [#4](https://github.com/azl0724/agent-company/issues/4) |

CEO 没有自动投递目标。`doctor` 保留其真实配置状态，但不要求虚假的 CEO 适配器。`doctor` 也不会查询提供方在线状态、认证真实客户端或证明监听正在运行。

2026-11-30 的[运行环境实测记录](../evaluations/2026-11-30-runtime/observations.json)另行记录 Codex 本地初始化修复、云端认证结果与 GitHub webhook 自动化创建失败。连接器具备仓库读写权限，不代表自动化服务已经成功订阅；订阅失败没有创建后台监听任务。

## 接入时登记什么

由部署操作者在受控运行记录中提供以下内容，并将可公开的状态与证据索引写回对应 Issue：

1. 责任角色、技术接入协调者、实际部署操作者，以及这次连接适用的仓库。
2. 实际产品 / 客户端、执行实例、运行位置和接收入口的受控引用。
3. 连接配置位置、角色凭据引用及访问身份的绑定。公开记录只写引用和状态，不写密钥。
4. 如何查询已有外部任务、识别重复投递、确认结果，以及失败后如何恢复；不支持的能力明确标记。
5. 审查角色的实际模型、推理设置和可核对来源。
6. 最近验证时间、真实投递与任务 ID、结果写回 URL、尚未通过的条件。

在运行环境中用实际配置执行 `python3 -m agent_company doctor --config company.local.json`；该命令的成功只说明本地配置检查通过。之后仍需真实接收回执和任务结果验证。当前不存在一份可以据此推断所有外部角色已在线的自动状态名册。

## 新线程如何使用登记

先从本次交接取得连接引用和任务实例；再核对对应 Issue 的最近接入证据。只有默认配置或角色名称时，将这条边标记为**未验证**，准备交接或报告缺项；不要猜测服务 URL、账户、CLI 参数或实际执行者。

连接缺失记录在已有接入 Issue，由 CTO 协调解决。连接信息变更后重新验证，不把过去一次手工投递、离线演示、公开审查评论或某个可执行文件存在，等同于持续运行的接入验收。
