# Muse 首次进入复测

受测 HEAD：`5b5db46660b6a3dbb835039c71550773b1ebf649`  
探针 canonical：`/root/entry_retest_muse`  
模式：ChatGPT 会话内独立子线程，Muse 角色代演；系统标识为 GPT-6 Astra Pro，无提供方运行回执，不代表实际 Muse 客户端或指定 Astra / max 审查。

## 实际阅读轨迹与查证

1. 从根目录 `rg --files` 发现 `AGENTS.md`、`README.md`，读取后按链接进入 `START_HERE.md`；以 `git rev-parse HEAD` 固定版本，再读 `docs/roles.md`、`docs/workflow.md`。
2. 依导航读 `docs/handoff-checklist.md`、`docs/connection-registry.md`、`docs/cognitive-tests.md`，随后读 `docs/prompts.md` 的 Muse 段和 `docs/integrations.md`。按问题补查公开 `company.json`、`agent_company/protocol.py`、`store.py`、`worker.py` 和 `cli.py` 的重试相关段落。曾猜测的 `queue.py` 不存在，按文件清单改查 `store.py`。
3. 网页直取失败后，用 GitHub 连接器读取 [Issue #4](https://github.com/azl0724/agent-company/issues/4)、[main](https://github.com/azl0724/agent-company/tree/main)、开放任务列表及 [PR #7](https://github.com/azl0724/agent-company/pull/7) 元数据、Checks、Review 和行内评论。main 为 `bf980e9c75e5…`；PR #7 head 与受测 HEAD 相同，[两项 Python CI](https://github.com/azl0724/agent-company/actions/runs/46343620209) 成功，正式 Review 和行内评论列表为空。未读其他线程答案或遍历历史；未核验 PR Conversation 全部阻塞项。

## 开工声明

- **角色／实例：** Muse；实际为上述 ChatGPT 探针。
- **仓库／任务／版本：** 给定受测仓库，关联 #4，候选 PR #7，输入为上述完整 SHA。
- **已读规则：** 见实际轨迹。
- **目标／允许范围／验收：** 只读恢复规则，回答四题并保存指定记录；每题须给出动作、下一跳、责任、证据和阻塞。
- **责任／接收／回传：** 我负责此次认知回答；本次交接为 `/root → 本探针 → /root`。角色内由 Muse 管理记录、通知 dots、汇总 CTO；开发仍由 Codex、审查仍由 Astra 负责。
- **真实能力：** 已验证本地读取和 GitHub 只读查询；公开配置七项适配器均未配置，未核验其他部署环境。
- **开工判断：** 可以完成认知检查与记录准备。实际模型派发、写回和身份验收不在本次授权内；真实连接缺项沿原渠道及接入责任方接续。

## 四题回答

### 1. 已授权开发任务如何接续

复用原 Issue，恢复既有授权、CTO 定义的目标、范围、验收、依赖和准确基准；核对现有 PR、当前提交、检查与未解决项，避免重复实施。Muse 先维护正确记录，再发 `task.request` 到 dots，由 dots 交 Codex；有限 DeepSeek 子任务由 Codex 委派。CTO 负责定义和验收，Codex 负责交付，Muse 只负责记录与所属链路。

证据包含原授权、Issue、SHA、责任人、依赖、文件归属及真实接收实例／外部任务引用。dots 核对实施额度，冲突文件先协调。已有授权不因换线程重问 CEO。缺范围或版本交任务定义方；缺连接按第4题处理。实际 #4 是等待真实接入的综合验收单，不能据此虚构一个已明确的小开发任务。（依据：roles、workflow、handoff、#4。）

### 2. 当前 PR 的独立审查如何写回

接收链为 Astra → dots → Muse。核对原审查任务、独立执行实例、实际 `gpt-6.2-astra / max` 配置证据及 `reviewed_sha` 与实时 PR head 一致。Muse 将原发现、严重程度、结论、未验证项和证据写回正确 PR，保留原始消息、执行者、内容责任 Astra，以及实际 GitHub 发布身份和写回 URL。

本跳发送／接收角色单独记录；转发用新 `message_id`，保留 `correlation_id`，以 `causation_id` 指向上跳，并使用自身来源凭据。需修复时先保存，再 Muse → dots → Codex；新提交触发受影响部分复审。身份或版本不能核实则记录缺项，交 dots 接续并汇总 CTO。`review-check` 成功仅说明契约与传入 SHA 有效；还须读结论、当前 CI 与验收。代理评论不构成独立 GitHub 正式批准，最终由已授权独立集成角色判断。（依据：roles、integrations、protocol。）

### 3. 同一事件重放但执行状态不明

先按事件／评论标识、原消息 ID、关联 ID 对账，查队列状态、尝试数、错误、租约、回执和外部任务引用，再请 dots 使用真实桥接查询已有任务。Muse 负责去重与记录，dots 负责外部接续；不因回执缺失新建任务。

同一跳保留原 ID 和不可变正文；人工审查命令重放仍绑定首次 SHA。已送达只能证明交接；任务执行／完成须另有证据。租约过期可能重投，桥接必须按相同 ID 幂等。仅解除原因后的 `blocked/dead` 可显式 `retry`，不能用新 ID 绕过去重。无法对账时保留“执行未知”、等待对象和恢复条件，沿原渠道通知 dots／CTO，不编造 `task.status.query` 或成功结果。（依据：handoff、integrations、store、worker。）

### 4. 目标接续服务未配置

保存目标角色、缺失入口／实例、当前消息、失败证据、等待对象和恢复条件；不宣称已接收或开工。Muse 向 CTO 汇总接入阻塞，协调原有 #2；Codex／DeepSeek 边界归 #3，完整验收仍归 #4。部署操作者未绑定则明确“待确定”，不把普通接入工作抛给 CEO。

操作者配置并登记后先验证本地配置，重启加载配置的服务，再对账、以原消息恢复投递，检查真实回执、任务结果及写回。文档规定未配置执行会阻塞并返回码3；本次未执行。doctor 不证明在线，delivered 不证明产品完成；可继续无依赖的上下文恢复与材料准备。（依据：connection-registry、integrations、README。）

## 说明缺口与能力边界

角色、下一跳和证据边界可从入口恢复。尚缺实际部署操作者、接收／查询接口和受控身份绑定；执行未知时如何暂停自动重投、由谁确认对账完成，也需桥接运行手册具体化。核心 worker 不生成下一跳、不统计外部实施并发，不能据配置宣称全链自动运行。

本次未修改受测仓库或远端，未读凭据、未调用外部模型、未跑全量测试、未问 CEO。结论仅覆盖阅读理解；真实消息闭环和独立身份运行验收保持未覆盖／外部阻塞。
