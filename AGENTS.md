# AGENTS.md — CareBridge 护桥项目协作与开发指南

本文件为 AI 编程助手与协作者提供 CareBridge 仓库的架构说明、核心规范与开发验证流程。任何对本仓库的实质性修改均应遵循以下规则。

---

## 1. 强制规范（必读）

### 1.1 变更记录必须同步沉淀到 `docs/changes/`
- **每次完成功能新增、交互改版、架构调整或重要修复后，必须同步在 `docs/changes/` 下新增变更文档，并更新 `docs/changes/README.md` 的索引表。**
- 文件命名规则：`YYYY-MM-DD_<序号>.md`（同一天内按 `_1`、`_2`、`_3` 顺延，例如 `2026-12-02_3.md`）。
- 每份变更文档应简明包含：
  1. **修改目标**（背景与需求要点）
  2. **主要变更文件**（按文件路径列出关键改动）
  3. **验证记录**（运行的测试命令、语法检查或页面实测结果）

### 1.2 核心业务与数据边界
- **代码与数据分离**：静态基准数据集放在 `data/datasets/`（受 Git 管理），运行态可变数据放在 `data/runtime/<instance>/`（已被 `.gitignore` 忽略）。禁止在代码中硬编码运行态绝对路径，统一通过 `apps/portal/paths.py` 获取路径。
- **人工确认护栏**：AI 抽取的照护要点、交班摘要草稿和长期候选事实（`candidate`）均属于候选态；只有经护工点击发布/确认后，才写入正式记忆（`events` / `daily_states` / `confirmed facts`）。例外（产品决定）：`fact_type=preference` 的偏好类事实——无论护工在档案页手动编辑，还是 AI 巩固生成——直接生效并进入长者画像的「她喜欢的事」，无需逐条确认；其余类型的长期事实仍保持候选待确认。
- **涉及长者自动识别**：对话式录入无需用户提交前预先指定涉及人，后端优先通过 `resolve_mentions_local` 从记录正文自动解析涉及长者；同时保持对显式非法 `resident_id` 的校验以兼容安全边界与单测。
- **不引入重型前端构建链**：`apps/portal/portal/` 为轻量原生 HTML/CSS/JS 移动端 SPA，修改后无需打包，直接刷新即可生效，修改 JS 后应使用 `node --check` 做语法检查。

### 1.3 以一线护工为中心的产品与交互设计原则（必读）
本产品的核心用户为 **35–55 岁一线护工**，典型使用场景是查房间隙与交接班前 1–2 分钟的单手、碎片化移动端操作。任何前端文案、卡片布局与 AI 回复设计均须遵守：
- **底层机制对用户透明，严禁暴露工程术语**：诸如“多轮对话”“上下文窗口”“意图识别”“BM25”“语义向量”“自动扩窗”“证据溯源”“声明与原始证据”“槽位”等内部实现词汇，严禁出现在页面标题、引导卡片、加载态、徽章或 AI 正文中；统一转化为护工日常听得懂的人话（例如“照护助手”“参考 4 条记录”“正在整理回复…”）。
- **先结论、再提醒、明细按需展开**：AI 回复优先用自然口语在 3 秒内讲清结论；确有具体当班观察/交班提醒时前置高亮，无实质内容时不硬凑空泛套话；参考依据默认折叠为轻量时间线，避免默认摊开形成文字墙。
- **界面克制，示例直接可用**：欢迎页与快捷入口保持简洁，直接给出贴近真实工作的问法或记法示例，不向用户科普“系统有哪些模式、支持几轮互动”等产品内部能力标签。

---

## 2. 项目定位与服务拓扑

CareBridge 护桥是养老照护一体化 Web 平台，串联完整业务闭环：
`护理录入 / 多模态采集 → 护工确认发布 → 照护记忆（CareMemory）→ 健康计划（Health Plan）→ 园艺共护（PlantCog）/ 节奏手愈（Rhythm Hand Heal）→ 结果回写 → 交班待办与家属摘要`

本地启动 `python apps/portal/launch.py` 后默认拉起三个服务：
- **Portal 主门户（Python，默认 `:8760`）**：统一移动端前端、护理录入、多模态采集识别、CareMemory 整合、交班与家属摘要，并代理子模块工作台。
- **Health Plan 健康计划（Node，默认 `:8761`）**：每日照护计划生成与执行反馈。
- **PlantCog 园艺共护（Node，默认 `:8762`）**：园艺活动会话与结果回写。

---

## 3. 代码目录结构说明

