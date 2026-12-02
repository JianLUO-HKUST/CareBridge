# CareMemory 技术审计

仓库：shenggeliashui/carememory-mvp，提交 `71886f15f60ca68c23d429c9d08aa208288f65b7`。GitHub连接可读取；审计源码与测试文件按固定提交取得。README声明居民与照护数据为合成演示数据。

## 技术栈与目录

Python>=3.11、Flask>=3,<4、Pydantic>=2,<3、LangGraph>=1,<2、langgraph-checkpoint-sqlite>=2,<4、LangChain>=1,<2、langchain-openai>=1,<2、httpx>=0.27,<1。pyproject使用setuptools和src布局；未发现Python依赖锁。[pyproject.toml](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/pyproject.toml)

```text
src/carememory/web_app.py         Flask交互API
src/carememory/demo_service.py    名册、笔记、画像与交互会话
src/carememory/llm_pipeline.py    事件、事实、趋势和跟进流水线
src/carememory/agent/             Coordinator图、工具、校验、审计、审批
src/carememory/store.py           SQLite存储与schema迁移
src/carememory/sql/schema.sql     业务表和审计表
src/carememory/portrait.py        confirmed Facts + seed画像投影
src/carememory/dashboard/         只读数据看板
src/carememory/deepseek.py         服务端DeepSeek客户端
web/                             原生HTML/JS/CSS
scripts/                         造数、流水线、Web、检索、Excel导出
tests/                           unittest测试
config/deepseek.example.toml      模型配置模板
data/generated/、data/derived/    合成输入与运行快照
```

