# PlantCog 接口文档

版本：当前仓库 `main`（导出契约 `contract_version: "0.4"`）  
更新日期：2026-10-13  
仓库：https://github.com/ChengwenE/plantcog  
Base URL：`http://127.0.0.1:8787`（部署后换成服务器地址）

前端只调本服务。密钥、模型、讯飞、Supabase 都在服务端。其他模块**不要改 PlantCog 内部流程**，只拉确认后的出口。

---

## 1. 约定

| 项 | 值 |
|--|--|
| 前缀 | `/api/v1/garden` |
| 编码 | JSON，UTF-8；时间用 ISO 8601，东八区 `+08:00` |
| CORS | 允许 `GET, POST, PATCH, OPTIONS`，`Content-Type` |
| 鉴权 | 当前无 token；演示环境默认开放 |
| 错误 | `{ "error": "..." }`，可选 `code` `message` `detail` |
| 模块标记 | 下游对象一律带 `"module": "plantcog"` |

演示身份（种子数据）：

| 字段 | 值 |
|--|--|
| `resident_id` / `elder_id` | `9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`（王奶奶） |
| `caregiver_id` | `2e11a5d0-7f3d-48a2-9f55-1ca1f1c6a003` |
| `plant_id` | `P-MINT-01`（薄荷） |
| 种子活动 | `GA-20260819-007` |

新会话 ID 形如 `GA_20261013_008`。

### 确认门

AI 输出都是候选。只有护工点确认后，任务、交接、本次参与情况才会进入正式出口。未确认内容**不得**写入健康计划或交接正式记录。

单次 `support_level` **不是认知诊断**，也不做跨次对比。

### 五段活动与支持等级

环节：`observe` 观察 · `recall` 回忆 · `sense` 感知 · `decide` 决定 · `predict` 预测。

护工在每一段选一档（写入 event 的 `payload.support_level`）：

| `support_level` | `support_code` | `label_cn` |
|--|--|--|
| `2` | `independent` | 独立完成 |
| `1` | `guided` | 引导后完成 |
| `0` | `assisted_or_incomplete` | 需要较多协助 / 未完成 |

不要和旧字段 `support_level_used`（脚手架 0–3）混用。出口里只用上面这三档。

---

## 2. 其他模块只读这个

其他组联调优先读这一条。每确认一次活动，这里会多出对应任务、交接和本次参与情况。

```
GET /api/v1/garden/integration/export
```

```json
{
  "module": "plantcog",
  "contract_version": "0.4",
  "generated_at": "2026-10-13T12:23:51.965Z",
  "routing_notes": [
    "护工确认后，本次参与情况进入健康计划（record_type=session_support）",
    "未确认的 AI 推断不进入正式记录",
    "不是认知诊断；健康计划按本次所需支持更新即可",
    "本版不输出跨次模式",
    "园艺模块第一阶段不自动进入家属总结"
  ],
  "to_caregiver_work_schedule": [],
  "to_handover_report": [],
  "to_care_plan_co_creation": []
}
```

| 字段 | 给谁 | 何时有数据 |
|--|--|--|
| `to_caregiver_work_schedule` | 护工每日任务 | 护工确认后自动生成 |
| `to_handover_report` | 交接 | 同上 |
| `to_care_plan_co_creation` | 健康计划 | 本次 `session_support` |

目前没有 webhook。对方可轮询本接口。没有按 `resident_id` 过滤：演示只有王奶奶。

### 2.1 护工任务

```json
{
  "task_id": "TASK_GA-20260819-007",
  "title": "陪王奶奶复看薄荷",
  "due_time": "2026-08-21T15:00:00+08:00",
  "assignee_role_or_id": "2e11a5d0-7f3d-48a2-9f55-1ca1f1c6a003",
  "support_needed": "准备本次薄荷照片，从标记处接着看",
  "opening_prompt": "上次你觉得这片新叶还会再展开一点，我们今天一起看看结果怎么样。",
  "source_activity_id": "GA-20260819-007",
  "resident_id": "9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21",
  "plant_id": "P-MINT-01",
  "module": "plantcog"
}
```

用 `due_time` 当天待办，用 `opening_prompt` 开场。延期复看日会同步改对应任务的 `due_time`。任务完成/取消**不会**回写 PlantCog。

### 2.2 交接

```json
{
  "participation_summary": "长者主动参与植物观察和实际照料；通过触摸土壤作出浇水选择。",
  "interaction_summary": "观察 · 开放提问；回忆 · 聚焦提示；感知 · 开放提问；决定 · 选项支持",
  "completed_action": "浇水动作已完成",
  "next_step": "新叶是否继续展开",
  "source_activity_id": "GA-20260819-007",
  "resident_id": "9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21",
  "plant_id": "P-MINT-01",
  "family_output": false,
  "module": "plantcog"
}
```

`family_output` 恒为 `false`。交接组可再编辑后再进正式交班。

### 2.3 本次参与情况（健康计划）

