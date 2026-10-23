# CareBridge V0 审核闭环

本契约适用于组内合成演示数据。入口是主平台计划页；原模块独立工作台内随意创建的会话不自动导入。

统一老人 UUID 为 `9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`，Health Plan 本地整数 ID 为 `1001`。适配由 `v0/care_loop.py` 承担，原仓库保持锁定。写请求沿用同源、本地 HTTP 与 JSON 大小限制。

| 主平台 API | 输入 | 输出 / 约束 |
|---|---|---|
| GET `/api/v0/loop?as_of=日期` | 查看日期 | 当日计划及不晚于查看日期的关联活动 |
| POST `/api/v0/loop/plans?as_of=日期` | `request_key` UUID、`actor` | 202，异步真实模型草稿；同键同请求返回原记录 |
| POST `/api/v0/loop/plans/{id}/edit` | `revision,tasks` | 人工修改，校验真实记忆证据及原模块反馈/时长规则 |
| POST `/api/v0/loop/plans/{id}/approve` | `revision` | 版本与记忆快照一致才写原生 live 日账本；回读版本标记核验 |
| POST `/api/v0/loop/plans/{id}/launch` | `task_id` | 只派发今天已审核的园艺任务；返回稳定关联活动 |
| GET `/api/v0/loop/activities/{id}` | 查看日期 | 原生会话、规则提示、审核草稿及同步回执 |
| POST `/api/v0/loop/activities/{id}/responses` | 五项 `responses[{block,response,support_level}]`，`duration_minutes,completion,condition,activity_limit_minutes,note` | 调原模块事件与完成接口；此时不写正式记忆 |
| POST `/api/v0/loop/activities/{id}/confirm` | `summary,actor` | 原模块人工确认 → 核验0.4导出 → 记忆事务 → 计划反馈 |
| POST `/api/v0/loop/activities/{id}/sync` | 空对象 | 重试核对，不重复创建记忆或反馈 |

所有写请求带 `?as_of=日期`。阶段信息：计划 `generating → draft_ready → approving → approved`，生成失败为 `failed`；活动 `launching → in_progress → capturing → awaiting_review → confirming → confirmed`。同步状态单独区分 `not_confirmed / memory_saved / acknowledged`，避免只写入一端就宣称全成功。

计划包含3–5任务，每项 `evidenceIds` 必须引用本次已确认 CareMemory 事件。至少一个 `module=plantcog` 的1–15分钟任务。已有本次活动时，下一轮园艺任务须引用最新活动事件。`source_version` 对完整记忆投影计算摘要；审核时拒绝过期快照。重生成保留其他老人、已完成任务、反馈及已绑定活动的任务。

实时 PlantCog 使用0.4 `session_support`：2独立、1引导、0较多协助或未完成。这不是历史Mock的0–3提示等级，也不是认知评分或跨次趋势。原始会话、回答、原模块确认人/时间及选中导出记录保存在 `v0_activity_memory.raw_json`，正式记忆只保存单次参与事件；不自动写长期facts/trends。

SQLite新增 `v0_loop_plans`（生成上下文与投递意图）、`v0_loop_activities`（任务/原生会话关联）、`v0_activity_memory`（来源摘要与入库回执）。稳定ID分别用于PlantCog创建/事件重试、CareMemory intake/event、Health Plan feedback。发生未知回执先回读，内容冲突拒绝覆盖。记忆成功但计划反馈失败时显示待同步，可重试；目标账本发生冲突须人工核对或重新生成。

`runtime_adapters.py`只改锁定源码的运行副本：保留证据字段、提供原规则校验入口、适配现有DeepSeek配置；修正PlantCog新记录UTC被误标+08:00、重复创建/完成/确认的行为。不改历史时间，不改队友原始文件。

V0没有账户认证、跨进程分布式事务、长期模式自动归纳或节奏实时训练。模型缺失/失败返回真实错误，不用历史样例冒充生成结果。仅适用于本机合成数据演示。