没有React/Vite前端构建；页面依赖外部Tailwind CDN、Google Fonts，看板还依赖Chart.js与vis-network CDN。Excel脚本用Node + @oai/artifact-tool，但此包没有在Python依赖中声明，仓库也没有对应Node package.json；它是额外导出运行条件。[导出脚本](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/scripts/build_workbooks.mjs#L1)

## 启动与运行边界

```sh
python -m pip install -e .
# 配置DeepSeek后，README给出的演示流程：
python scripts/generate_demo_data.py
python scripts/run_llm_pipeline.py all
python scripts/demo_web.py
# http://127.0.0.1:8765/
# http://127.0.0.1:8765/dashboard/
```

无API时可运行规则对照脚本 `run_baseline_pipeline.py`。Web命令支持 --host/--port/--run-id/--as-of/--config；默认本机8765。Windows若没有IANA时区数据库，需要额外tzdata以支持ZoneInfo("Asia/Shanghai")，pyproject未声明该包。本轮隔离运行环境额外装入tzdata。[启动脚本](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/scripts/demo_web.py)

**Web不是直接写唯一主库。** 会话初始化优先复制 `data/carememory.sqlite` 到 `data/derived/<interactive_run>/carememory.sqlite`；没有活库时从JSON快照建沙箱。Web后续查询和写笔记使用该会话副本。reset会重建会话，不代表把副本写回活库；finish主要更新manifest和关闭Agent runtime。直接把Web API接入主平台后再从活库读，会出现“写成功但另一个入口看不到”。[沙箱创建](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/interactive_demo.py#L325)、[会话初始化](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/demo_service.py#L130)

造数脚本会重建演示名册/数据，不能作为真实护理档案的初始化或日常启动步骤。Excel导出缺依赖也可能影响按README一口气执行造数的体验。

## 业务模型、数据库和ID

业务事实为SQLite；JSON/JSONL和Excel是运行快照/导出，LangGraph独立checkpoint仅用于恢复执行。MemoryStore schema version=7，有少量内置迁移代码。

| 表/实体 | 核心字段与含义 |
|---|---|
| residents | resident_id、full_name、birth_date、room/bed、form_of_address、preferences/usual/care_plan |
| intakes | observation_id、observed_at、caregiver_id、note、synthetic/interactive、resolve_status；原文可涉及多人，无resident_id |
| intake_mentions | observation_id + resident_id、note_slice、source_excerpt、confidence |
| events | memory_id、resident_id、category/predicate/value、occurred_at、摘录、confidence、polarity |
| daily_states / signals | 一人一天summary与维度/极性 |
| fact_clusters / facts | 多日事实证据、有效期、candidate/confirmed/contested等状态 |
| trend_clusters / trends | 多日变化窗口、方向、程度与状态 |
| follow_ups | follow_up_id、resident_id、建议动作、到期日、复核/执行状态 |
| evidence_link | src_kind/src_id/rel/dst_kind/dst_id统一来源链 |
| agent_runs / steps / tool_calls / approval_requests | Agent运行、工具、幂等与审批审计 |

内部SQLite整数id只用于行标识；外部业务主键为UUID。新ID用uuid4，演示/部分派生ID用固定namespace的uuid5。[schema](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/sql/schema.sql)、[ID函数](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/ids.py)

源码演示王奶奶为王秀兰，resident_id=`956cb40b-f537-52ea-afbf-78ecd114a1d8`；与另两模块的 `9b3d...` 并不一致。数据库里实际名册以运行时查询为准，不能由源码演示值替代。

没有证据表明接了外部向量数据库；embeddings.py是进程内字符/词hash指纹与余弦相似度。HashingEmbedder使用Python内置hash，跨进程复现需注意hash seed；不能把它描述成云端Embedding服务。[embeddings](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/embeddings.py)

## 现有API与真实输入输出

以下均为根路径API，dashboard子路由另见下表。[路由定义](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/web_app.py#L105)

| 方法/路径 | 输入 | 输出/限制 |
|---|---|---|
| GET /api/health、/api/status | 无 | run_id/as_of、计数、DeepSeek configured/reachable/authenticated等 |
| GET /api/residents | q/filter | items列表，包含resident_id |
| GET /api/residents/:resident_id | 路径ID | profile/portrait/facts/life_records/life_days/insights/weekly_brief/follow_ups等 |
| GET /api/work-records、/:observation_id | 路径ID | 原文/事件/相关老人、工作记录摘要 |
| POST /api/notes/preview | note | mentions/unresolved/sample_note；只预览身份，不是AI结构化草案 |
| GET /api/notes/sample | 无 | 演示note |
| POST /api/notes | note、可选as_of | 先保存原文；返回observation/mentions/changes/new_event_count/pending_facts/draft/work_record、pipeline_ran |
| GET /api/facts/pending | 无 | 候选/争议长期事实列表 |
| POST /api/facts/:memory_id/review | action=confirm/reject/supersede | ok/message |
| GET /api/follow-ups/today | 无 | 今日跟进列表 |
| POST /api/agent/runs | input、operation、可选resident_id/thread_id/as_of/created_by | 201运行结果；Accept:text/event-stream时SSE |
| GET /api/agent/runs/:run_id | 运行ID | result/approval/steps等运行审计 |
| POST /api/agent/runs/:run_id/decision | approved、decided_by、可选note/revised_title/revised_action | 恢复审批中运行 |
| POST /api/session/finish、/reset | 无 | 完成或重建整个演示会话 |

Agent operation仅answer / handoff / create_follow_up。`resident_id`可缺省，由姓名/称呼解析或返回澄清；as_of由服务默认补齐。审批结构为Pydantic模型，属于特定写任务，不能拿它充当护理笔记的通用确认。[Agent请求模型](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/agent/types.py)

SSE事件包括run_started、planning、tool_call、awaiting_approval或answer_delta/completed/error。answer_delta是在图完成后按48字符分段发送，不能解释为全过程模型实时token流。[runtime](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/agent/runtime.py#L60)

同服务 `/dashboard/api/*` 提供overview、clusters、cluster/:kind/:id、graph、signals、prompts、residents；还可通过 /dashboard/t/:table 查看白名单业务表。它是演示/调试界面，不能作为新平台正式数据契约。[dashboard](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/dashboard/app.py#L303)

## 重要输入与确认差异

1. POST /api/notes 不接受受校验的resident_id/真实observed_at/caregiver_id/source_id字段；主要依赖note中的称呼。构造交互记录时会固定到as_of当日16:30，并使用演示caregiver ID。[build_intake](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/interactive_demo.py#L190)
2. 预览仅本地身份识别；submit_note先保存intake，再在配置可用时抽事件、更新日记忆与反思。某一步失败时原文可能已保存，不能盲重试整个POST。[submit_note](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/demo_service.py#L838)
3. 无模型时也可返回ok=true，同时pipeline_ran=false；这表示原文保存，不是结构化记忆已更新。
4. Facts有confirm/reject/supersede，画像只投影confirmed事实；Agent新建跟进有审批。但“护理AI整理结果先确认再入正式档案”的完整两阶段入口尚未实现。[画像](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/portrait.py#L29)
5. 缺少通用的外部ActivityResult/TrainingResult导入API、外部来源幂等键、附件/音频上传与结构化指标存储契约。现有notes是文字路径，不能当作这些能力已存在。
6. create_app内只有一个session_holder，共享as_of和会话库；没有机构租户、用户会话隔离或认证中间件。

## LLM与环境变量

deepseek.py使用urllib请求 /models（探测）与 /chat/completions（JSON输出、重试/流式）；web_app另外构造ChatOpenAI，Coordinator在LangChain/LangGraph中调受限工具。llm_extractor / llm_memory / llm_pipeline负责结构化记忆，agent目录负责查询与提案，二者都属于后端。[客户端](https://github.com/shenggeliashui/carememory-mvp/blob/71886f15f60ca68c23d429c9d08aa208288f65b7/src/carememory/deepseek.py)

环境变量：DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL、DEEPSEEK_MODEL、DEEPSEEK_REVIEW_MODEL、DEEPSEEK_TIMEOUT_SECONDS、DEEPSEEK_MAX_TOKENS、DEEPSEEK_TRUST_ENV；环境覆盖config/deepseek.local.toml中的[deepseek]配置。额外CAREMEMORY_NODE用于Excel导出。代码默认模型字符串deepseek-v4-flash/review deepseek-v4-pro，未验证供应商可用性。trust_env默认false。

## 验证与最小适配

现有单测在隔离安装依赖、屏蔽外部网络/模型配置的环境执行；完整结果见本交付包的验证记录，存在失败，不能标记全部通过。测试中的模型桩/降级行为不证明真实LLM质量。源码副本的83个初始文本文件已按Git blob SHA核对一致；后续补齐同提交合成JSON和一组运行快照以满足数据依赖。

主平台适配优先复用MemoryStore、证据链、画像投影、既有Agent API；必须先明确一个持久业务库、保留老人UUID映射，并新增有明确resident_id/observed_at/caregiver_id/source_ref/idempotency_key的受控输入。护理草案预览与确认需独立支持，不能给 /api/notes/preview 重新贴标签后宣称满足。
