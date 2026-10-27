# 节奏手愈实时结果适配 V0

此契约与 `rhythm-hand-heal.mock-v2.1.schema.json` 分开：Mock历史保持0–1准确率，实时原生结果保持0–100百分数，禁止直接混用。

| API | 请求 | 返回 |
|---|---|---|
| POST `/api/v0/rhythm/runs` | `{request_key:UUID,actor:称呼}` | run_id、统一resident_id、participant_id=CB-1001、display_name、历史初始设置及源日期 |
| GET `/api/v0/rhythm/runs/{id}` | 已生成入口ID | 不含试次的绑定信息 |
| POST `/api/v0/rhythm/runs/{id}/trials` | 原生recordTrial完整JSON，附carebridge_session_id | trial_id、observation_id、stage、formal_memory_written |
| GET `/api/v0/rhythm?as_of=YYYY-MM-DD` | 查看截止日期 | 试次原始JSON、来源、关联护理记录和审核状态 |

试次必须匹配入口及实验代码；phase_code为sync/async-basic/async-advanced；UTC或明确时区起止时间不得早于入口或晚于当前时间；duration_ms大于0且不超过实际起止窗口（允许2秒计时误差）。left/right_hits和total为非负整数，hits不得超过total；left/right/overall_accuracy须为相应轮数算得的四舍五入0–100百分数。avg_timing_bias_ms和async_accuracy允许null，不将缺失变成0。支持completed/stopped/music_ended结束原因。

SQLite新增 `v0_rhythm_runs`、`v0_rhythm_trials`。原始JSON和内容摘要持久保留；相同trial_id相同内容可重试，不同内容409。结果先转为护理draft_ready，原文包含本次实际指标；人工确认仍走 `/api/v0/nursing/intakes/{observation_id}/confirm`，复用版本保护、原文证据校验和事务。通过护理编辑可以调整正式解读，不能覆盖原始摄像头结果。

Health Plan只读取已确认的事件解读。careMemory.training_results提供trial_id、模式、时间、source_ref、evidenceIds和confirmed_observations；未确认试次不进入计划上下文。单次训练结果不自动成为长期认知/上肢评估。暂不建立Health Plan任务ID与训练试次的一一派发/完成关联，避免把自由训练冒充计划任务完成。

静态入口 `/modules/rhythm/` 由主平台提供；保持原生三关和CSV。后端不收摄像头图像、视频或手部关键点，仅接收统计JSON。API同源保护与64KiB提交限制复用主平台，V0仅限本机合成画像演示，不等同生产认证或防作弊系统。
