# CareMemory：以 CareCoordinator 为中心的照护记忆 Agent

CareMemory 是一个面向养老照护场景的 Agent 原型。它把自然语言问答、交班摘要和跟进任务统一收进 `CareCoordinator`，再通过受控工具读取可追溯的长期记忆。

系统的核心不是“让大模型记住所有内容”，而是让 Agent 在明确的居民范围、时间边界和工具预算内工作，并让每个事实性结论都能回到原始记录。

> 仓库中的居民与照护数据均为合成演示数据。系统输出用于照护信息整理，不构成医疗诊断、病因判断、处方或用药建议。

## 1. 设计目标

CareMemory 解决三个相互关联的问题：

1. **统一入口**：问答、交班和创建跟进任务都由同一个 Coordinator 处理，不维护彼此割裂的业务链路。
2. **可信取证**：Agent 不能自由扫描数据库，只能调用有范围、有参数上限、可审计的业务工具。
3. **安全闭环**：只读回答先完成引用和医疗安全校验；写操作必须经过人工审批，并在执行后核验持久化结果。

这种设计把“语言模型擅长的判断与表达”和“代码必须保证的事实约束”分开：

| 层次 | 主要职责 | 是否允许模型决定 |
|---|---|---|
| CareCoordinator | 理解任务、安排步骤、维护运行状态 | 是，但受图流程约束 |
| Tool Agent | 在白名单和预算内选择检索工具 | 是，但不能扩大范围 |
| 检索工具 | 过滤、召回、融合排序、返回来源链 | 否，确定性执行 |
| AnswerComposer | 将证据组织成带声明级引用的回答 | 是，随后必须校验 |
| Validator / Store | 日期、居民归属、摘录、证据链、状态转换 | 否，是最终裁决者 |
| Approval | 决定是否执行写操作 | 人工决策 |

## 2. 总体架构

```mermaid
flowchart TB
    Client[Web / CLI / API Client] --> API[Agent Run API]
    API --> Coordinator[CareCoordinator · LangGraph]

    subgraph CoordinatorFlow[可恢复的运行图]
        Normalize[规范化请求] --> Scope[意图与对象范围]
        Scope --> ToolAgent[受限 Tool Calling]
        ToolAgent --> Context[Operation Context / Draft Action]
        Context --> Composer[AnswerComposer]
        Composer --> ClaimCheck[Rule Validator]
        ClaimCheck --> GoalCheck[LLM Goal Validator]
        GoalCheck --> Loop[Loop Engineer]
        Loop -->|repair| ToolAgent
        Loop -->|repair| Composer
        Loop --> Safety[MedicalSafetyGuard]
        Safety --> ReadFinal[只读结果]
        Safety --> Proposal[写操作提案]
        Proposal --> Approval[人工审批]
        Approval --> Execute[执行与核验]
    end

    ToolAgent --> Tools[强类型照护工具]
    Tools --> Memory[(CareMemory 业务库)]
    Coordinator --> Checkpoint[(LangGraph Checkpoint)]
    Coordinator --> Audit[(Run / Step / Tool / Approval 审计)]

    Intake[原始观察记录] --> Pipeline[确定性记忆流水线]
    Pipeline --> Memory
```

这里有两套职责不同、但共享业务数据的运行系统：

- **记忆流水线**负责把原始观察转成 Event、DailyState、Fact、Trend 和 Follow-up，并维护证据关系。
- **CareCoordinator**负责围绕用户当前任务规划、取证、作答、审批和恢复运行。

LangGraph checkpoint 只表示“一次 Agent 运行到了哪一步”，不替代业务记忆数据库。

## 3. CareCoordinator 的运行模型

统一入口支持三类操作：

| `operation` | 用途 | 是否写入业务数据 |
|---|---|---|
| `answer` | 回答居民或机构范围的问题 | 否 |
| `handoff` | 生成某位居民的交班信息 | 否 |
| `create_follow_up` | 基于证据提出并创建跟进任务 | 是，必须审批 |

所有操作先经过同一条主路径：

```text
normalize_request
→ intent_and_scope
→ bounded_tool_agent
→ answer_composer
→ claim_validator
→ medical_safety_guard
→ finalize 或进入审批/执行
```

