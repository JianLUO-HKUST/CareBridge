# 第四阶段验收：计划—园艺—记忆闭环

2026-10-23，分支 `codex/v0-data-loop`，基于Kimi界面版本 `1f2808b`。主分支与队友源码未修改。

已完成：已确认护理事件及统一画像 → Health Plan真实AI生成 → 护工修改/审核 → 原生live日账本 → 关联PlantCog会话与五环节回答 → 原模块护工确认 → 0.4导出核验 → CareMemory事件/日记忆 → Health Plan执行反馈 → 引用新事件的下一轮计划。

## 实际浏览器与模型验证

使用共享合成画像（synthetic=true）和演示标记记录，真实模型 `deepseek-flash`，未伪造模型响应。

1. 2026-10-23第一轮计划 `ed1a33e9-6bb2-4c7d-af1e-0607bde90d2b`，5项任务，园艺10分钟，经主平台审核保存。
2. 关联活动 `4c4dda4a-5388-4cee-8a24-c54ef5a6c67f` / 原模块 `GA_20261023_002`。五环节输入全部标注闭环演示，支持等级依次2/1/1/1/0，实际8分钟；并非真实老人实验采集。
3. 主平台人工修改摘要后调用原模块确认。CareMemory事件 `ad6a784a-bc51-5059-b6ed-fa698748e5ac`；Health Plan反馈 `garden-feedback:4c4dda4a-5388-4cee-8a24-c54ef5a6c67f`。同步状态 `acknowledged`，浏览器显示两端均已更新。
4. 第二轮计划 `4523e571-d138-42a3-ad34-d1fa0c809216`，真实AI将园艺缩短至8分钟，以观察及简单选择为主、不追问预测；园艺任务的evidenceIds引用上述新增事件，reason引用护理反馈和参与支持情况。通过浏览器修改名称并保存、审核，原规则校验通过。
5. 记忆页面能打开园艺原文、确认人和实际时间。360/390/430视口检查无横向溢出；保留Kimi医疗蓝、卡片和图标。

证据：[本次同步画面](../../work/phase4/screenshots/confirmed-390.png)、[第二轮计划](../../work/phase4/screenshots/next-plan-390.png)、[实际ID和计数](../../work/phase4/actual-loop-evidence.json)。这些本地证据不纳入Git，最终打包时整理。

## 自动检查

`python -m unittest discover -s v0 -p 'test_*.py' -q`：28项通过。原26项回归保留；新增2项集成测试使用隔离SQLite和真实Node模块，模型输出明确使用测试fixture，不替代上述真实模型验证。

覆盖：未确认活动不可入库、会话/回答/同步重试无重复、反馈中断后显示memory_saved并可恢复、下一轮引用新增记忆、已完成与执行中任务不被新计划移除、过期记忆拒绝审核、无模型配置真实失败且任务为空。

`python v0/manage.py check --json`：149个锁定源码文件及45个共享数据文件核验通过；Python与门户JS语法检查通过。

实际停止并重新启动后，API确认phase=4、闭环连接可用，两轮审核计划、1条反馈、1项已完成任务均保留；原生Health Plan工作台实际显示同一份6项任务账本（1已完成、5待执行）。浏览器检查中发现新园艺按钮的data-task与旧历史详情处理器重名，已改为data-loop-task隔离，避免旧处理器误读空历史快照。

## 数据保留与边界

改动前SQLite一致性备份：`work/phase4/pre-loop/carememory.sqlite`。原33条intakes和3条护理录入保留；本次新增1条园艺intake、1正式事件，当前34条intakes/5事件/2日记忆。facts与trends仍为0，未将单次支持情况说成长期认知结论。

验证完成状态另存 `work/phase4/verified-state/`（SQLite、Health Plan账本、PlantCog会话存储），用于保留本次完整演示记录。

已实现的是主平台派发活动的审核闭环；原生园艺独立演示中新建的其他会话不会自动导入。节奏模块仍为预留入口和共享历史。V0本机单一业务进程、护工称呼不等于身份认证；部署/权限/模型费用与最终迁移包属于后续阶段。

契约见[care-loop-v0.md](../../contracts/care-loop-v0.md)。第五阶段整理汇报体验与演示脚本，第六阶段完成打包迁移与最终验收；不得据此将整个V0标为最终交付完成。
