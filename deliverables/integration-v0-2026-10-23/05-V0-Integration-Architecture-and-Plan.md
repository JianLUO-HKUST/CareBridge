# CareBridge V0 Integration Architecture + Repository Integration Plan

版本：V0 proposal，2026-10-23。依据三个已取得源码的固定提交和本地合成数据验证；Rhythm按用户指示预留。**这是整合方案，尚未实施统一平台或打通跨仓库真实闭环。**

## 决策依据

保留三个已有服务与UI，新增你的“主平台 + 护理入口 + 接口适配层”。先用PlantCog跑一条有确认、有证据、能回写的闭环，再接节奏训练。CareMemory承担长期记忆层；Health Plan保留计划生成/审批；PlantCog保留活动流程。

当前不能直接拼页面或只统一字段名就说完成整合：身份不是同一份名册，园艺输入版本不匹配，CareMemory Web写的是演示副本，护理AI确认入口还缺一阶段。

| 维度 | CareMemory | Health Plan | PlantCog |
|---|---|---|---|
| 运行 | Python/Flask，8765 | Node原生HTTP，4173 | Node/Express，8787 |
| UI | 原生Web | 原生Web | 原生Web |
| 主数据 | SQLite + 运行快照 | JSON按日账本 | JSON + 可选Supabase |
| 居民身份 | resident_id UUID | id/residentId整数，部分有sourceResidentId | 内部elder_id，出口resident_id UUID |
| 人工确认 | Facts与Agent写提案；笔记入口非完整两阶段 | UI草案审批+整日保存 | 活动确认后导出 |
| 对外活动接口 | 没有通用结构化结果导入 | 没有设备/活动派发API | 0.4单次session_support全量导出 |
| 现状 | 长期记忆原型 | 独立计划原型 | 独立活动原型 |

详见三份审计中的源码链接；其中“没有某API”指本次固定提交的已审路由，不排除队友未推送的代码。

## 目标架构

```mermaid
flowchart LR
  Worker[护理人员] --> Portal[CareBridge主平台]
  Portal --> Draft[护理记录草案与确认]
  Portal --> BFF[平台后端/适配层]
  Draft --> BFF
  BFF --> IDs[老人ID映射与来源账本]
  BFF --> CM[CareMemory长期记忆服务]
  CM --> HP[HealthPlanAdapter与计划生成]
  HP --> Review[护工审核计划]
  Review --> Activity[PlantCog活动入口]
  Activity --> Confirm[PlantCog护工确认]
  Confirm --> GA[PlantCogAdapter]
  GA --> Result[ActivityResult与同步队列]
  Result --> CM
  CM --> HP
  Review -.预留.-> RH[Rhythm Hand Heal]
  RH -.TrainingResult/待接入.-> Result
```

图中HP→Review→Activity是拟议主平台业务链，不代表现有Health Plan后端已具备派发能力。图中模块间直接箭头均由平台适配服务协调，不让浏览器自行拼接跨源状态。

## 数据所有权

| 数据 | V0权威来源 | 平台保存内容 |
|---|---|---|
| resident_id与跨模块映射 | 统一名册/明确的演示场景 | 统一UUID、各模块local_id、映射确认者/时间/来源 |
| 确认后的护理记录 | 平台原始记录账本 | 原文、附件引用、结构化草案、确认版本、操作者 |
| 长期事实/事件/趋势/证据 | CareMemory | 来源ID、投影缓存和同步状态 |
| 计划草案/版本/任务 | Health Plan | plan/task外部映射、审核引用、活动派发关联 |
| 园艺活动/照片/五段记录 | PlantCog | 确认后的原始导出、规范化活动摘要与关联 |
| 训练原始指标 | 未来Rhythm模块 | 结果版本、单位、来源与护工确认 |
| 投递与失败状态 | 平台适配层 | inbox/outbox、幂等键、目标ack、尝试次数、错误 |

V0不把所有模块改成同一数据库。CareMemory是共享长期照护记忆层，不承担替代所有模块的照片、计划版本和训练指标数据库。正式档案原文的归档入口与记忆加工状态要分别展示。

## 先解决居民身份

已证实的冲突：

| 模块 | 演示人物 | 本地ID |
|---|---|---|
| CareMemory源码造数 | 王秀兰 / 王奶奶 | 956cb40b-f537-52ea-afbf-78ecd114a1d8 |
| Health Plan基础档案 | 王桂芳 / 王奶奶 | 1001，sourceResidentId=9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21 |
| PlantCog seed | 王奶奶，仅称呼 | elder_id=9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21 |

不自动合并这两位老人。首个闭环必须明确选择一个**合成测试居民**，在隔离联调数据集中为三个模块设置一致身份；保留原仓库默认fixture。名册映射记录必须有namespace、local_id、canonical_resident_id、confirmed_by、confirmed_at、mapping_version。未知/冲突映射阻止写入，不能按姓名兜底。