### 3.1 请求规范化与对象范围

`normalize_request` 统一处理输入、操作类型、`as_of` 和对话标识。`intent_and_scope` 判断：

- 用户在问什么；
- 是否涉及特定居民；
- 可查询到哪个日期；
- 本轮允许使用哪些工具；
- 是否需要先向用户澄清。

`resident_id` 可以为空。若文本中的姓名或院内称呼只能匹配一个居民，系统可解析到该居民；若同名、多匹配或无法确认，则返回澄清问题。居民相关任务不会遍历所有居民后猜一个答案。

无居民对象的问题可以进入机构级能力。第一版主要支持查询开放中的 Follow-up；它不是一个通用知识问答库。

### 3.2 受限 Tool Calling

Coordinator 内部使用 LangChain `create_agent` 执行工具循环，外层 LangGraph 负责固定流程、审批、暂停与恢复。单次运行最多调用 8 次工具。

首批只读工具：

- `resolve_resident`：用姓名或院内称呼解析居民；
- `search_resident_events`：查询时间窗内的情景事件；
- `get_resident_facts`：读取在 `as_of` 时有效的事实；
- `get_resident_trends`：读取风险或变化趋势；
- `get_open_followups`：读取未结束的跟进事项；
- `get_evidence_chain`：沿证据 ID 查看来源链。

写操作使用 `propose_follow_up` 和 `create_care_task`。前者只生成提案；后者只能在审批通过后执行，并使用稳定幂等键避免恢复或重试时重复创建任务。

工具调用包装层会固定本次运行的居民范围和 `as_of`，把操作者写入审计参数，限制参数和返回数量，并记录工具输入与结果。模型不能通过工具参数把检索范围扩大到本轮授权之外。

如果没有可用的 Tool Calling 模型，系统使用相同白名单和预算执行确定性回退，不绕过工具层。

## 4. Agentic RAG：工具调用与检索如何配合

本项目不是在“Tool Calling”和“RAG”之间二选一：Tool Calling 负责决定何时取哪类资料，RAG 负责某个检索工具内部如何找资料。

每个检索工具固定执行：

```text
resident_id / as_of / status 等硬过滤
→ 关键词召回
→ 本地向量召回
→ Reciprocal Rank Fusion
→ 稳定排序与 top-k
```

硬过滤先于相似度计算，因此再相似的文本也不能跨居民、越过 `as_of` 或绕过状态约束。第一版复用本地 `HashingEmbedder` / `EmbeddingIndex`，不依赖外部向量数据库。

工具统一返回带来源信息的证据项：

```json
{
  "evidence_id": "event_123",
  "kind": "event",
  "resident_id": "resident_001",
  "occurred_at": "2026-09-21T22:30:00+08:00",
  "content": "夜间醒来三次",
  "source_excerpt": "夜间醒来三次",
  "source_ids": ["observation_88"],
  "evidence_links": [],
  "retrieval": {
    "keyword_score": 0.7,
    "vector_score": 0.81,
    "fusion_score": 0.03
  }
}
```

这意味着 Agent 看到的不只是一个文本片段，还包括它属于谁、发生在何时、来自哪条原始记录以及如何被召回。

## 5. AnswerComposer 与声明级引用

`AnswerComposer` 是 CareCoordinator 内部节点，不是独立问答入口。它把本轮工具证据组织为结构化回答：

```json
{
  "answer_text": "过去一周的记录中出现了夜间醒来的情况。[C1]",
  "conclusion": "当前记录提示睡眠情况需要继续观察。",
  "claims": [
    {
      "claim_id": "C1",
      "text": "过去一周的记录中出现了夜间醒来的情况",
      "claim_type": "observed_change",
      "confidence": "supported",
      "evidence_refs": [
        {
          "evidence_id": "event_123",
          "kind": "event",
          "occurred_at": "2026-09-21T22:30:00+08:00",
          "source_excerpt": "夜间醒来三次",
          "source_ids": ["observation_88"]
        }
      ]
    }
  ],
  "suggestions": [],
  "safety_notice": "照护跟进信息，非医疗诊断。"
}
```

引用单位是“声明”，不是在整段回答末尾随意附几条 records。所有事实性陈述都必须带 `[C<n>]`，并映射到 `claims` 中的证据。

