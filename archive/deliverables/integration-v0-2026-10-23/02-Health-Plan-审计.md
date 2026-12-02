# Health Plan 技术审计

仓库：takuuuuuu/CareBridge。提交 `c894ac6b9a0a45966784658a1feb26b40c8e2133`，2026-10-13。根据代码内容确认这是“颐护计划 Demo”，不能因仓库名 CareBridge 把它当作已整合的五模块主平台。

## 技术栈、目录与启动

原生 HTML/CSS/JavaScript + Node 内置 HTTP 服务，无第三方运行依赖，无 package.json。README 建议 Node >=22；本轮用 Node24.19.0。

```text
index.html / styles.css      页面与样式
app.js                      UI、规则降级、草案审批和反馈
server.js                   HTTP、模型代理、旧账本
daily-store.js              按日账本、revision 与日期规则
care-policy.js              反馈约束与时长限制
mock-data/wang-grandma/     四组文件输入
health-plan-data.json        默认旧账本
health_plan_data.json        另一个已提交数据文件，不是默认 DATA_FILE
scripts/test-*.cjs           已有回归和假网关测试
.env.example                模型与端口示例
```

```sh
node server.js
# http://127.0.0.1:4173
```

直接打开 index.html 可以运行离线演示，使用本地规则生成；它不等于有服务端持久化。服务端读取 .env，默认 HOST=127.0.0.1、PORT=4173。[README](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/README.md)、[启动实现](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/server.js#L1)

## 已实现功能与架构角色

已实现老人列表/档案、计划生成、生成理由、待审核草案、确认替换未执行任务、保留已执行反馈与计划历史、按日记录与历史只读、家属摘要展示/模拟同步、规则降级。前端反馈会更新模块内部的 careMemory/近期观察，并影响下一轮生成。

**这些 careMemory 字段是该模块内部的派生记忆，不是调用外部 CareMemory 仓库的结果。** 当前没有向外部 CareMemory 服务读取/回写的 HTTP 客户端。[前端记忆更新](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/app.js#L479)、[模型输入](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/server.js#L143)

草案确认 `approvePlan()` 在浏览器 app.js 中执行，不存在对应的专用后端审批路由；服务端主要保存整日状态。复用现有 UI 可以保留此流程；如果新主平台自己提供审核界面，需要把这段行为提取到可复用适配服务，并校验 stale fingerprint / revision，不能只调用生成接口就算“计划已确认”。[草案处理](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/app.js#L1372)

## API 与 Input / Output

| 方法/路径 | 输入 | 输出/行为 |
|---|---|---|
| GET /api/health | 无 | ok、aiConfigured、model、baseUrl、timeoutMs；aiConfigured只表示存在Key |
| GET /api/date | 无 | today、serverNow、timeZone、mockDates、recordedDates、legacyAvailable |
| GET /api/day | mode=live/mock/legacy；live/mock需要date | 某日 residents/tasks/feedbacks/planDrafts/planHistory、revision、provenance等 |
| POST /api/day | mode/date；revision及五个数组 | ok/revision/updatedAt；409拒绝过期revision，校验居民、日期、反馈关联和执行保护 |
| GET /api/state | 无 | 旧账本完整状态 |
| POST /api/state | residents/tasks/feedbacks，另有草案/历史 | 保存旧账本；不是按日接口的同等级校验路径 |
| POST /api/generate-plan | resident、careMemory、recentTasks、recentFeedbacks、可选planDate/dateContext | source=ai、model、latencyMs、dailyTasks；失败返回非2xx |
| GET/HEAD 静态 | 白名单资源路径 | UI资源；.env/服务端源码/账本不提供静态下载 |

[真实路由](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/server.js#L308)

模型返回任务需要3–5条，合法 time/type、非空 title/detail/risk/reason，以及 feedbackIds、durationMinutes；类型为状态观察、翻身护理、身体活动、认知训练、情绪陪伴、饮食关注、家属互动。后端校验反馈引用和护工确认的时长上限。离线降级发生在前端，不是 /api/generate-plan 后端自动返回离线任务。[返回校验](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/server.js#L119)、[前端降级](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/app.js#L1401)

## 数据、ID、存储与 Mock

默认旧账本 `health-plan-data.json`；按日保存到 `<DATA_FILE>.days.json`，内含 schemaVersion=1 和以 live:YYYY-MM-DD / mock:YYYY-MM-DD 分组的 days。使用单进程写队列和临时文件rename，带 revision 冲突保护；没有数据库/多进程锁。

居民主键 `resident.id` 为整数，任务/反馈为 `residentId`；王奶奶为1001。其 `sourceResidentId` 来源于 mock 基础档案 UUID：
`9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`。其他内置演示居民不保证有跨模块UUID。task.id、feedback.id也可能是数字；不能直接改成统一UUID而不做映射。[按日存储](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/daily-store.js#L20)

四个数据输入文件固定从王奶奶目录读取：

- 01_core_profile/resident_master.json
- 04_carememory/profiles.json
- 05_health_plan/health_plan_snapshots.json
- 07_garden_care/downstream_interface_exports.json

这是一套文件级场景接入，**没有**实时拉取 PlantCog 或 CareMemory API。当前 gardenContext 只接受 human_confirmed 且具有 time_range 的旧模式；最新PlantCog0.4改为session_support时不兼容。[gardenContext](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/daily-store.js#L68)

王奶奶基础档案 full_name=王桂芳，与 CareMemory 当前源码演示名册的王秀兰不一致。相同称呼不构成同一人证据；即便部分文件共用UUID，也需要团队先明确场景身份。

## LLM 与环境变量

服务端 `callLanguageModel()` 读取 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL，经 /chat/completions 调用兼容服务，不使用 OpenAI SDK。默认模型字符串gpt-4o-mini，仅是代码默认值，未验证账号可调用性。

配置变量：OPENAI_API_KEY、OPENAI_BASE_URL、OPENAI_MODEL、OPENAI_TIMEOUT_MS（默认45000、限制1000–120000）、OPENAI_JSON_MODE（off关闭response_format）、HOST、PORT、HEALTH_PLAN_DATA_FILE。[配置与调用](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/server.js#L9)、[环境示例](https://github.com/takuuuuuu/CareBridge/blob/c894ac6b9a0a45966784658a1feb26b40c8e2133/.env.example)

## 验证结果

以下原有测试通过，均为合成数据/本地假网关：

- test-regressions.cjs：8组回归通过。
- test-dates.cjs：北京时间跨日、Mock日期、持久化、revision和执行保护通过。
- test-history-ui.cjs：DOM桩下历史/日期行为通过。
- test-llm-loop.cjs --daily：生成 → 审批 → 反馈 → 保存重载 → 再生成通过，source=ai来自test-gateway。

Windows沙箱首次限制临时文件rename和回环网络；在允许本机测试的环境重跑后通过。没有真实LLM调用验收，没有浏览器视觉/摄像头验收。tracked源码diff为空。

已通过独立探针复现：用真实 PlantCog0.4确认后出口替换临时园艺输入，Health Plan `gardenContext()` 抛出 `Cannot read properties of undefined (reading 'split')`。这不是模型问题，而是输入契约已变化。

## 最小接法与冲突

平台新增 HealthPlanAdapter，把外部CareMemory有效事实/趋势/证据投影成resident.careMemory与独立evidence_refs；保留当前生成与审核逻辑。不能把所有事实简单压成五段字符串后丢掉证据ID。

园艺按record_type分派：session_support作为单次活动上下文；旧pattern仅在有多次证据且已确认时保留。不要为兼容旧代码给session_support捏造pattern_id/time_range/observation_count。

V0可以复用 /api/generate-plan 和 /api/day，但审批行为、设备/活动派发、结果回写外部CareMemory仍需新增适配。/api/state旧写路径与按日保护不同，主平台只接按日路径，避免绕过保护。模型降级结果保留source=offline及原因。家属“同步”仍为模拟，没有真实消息通道。