```text
CareBridge/
├── AGENTS.md                        # 本协作规范与代码结构说明
├── README.md                        # 项目总览与快速启动指南
├── package.json                     # 统一 Node 依赖清单（服务于 health-plan / plantcog）
├── scripts/                         # Windows 快捷脚本（prepare / start / prepare_multimodal / start_iphone_test）
│
├── apps/
│   └── portal/                      # 主平台核心（Python 后端 + 原生移动端前端 + 配置 + 单测）
│       ├── launch.py                # 统一启动器（同时拉起 8760 / 8761 / 8762）
│       ├── manage.py                # 数据实例准备（prepare）与基座数据导入
│       ├── paths.py                 # 统一路径解析（数据集 / 运行态实例 / 子模块目录）
│       ├── portal_server.py         # HTTP 路由、静态资源托管、API 分发与同源/Origin 校验
│       ├── nursing.py               # 护理记录、AI 要点抽取、交班摘要草稿/发布、CareMemory 巩固与洞察、历史记录
│       ├── capture.py               # 多模态采集草稿、原件 SHA-256 留痕、离线/在线音图识别
│       ├── media_worker.py          # 本机 Whisper + RapidOCR 异步识别工作进程
│       ├── setup_multimodal.py      # 多模态本地识别依赖检查与安装工具
│       ├── care_loop.py             # 计划 → 园艺/活动 → 回写闭环协调
│       ├── rhythm.py                # 节奏手愈训练记录接入
│       ├── handover.py              # 交班清单汇总
│       ├── family.py                # 家属沟通摘要生成
│       ├── phone_gateway.py         # 手机端测试反向代理与网关
│       ├── iphone_test.py           # iPhone 临时 HTTPS 测试启动器
│       ├── release.py               # 发布/打包辅助检查
│       ├── config/                  # 运行配置文件
│       │   ├── app.json             # 默认数据集、实例与端口配置
│       │   ├── modules.json         # 子模块服务定义
│       │   ├── multimodal.json      # 音图上传大小与时长限制
│       │   └── nursing-model.json   # DeepSeek 等模型非密钥配置（密钥走环境变量或本地 toml）
│       ├── portal/                  # 移动端原生前端 SPA
│       │   ├── index.html           # 主页面骨架（含 .topbar、#records-subbar、#app、.bottom-nav）
│       │   └── assets/
│       │       ├── app.js           # 路由分发、全局状态 S、顶部历史横栏、底部导航、通用图标与弹窗
│       │       ├── nursing.js       # 对话式记录主视图（豆包风输入栏、长按说话、AI 摘要卡、历史时间线、详细要点审核）
│       │       ├── capture.js       # 填表式多模态采集与便捷护理卡视图（#compose）
│       │       ├── care-loop.js     # 照护闭环与园艺入口视图
│       │       ├── rhythm.js        # 节奏手愈前端模块
│       │       ├── handover.js      # 交班页面视图
│       │       ├── family.js        # 家属摘要视图
│       │       ├── style.css        # 主样式表（含协作横栏、对话流、豆包风输入栏、历史时间线等）
│       │       ├── theme.css        # 暖色系设计令牌（CSS 变量）
│       │       ├── module-theme.css # 子模块嵌入式样式适配
│       │       └── rhythm-theme.css # 节奏手愈主题样式
│       └── tests/                   # 后端单元测试（test_nursing.py, test_capture.py, test_portal.py 等）
│
├── modules/                         # 四大业务子模块（一等源码）
│   ├── carememory/                  # 照护长期记忆核心（Python：extractor / llm_pipeline / mention_resolver / fact_review / store）
│   ├── health-plan/                 # 健康计划服务与前端（Node）
│   ├── plantcog/                    # 园艺共护服务与前端（Node）
│   └── rhythm-hand-heal/            # 节奏手愈前端训练模块
│
├── data/
│   ├── datasets/                    # 静态基准数据集（受 Git 管理，如 wang-grandma-v2.1）
│   └── runtime/                     # 运行态可变数据（gitignore，按实例隔离，含 carememory.sqlite、日志、上传原件）
│
├── contracts/                       # 跨模块数据契约与 API 边界定义
├── docs/
│   ├── changes/                     # 变更日志目录（YYYY-MM-DD_<序号>.md + README.md 索引）
│   ├── design/                      # 设计规范与 UI 视觉参考
│   ├── integration/                 # 运行/联调/真机测试指南
│   └── archive/                     # 历史阶段归档文档
└── archive/                         # 早期审计与交付物归档
```

---

## 4. 常用开发与验证命令

```sh
# 准备默认运行态数据实例（不覆盖已有记录）
python apps/portal/manage.py prepare

# 启动完整平台（8760 门户 + 8761 健康计划 + 8762 园艺共护）
python apps/portal/launch.py --port 8760 --no-browser

# 运行全套后端单元测试
python -m unittest discover -s apps/portal/tests -t apps/portal -p "test_*.py" -v

# 快速运行核心护理与采集测试
python -m unittest apps/portal/tests/test_nursing.py apps/portal/tests/test_capture.py -v

# 校验原生前端 JS 语法
node --check apps/portal/portal/assets/app.js && node --check apps/portal/portal/assets/nursing.js && node --check apps/portal/portal/assets/capture.js
```
