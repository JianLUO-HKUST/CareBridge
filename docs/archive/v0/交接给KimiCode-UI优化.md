# CareBridge V0 → Kimi Code UI优化交接

用户委托：在现有可运行平台上参考两份案例优化UI，保留现有版本，在独立分支工作；完成后交还Codex继续业务整合。用户没有技术背景，请直接执行、验证和说明实际结果，避免让用户手工处理接口或数据库。

## 1. 项目与目标

CareBridge为养老院真实护理场景提供“养老院—老人—家属”数字化照护平台，减少护工重复记录整理，将碎片观察连接为持续照护。五个模块：主平台/护理入口、CareMemory长期记忆、Health Plan个性化计划、PlantCog园艺共护、Rhythm Hand Heal节奏手愈。

最终闭环：护理录入 → 人工确认 → CareMemory → 健康计划 → 园艺/节奏活动 → 活动结果 → 记忆更新及下一轮计划。当前是快速用于汇报的V0；不要求所有队友UI完全重写。V1未来另建正式仓库继续开发。

主平台由用户负责，本次Codex已经建立。不要推翻队友实现或为UI任务迁移技术栈。

## 2. 工作区、文档与代码入口

所有相对路径均相对于：

`C:\Users\luoji\Documents\ChatGPT\CareBridge`

| 内容 | 相对路径 |
|---|---|
| 当前应用与启动说明 | v0/README.md |
| 完整六阶段计划（最新状态在文件末尾） | docs/integration/V0-execution-plan.md |
| 整体架构及最小整合方案 | deliverables/integration-v0-2026-10-23/05-V0-Integration-Architecture-and-Plan.md |
| 三个仓库审计、节奏预留与证据 | deliverables/integration-v0-2026-10-23/ |
| 手机页面约束 | docs/integration/V0-mobile-spec.md |
| 第二/三阶段验收 | docs/integration/V0-phase2-verification.md、V0-phase3-verification.md |
| 数据基准说明 | docs/integration/shared-mock-baseline.md |
| 护理接口契约 | contracts/nursing-v0.md |
| 节奏Mock契约 | contracts/rhythm-hand-heal.mock-v2.1.schema.json |

主要文件：

```text
v0/
  启动CareBridge.cmd        # 用户双击入口
  launch.py                # 服务监督、进程管理、运行副本适配
  portal_server.py         # 同源入口、历史API、护理API、模块代理
  nursing.py               # 持久护理流程、草稿版本、确认事务
  manage.py                # 固定源码和共享数据校验/基线准备
  portal/
    index.html             # 主平台HTML外壳
    workbench.html         # 队友工作台容器与返回入口
    assets/style.css       # 现有样式，含追加覆盖；优先优化入口
    assets/app.js          # 主导航、档案、历史、计划、活动
    assets/nursing.js      # 录入、审核、记忆、来源交互
  config/
    repositories.lock.json # 固定的三份源码版本
    modules.json
    nursing-model.json     # 非密钥模型配置
  test_baseline.py
  test_portal.py
  test_nursing.py
  runtime/                 # 本地数据库/日志/运行副本，Git已忽略
```

技术栈：主平台为原生HTML/CSS/JS，无前端构建步骤；Python标准库HTTP服务及SQLite；两个工作台保留各自Node服务。CareMemory固定源码以Python模块形式复用。

## 3. 已完成什么，什么不能当作已完成

阶段1–3已完成：统一画像、独立数据基线、手机主平台和统一启动；文字录入、真实DeepSeek草稿、人工修改与确认；确认后进入同一持久CareMemory的事件/日记忆，原文证据及确认来源可查。26项检查最终通过，真实AI和浏览器操作另有实测。

保留的联调状态：

- 2026-08-28一条“【联调演示】”护理记录，AI原稿和人工修改版本均保留，已确认生成4事件、1日记忆。
- 2026-08-30一条“【人工录入演示】”人工草稿，尚待确认。
- 当前业务库32原文：30条共享CareMemory原文 + 2条上述本次录入。facts/trends均0，不自动把一次观察包装为长期结论。

