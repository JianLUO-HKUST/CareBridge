# 五人模块数据映射（最终版 v2.1）

> 全部核心数据围绕同一位合成长者：**王桂芳（王奶奶）**  
> Canonical resident_id: `9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`  
> Health-plan numeric id: `1001`
> 地域/语言：广东广州；日常粤语优先，普通话可交流；文化偏好以粤曲/经典粤剧选段为主

## 1. Situated UI / 数据入口模块
- `03_situated_ui_intake/raw_multimodal_intakes.jsonl`：文本、语音转写、纸表照片描述等原始输入
- `03_situated_ui_intake/ai_structured_drafts.jsonl`：AI抽取草稿、置信度、人审编辑与确认
- `03_situated_ui_intake/night_reposition_form_schema.json`：夜间翻身纸表目标结构
- `02_longitudinal/*`：最终长期结构化健康/照护/活动数据
- `02_longitudinal/unified_event_log.jsonl`：五个模块可共同消费的统一事件流

## 2. CareMemory
- `04_carememory/profiles.json`
- `04_carememory/observations.jsonl`
- `04_carememory/ground_truth.json`

`observations.jsonl` 故意不含 resident_id，按契约从原文中的“王奶奶/王桂芳”完成指认。

## 3. 健康计划模块
- `05_health_plan/health_plan_2026-08-18.json`：稳定期
- `05_health_plan/health_plan_2026-08-23.json`：低谷期
- `05_health_plan/health_plan_2026-08-28.json`：恢复期
- `05_health_plan/health_plan_snapshots.json`：三阶段合并版

恢复期文件额外标明可消费经人工确认的 Garden Care 跨次模式，而不是直接读取单次园艺问答。

## 4. 节奏手愈
- `06_rhythm_hand_heal/rhythm_hand_heal_sessions.json`
- `06_rhythm_hand_heal/rhythm_hand_heal_io_records.jsonl`

保持队友约定的 6 个输入字段与 6 个输出指标。

## 5. Garden Care / Guided Garden Activity
- `07_garden_care/garden_sessions.json`：9次完整活动，含输入、interaction trace、输出
- `07_garden_care/activity_records.jsonl`：经确认活动事实和长者决定
- `07_garden_care/scaffolding_traces.jsonl`：逐活动块提示支持
- `07_garden_care/next_session_hooks.jsonl`：下次复看目标/上次预测/开场提示
- `07_garden_care/short_term_tasks.jsonl`：给护工工作安排
- `07_garden_care/pattern_summaries.json`：跨次模式候选与人工确认
- `07_garden_care/handover_items.jsonl`：院内交接条目
- `07_garden_care/downstream_interface_exports.json`：三个主要下游接口导出

核心链路：**Observe → Recall → Sense → Decide → Act → Predict/Revisit**。AI/护工负责脚手架和整理，但不替王奶奶作园艺决定；单次表现不形成医学/认知诊断。

## 6. 跨模块共享时间线
- 2026-06-18：单次晨间血压偏高，晚间回落；测试单次异常与AI纠错。
- 2026-07-13：夜间04:00记录缺失 + 左髋短时轻微发红；“缺记录 ≠ 未护理”。
- 2026-08-16→19：建立并复看薄荷新叶观察点，形成连续园艺接续。
- 2026-08-20：下雨但完成室内替代活动；天气是情境，不是风险。
- 2026-08-21～24：整体活动/进食/社交下降；8/21园艺复看也缩短并增加提示，但不据此推断诊断。
- 2026-08-27：女儿通话后观察到参与意愿改善，仅保留时间关联。
- 2026-08-28～30：多维指标回升；8/28再次接续园艺观察。

## 7. QA / 分析
`08_analytics_qa/` 包含周趋势、7日滚动趋势、join key 与17条预期断言。