院内多老人/多机构身份扩展可加入facility_id，但不是现有API字段；不可伪称已支持多租户。

## 拟议公共对象

统一边界用snake_case。模块内部继续保留原字段，适配器集中转换。

```json
{
  "schema_version": "0.1",
  "record_id": "<平台UUID>",
  "resident_id": "<已映射UUID>",
  "source": {
    "module": "plantcog",
    "record_type": "session_support",
    "record_id": "<原活动ID>",
    "contract_version": "0.4"
  },
  "occurred_at": "<实际发生时间，带时区>",
  "recorded_at": "<平台接收时间，带时区>",
  "confirmation": {
    "status": "confirmed",
    "confirmed_by": "<来自可信确认记录>",
    "confirmed_at": "<确认时间>"
  },
  "evidence_refs": [],
  "raw_payload_ref": "<原始JSON快照引用>"
}
```

这是拟议外层结构，字段必须真实可得。PlantCog公开出口没有confirmed_by时，查询会话review取得；取得不到则明确“原模块已确认、确认者未知”，不填当前平台护工冒充。occurred_at、confirmed_at、recorded_at分别保留；不以generated_at充当活动时间。Health Plan计划所属plan_date和反馈录入recordedAt分开。

证据引用至少包含source_module/source_record_id/source_version、原文或原始结果引用；不把“AI认为”写成观察事实。结构化数值保留单位、分母和缺失值。保留现有五段等级含义，不强行把园艺支持等级映射为认知评分。

## 每条适配链的落点与缺口

| 链路 | 可复用能力 | 必须补齐的内容 |
|---|---|---|
| 主平台护理输入→CareMemory | 文字识别、MemoryStore、LLMPipeline | 真正的结构化草案预览/确认；明确resident_id/真实时间/操作者/来源键；持久业务库 |
| CareMemory→Health Plan | 老人详情、portrait、facts/trends/证据工具；generate-plan | 有效日期/确认状态过滤；五类careMemory投影与证据对应，不能直接用界面文案作完整契约 |
| Health Plan→PlantCog | 计划草案审核、PlantCog会话创建与约束 | 平台task→session映射；计划中的园艺类型/意图映射；不假定现有HTTP已自动派发 |
| PlantCog→平台结果 | integration/export0.4、session/review/downstream | 按record_type解析；全量拉取去重、确认核验、时间纠错、原始快照 |
| 活动结果→CareMemory | 事件/日记忆/证据链内部能力 | 结构化结果入口和稳定source_ref，不能只拼成长笔记后丢掉来源与指标 |
| CareMemory→下一轮计划 | 现有生成与反馈校验 | 证明使用更新后的记忆版本与来源；再次护工审核 |
| Rhythm→平台 | 暂无源码可复用 | 预留契约与模块状态，源码到位后再做字段映射 |

特别注意：Health Plan的gardenContext当前读取旧pattern.time_range，PlantCog0.4不提供该字段。适配应增加session_support上下文，保留source_activity_id、blocks、确认信息；不能给单次活动捏造长期pattern。

## 最小闭环实施顺序

1. **联调基线**：固定三个commit；各自隔离运行；确定同一合成居民、业务日期与时区；保留原fixture；准备可重置的联调数据库。
2. **持久记忆入口**：明确CareMemory服务固定使用哪个SQLite，取消仅对平台输入生效的演示fork；新增受控的草案预览/确认入口。原始输入允许暂存，但正式结构化记忆只能来自护工确认版本。补齐幂等source_ref与错误恢复。
3. **计划上下文适配**：从CareMemory取as_of下有效且已确认的画像/事实，趋势保留自身状态与证据；生成Health Plan草案，保存source_memory_version/evidence_refs。复用现有审核与已执行保护。
4. **园艺执行**：计划确认后由护工选择园艺入口，创建PlantCog会话，记录task_id↔session_id；传constraints仅限现有支持的max_blocks/duration_minutes等字段，其他内容不强塞给原模块。
5. **结果归档与记忆更新**：拉PlantCog0.4，确认后创建ActivityResult；按来源活动+类型+版本幂等投递CareMemory；核验事件/证据存在，保留数值原件。任务执行与园艺复看任务分别关联，不能将“生成复看任务”计为“已执行复看”。
6. **下一轮计划**：读取新的记忆版本生成下一轮草案，显示本次活动证据，验证计划理由确实引用新结果，并由护工再次确认。
7. **节奏模块接入**：按预留契约补真实仓库审计，映射训练模式、能力配置与指标，复用相同结果确认/投递流程。

