# CareBridge 整合版界面改造记录

本次改动基于未拆分角色的整合版。正式页面去掉演示日期说明、开发配置说明和模拟同步入口，保留工作日期、原始材料日期、人工确认状态和失败提示。

| 区域 | 落点与行为 |
| --- | --- |
| 工作台、档案与录入 | 共享背景、文字与卡片。保留文字、照片、语音录入和人工核对 |
| CareMemory 与交班 | 已确认观察按日期折叠；交班摘要可打开事件证据 |
| 计划共创 | 平台草稿与审核沿用现有流程，原模块的执行与反馈页使用共享主题 |
| 活动 | 园艺、手愈使用同层级入口，各自显示历史。园艺区区分计划任务和植物档案 |
| PlantCog | 关联任务确认后更新照护记忆与计划反馈。独立养护记录保存到植物档案 |
| Rhythm Hand Heal | 设置、记录及返回平台导航接入主题；保留原训练画布、指标和数据协议 |

## 改动位置

主平台位于 `v0/portal`，入口与路由在 `assets/app.js`，各业务界面沿用 capture、nursing、care-loop、family 和 rhythm 脚本。共享样式见 [设计规范](DESIGN_SYSTEM.md)。`v0/portal_server.py` 为节奏模块 HTML 加载主题，`v0/runtime_adapters.py` 清理计划模块运行副本中的演示页脚。

## 手机对照

以下截图均为 390 × 844 CSS 像素、2 倍像素密度，左侧为改造前，右侧为改造后。同一套隔离测试数据覆盖园艺待办、执行后计划和交班证据。

[工作台](docs/design/home-comparison.webp) · [活动与训练](docs/design/activities-comparison.webp) · [交班](docs/design/handover-comparison.webp) · [计划共创](docs/design/health-plan-comparison.webp) · [园艺](docs/design/plantcog-comparison.webp)

## 验证范围

50 项 Python 回归测试通过。Edge 手机视口检查覆盖底部导航、交班证据弹窗、园艺任务执行和核对、档案与计划反馈成功状态、两个嵌入模块样式以及 320 px 首页宽度。主平台 JavaScript 通过 Node 语法检查。主平台直接提供静态 HTML、CSS 和 JavaScript，无独立转译或类型构建步骤。

本次使用隔离数据与测试模型响应。尚待 iPhone 真机验证摄像头授权、横屏节奏训练、语音和拍照。独立植物档案的活动没有关联计划任务，不能据此标记某项计划已完成。
