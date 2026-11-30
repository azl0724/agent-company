# 2026-11-30：入仓认知、职责与消息接续验收

本轮响应 CEO 的要求：先检查一个新 Agent 进入仓库后是否知道去哪里看、看什么，再检验职责理解和消息链路。结果按证据层分别记录，角色代演、平台写回与真实外部执行不能互相替代。

## 当前结论

- **认知题通过。** 六个角色的基线与新入口复测均能恢复所问情境的职责、下一跳、证据要求、阻塞处理和能力边界；基线并未出现核心角色混淆。
- **入口已集中。** 根目录增加 [START_HERE](../../START_HERE.md)，配套[交接清单](../../docs/handoff-checklist.md)和[连接登记](../../docs/connection-registry.md)，README、AGENTS、角色提示词、Issue / PR 表单共同接入。六个新复测线程均实际找到新入口并返回开工声明。
- **真实 GitHub PR 写回发现故障后恢复。** 原路由 POST 返回 403；[PR #8](https://github.com/azl0724/agent-company/pull/8) 完成权限修复、现有安全检查更新、指定模型独立审查和正常合并。新命令已生成正确的持久交接评论。
- **会话内逐跳演练通过。** 12 条发件均有内容一致的收件，唯一标识、版本、因果链和转发中的责任字段核对通过；真实评论保存了待审摘录与最终有限审查意见。它不代表生产 Muse / dots / Codex / DeepSeek 产品已经接通。
- **真实外部闭环仍待接入。** 当前工作区未发现本地桥接配置；公开七项适配器均为 `unconfigured`。原生 Codex CLI 已做实际只读调用，但在模型启动前初始化失败；当前 PATH 未找到名为 `deepseek` 的命令，实际 DeepSeek CLI 接入未确认。上述结论只适用于受测环境。

## 版本与执行者

| 对象 | 固定版本或实际执行方式 |
|---|---|
| 基线认知 | [`bf980e9c75e52b09142e635a64b2ecb820793c1a`](https://github.com/azl0724/agent-company/tree/bf980e9c75e52b09142e635a64b2ecb820793c1a) |
| 新入口认知 | [`5b5db46660b6a3dbb835039c71550773b1ebf649`](https://github.com/azl0724/agent-company/tree/5b5db46660b6a3dbb835039c71550773b1ebf649) |
| 独立预审后的入口补充 | [`c44afba7c0bd4f6a092bf2fb41b44851d308bba2`](https://github.com/azl0724/agent-company/commit/c44afba7c0bd4f6a092bf2fb41b44851d308bba2)：README 必读顺序、声明中消息两端 |
| PR 写回修复 | 受审 head `a391a9f36b04ebb616152037a8d94c4800d7676f`；合并提交 [`052631433c030f9ac0516b464c6dc53ae04f4e41`](https://github.com/azl0724/agent-company/commit/052631433c030f9ac0516b464c6dc53ae04f4e41) |
| CTO / Muse / dots / Codex / DeepSeek 认知 | 当前 ChatGPT 中分别新建的独立角色线程，`fork_turns=none`；不是相应提供方产品 |
| Astra 两轮认知与 PR #8 独立审查 | 实际调度指定 `gpt-6.2-astra`、`reasoning_effort=max`、`fork_turns=none`；会话调用记录支持该配置，不代表生产 dots 或第二个 GitHub 身份 |
| 会话内演练 | 当前协作工具逐跳投递；地址映射、输入、消息与收发记录在 [relay/](relay/) |

答卷绑定以上快照，不能追溯声称探针读取了后来的报告或最终合并提交。六角色复测后，独立预审另外指出两处细节：README 不应在新导航中被写成可选；开工声明应单列当前消息发送方。这两处已在 `c44afba7…` 修正，并由一个全新线程完成[定向入口检查](focused-entry-probe.md)：它独立恢复了必读顺序，按新表单区分本次发送方、接收方、回传对象、内容责任及生产下一跳。该样本禁止读取其他原答、报告和 PR #7 正文，未做在线任务核验，不能扩成六角色第三轮或真实生产接入测试。原来十二份首答保持不变。

## 入口审计与改动理由

原仓库已经具备 AGENTS、角色、工作流、提示词和集成说明。六份基线首答均能从这些材料恢复核心规则，因而没有把已有入口定性为不可用。实际缺口是阅读顺序与开工材料分散：新线程需要自行拼出当前任务、版本、输入文件、接收实例和回传对象。

| 改动 | 解决的具体问题 |
|---|---|
| START_HERE 与显眼导航 | 从首次进入到角色规则、任务列表、输入版本和能力判断形成明确阅读顺序 |
| 开工声明与交接清单 | 任务源、责任方、消息两端、允许范围、验收、可用能力与阻塞逐项核对 |
| 连接登记入口 | 告诉执行者去哪查真实实例、操作者、配置引用、任务状态和提供方证据；缺项仍如实待接入 |
| Issue / PR 字段拆分 | 内容责任角色与消息接收方、GitHub 操作账号分别填写，避免由转发推导责任 |
| 认知测试方法 | 固定版本、保存首次回答、使用新线程复测，分别报告理解、交接和真实接入 |

新入口没有引入新协议类型，也没有自动注册服务、赋予角色权限或代替接收方核查。

## 两轮认知结果

完整逐维度判断和样本限制见[独立证据核对](cognitive-assessment.md)。每角色每轮一个线程，回答四个合成情境；题目主题见[测试方法](../../docs/cognitive-tests.md#情境覆盖)。这是情境判断样本，没有统计保证或阅读效率比较。

| 角色 | 两轮观察到的核心理解 | 原始首答 |
|---|---|---|
| CTO | 负责目标拆解、技术决定和验收；任务交 Muse，不把送达或一项绿灯当完成 | [基线](baseline/cto.md) / [复测](retest/cto.md) |
| Muse | 管理 GitHub、通知 dots、保留原内容责任；重复事件先对账，缺连接如实阻塞 | [基线](baseline/muse.md) / [复测](retest/muse.md) |
| dots | 分派 Codex / Astra，保留准确版本与执行证据；接收与任务结果分别接续 | [基线](baseline/dots.md) / [复测](retest/dots.md) |
| Codex | 对副手结果和整体交付负责；自己检查证据与集成，结果回 dots，经 Muse 管理 PR | [基线](baseline/codex.md) / [复测](retest/codex.md) |
| DeepSeek | 只接受有限子任务，缺项和越界发现交 Codex；NOT_RUN 不算通过，不自批自合 | [基线](baseline/deepseek.md) / [复测](retest/deepseek.md) |
| Astra | 绑定固定设计文件 / head，实际模型须可核查；新版本需对应新结论，结果回 dots | [基线](baseline/astra.md) / [复测](retest/astra.md) |

“首次进入”指没有继承项目聊天的新线程，不应称完全盲测。DeepSeek 复测明确接触 PR #7 的总体摘要；Codex 读取过该 PR 当前说明；Muse、CTO 的开放 PR 查询可能带回正文。未向探针提供其他角色的具体原答，但总体摘要可能影响预期。dots 的记录未见该 PR 阅读；Astra 复测明确排除该正文、评论和其他答案。详见独立评阅中的限制。

原始答案中的本地 `sandbox:` 路径是当时实验快照的引用，保留以免改写证据；在 GitHub 浏览时可对照本页固定提交中的对应文件。它们不是新 Agent 的正式工作入口。

[manifest.json](manifest.json)记录样本、实际执行配置的可知范围和文件散列。原答保留当时的 Markdown 换行及末尾空行；五处 Git 空白格式提示没有通过改写首答消除。演练目录还保留一份当时的 DeepSeek 角色核验脚本，含实验工作区路径，作为执行证据归档，不是可直接套用到其他环境的 CLI 或生产入口。

## GitHub 实际写回：故障、修复与再验证

1. 在 PR #7 发布[初始命令](https://github.com/azl0724/agent-company/pull/7#issuecomment-7267442562)。普通 [CI](https://github.com/azl0724/agent-company/actions/runs/46343620209) 成功，但[路由运行](https://github.com/azl0724/agent-company/actions/runs/46343892660) 在 POST 写评论时返回 403；token 日志只有 PullRequests read。
2. PR #8 调整 PR 写权限。第一次 CI 又暴露现有安全测试仍硬编码旧只读值；[独立初审](https://github.com/azl0724/agent-company/pull/8#issuecomment-7267684544) 保持阻塞。实现方修正断言，并补充内容只读、Issue 写权限和关闭凭据持久化检查。默认分支执行和禁止执行 PR 代码的边界保留。
3. 修正 head 的[两版本 CI](https://github.com/azl0724/agent-company/actions/runs/46345616852)各通过 134 项测试；[独立复审](https://github.com/azl0724/agent-company/pull/8#issuecomment-7267706708)通过，由未参与实现的线程按普通保护规则合并。
4. 合并后发布[新命令](https://github.com/azl0724/agent-company/pull/7#issuecomment-7267724273)，[运行 46345890105](https://github.com/azl0724/agent-company/actions/runs/46345890105)成功，生成[交接评论](https://github.com/azl0724/agent-company/pull/7#issuecomment-7267726714)。其 source=muse、target=dots、kind=review.request，要求 Astra 6.2 / max，绑定当时 PR head `5b5db46…`。原失败记录没有删除。
5. 将修复同步到 PR #7 后，新 head `ba2ead79cd0381f560fddcd8e578c1a2be9bccbb` 的 [CI](https://github.com/azl0724/agent-company/actions/runs/46346382660)触发[自动路由运行 46346419405](https://github.com/azl0724/agent-company/actions/runs/46346419405)，也成功生成[代码审查请求](https://github.com/azl0724/agent-company/pull/7#issuecomment-7267802045)，准确绑定新 head。手工命令与 CI 完成事件两条入口均已实际写回。

这证明评论事件、Actions 路由与 PR 持久记录这段链路可以工作。交接评论作者是 `github-actions[bot]`；envelope 的角色名称不证明真实 Muse 产品已经执行。评论明确等待外部消费。完整数据见 [github-routing.json](github-routing.json)。修复后的 [main CI](https://github.com/azl0724/agent-company/actions/runs/46345812873)也成功。

## 会话内逐跳演练：十二条消息返回 CTO

任务是从固定仓库版本提取两项责任说明。Codex 把其中一项有限委派给 DeepSeek 角色线程，亲自核对副手返回后，对两项合计六条原句、文件行号和固定链接负责。Muse 保存待审结果，dots 投递给独立 Astra，Astra 的有限意见按原链回到 Muse，Muse 保存最终评论再交回 CTO。组织者只投递初始任务并接收最后结果，中间各跳由相应角色线程直接调用协作工具完成。

| 阶段 | 实际演练中的消息 |
|---|---|
| 任务派发，4 条 | CTO → Muse；Muse → dots；dots → Codex；Codex → DeepSeek |
| 开发结果回传，3 条 | DeepSeek → Codex；Codex → dots；dots → Muse |
| 独立审查派发，2 条 | Muse → dots；dots → Astra |
| 审查结果回传，3 条 | Astra → dots；dots → Muse；Muse → CTO |

[演练指令与地址映射](relay/instructions.md)限定了真实工具、固定提交、可写位置和角色实例。消息使用合成 nonce `synthetic-57ac5a8a07c048cc9376847923b5bba9`，每跳新建消息 ID，并用 causation_id 指向直接触发消息。收发原件、校验、实际调用观察和原文回读均保存在 [relay/](relay/)。

[逐跳审计](relay-trace-audit.json)逐个调用固定版本的 `validate_message`，匹配每条发件与收件的完整 JSON 内容，检查仓库、nonce、关联 ID、固定版本、唯一消息 ID、无环因果链、父消息的接收角色与下一消息发送角色，以及 Muse / dots 同类转发时的责任和审查核心字段。结果为 **12 条发件、12 条配对收件，全部通过**。散列保留各文件的字节指纹；JSON 内容一致不依赖格式空白相同。

- [待审摘录评论](https://github.com/azl0724/agent-company/pull/7#issuecomment-7267883784)保留 Codex / DeepSeek 作者与复核责任。
- [最终独立摘录意见](https://github.com/azl0724/agent-company/pull/7#issuecomment-7268031418)保留 Astra 原文，限定 `approve` 仅适用于两项摘录和能力声明，阻塞发现为 0。Muse 与组织者均回读了最终评论并匹配准备稿。
- 实际 GitHub 写入账号是 `azl0724`。Astra 的原 `evidence_url` 继续标明待审输入，最终评论 URL 另存，不覆盖审查来源。

本次 dots 投递到组织者事先以 `gpt-6.2-astra / max` 创建的独立会话线程；没有验证生产 dots 自行创建提供方线程。演练使用会话协作工具和共享消息文件，没有经过生产 HTTP / CLI 桥接；没有测持续监听、网络断线、生产去重、取消或自动恢复。PR #7 只承载演练评论；其后来更新的 head 不在这份有限摘录审查中，最终 PR 审查由另一独立线程执行。文件中的角色名、工具投递观察和协议校验均不构成外部身份认证。

## 真实执行边界与待接入项

原生 Codex CLI 在本环境存在，登录状态命令返回已登录；实际执行 `codex exec --ephemeral --sandbox read-only --json …` 退出 1，初始化 in-process app-server 时遇到只读文件系统及状态数据库打开失败。输出答案和 JSON 事件均为 0 字节；没有取得模型回答或提供方任务回执。这是客户端初始化阻塞，不是认知答题错误，更不是模型执行成功。未通过复制凭据、改变受控目录权限或跳过访问限制来掩盖该失败。

当前 PATH 未找到名为 `deepseek` 的命令；这不排除其他名称或其他环境中的客户端，没有尝试猜测其 CLI。公开配置七项适配器均未配置，doctor 返回 3；它只检查本地配置，不检查提供方在线状态。以上不推断用户其他环境的部署状态。精简、去敏记录见 [native-cli-attempt.json](native-cli-attempt.json)。

| 后续验收 | 对应记录 | 恢复所需事实 |
|---|---|---|
| Muse 实时监听与 GitHub 管理，Muse ↔ dots | [Issue #2](https://github.com/azl0724/agent-company/issues/2) | 真实实例、操作者、收件 / 查询入口、配置与身份引用、实际往返和写回证据 |
| dots → Astra / Codex 与结果返回 | [Issue #2](https://github.com/azl0724/agent-company/issues/2)、[Issue #3](https://github.com/azl0724/agent-company/issues/3) | 真实任务 ID、当前版本、生命周期与失败恢复；Astra 6.2 / max 的实际设置 |
| Codex ↔ DeepSeek CLI | [Issue #3](https://github.com/azl0724/agent-company/issues/3) | 可运行的实际客户端、受控配置与工作区、有限任务、补丁及 Codex 复核 |
| 独立身份、真实产品任务与完整验收 | [Issue #4](https://github.com/azl0724/agent-company/issues/4) | 角色与 GitHub / 提供方身份绑定、准确 head 审查、完整检查、实际交付和恢复证据 |

这些 Issue 保持开放；本轮入口改进、情境答案和平台评论写回不能替代真实闭环验收。