阶段4尚未完成：当前确认结果还未自动生成动态健康计划，也未贯通园艺执行结果回写。两个工作台能打开，不代表自动数据闭环。节奏源码尚缺，仅提供共享训练历史与接口，不能制作假摄像头识别/假训练按钮。

护理记录原文、草稿、人工修改、确认状态必须继续区分。未确认内容不能进入正式记忆，UI动效不能代替真实业务成功。

## 4. 共享老人和队友代码

共享数据权威源：`integration-fixtures/shared-mock-v2.1/source/`；originals保留原Excel/ZIP，source-manifest.json记录散列。不要改原始数据来配合视觉设计。

老人：王桂芳，院内称王奶奶，1943-11-18出生，演示时82岁，2号楼207室A床，二级护理，粤语优先。UUID：`9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21`；Health Plan数值ID1001。

历史覆盖2026-06-01至08-30；默认08-28。快捷场景08-18稳定、08-23低参与、08-28恢复、08-30待确认；支持新增录入至当前日期。按观察发生日过滤，实际确认时间单独保留。没有统计的日期保留空态。

固定原仓库快照（只读，本次不要修改）：

```text
tmp/integration-audit-2026-10-23/plantcog
tmp/integration-audit-2026-10-23/health-plan
tmp/integration-audit-2026-10-23/carememory-mvp
```

原始地址分别为https://github.com/ChengwenE/plantcog、https://github.com/takuuuuuu/CareBridge、https://github.com/shenggeliashui/carememory-mvp；空节奏仓库为https://github.com/YinuoQIN/Rhythm-Hand-Heal。

149个锁定源码文件、45个共享数据文件已核验；当前不要重新拉取未知新版本。运行副本在v0/runtime/modules，由launch.py每次重新生成；修改运行副本会在下次启动丢失。必要的工作台样式适配应放在版本管理下的主平台样式/容器，或launch.py的受控适配代码，不直接修改原快照。

## 5. 先保留版本，再建分支——必须执行

交接时根Git位于master，但**还没有任何提交**，v0/docs/contracts等仍未跟踪。仅执行git switch -c不能提供回滚基线。

请先检查git status与本地作者配置，检查待提交文件，然后：

1. 在现有master建立“第三阶段完成、UI改造前”的本地基线提交。至少保存v0/、docs/、contracts/；先确认v0/runtime/和__pycache__已被忽略。不要使用git add .或强制添加被忽略文件。
2. 不提交runtime数据库、日志、密钥、.env、tmp运行依赖/嵌套队友Git目录、work备份、微信临时文件。现有源码快照与共享数据留在原位，不清理未跟踪目录。
3. 记录基线commit SHA，必要时创建不覆盖已有标记的本地tag。
4. 从基线新建并切换至`codex/kimi-ui-v0`；如同名分支已存在先核对，不重置/覆盖它。UI改动仅提交到独立分支。
5. 禁止force push、git clean -fd、reset --hard、删除runtime或覆盖用户新增记录。不要自动合并回master，不创建/推送远程仓库。

本地额外保险快照将存放在`work/handoff/pre-kimi-ui-2026-10-23/`：ui-baseline.zip、carememory.sqlite和snapshot.json。它不是便携安装包；原依赖/共享数据仍需保留在工作区。正常回滚优先用基线分支；不要直接覆盖仍在运行的数据库。

## 6. 本次UI委托与参考

用户指定：

1. https://www.zcool.com.cn/work/ZNzQxNDg4NzI=.html —— **配色优先参考第一份**。
2. https://www.zcool.com.cn/work/ZNDc2MjYyNjg=.html —— 参考结构、图标、版块和设计语言。

Codex本次网页抓取遇到访问限制，尚未核实图片中的具体配色/布局。请先实际查看两份案例，再提取可借鉴的色彩、层级、卡片、图标和导航原则。不要假称已看过；若仍无法访问，请如实说明并让用户提供参考截图。参考设计思路，不直接复制品牌、标志、人物或整页素材。

建议执行顺序：

