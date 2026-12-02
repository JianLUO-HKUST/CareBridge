# PlantCog · 园艺共护

护桥 CareBridge 里的园艺模块原型。界面走前端，**数据一律走本仓库 Express API**（本机 JSON 备份 + 可选 Supabase）。

当前导出契约：`contract_version: "0.4"`  
仓库：https://github.com/ChengwenE/plantcog

## 启动

```bash
npm install
npm run seed   # 可选：重置王奶奶/薄荷种子数据
npm start
```

打开 http://127.0.0.1:8787/

没有 `.env` 时，AI / 讯飞会降级。密钥只放服务端，不要提交进 git。

## 现在这版做什么

选植物 → 拍照 → AI 变化候选（须确认）→ 五段引导（观察 / 回忆 / 感知 / 决定 / 预测）→ 护工确认 → 生成任务、交接、下次开场词。

护工确认后，**本次**五个环节各需要多少支持会进入健康计划出口。不是认知诊断。本版不做跨次模式。

每段支持三档：`2` 独立完成 · `1` 引导后完成 · `0` 需要较多协助 / 未完成。

## 给其他模块

`GET /api/v1/garden/integration/export`

| 字段 | 给谁 |
|--|--|
| `to_caregiver_work_schedule` | 护工任务 |
| `to_handover_report` | 交接 |
| `to_care_plan_co_creation` | 健康计划（本次 `session_support`） |

完整接口见 [`docs/API.md`](docs/API.md)。联调说明见 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)。

演示身份：`resident_id = 9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`（王奶奶），植物 `P-MINT-01`。

## 目录

```text
server/          Express API + AI adapter（密钥只在服务端）
public/js/api/   前端 API client
public/js/app.js 护桥风格 UI
docs/            接口与交付说明
data/db/         本地 JSON 备份
data/uploads/    上传图片
supabase/        建表脚本
```

## Supabase（可选）

没配 `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` 时，只用本机 `store.json`。配了之后会话、照片、复看日期会双写。
