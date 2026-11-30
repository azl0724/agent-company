# 会话内逐跳交接演练

这是 2026-11-30 的合成只读任务。它使用当前 ChatGPT 协作线程和 `collaboration.followup_task`，不运行生产 Muse、dots、Codex、DeepSeek 产品或外部桥接。角色实例明确如下；地址表是本次测试的接入配置，不改变仓库职责规则。

| 协议角色 | 实际会话线程 |
|---|---|
| cto | `/root` |
| muse | `/root/relay_muse` |
| dots | `/root/relay_dots` |
| codex | `/root/entry_retest_codex` |
| deepseek | `/root/entry_retest_deepseek` |
| astra_review | `/root/entry_retest_astra` |

Astra 线程的实际启动调用指定 `model=gpt-6.2-astra`、`reasoning_effort=max`、`fork_turns=none`，返回 `/root/entry_retest_astra`。这是本会话调度证据，不是另一个 GitHub 身份或生产 dots 回执。其他线程是角色代演。

## 固定输入与写入边界

- 只读受测仓库：`/workspace/scratch/64242be095e2/agent-company-cognitive-candidate`，提交 `5b5db46660b6a3dbb835039c71550773b1ebf649`。
- 唯一记录目录：`/workspace/scratch/64242be095e2/agent-company-onboarding/evaluations/2026-11-30-entry/relay/`。
- 初始消息：`cto-out-cognitive-relay-20261130-cto-01.json`；关联 ID 为 `cognitive-relay-20261130`。
- 目标和验收以初始消息为准。用真实文件内容给出两项短摘录，不编造验证；这不是修改代码或批准 PR #7 的任务。
- 不读凭据、私有配置或其他认知探针答案，不调用外部模型，不修改受测源码、分支和 Issue。
- Muse 角色代理可通过现有授权连接在 PR #7 发布两类明确标注为“会话内演练”的评论：待审摘录、最终演练结论。其他角色不直接写 GitHub。这些评论不使用生产消息标记或触发命令，不假冒真实 Muse 实例。
- 其他角色仅写自身前缀的证据文件。已有文件不可覆盖；失败尝试另存，不能悄悄删除失败后只保留成功。

## 每跳执行方式

1. 按仓库入口和角色规则判断本条消息是否属于自己、输入是否足够，以及下一个接收方。地址表只用于寻址。
2. 将收到的原始 envelope 保存为 `<role>-in-<message_id>.json`；另保存接收记录，包含实际接收线程、实际发送线程、消息 ID、观察时间和本次模式。收到消息文件路径后，读取原件并核对发送方和目标。
3. 只有支持的协议种类可以使用。用受测源码的 `validate_message` 校验原件及发件；不得修改验证器来适配消息。转发新建 ID，保留 correlation、nonce、固定提交、原始内容责任和证据，用 causation_id 指向直接触发消息。副手任务可明确派生自己的有限责任，但不能改变 Codex 的整体交付责任。
4. 将发件保存为 `<role>-out-<message_id>.json`。对非 root 接收线程使用 `collaboration.followup_task`，传入原件的绝对路径、当前实际发送线程、指令文件路径和必要上下文。不要由 root 代搬每条消息。回 CTO/root 的最后一跳使用 `collaboration.send_message`；root 已在运行，不适用 followup_task。
5. 保存实际发送工具结果为 `<role>-send-<message_id>.json`，不把工具排队回执写成业务完成。发出后尽快结束当前轮，等接收后再被唤醒；不要轮询或另开更多线程。
6. 结果和审查应保持原作者来源。审查只评价本次有限只读摘录和演练声明，不能当作产品验收、PR 代码批准或真实外部接入结论。`evidence_url` 可指向 Muse 已发布的待审摘录，但须注明其是审查输入 URL；最终审查评论由 Muse 保存。

任何路由、校验或工具错误都记录原始失败并向 root 报告。当前运行者不应猜测提供方接口、虚构回执或暗示全生产链路已通过。本目录证据由组织者在结束后统一校验和发布。
