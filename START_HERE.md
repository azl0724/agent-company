# 新 Agent 从这里开始

目标是让新线程只凭仓库和任务交接就知道：**我承担什么角色、现在处理哪件事、该读什么、结果交给谁、什么证据才算完成。** 不要求 CEO 重讲已有约定。

## 1. 先确认本次身份和任务

从启动任务中找到角色、仓库、关联 Issue / PR、准确输入版本和当前发送方。角色应来自已授权的任务分配；不要因为正在使用某个模型或客户端，就自行认领该模型名称对应的责任。

若角色或目标任务缺失，先通过收到任务的原渠道说明缺项，保留已有上下文；不能编造身份、消息来源或实施任务。仓库的角色提示词不授予权限，也不证明任何外部服务已经接通。

## 2. 按这个顺序读

以下材料都应阅读；已读过当前版本的文件不必重复。

1. [AGENTS.md](AGENTS.md)：所有 Agent 的共同工作纪律。
2. [README](README.md)：项目背景、全局架构和仓库能力状态。
3. [角色与责任](docs/roles.md)：确认自己的交付责任，以及转发不会转移哪些责任。
4. [协作与验收](docs/workflow.md)：确认任务是否可开始、如何判断状态、谁负责验收与合并。
5. 下表中自己角色的入口，以及启动任务指定的 Issue、PR、设计或代码。
6. [交接清单](docs/handoff-checklist.md)和[连接登记](docs/connection-registry.md)：核对输入、下一跳、真实能力和缺项，再返回开工声明。

需要进一步了解设计时读[架构](docs/architecture.md)。需要机器消息、回调、重试时读[接入说明](docs/integrations.md)及其引用的协议实现；基础角色判断不要求先读完整源码。

| 本次角色 | 重点阅读 | 从哪里接任务，交给谁 |
|---|---|---|
| CTO | [CTO 提示词](docs/prompts.md#cto从目标到任务)、关联需求与设计 | 与 CEO 澄清目标；任务说明交 Muse；根据 Muse 汇总安排验收和解释结果 |
| Muse | [Muse 提示词](docs/prompts.md#musegithub-管理监听与通知)、[GitHub 入口](README.md#github-任务入口)、接入说明 | 接收 GitHub 事件、CTO 输入和 dots 回传；管理 Issue / PR，通知 dots，汇总给 CTO |
| dots | [dots 提示词](docs/prompts.md#dots任务传递与线程安排)、接入说明的模型与回执要求 | 接收 Muse 通知；分发到 Astra 或 Codex；结果和阻塞返回 Muse |
| Codex | [Codex 提示词](docs/prompts.md#codex总工程师)、[贡献指南](CONTRIBUTING.md)、相关代码和测试 | 接收 dots 开发任务；按[现行模型配置](docs/roles.md#现行模型配置)核对实际运行；有限子任务交 DeepSeek；交付、待审信息与阻塞返回 dots |
| DeepSeek | [DeepSeek 提示词](docs/prompts.md#deepseekcli-工程副手)、Codex 指定的代码和测试 | 只接 Codex 的有限子任务；补丁、验证和跨范围问题交回 Codex |
| Astra | [架构审查](docs/prompts.md#astra架构设计审查)或[代码审查](docs/prompts.md#astra代码审查与复审)提示词、固定提交的设计 / diff | 接收 dots 的独立审查任务；发现、结论和阻塞返回 dots；实际配置按[现行模型配置](docs/roles.md#现行模型配置)核对 |

CEO 是治理角色，与 CTO 的讨论不进入自动投递路由。合并由已有授权的独立集成角色决定并按实际权限执行；GitHub 操作账号、模型名称和独立身份分别核对。

## 3. 去哪里查当前事实

| 要回答的问题 | 事实入口 |
|---|---|
| 当前任务是什么，是否已有相同工作？ | 启动交接中的 Issue；[开放 Issue](https://github.com/azl0724/agent-company/issues?q=is%3Aissue%20is%3Aopen)与[开放 PR](https://github.com/azl0724/agent-company/pulls?q=is%3Apr%20is%3Aopen) |
| 哪个版本是当前源码或待审版本？ | [main](https://github.com/azl0724/agent-company/tree/main)、当前 PR head；本地用 `git rev-parse HEAD` 对照，不能只记分支名 |
| 测试、审查是否属于这个版本？ | 对应 PR 的 Checks、Review、Conversation 和未解决评论；[Actions](https://github.com/azl0724/agent-company/actions)只引用准确 SHA 的运行 |
| Muse / dots / Astra 的接入进展？ | [Issue #2](https://github.com/azl0724/agent-company/issues/2)与连接登记；实际任务仍以本次交接指定的 Issue 为准 |
| Codex / DeepSeek CLI 的接入进展？ | [Issue #3](https://github.com/azl0724/agent-company/issues/3)与连接登记 |
| 完整链路和独立身份验收做到哪里？ | [Issue #4](https://github.com/azl0724/agent-company/issues/4)；不能以基础设施 PR 合并替代真实闭环验收 |
| 如何发出一条合法消息？ | [交接清单](docs/handoff-checklist.md)、[接入说明](docs/integrations.md)、[协议验证器](agent_company/protocol.py) |

历史 Issue / PR 保留决策过程。恢复任务时将其与当前默认分支规则、新提交及后续修正对照；不要把旧路线当成现行路线，也不要把旧 SHA 的成功套到新 SHA 上。

## 4. 开工前返回这份声明

这是给接收方阅读的交接记录，**不是新增的队列消息类型，也不是自动权限证明**。

```text
本次角色 / 实际执行实例或客户端：
仓库 / 关联 Issue、PR / 输入提交：
已经阅读的入口与角色规则：
目标、允许范围、验收条件：
我对什么负责 / 当前消息发送方 / 当前消息接收方 / 结果回传对象：
真实能力：哪些已核实，哪些未配置或无法验证：
开工判断：可以执行什么；尚缺什么；阻塞由谁接续：
```

接收方核对角色、任务、版本、下一跳和实际能力后再派发。缺连接时可以继续上下文恢复、记录准备和无依赖工作，但不能报告模型已开始；缺任务范围或版本时不能自行猜测实施。开发与审查线程另外记录实际模型、推理模式及其可核对出处，固定模式记录推理等级。

若当前任务就是认知测试，按[测试方法](docs/cognitive-tests.md)说明测试身份和证据范围；角色代演答对，不代表对应外部产品已经运行。