1. 先记录现有主路径截图和基线，再用简短说明列出“参考特征 → CareBridge适配方式”。
2. 从第一案例提取配色到统一CSS变量；统一字号、圆角、间距、阴影和图标描边。重整现有CSS覆盖层，避免继续无限追加互相冲突的规则。
3. 优先首页：老人身份卡、当日概览、护理入口、计划摘要、园艺/训练卡片。突出实际工作入口，减少说明占位，避免为了装饰伪造图表或分数。
4. 统一档案、计划、护理列表、录入、草稿审核、记忆/证据弹层；让原文—候选—确认—正式记忆的层级和状态清楚。保持人工确认操作可见。
5. 改进底栏、返回、日期选择、空态、加载、失败与禁用态。风格要精致、温暖、专业；用户明确不要为过度无障碍设计把页面做得笨重或丑，也不能牺牲基本可读性、点击和键盘操作。
6. 工作台先统一容器、入口和返回风格；不用为了完全一致重写队友完整页面。语音/图片未启用及节奏未接入的边界继续如实展示。

移动优先：390×844 CSS像素参考，兼容360/390/430宽度，自然纵向滚动；不写死整页高度。桌面主平台目前最大430居中，工作台480；不要做成桌面后台缩小版。底栏留安全区和内容避让，弹层可滚动。真实手机相机/软键盘测试尚未完成，不应声称已验证。

此次范围为UI优化与必要交互整理。不要顺便执行第四阶段业务整合，不改API契约、数据库迁移、共享数据和确认事务，不删除测试断言以掩盖问题。遇到必须改业务的设计提议，先保留可用路径并在交接中说明。

## 7. 怎样启动和验证

PowerShell工作目录切到项目根：

```powershell
python v0/launch.py
python -m unittest discover -s v0 -p 'test_*.py' -v
python v0/manage.py check --json
```

用户也可双击`v0/启动CareBridge.cmd`。默认http://127.0.0.1:8760/，工作台8761/8762由启动器管理；只绑定本机，不是公开部署。保留启动窗口，Ctrl+C或关闭后停止本次模块。若已有实例，先核对其归属，不强占端口或结束未知进程。同一业务库独占，换端口也不能启动第二份。

依赖已在本机准备：Python、Node、Git；Node依赖为`tmp/integration-audit-2026-10-23/runtime-node/node_modules`。保持现有结构，无需为前端运行npm安装或引入新框架。

DEEPSEEK_API_KEY仅来自进程环境；Kimi进程未必继承Codex的环境。只检查是否配置，不打印或写出值。UI改造不需要额外调用模型；未配置时保留原文和人工整理路径，不能用假AI替代。模型非密钥设置在v0/config/nursing-model.json。

必要浏览器回归：360/390/430无横向溢出；四个底栏入口；日期18/23/28/30及当前日期；护理录入/草稿编辑/确认/证据查看；待确认内容不入记忆；两个工作台往返；模型不可用提示。验证会新增合成记录时明确标注，不清空已有记录。测试使用独立数据库。26项既有检查是基线，不因UI任务删改业务检查。

## 8. 完成后必须交还Codex的信息

请新建`docs/integration/Kimi-UI-交还Codex.md`，并在最终回复里给出该文件的绝对路径，至少包含：

- 分支名、改造前基线SHA、最终提交SHA、是否有未提交内容；保留未合并的独立分支。
- 两份参考中实际看见并采用的设计特征、最终配色/设计变量、图标来源；无法访问的部分如实说明。
- 修改文件清单及用途；新增依赖、启动方式或配置变动；说明是否触及后端/数据/队友代码。
- 实际完成和未完成页面，保留原界面的模块范围及原因。
- 测试命令、实际通过/失败结果；360/390/430截图和端到端实际点击路径；未测部分不得写成通过。
- 数据库是否有新增合成测试记录、日期及标记；是否仍存在待确认草稿，明确没有清空原数据。
- 已知问题、风险、临时适配、后续建议和回滚方法。
- Codex接回后的建议起点：读取本交接和UI改动后，继续原计划第四阶段，接通已确认CareMemory → Health Plan → PlantCog → ActivityResult → CareMemory。

完成后不要擅自合并到主分支、部署或改业务闭环；让用户与Codex可以检查、继续或回滚。
