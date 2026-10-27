# 节奏手愈源码审计与V0接入

## 版本与范围

仓库 `YinuoQIN/Rhythm-Hand-Heal` 已有代码；本机Git确认main/HEAD为 `656722206ddba9a3e63ab2646375053b1dca4838`。GitHub连接器本次返回404，本机Git已有读取能力，使用Git取得独立副本并固定提交。52个文件加入锁定清单，源码位于 `tmp/integration-audit-2026-10-27/rhythm-hand-heal/`。未更改或推送队友仓库。

整合分支 `codex/rhythm-v0-integration`，基于 `449b897` 的四模块闭环。此次接入独立训练入口和已确认训练结果反馈；尚未开发Health Plan直接派发/完成节奏任务的关联账本，也不修改多模态录入范围。

## 真实实现审计

| 项目 | 源码事实 |
|---|---|
| 技术栈 | 原生HTML/CSS、浏览器ES Module；无package.json、构建步骤或后端 |
| 启动 | 仓库根目录静态HTTP服务；README写web子目录，但此次仓库根就是Web源码。CareBridge由现有启动器托管 `/modules/rhythm/` |
| 页面 | index首页；同步、初级异步、高级异步、设置、调速、实验登记/CSV页 |
| 训练 | `phase1/2/3.js`；每4拍一轮，拳/掌命中按左右手分别计数；原生音频/视频资产已包含 |
| 摄像头 | `camera/stream.js` 调用getUserMedia，audio=false；`hands.js` 使用MediaPipe Hand Landmarker，GPU失败回退CPU；拳掌几何分类见gesture.js |
| 输入 | 浏览器摄像头手部识别、被试登记、认知/上肢/难度/目标时长、调速 |
| 输出 | `experiment.js::recordTrial`：trial_id、participant_id、模式、UTC起止时间、时长ms、结束原因、左右命中/轮数/准确率、整体/异步准确率、平均时间偏差及设置快照；CSV由本地试次生成 |
| 存储/API | 被试、当前被试、结果、设置、速度存在localStorage；没有HTTP业务API、服务器数据库或统一resident_id |
| LLM/环境变量 | 无LLM调用；无服务端环境变量要求 |
| 外部依赖 | jsDelivr `@mediapipe/tasks-vision@0.10.14/+esm` 及wasm；Google Storage `hand_landmarker/float16/1` 模型；首次识别需联网。摄像头需localhost或HTTPS |
| 难度边界 | 设置按认知/上肢映射初始速度，单次固定；未发现根据当次表现自动调难度。target_duration保存/导出，但未接到训练自动停止逻辑；结束依音乐或手动停止 |
| 指标含义 | 实时准确率0–100百分数；`avgTimingBiasMs`为命中相对本轮首拍的平均绝对延迟，不是有正负的拍点偏差。同步模式异步准确率可为null |

摄像头画面在浏览器本地处理；源码未发现向服务端上传视频/图像的业务逻辑。CareBridge仅接收结果JSON。原生音效playDing为空实现，不能称单独提示音已完成。

## 最小接入实现

1. 一次启动复制锁定源码到 `v0/runtime/modules/rhythm_hand_heal`。`rhythm_adapter.py`只对运行副本加桥接、存储前缀、身份约束和手机布局；原目录不改。
2. 主平台“活动与训练”进入“节奏手愈与结果核对”。UUID身份绑定到本地实验代码 `CB-1001` / 王奶奶。每次入口生成run_id，原生trial保留trial_id，并附入口ID。
3. 初始设置取8月29日共享历史：mild/weak/auto/10分钟；明确属于历史样例，护工需核对，非当天评估。用户修改的设置在同一入口后续页面保留。
4. 原生recordTrial保存后发事件；桥接把结果投递本地API。失败保留本地记录，支持重试和回读；同一ID不同内容拒绝覆盖。老localStorage键不改，CareBridge另用前缀，避免碰其他独立演示。
5. 服务端检查身份、模式、时区、时间窗口、时长、轮数与0–100准确率一致性。原始JSON不可变保存到 `v0_rhythm_trials`；转换为现有护理审核草稿，不提前写正式事件。
6. 复用护理页人工修改/确认流程。确认后形成CareMemory单次活动事件及日记忆；source_ref为 `rhythm:trial:<trial_id>`，可追溯模块原始记录。Health Plan后续生成读取已确认事件和训练来源元数据；不让原始指标覆盖护工修改后的正式解释。
7. 原生横屏画布保留；窄屏摄像头/统计移到画布下方，提示横屏，不将训练画布强行套在竖屏主平台卡片中。视频支持HTTP单段Range。

## 验证结果与边界

- 31项回归通过。新增3项覆盖：待确认不入记忆；确认后来源/计划投影；重复回传与冲突保护；错误身份/准确率单位/轮数/时间；重启持久化；原生recordTrial在隔离环境产生结果和CSV；通过HTTP回传并人工确认。
- 自动测试中的成绩是明确的隔离fixture，不是摄像头实验结果。正式演示数据库保留原34条intakes/5事件，无测试成绩混入。本轮浏览器只创建了训练入口，正式回传试次仍为0。
- 本地浏览器实际打开三种训练入口、同步开始面板、设置与返回平台；显示CB-1001王奶奶及mild/weak/auto/10共享设置，自动解析0.9倍速。原生CSV函数已执行验证；未代替用户导出真实实验数据。
- `/api/v0/modules`显示节奏入口ready、camera_verified=false；视频Range请求返回206和32字节，资源加载代理可用。
- 摄像头预览显示权限被拒绝，未批准权限或模拟摄像头。真人拳掌识别、左右镜像、音乐/摄像同步及不同手机兼容性尚待设备验收；不能声称已实测准确率。
- 当前仍本机单业务进程、无账户权限。电脑localhost能使用摄像头不代表手机访问电脑HTTP地址也可用；手机真机部署需HTTPS，后续单独处理。

备份 `work/rhythm-integration-2026-10-27/pre-rhythm.sqlite`；本地HTTP证据和截图在同目录。全量锁定源码201文件、共享数据45文件核验通过。

## 人工设备验收步骤

启动CareBridge → 活动 → 节奏手愈与结果核对 → 输入护工称呼 → 进入原生模块 → 核对设置 → 允许浏览器摄像头 → 同步训练 → 开始，实际做数轮拳掌 → 手动停止或等音乐结束 → 返回平台核对结果 → 检查起止时间、时长、左右轮数与准确率 → 人工确认 → 查看照护记忆。再验证两个异步模式和CSV导出。拒绝摄像头或识别组件加载失败时，不应产生训练成功记录。

接口见 [rhythm-hand-heal.live-v0.md](../../contracts/rhythm-hand-heal.live-v0.md)。