护工确认后自动进入 `to_care_plan_co_creation`。本版只有 `record_type: "session_support"`：这一次五个环节各需要多少支持，可直接更新计划。不做跨次模式。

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
    { "block": "observe", "support_level": 2, "support_code": "independent", "label_cn": "独立完成" },
    { "block": "recall", "support_level": 1, "support_code": "guided", "label_cn": "引导后完成" },
    { "block": "sense", "support_level": 2, "support_code": "independent", "label_cn": "独立完成" },
    { "block": "decide", "support_level": 1, "support_code": "guided", "label_cn": "引导后完成" },
    { "block": "predict", "support_level": 2, "support_code": "independent", "label_cn": "独立完成" }
  ],
  "human_confirmed": true,
  "note": "本次园艺活动所需支持，供健康计划直接更新；不是认知诊断",
  "module": "plantcog"
}
```

---

## 3. 按次下游

```
GET /api/v1/garden/sessions/:sessionId/downstream
```

```json
{
  "session_id": "GA-20260819-007",
  "confirmed": true,
  "hook": { "hook_id": "HOOK-20260819", "revisit_at": "2026-08-21T15:00:00+08:00" },
  "task": { "task_id": "TASK_GA-20260819-007" },
  "handover": { "source_activity_id": "GA-20260819-007" }
}
```

未确认时 `confirmed` 为 `false`，`task` / `handover` 为 `null`。

---

## 4. PlantCog 内部流程接口

下面这些给本模块前端用。其他组一般不需要调。

### 4.1 健康检查

```
GET /api/v1/garden/meta/health
```

```json
{
  "ok": true,
  "module": "garden_care",
  "version": "0.2",
  "ai_provider": "openai_compatible",
  "ai_model": "gpt-5.6-sol",
  "xfyun_iat_configured": true,
  "supabase_configured": true,
  "integration_export": "/api/v1/garden/integration/export"
}
```

`version` 是服务标签；对外契约看导出里的 `contract_version`。

### 4.2 植物

```
GET /api/v1/garden/plants/:plantId
GET /api/v1/garden/plants/:plantId/sessions
GET /api/v1/garden/plants/:plantId/album
GET /api/v1/garden/plants/:plantId/next-hook
PATCH /api/v1/garden/plants/:plantId/next-hook
```

`GET plants/:plantId` 返回植物、下次复看 `next_hook`、最近一次已完成会话摘要。

相册按日各取一张最新照片：

```json
{ "plant_id": "P-MINT-01", "days": [{ "date": "2026-08-19", "photos": [{ "photo_id": "PHOTO-20260819-001", "url": "/seed-media/PHOTO-20260819-001.png" }] }] }
```

延期复看：

```json
PATCH /api/v1/garden/plants/P-MINT-01/next-hook
{ "revisit_at": "2026-10-20T15:00:00+08:00" }
```

- `revisit_at` 必填，必须是**未来**时间，否则 `400`  
- 成功同时改 hook 和对应任务的 `due_time`  
- 找不到 hook 时 `404`

### 4.3 会话

```
POST /api/v1/garden/sessions
GET  /api/v1/garden/sessions/:sessionId
POST /api/v1/garden/sessions/:sessionId/activity-plan
POST /api/v1/garden/sessions/:sessionId/events
POST /api/v1/garden/sessions/:sessionId/scaffold
POST /api/v1/garden/sessions/:sessionId/complete
```

创建：

```json
POST /api/v1/garden/sessions
{ "plant_id": "P-MINT-01", "elder_id": "9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21", "caregiver_id": "2e11a5d0-7f3d-48a2-9f55-1ca1f1c6a003" }
```

`201`：`{ "session_id", "status": "in_progress", "session" }`。`elder_id` / `caregiver_id` 可省略，默认跟植物走。

状态：`in_progress` → `awaiting_review`（complete）→ `confirmed`（护工确认）。

生成活动计划（拍照对比后调用，会按养护分析冻结五段提示）：

```json
POST /api/v1/garden/sessions/:sessionId/activity-plan
{ "constraints": { "max_blocks": 5, "duration_minutes": 15 } }
```

记录一段活动（仅 `in_progress`，否则 `409`）：

```json
POST /api/v1/garden/sessions/:sessionId/events
{
  "block": "observe",
  "event_type": "response",
  "payload": {
    "response": "这片叶子好像打开了一点。",
    "response_text": "这片叶子好像打开了一点。",
    "support_level": 2
  }
}
```

`201`：`{ "ok": true, "event": { "event_id", "block", "event_type", "at", "payload" } }`。

`decide` 段可再带 `choice`、`care_action`、`care_date`。`support_level` 必须是 `0 | 1 | 2`，结束会话时据此汇总参与情况。

结束活动、生成复核草稿：

```
POST /api/v1/garden/sessions/:sessionId/complete
```

返回 `{ session_id, status: "awaiting_review", review }`。`review.participation` 此时是草稿：`human_confirmed: false`。

`POST .../scaffold` 仍可用，返回提示建议；当前界面不再走这条路径。

### 4.4 照片

```
POST /api/v1/garden/photos          multipart，字段 file（必填，≤8MB）
GET  /api/v1/garden/photos/:photoId
静态  /uploads/:filename
静态  /seed-media/:filename
```

表单可选：`plant_id` `activity_id` `purpose`（`now` / `before`）`captured_at`。带 `activity_id` 时会把该会话的 `current_photo_id` 设成这张。`201` 含 `photo_id` 和 `url`。

### 4.5 AI 与观察确认

```
POST /api/v1/garden/ai/compare-photos
POST /api/v1/garden/ai/identify-plant
POST /api/v1/garden/observations/:candidateId/confirm
```

对比：

```json
{
  "plant_id": "P-MINT-01",
  "previous_photo_id": "PHOTO-20260816-001",
  "current_photo_id": "PHOTO-20260819-001",
  "session_id": "GA_20261013_008"
}
```

成功会写入 `care_assessment`、活动计划草稿。失败 `503`，带 `fallback: "manual_compare"`，活动可继续人工对比。结果是候选，须再确认。

确认观察：

```json
POST /api/v1/garden/observations/:candidateId/confirm
{ "session_id": "GA_20261013_008", "edited_text": "新叶比上次展开", "confirmed_by": "caregiver" }
```

### 4.6 护工确认

```
GET  /api/v1/garden/sessions/:sessionId/review
POST /api/v1/garden/sessions/:sessionId/review/confirm
POST /api/v1/garden/sessions/:sessionId/next-hook
```

确认（这一步才会写出任务、交接、下次接续、本次参与情况）：

```json
POST /api/v1/garden/sessions/:sessionId/review/confirm
{
  "edited_summary": "长者主动参与植物观察和实际照料。",
  "confirmed_fact_ids": ["FACT_1"],
  "rejected_candidate_ids": [],
  "confirmed_by": "2e11a5d0-7f3d-48a2-9f55-1ca1f1c6a003",
  "revisit_at": "2026-10-20T15:00:00+08:00",
  "revisit_target": "新叶是否继续展开",
  "opening_prompt": "上次你觉得这片新叶还会再展开一点，我们今天一起看看结果怎么样。",
  "previous_prediction": "应该会再展开一点"
}
```

返回 `review`（`status: "confirmed"`，`participation.human_confirmed: true`）以及 `hook` `task` `handover`。

`POST .../next-hook` 可单独保存复看钩子；确认接口里也会写一份。

### 4.7 再生成任务 / 交接

```
POST /api/v1/garden/sessions/:sessionId/route/task
POST /api/v1/garden/sessions/:sessionId/route/handover
```

未确认会 `409` `{ "error": "human confirmation required before routing" }`。已确认则幂等返回已有对象（不会重复造一条）。

### 4.8 语音听写

```
POST /api/v1/garden/speech/iat
{ "audio_base64": "<16kHz 16bit mono PCM 的 base64>" }
```

成功：`{ "text", "sid", "provider": "xfyun_iat" }`。未配讯飞 `503` `XFYUN_CREDENTIALS_MISSING`。过短 `400`。前端在未配置时会降级到浏览器识别。

---

## 5. 一次完整活动怎么打接口

```text
GET  /plants/P-MINT-01
POST /sessions
POST /photos                         multipart，绑 activity_id
POST /ai/compare-photos
POST /observations/:id/confirm       可选
POST /sessions/:id/activity-plan
POST /sessions/:id/events            ×5（每段带 support_level 0|1|2）
POST /sessions/:id/complete
POST /sessions/:id/review/confirm    ← 从此刻起下游才有数据
GET  /integration/export             其他模块来拉
```

超期复看改期：`PATCH /plants/:plantId/next-hook`。

---

## 6. 状态码

| 码 | 何时 |
|--|--|
| 200 / 201 | 成功 |
| 400 | 缺字段、时间非法、音频过短、照片 ID 不存在 |
| 404 | 植物 / 会话 / 照片 / hook / 候选不存在 |
| 409 | 会话不在进行中；未确认就 route |
| 503 | AI / 讯飞失败或未配置 |

没有分页、过滤、鉴权。导出是全量数组。

---

## 7. 给各模块怎么接

| 模块 | 读什么 | 注意 |
|--|--|--|
| 护工任务 | `to_caregiver_work_schedule` | `due_time` + `opening_prompt` |
| 交接 | `to_handover_report` | 可再编辑；不要当家属总结 |
| 健康计划 | `to_care_plan_co_creation` | `session_support` 更新本次所需支持，不是诊断。本版没有跨次模式 |
| CareMemory | 确认后的 `participation_summary` | 本模块不写护工长笔记 |

更短的联调说明见 `docs/INTEGRATION.md`。交付背景见 `docs/HANDOFF.md`。
