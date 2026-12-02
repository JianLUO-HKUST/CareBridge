# Rhythm Hand Heal：待接入模块与预留契约

2026-10-23检查原地址 YinuoQIN/Rhythm-Hand-Heal：git ls-remote没有返回refs，clone提示空仓库，工作区为“No commits yet on main”。因此没有可审计的技术栈、目录、API、数据库、配置或模型调用证据。

按用户后续指示，本轮先完成另外三个仓库，节奏训练保留功能入口和接口边界。**本文件与 rhythm-hand-heal.openapi.json 是平台侧拟议契约，不是现有训练仓库API，也不表示训练服务已经可用。**

## 平台入口

老人详情 → 活动与训练 → 节奏手愈。当前模块状态为 not_connected，显示“待接入训练模块”。可以展示模块用途和接入状态；不生成训练分数，不把Mock当作已完成训练，不自动开启摄像头。

接入后入口需要明确：选中老人、关联计划任务、训练设置、训练启动、训练结果、护工确认、回写状态。摄像头识别与训练核心算法仍由队友模块负责，平台只提供身份/任务上下文与结果承接。

## 拟议接口

| 平台侧接口 | 用途 | 未接入状态 |
|---|---|---|
| GET /api/v0/modules/rhythm-hand-heal | available、status、capabilities、reason | available=false，status=not_connected，capabilities=[] |
| POST /api/v0/training/launches | 带resident_id、可选plan/task引用和设置，建立启动上下文 | 503 MODULE_NOT_CONNECTED |
| POST /api/v0/training/results | 外部训练结果先进入待确认区，使用幂等键 | 503 MODULE_NOT_CONNECTED |
| POST /api/v0/training/results/:result_id/confirmation | 护工确认/驳回已有结果 | 尚无服务，契约预留；不承诺可调用 |

正式接入前不存在以上运行路由。本轮交付只定义接口文档。

## 启动上下文示意

```json
{
  "resident_id": "<平台UUID>",
  "plan_id": null,
  "task_id": null,
  "requested_mode": "synchronous",
  "configuration": {}
}
```

requested_mode拟议枚举为synchronous/basic_asynchronous/random_asynchronous，来自用户描述的三类训练。配置项先保留object，不猜测实际系统的认知等级编码、上肢能力枚举、难度或节奏单位。拿到源码后由RhythmAdapter映射，不强迫原项目重命名。

launch_id由平台生成并绑定已确认老人映射。实际启动可返回受控launch URL或嵌入握手，取决于后续源码；不能假设原系统已支持URL参数或postMessage。

## 训练结果示意

```json
{
  "schema_version": "0.1",
  "launch_id": "<平台启动ID>",
  "source_result_id": "<原模块结果ID>",
  "resident_id": "<平台UUID>",
  "started_at": "<带时区ISO>",
  "ended_at": "<带时区ISO>",
  "mode": "synchronous",
  "metrics": {
    "accuracy": null,
    "left_accuracy": null,
    "right_accuracy": null,
    "mean_signed_timing_error_ms": null
  },
  "raw_source_payload": {}
}
```

这些指标是**拟议规范名**，尚未核验原实现。准确率拟用0–1或null，未知值不填0；节奏偏差拟用毫秒并明确正负方向，原模块若只有绝对误差就必须另存，不能假装等价。保留原始payload便于复核。CSV在拿到列名、单位和导出样例前不写解析器。

幂等规则：同source_result_id/来源版本和同内容返回同一result_id；相同键不同内容返回409；结果先pending_review。正式护工确认由平台身份决定，不能采信外部payload自报human_confirmed=true。

确认后投递TrainingResult到CareMemory：数值指标留在结果账本，附确切来源和指标单位；长期事实/能力结论仍经过记忆层的证据和复核机制。单次准确率不自动变成认知等级，也不由平台猜测计划时长。

## 收到源码后补审

检查实际启动方式、摄像头/MediaPipe等依赖、结果触发时机、resident绑定、指标分母与单位、训练中断、重复保存、CSV列、是否只存在浏览器内存/localStorage。然后补完真实字段映射和适配器，增加真实结果回传测试。当前未实现这部分，也未声称完成节奏训练技术审计。


后续状态（2026-10-27）：仓库已有代码并已审计接入。本文件保留最初空仓库时的记录；最新实现及验收限制见[节奏手愈接入验收](../../docs/integration/Rhythm-Hand-Heal-接入验收-2026-10-27.md)。