`ClaimValidator` 的规则层会检查：

- 引用是否来自本轮工具结果；
- 证据 ID 是否真实存在；
- 居民与时间范围是否一致；
- 日期是否晚于 `as_of`；
- `candidate` Fact 是否被错误表述为已确认事实；

规则层通过后，`LLM Goal Validator` 会检查每个事实主张是否被证据蕴含，以及本次 `answer`、`handoff` 或 `create_follow_up` 是否达成其固定业务目标。两层任一失败都由 `Loop Engineer` 路由到 Composer 修订，或在白名单和全局 8 次预算内补充证据；初稿外最多修复两轮。LLM 校验不可用、无进展或预算耗尽时，系统安全降级为“当前证据不足/无法安全回答”。SSE 也只分块发送完整校验后的答案，不向前端直播尚未审查的模型 Token。

## 6. 安全与 Harness 边界

这里的 Hook/Harness 是执行约束的入口，不是业务真相本身。

### 6.1 MedicalSafetyGuard

`MedicalSafetyGuard` 集中管理通用医疗安全规则，包括：

- 把观察描述成医疗诊断；
- 无证据推断病因；
- 给出处方、剂量或用药调整建议；
- 其他超出照护记录边界的危险表达。

Router、抽取器、记忆巩固和 AnswerComposer 共用同一 Guard。只读回答命中规则时允许修复一次；写操作或任务参数命中时立即阻断，不靠静默删词“修好”。

### 6.2 为什么领域规则不能只写成 Hook

Hook 可以在工具调用前后执行校验、拒绝结果并记录审计，但具体规则仍由确定性 Validator 或 Store 实现：

- `source_excerpt` 必须是原文连续片段；
- `occurred_at` 必须来自记录时间，而非模型猜测；
- 事件、事实和证据必须属于同一居民；
- 不能引用 `as_of` 之后的数据；
- Fact/Trend 必须达到日期跨度、支持数量和状态门槛；
- Evidence Link 必须有效；
- `candidate → confirmed → contested/superseded` 等状态转换必须合法。

换句话说，Hook 负责“每次都调用裁判并拦下失败结果”，Validator/数据库约束负责“裁判规则只有一个权威实现”。这样 CLI、批处理、Agent 和未来其他入口不会各自复制一套安全逻辑。

## 7. 长期记忆模型

Agent 的回答质量依赖底层记忆是否可靠。CareMemory 使用分层记忆，而不是把所有原文直接塞进提示词：

```text
Observation
→ Mention Resolution
→ Event
→ DailyState
→ Fact / Trend
→ Follow-up
```

| 对象 | 作用 | 关键约束 |
|---|---|---|
| Observation | 保存自然语言原始记录 | 允许多人或指代不清 |
| Mention | 将记录片段绑定到居民 | 无法唯一解析时不猜身份 |
| Event | 可追溯的单次情景事件 | 摘录连续、时间对齐、居民一致 |
| DailyState | 一人一天的 Event 与维度信号集合 | 确定性生成，不是健康分数 |
| Fact | 偏好、常态、背景和照护偏好 | 多日证据，先 `candidate`，人工确认 |
| Trend | 跨日风险或变化 | 按日入簇，达到跨度和支持门槛 |
| Follow-up | 需要后续核实或处理的事项 | 必须引用当时可见证据 |

### 7.1 Event 抽取

原始 intake 先按名册中的真实姓名或院内称呼做指认，再让 DeepSeek 为每位已绑定居民提出 Event 候选。代码验证字段、类别、时间、连续摘录、去重和安全表达后才入库。无法指认的片段进入 unresolved 记录，不写入任何个人槽。

### 7.2 Fact 巩固

Fact 只描述相对稳定的 `preference`、`routine`、`baseline_context` 和 `care_preference`。候选必须至少由两个不同日期的 Event 支持，且首末日期跨度不少于 3 天。模型只能提出 `candidate`；人工确认后才可作为正式画像和下游检索依据。

### 7.3 DailyState 与 Trend

DailyState 由同一居民同一天的 Event 确定性聚合，记录 `positive`、`concerning`、`context` 或 `care_gap` 信号。Trend 以“天”为时间单元，只有同一维度跨日信号达到门槛时才形成或更新。单日噪声不会直接变成趋势。

