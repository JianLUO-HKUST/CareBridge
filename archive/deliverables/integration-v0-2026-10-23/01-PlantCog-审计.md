# PlantCog 技术审计

审计日期：2026-10-23（Asia/Shanghai）。仓库：ChengwenE/plantcog，提交 `e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6`，提交日期 2026-10-14。以下区分源码事实、本地验证和整合建议；没有修改仓库源码。

## 定位与实现范围

这是独立运行的园艺活动模块，前端为原生 HTML/CSS/JavaScript，后端为 Express。已实现植物详情、照片上传、相册、照片分析候选、五段活动、活动事件记录、护工复核、下次复看 hook、任务/交接和下游导出。五段为 observe / recall / sense / decide / predict。

**最新正式出口是单次 `session_support`，不输出跨次 Pattern Summary。** 源码虽然仍保留 `publicPattern()`、patterns 集合和旧脚手架辅助函数，但 `buildExport()` 没有把 patterns 导出，不能以遗留函数推断功能已经接通。[当前导出实现](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/integrationExport.js#L144)

## 目录、依赖与启动

```text
server/index.js                HTTP 路由与活动流程
server/aiAdapter.js            AI / mock / 百度适配
server/providers/              模型、百度植物识别、讯飞听写
server/participation.js        本次五段支持情况
server/integrationExport.js    确认后的任务、交接和参与情况
server/store.js                本机 JSON 与可选 Supabase 同步
server/supabaseClient.js       远程记录与照片存储
public/                        独立 UI 和 API client
supabase/schema.sql            Supabase 建表与照片 bucket
docs/API.md, INTEGRATION.md     模块接口说明
Dockerfile, package-lock.json  容器与依赖锁
```

Node.js 要求 >=18；package 0.2.0。依赖：Express ^4.21.2、Multer ^1.4.5-lts.2、uuid ^11.1.0、ws ^8.21.3、@supabase/supabase-js ^2.57.4。有 package-lock.json；Docker 使用 Node 22 Alpine 和 npm ci。[package.json](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/package.json)

```sh
npm install
npm start
# http://127.0.0.1:8787/
```

`npm run dev` 启用 node --watch。`npm run seed` 会重置演示数据，不能用于已有护理数据的正常启动。服务在本地 JSON 不存在时自动 seed。首次联调要明确使用合成演示库。[启动与 seed](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L18)

## 数据存储与身份

本地事实存储是 `data/db/store.json`，上传文件在 `data/uploads`。内存缓存修改后同步写本地 JSON，Supabase 通过队列异步同步；远端失败写日志，不等于事务双写成功。启动时有非空远端数据会拉取并替换本地缓存，离线缓存与远端不是独立可并发编辑的两份主库。[store.js](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/store.js)

Supabase 使用通用表 `garden_records(collection,id,payload jsonb,updated_at)`，主键为 collection + id；照片为 `garden-photos` bucket。没有单独 residents 主表。远端同步会删除本地快照中不存在的记录，多进程同时推全量快照有覆盖风险。[Supabase 实现](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/supabaseClient.js)

内部老人字段为 `elder_id`，对外导出为 `resident_id`；演示 UUID 为 `9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`。植物 ID 如 P-MINT-01；新活动 ID 如 GA_20261023_003。当前接口没有老人名册创建/查询入口，创建会话时从植物继承身份或接受 elder_id。[会话创建](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L211)

## API 清单与真实 Input / Output

前缀 `/api/v1/garden`；接口源码集中在 [server/index.js](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js)。错误一般为 `{error}`，部分 AI/语音失败带 code/fallback。

| 方法 | 相对路径 | 实际用途 |
|---|---|---|
| GET | /meta/health | 服务、AI、讯飞、Supabase 配置状态 |
| GET | /plants/:plantId | 植物、hook 和会话摘要 |
| GET | /plants/:plantId/sessions、/album、/next-hook | 活动列表、相册和接续点 |
| PATCH | /plants/:plantId/next-hook | 修改未来复看时间，同时更新任务 due_time |
| POST | /sessions | 输入 plant_id、可选 elder_id/caregiver_id；201 返回 session_id/status/session |
| GET | /sessions/:sessionId | 会话详情 |
| POST | /sessions/:sessionId/activity-plan | 输入 constraints/available_blocks；返回活动引导计划 |
| POST | /sessions/:sessionId/events | 输入 block/event_type/payload；201 返回 event |
| POST | /sessions/:sessionId/scaffold | 遗留辅助提示接口，当前 UI 不走主路径 |
| POST | /sessions/:sessionId/complete | 生成 awaiting_review 草稿 |
| POST / GET | /photos、/photos/:photoId | multipart file <=8MB 上传；查询照片 |
| POST | /ai/compare-photos、/ai/identify-plant | 图片 ID 输入；输出分析候选或失败降级 |
| POST | /observations/:candidateId/confirm | 确认/编辑观察候选 |
| GET / POST | /sessions/:sessionId/review、/review/confirm | 获取草稿；确认后生成任务、交接、参与情况 |
| POST | /sessions/:sessionId/next-hook | 保存接续信息 |
| POST | /sessions/:sessionId/route/task、/route/handover | 未确认 409；确认后返回已有或新路由对象 |
| GET | /sessions/:sessionId/downstream | 当前会话确认状态及 hook/task/handover |
| GET | /integration/export | contract_version=0.4 的全量下游数组 |
| POST | /speech/iat | 输入 audio_base64（16kHz 16bit mono PCM），返回 text/sid/provider |

导出结构：

```json
{
  "module": "plantcog",
  "contract_version": "0.4",
  "generated_at": "<ISO时间>",
  "to_caregiver_work_schedule": [],
  "to_handover_report": [],
  "to_care_plan_co_creation": [{
    "record_type": "session_support",
    "source_activity_id": "<活动ID>",
    "resident_id": "<UUID>",
    "plant_id": "P-MINT-01",
    "confirmed_at": "<确认时间>",
    "confirmed_summary": "<本次事实>",
    "participation_summary": "<本次支持情况>",
    "blocks": [{"block":"observe","support_level":1,"support_code":"guided","label_cn":"引导后完成"}],
    "human_confirmed": true,
    "module": "plantcog"
  }]
}
```

以上是结构示意，不是该次实测活动内容。`support_level` 为 2 独立、1 引导、0 较多协助或未完成，不得与旧 scaffolding 0–3 的等级混用。下游目前无 webhook、分页、游标、按 resident_id 过滤或任务执行回写。[API 文档](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/docs/API.md)

## LLM、语音与配置

实际模型调用在服务端 `providers/openaiCompatible.js` 的 `chatCompletions()`，走兼容 Chat Completions 接口，支持图像分析与 JSON 修复。provider 由 aiAdapter 分派；mock 结果必须明确标记，不能算作真实模型验证。百度植物识别和讯飞听写分别位于独立 provider；浏览器语音降级依赖浏览器能力。[AI adapter](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/aiAdapter.js)

环境变量按当前代码读取：

| 范围 | 变量 |
|---|---|
| 模型 | AI_PROVIDER、AI_API_BASE_URL、AI_API_KEY、AI_MODEL、AI_VISION_MODEL；兼容 GARDEN_AI_PROVIDER / GARDEN_AI_API_BASE_URL / GARDEN_AI_API_KEY / GARDEN_AI_MODEL / GARDEN_AI_VISION_MODEL |
| 讯飞 | XFYUN_APP_ID、XFYUN_API_KEY、XFYUN_API_SECRET |
| 百度 | BAIDU_API_KEY、BAIDU_SECRET_KEY、BAIDU_BAIKE_NUM |
| 存储 | SUPABASE_URL、SUPABASE_SERVICE_ROLE_KEY |
| 服务与调试 | PORT（默认8787）、GARDEN_RESEED、GARDEN_AI_FAIL |

[环境示例](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/.env.example)中的供应商和模型只是示例，不代表当前真实账号可用性。本轮使用 mock；未验证真实模型、讯飞、百度或 Supabase。

## 验证和已发现的问题

已在 Node 24.19.0、本地隔离依赖下启动 Express；用合成活动跑通五段记录 → complete → confirm → export，验证未确认不导出、未确认 route 返回409、重复路由复用任务 ID。原有 tracked 源码 diff 为空。

已复现：

1. **时间戳错误**：`nowIso()` 把 UTC 的 Z 字样替换为 +08:00，没有转换钟表时间；创建时间相对实际时刻偏移 -28800 秒。[server/index.js:53](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L53)。此类历史数据不能一律自动 +8 小时，因为 seed/人工传入时间未必来自同一函数；需要按来源修正。
2. **跨次衔接状态不一致（静态发现）**：读取最近活动和创建上一会话关联按 status=completed 过滤，新确认流程却写 confirmed；新确认会话可能不会成为下次活动的上一会话。[读取条件](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L84)、[确认写入](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L568)。
3. **事件入参校验不足（静态发现）**：events 路由接收任意 block/payload；collectFromSession 再过滤。缺段/非法等级不能由主平台当成完整量表，`Number(null)` 也可能归成0。[路由](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/index.js#L278)、[汇总](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/participation.js#L25)。
4. task/handover 全量出口直接遍历存储，session_support 另有确认检查。主平台仍应按活动查询确认状态，不能只因一个对象出现在 task 数组就信任任意导入数据。[出口构建](https://github.com/ChengwenE/plantcog/blob/e1fec3a2aabd4d0e23c5d1efc60ffb501b6a6ad6/server/integrationExport.js#L169)。
5. 无鉴权、CORS *、照片公开读取是当前演示实现；主平台适配需要集中身份与代理权限，不能把这些服务直接当正式机构 API。

## 最小接法

保留 PlantCog UI/后端，新增平台侧 PlantCogAdapter：拉取0.4出口 → 校验确认状态和老人映射 → 保留原始JSON → 分别生成 ActivityResult、任务与交接候选 → 幂等写回 CareMemory。导出全量轮询要以 source_activity_id + record_type + 内容版本去重；generated_at 每次变化，不能作为业务版本。第一轮只接单次 session_support；不得伪造跨次模式。
