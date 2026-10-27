# V0 护理录入与确认契约

阶段3，2026-10-23。统一老人UUID沿用共享数据；当前只支持王桂芳。本机JSON接口，不包含账号授权系统。

## 状态与来源

`saved → extracting → draft_ready → confirmed`。提取异常为`extraction_failed`，可重试；未配置模型也保留原文。`draft_ready`可以来自AI、人工或AI后人工修改，分别为`llm / manual / llm_edited`。编辑与重试均有版本控制，已确认版本不可通过本接口改写。

发生时间为含时区ISO时间，入库统一+08:00；created_at/confirmed_at为真实本次时间。as_of按观察发生日过滤，是业务日期视图，不是“当时系统已知信息”的知识截止时间。历史补录在UI明确标为本次演示录入。shared_mock和interactive_synthetic分别展示；不修改共享fixture。

## 接口

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | /api/v0/nursing?as_of=YYYY-MM-DD | 当天本次录入、模型是否配置及可选日期上界 |
| POST | /api/v0/nursing/intakes?as_of=YYYY-MM-DD | 保存原文，按generate_draft选择是否异步请求草稿 |
| GET | /api/v0/nursing/intakes/{observation_id}?as_of=YYYY-MM-DD | 原文、进度、当前草稿、确认回执 |
| POST | /api/v0/nursing/intakes/{id}/extract?as_of=YYYY-MM-DD | 使用当前revision重试提取 |
| POST | /api/v0/nursing/intakes/{id}/draft?as_of=YYYY-MM-DD | 使用当前revision保存编辑过的events候选 |
| POST | /api/v0/nursing/intakes/{id}/confirm?as_of=YYYY-MM-DD | 使用已审核revision事务确认入记忆 |
| GET | /api/v0/memory?as_of=YYYY-MM-DD | 截止业务日的已确认事件、日记忆、原文与确认来源 |

创建字段：resident_id、note（1–5000字）、observed_at、caregiver_label（1–40字）、idempotency_key（客户端UUID）、generate_draft（可选boolean，默认true）。本地记录人由称呼派生UUID，仅用于演示留痕，不等于已认证身份。

草稿字段：revision整数、events数组（0–8项）。每项category为activity/health/sleep/social/mood_signal/care_delivery/context，predicate、value各1–500字，source_excerpt必须是原文连续摘录。事件ID、老人ID、发生时间、来源由服务器拥有，不采用客户端伪造值。沿用原CareMemory的证据/内容边界校验；非法或非有限评分被拒绝。

确认字段：revision整数。至少一个有效要点才可确认。返回记录带confirmation：event_ids、daily_state_ids、revision、confirmed_by、confirmed_at、source_ref。source_ref为`carememory:intake:{UUID}`。

## 幂等、事务与保护

- 创建重试用同一idempotency_key；相同负载返回同一原文ID，不新建。相同key不同负载返回409。
- 版本过期409；人工修改的草稿不能被AI重试覆盖。重复确认同一已确认revision返回原回执。
- BEGIN IMMEDIATE串行化确认；确定性事件UUID、原有evidence_link、日记忆和确认回执同事务写入。任一步失败整体回滚，草稿仍可确认。
- 同一天追加记录更新同一个日记忆，保留当天已确认事件与来源；未确认草稿不会被日记忆读取。
- 原文在原有intakes中；流程状态在v0_nursing；不可变候选版本在v0_nursing_revisions。AI原稿不会因人工修改而丢失。facts/trends不由单次确认直接生成。
- 本机独占锁防止第二实例重置正在提取的草稿；异常退出的extracting在下次启动恢复为失败待重试。
- 写接口只接受限长application/json，并拒绝其他站点Origin。密钥留在进程环境；远端原始错误不返回页面或日志。

## 模型与后续对接

使用锁定仓库的DeepSeekEventExtractor，不使用完整LLMPipeline自动跑未审核原文，也不创建演示fork数据库。模型候选经同一验证器后仅入草稿。正式事件状态human_confirmed，日记忆由原build_daily_states生成。

第四阶段从已确认事件/日记忆读取上下文接入健康计划；本阶段不伪造长期偏好、不自动执行活动、不把共享历史草稿当成实时生成结果。未来活动导入必须保留独立来源类型，不把它当作本接口新护理输入。

2026-10-27补充：主平台已新增多模态采集层，见[multimodal-intake-v0.md](multimodal-intake-v0.md)。本契约中的文字与确认接口继续兼容；多模态提交通过确定性幂等键调用现有护理入口，仍只在人工确认后进入正式事件。护理详情可附带capture来源，日列表仅返回材料摘要。