### 7.4 Agent 的写入边界

当前 Agent 可以在人工审批后创建 Follow-up，但不能自动写入已确认 Fact 或 Trend。Fact 审核、Trend 门控和证据状态转换仍由领域流程负责。

## 8. 运行状态、审计与恢复

业务记忆保存在 `data/carememory.sqlite`。每张业务表使用内部整数主键和对外业务 UUID；证据链使用业务 UUID。

Agent 运行另外记录：

- `run_id`：一次请求从开始到完成或等待审批的运行；
- `thread_id`：一个对话，可包含多个 `run_id`；
- step：每个图节点的输入、输出和状态；
- tool call：工具名、受控参数、结果、耗时和幂等键；
- approval：审批人、决定、备注和可能的修订；
- checkpoint：LangGraph 暂停与恢复所需状态。

业务事实不依赖某次 Agent run 才存在；Agent 审计也不会混进 Event/Fact/Trend 表中。

## 9. API

### 9.1 启动运行

```http
POST /api/agent/runs
Content-Type: application/json
```

```json
{
  "input": "王阿姨最近一周睡眠怎么样？",
  "operation": "answer",
  "resident_id": null,
  "thread_id": null,
  "as_of": "2026-09-23",
  "created_by": "demo-user"
}
```

普通请求同步返回结果。设置 `Accept: text/event-stream` 后返回以下 SSE 事件：

```text
run_started → planning → tool_call → answer_delta → completed
                                                  → awaiting_approval
                                                  → error
```

`answer_delta` 是已通过声明引用和安全检查的结果分块，不是模型原始流。

### 9.2 查询运行

```http
GET /api/agent/runs/<run_id>
```

返回运行状态、步骤、工具调用、审批记录和最终结果。

### 9.3 审批并恢复

```http
POST /api/agent/runs/<run_id>/decision
Content-Type: application/json
```

```json
{
  "approved": true,
  "decided_by": "shift-lead",
  "note": "同意创建",
  "revised_title": null,
  "revised_action": null
}
```

拒绝会结束写入路径；批准后 Graph 从 checkpoint 恢复，创建 Follow-up 并验证数据库中的最终状态。

## 10. 本地运行

要求 Python 3.11 或更高版本。以下命令均在 `carememory/` 目录执行。

```powershell
# 安装项目与 Agent 依赖
python -m pip install -e .

# 重建 3 位居民、30 天的合成名册和原始观察
python scripts/generate_demo_data.py

# 使用 DeepSeek 生成 Event / Fact / Trend / Follow-up 候选
python scripts/run_llm_pipeline.py all

# 启动 Web UI 与统一 Agent API
python scripts/demo_web.py
# 浏览器打开 http://127.0.0.1:8765
# 同一服务的数据后台位于 http://127.0.0.1:8765/dashboard/
```

也可以从 CLI 直接调用 CareCoordinator：

```powershell
python scripts/demo_query.py "王奶奶最近有什么变化？" --as-of 2026-08-30
python scripts/demo_query.py "最近有哪些待跟进事项？" --json
python scripts/demo_query.py "最近一周睡眠怎么样？" --resident-id <resident_uuid>
```

`demo_query.py` 与 Web API 使用同一 Coordinator，不再维护独立的问答模板或 Router 参数。

## 11. DeepSeek 配置

复制 `config/deepseek.example.toml` 为不会提交到 Git 的 `config/deepseek.local.toml`，填入 API key；也可设置环境变量 `DEEPSEEK_API_KEY`。

客户端默认设置 `trust_env = false`，不会继承启动器中的 `HTTP_PROXY` / `HTTPS_PROXY`。只有运行环境确实提供可用代理时才应改为 `true`，也可以通过 `DEEPSEEK_TRUST_ENV=true` 覆盖。`GET /api/health` 的 `deepseek` 字段会分别报告配置、网络连通和鉴权状态。

```powershell
# 先用较小阶段检查配置和结构化输出
python scripts/run_llm_pipeline.py events

# 中断后续跑同一快照
python scripts/run_llm_pipeline.py all --run-id <run_id> --resume
```

