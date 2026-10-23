# 共享Mock基准：整合方案补充决策

日期：2026-10-23。用户明确指定团队共享Wang_Grandma_Mock_Dataset_Final_v2.1作为统一演示数据与画像依据。此前按各仓库独立默认fixture讨论的“选择演示人物”已由此决策替代；仓库审计描述本身仍保留为历史事实。

## 已完成

1. 归档用户Excel与ZIP，按字节保留；安全提取ZIP中的45个文件。
2. 建立integration-fixtures/shared-mock-v2.1，提供统一画像、ID映射、历史场景和各模块输入清单。
3. 完成58项独立一致性检查。两份Excel单元格/公式一致，ZIP自带44项哈希清单全部匹配。
4. 确认Health Plan现有4份Mock JSON与共享包语义一致，避免重复造一套数据。
5. 根据共享数据的6个输入和6个输出，建立节奏训练Mock schema。它补充了此前“字段未知”的预留方案，但仍不证明训练仓库已实现接口。

## 数据决策

- 统一人物：王桂芳；UUID 9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21；Health Plan本地整数1001。
- 数据时期：2026-06-01至2026-08-30，默认历史回放场景2026-08-28。
- 画像主源：source/01_core_profile/resident_master.json；模块只取需要的投影，不能各自重新编辑一份主画像。
- 原始输入、AI草稿、人审状态和长期历史表分开保存；不将源数据ground truth传给生成模型。
- CareMemory中王秀兰原fixture不与共享人物合并。未来使用共享数据创建独立联调库，不覆盖原默认库。

## 仍需适配

| 差异 | 处理 |
|---|---|
| Excel部分时间为UTC数值序列、未格式化 | API和时间线优先JSON/CSV显式时区；原Excel只读 |
| 3次园艺子活动linked_longitudinal_activity_id=null | 保留null与原文说明；不重复计算时长，不补造主活动记录 |
| 共享园艺跨次pattern与最新PlantCog0.4 session_support不同 | 适配器同时识别历史模式/实时单次结果，保留原类型与证据 |
| 两套园艺support_level尺度 | 原样保留，分开标注，不做未经验证的线性换算 |
| 8/23快照描述含8/24未来区间 | 按as_of排除未来上下文，原文留档，不把结局回填成当日已知 |
| Rhythm已有Mock但无运行源码 | 显示历史回放；保留未接入状态，不执行虚构训练 |

## 下一步

此补充决策最初只完成统一数据基准。用户随后已授权按完整V0计划逐步执行，暂停状态解除，进度以[V0执行计划](V0-execution-plan.md)为准。首先让独立CareMemory联调服务读取共享名册与原文，并验证同一UUID、确认状态和重启持久化；再接Health Plan与PlantCog。新版统一平台不再以各仓库默认seed作为数据依据。
