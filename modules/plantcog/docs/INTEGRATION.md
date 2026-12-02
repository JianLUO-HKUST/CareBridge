# PlantCog 联调出口

其他模块从这里读「护工确认之后」的数据。未确认内容不会出现在正式出口里。完整接口（含内部流程）见 [`docs/API.md`](./API.md)。

Base URL：`http://127.0.0.1:8787`

## 拉全量

```
GET /api/v1/garden/integration/export
```

返回：

| 字段 | 给谁 | 说明 |
|--|--|--|
| `to_caregiver_work_schedule` | 护工每日任务 | 复看日期、开场词、准备物 |
| `to_handover_report` | 交接 | 今天做了什么、下次从哪接 |
| `to_care_plan_co_creation` | 健康计划 | 护工确认后的**本次**参与情况（`session_support`） |

跨模块身份：`resident_id` 固定为王奶奶 `9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`。

## 字段约定

任务：

```json
{
  "task_id": "TASK_GA-20260819-007",
  "title": "陪王奶奶复看薄荷",
  "due_time": "2026-08-21T15:00:00+08:00",
  "assignee_role_or_id": "caregiver",
  "support_needed": "准备本次薄荷照片，从标记处接着看",
  "opening_prompt": "上次你觉得这片新叶还会再展开一点，我们今天一起看看结果怎么样。",
  "source_activity_id": "GA-20260819-007",
  "resident_id": "9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21",
  "plant_id": "P-MINT-01",
  "module": "plantcog"
}
```

交接：

```json
{
  "participation_summary": "……",
  "interaction_summary": "观察 · 开放提问；……",
  "completed_action": "长者选择：浇一点水",
  "next_step": "新叶是否继续展开",
  "source_activity_id": "GA-20260819-007",
  "family_output": false,
  "module": "plantcog"
}
```

本次参与情况（护工确认后自动进入健康计划）：

```json
{
  "record_type": "session_support",
  "source_activity_id": "GA-20260819-007",
  "resident_id": "9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21",
  "plant_id": "P-MINT-01",
  "confirmed_at": "2026-08-19T15:17:00+08:00",
  "confirmed_summary": "长者主动参与植物观察和实际照料；通过触摸土壤作出浇水选择。",
  "participation_summary": "本次 5 个环节均完成，其中观察、感知和预测可独立完成，回忆和决定在护工引导后完成。",
  "blocks": [
    { "block": "observe", "support_level": 2, "support_code": "independent", "label_cn": "独立完成" }
  ],
  "human_confirmed": true,
  "note": "本次园艺活动所需支持，供健康计划直接更新；不是认知诊断",
  "module": "plantcog"
}
```

`support_level`：`2` 独立完成，`1` 引导后完成，`0` 需要较多协助 / 未完成。

## 规则

1. 护工在 PlantCog 里点确认后，任务、交接、**本次参与情况**都会生成。
2. 健康计划用 `to_care_plan_co_creation` 更新本次所需支持，不要写成认知诊断。
3. 本版不输出跨次模式。
4. 不替代你们的界面；你们订阅这些 JSON 即可。
5. 第一阶段不输出家属总结。