记忆抽取与巩固使用项目原有的 DeepSeek JSON 客户端。Coordinator 的工具循环通过 `langchain-openai` 连接 OpenAI-compatible DeepSeek 接口。没有有效模型配置或模型临时不可达时，只读 Agent 路径会使用确定性工具编排和 Composer 回退，不让问答接口直接返回 500；需要生成新记忆的流水线仍要求 DeepSeek 可用。

完整 30 天流水线会产生较多模型调用和费用。无需 API 的规则基线仅用于科研对照：

```powershell
python scripts/run_baseline_pipeline.py
```

规则基线只写 JSONL，不会作为 LLM 主流程失败后的静默替代品。

## 12. 常用脚本

| 脚本 | 用途 | 示例 |
|---|---|---|
| `generate_demo_data.py` | 重建合成居民、观察与评估标签 | `python scripts/generate_demo_data.py` |
| `run_llm_pipeline.py` | 运行 Event、Fact、Trend、Follow-up 主流程 | `python scripts/run_llm_pipeline.py all` |
| `run_baseline_pipeline.py` | 生成无需 API 的规则对照快照 | `python scripts/run_baseline_pipeline.py` |
| `demo_query.py` | 从 CLI 调用 CareCoordinator | `python scripts/demo_query.py "问题" --json` |
| `demo_web.py` | 启动 Web UI 和 Agent API | `python scripts/demo_web.py` |
| `demo_interactive.py` | 交互录入 Observation 并观察记忆变化 | `python scripts/demo_interactive.py` |
| `review_facts.py` | 列出、确认、驳回或取代 Fact | `python scripts/review_facts.py list` |
| `browse_db.py` | 启动只读数据库看板 | `python scripts/browse_db.py` |
| `backfill_daily_summaries.py` | 为旧 DailyState 回填摘要 | `python scripts/backfill_daily_summaries.py` |
| `export_excel.py` | 导出 generated 或 derived 快照 | `python scripts/export_excel.py run data/derived/<run_id>` |

`demo_web.py` 会在 `http://127.0.0.1:8765/dashboard/` 同时提供只读数据后台，并自动读取当前演示会话的 SQLite 副本。演示页的手机框外提供“演示界面 / 数据后台”切换器，App 内部 UI 不变。后台包含概览、证据簇、关系图、日信号、Prompt 和业务表浏览。

如需只查看主数据库，仍可独立运行 `python scripts/browse_db.py`；该模式默认使用 `http://127.0.0.1:8766`。

## 13. 代码导航

```text
src/carememory/
├─ agent/
│  ├─ graph.py              # CareCoordinator 外层 LangGraph
│  ├─ tool_agent.py         # 受限 LangChain 工具循环与调用包装
│  ├─ tools.py              # 结构化查询、混合 RAG、写工具
│  ├─ answer_composer.py    # 声明级答案与引用校验
│  ├─ policy.py             # 写操作策略
│  ├─ repository.py         # Run / Tool / Approval 审计
│  ├─ runtime.py            # 运行、恢复和事件输出
│  └─ types.py              # Coordinator 状态与请求类型
├─ web_app.py               # 统一 Agent Run API
├─ retrieval_router.py      # 意图、范围、工具白名单与预算计划
├─ medical_safety.py        # 共享医疗安全 Guard
├─ llm_extractor.py         # Event 候选抽取
├─ llm_memory.py            # Fact / Trend / Follow-up 候选生成
├─ llm_pipeline.py          # 长期记忆流水线编排
├─ store.py                 # 业务库与领域持久化约束
└─ sql/schema.sql           # 业务记忆与 Agent 审计表结构
```

## 14. 测试

```powershell
python -m unittest discover -s tests
```

测试覆盖重点包括：

- 统一 Run API 的同步、SSE、澄清、审批与恢复；
- 居民范围、`as_of`、状态和工具预算限制；
- 结构化过滤先于关键词/向量排序；
- 伪造引用、跨居民引用、未来证据和候选事实误述；
- 医疗安全修复与写操作阻断；
- Follow-up 的审批、幂等和持久化核验；
- Event、Fact、DailyState、Trend 的既有领域门控。

修改 Agent 流程时，应同时验证两个边界：Agent 是否只能通过受控工具取得证据，以及底层 Validator 是否仍是业务规则的唯一权威实现。
