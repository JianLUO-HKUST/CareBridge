# CareBridge V0 仓库审计与整合提案

2026-10-23。按你的后续要求，先审计三个有源码的仓库，Rhythm Hand Heal保留模块入口与接口契约。未改三个仓库源码，未合并、推送或开发新的主平台应用。

后续补充：用户已指定团队共享Mock v2.1作为统一演示画像与数据依据。参见[共享数据基准](../../integration-fixtures/shared-mock-v2.1/README.md)与[补充决策](../../docs/integration/shared-mock-baseline.md)。下面的审计仍反映原仓库现状；后续演示采用共享数据，节奏字段优先参考新增的共享Mock schema。

**建议的首条闭环：护理记录确认 → CareMemory → Health Plan草案/审核 → PlantCog → 确认后ActivityResult → CareMemory → 下一轮计划。** 这是待实现方案，目前跨仓库闭环尚未跑通。

## 阅读顺序

1. [V0架构与Repository Integration Plan](05-V0-Integration-Architecture-and-Plan.md)：数据所有权、ID策略、适配点、接口、目录、实施顺序和验收条件。
2. [PlantCog审计](01-PlantCog-审计.md)、[Health Plan审计](02-Health-Plan-审计.md)、[CareMemory审计](03-CareMemory-审计.md)：技术栈、启动、API、输入输出、存储、ID、依赖、LLM和配置。
3. [节奏手愈预留](04-Rhythm-Hand-Heal-预留接口.md)与[OpenAPI契约](rhythm-hand-heal.openapi.json)：平台侧拟议定义，尚未实施。
4. [验证记录](06-验证记录.md)：实测条件、通过项、失败项和限制；[证据目录](evidence/)保存最终日志/结果。

## 关键发现

| 项目 | 结论 | 整合影响 |
|---|---|---|
| 身份 | CareMemory“王奶奶”为王秀兰；Health Plan为王桂芳，ID也不同 | 先选定同一合成居民并确认映射，不能按称呼自动合并 |
| 园艺契约 | PlantCog0.4输出单次session_support，Health Plan仍读旧pattern.time_range | 直接接入已复现报错，需要按record_type适配 |
| 记忆持久化 | CareMemory Web默认操作演示SQLite副本 | 先明确长期唯一业务库及接入方式 |
| 护理确认 | notes/preview只预览身份，notes会直接保存并运行流水线 | 需要真正的AI草案预览/确认入口 |
| 时间 | PlantCog部分新记录时间偏差8小时 | 修正函数并按来源处理历史记录 |
| 节奏训练 | 指定仓库当前为空 | 预留not_connected入口与launch/result/confirmation契约 |

## 验证状态

- Health Plan：8组回归、日期、历史UI桩和两轮本地假网关闭环通过。
- PlantCog：真实本地路由下的mock活动、确认、导出、防重复路由通过；复现时区与跨契约问题。
- CareMemory：离线104项现有测试，96通过、4失败、4错误；详情保留，不标记全部通过。
- 尚未验证真实模型服务、Supabase、养老院实测数据或跨仓库真实闭环。

下一阶段的开发应基于本方案逐条补接口和小范围修复，保留队友已有UI与业务核心。优先完成你的护理入口、统一名册、计划审核展示、活动导航与来源回溯，再扩展语音/图片和节奏训练。