原仓库确需的最小变更应单独成小提交：PlantCog时间/状态修复；Health Plan支持session_support和可复用审核行为；CareMemory持久业务服务与两阶段接入。主平台适配代码放在新目录，不把三个UI重写为一个框架。

## 拟议平台目录与接口

```text
apps/carebridge-portal/          你的主平台UI
services/integration-api/       统一API、确认与同步编排
adapters/carememory/            Python记忆服务适配
adapters/health-plan/           计划上下文/草案/状态转换
adapters/plantcog/              0.4出口与活动关联
adapters/rhythm-hand-heal/      预留，未接入状态
contracts/                     跨模块schema与样例
integration-fixtures/          明确合成的共同居民数据
docs/integration/              审计与决策记录
```

以上目录为方案；本轮没有创建这些应用或修改三个仓库。主平台技术栈尚未强制选定：保留HTTP/JSON边界即可，不需要先把所有成员迁移成React或同一后端。

拟议平台API：

| 路径 | 行为 |
|---|---|
| GET /api/v0/residents、/:id/timeline | 统一名册/时间线及来源状态 |
| POST /api/v0/care-record-drafts | 文字/附件引用→待确认结构化草案 |
| POST /api/v0/care-record-drafts/:id/confirmation | 保存确认版本并排队入记忆 |
| POST /api/v0/residents/:id/plan-drafts | 按记忆版本生成计划草案 |
| POST /api/v0/plan-drafts/:id/confirmation | 执行等价现有审核规则、持久化并核验 |
| POST /api/v0/activity-launches | 关联task创建园艺会话 |
| GET /api/v0/activity-results | 确认结果及记忆同步状态 |
| GET /api/v0/sync-deliveries/:id | pending/sent/acknowledged/failed/unknown状态 |
| /api/v0/training/* | 节奏训练预留，详见独立契约 |

**这些均未实现。** 笔记AI预览、语音转写、图片解析、任务派发、结果输入均需有真实后端处理后才能在主平台标为可用。

## 你的平台UI优先级

| 页面 | V0行为 | 数据约束 |
|---|---|---|
| 护理工作台 | 当班任务、待确认、同步失败 | 展示真实source/status |
| 护理记录录入 | 先文字/表单，结构化预览与编辑确认 | 原文不可被AI覆盖；语音/图片后续接实际provider |
| 老人详情 | 画像、事实/趋势、时间线、来源回溯 | 明确日期/确认状态，不用演示常量冒充当天测量 |
| 每日计划 | 生成、审核、执行反馈与历史版本 | 保留已执行记录、反馈约束和revision |
| 活动与训练 | PlantCog进入与结果；Rhythm待接入卡片 | 不生成虚构训练表现 |
| 数据同步详情 | 来源、确认版本、投递ack、重试/核对 | 展示“原文已保存”和“记忆已更新”的区别 |

首轮活动UI可打开原模块独立页面；现有页面有根路径/api和静态路径假设，不能简单挂到/memory或/garden前缀下就当代理完成。若嵌入需明确asset/API前缀、上下文握手和返回导航；首轮只做受控导航与task/session绑定最省改动。

## 幂等、异常与验收

平台inbox对(source_module,source_record_id,record_type,source_version/content_hash)设唯一约束；outbox记录目标、payload版本与ack。同键不同内容返回冲突或建立明确新版本。PlantCog全量导出的generated_at不参与内容hash；hash针对单条业务对象。确认后修改应成为新版本，不覆盖既有正式证据。

CareMemory现有POST /notes没有外部幂等键；请求超时属于unknown而非失败，必须按来源键查回后再重试。需要先补接入能力才能承诺防重；不能只在平台写一个sent标记就宣称跨服务“恰好一次”。

| 验收项 | 必须观察到的证据 |
|---|---|
| 身份 | 同一canonical_resident_id，映射明确且冲突输入被拒 |
| 草案隔离 | 未确认草案不进入正式结构化事件/事实 |
| 记忆持久化 | 重启后可读同一记录与原文来源 |
| 计划审核 | 草案不改执行记录；过期草案/旧revision被拒 |
| 活动确认 | 未确认不导出；已确认有source_activity_id与五段情况 |
| 回写 | 同步ack可回溯到CareMemory事件/证据，而非仅HTTP200 |
| 下一轮 | 计划上下文包含新活动来源/日期；理由可回溯 |
| 防重 | 重复轮询/超时重试不产生重复正式事件 |
| 时间 | 正确offset、真实发生/录入/计划日分离 |
| 模型 | stub/mock与真实provider结果分开验收 |

本轮验证了各模块的若干本地流程及跨契约错误；**尚未达到上表的跨仓库闭环验收**。先通过合成桩验收，再在已配置、可调用的真实模型环境验证相同来源链。真实养老数据、账号权限和多机构部署属于后续明确范围，不能由当前Demo推定已支持。
