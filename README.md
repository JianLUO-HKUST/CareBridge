# CareBridge 护桥

CareBridge 是一个养老照护一体化 Web 平台，串联「护理录入 / 多模态采集 → 护工确认 → 照护记忆（CareMemory）→ 健康计划（Health Plan）→ 园艺共护（PlantCog）/ 节奏手愈（Rhythm Hand Heal）→ 结果回写 → 交班待办与家属摘要」完整闭环。

## 快速开始

前置要求：**Python 3.11+**、**Node.js 18+**。

### 方式一：Windows 一键脚本（推荐）

- 首次准备（自动 `npm ci` + 初始化运行态数据实例）：双击 `scripts/prepare.cmd`
- 推荐准备本地中文语义向量模型（约 23MB，`Xenova/bge-small-zh-v1.5` 量化 ONNX，用于开启「语义向量 + BM25 混合检索」）：双击 `scripts/prepare_embedding.cmd`
- 日常启动（缺依赖也会自动安装）：双击 `scripts/start.cmd`

### 方式二：命令行

```sh
# 1. 安装 Node 依赖（仅首次或换机）
npm ci

# 2. 检查并准备数据实例（不覆盖已有记录）
python apps/portal/manage.py prepare

# 3. 推荐：下载本地中文语义向量模型（首次约 23MB，不上传任何照护记录）
python apps/portal/setup_embedding.py

# 4. 启动服务（自动拉起 8760 门户 + 8761 健康计划 + 8762 园艺共护）
python apps/portal/launch.py
```

默认打开：**http://127.0.0.1:8760/**

换到另一台电脑、准备 12 月 8 日现场演示时，按 [`docs/integration/CareBridge-现场部署.md`](docs/integration/CareBridge-现场部署.md) 操作。园艺识图和听写的密钥说明也在那份文档里。

## 数据集与运行实例注入

代码与数据完全分离，支持在不改代码的情况下切换数据集或新建干净的演示实例：

```sh
# 切换数据集与独立运行实例
python apps/portal/launch.py --dataset wang-grandma-v2.1 --instance demo-2
```

也支持环境变量：`CAREBRIDGE_DATASET`、`CAREBRIDGE_DATASET_DIR`、`CAREBRIDGE_INSTANCE`、`CAREBRIDGE_RUNTIME_DIR`。默认配置位于 `apps/portal/config/app.json`。

可选能力：
- 大模型对话、AI 整理与健康计划生成：复制仓库根目录 `.env.example` 为 `.env`（已被 `.gitignore` 忽略），填入 `DEEPSEEK_API_KEY` 后重启服务即可同时供门户（`:8760`）与健康计划（`:8761`）使用；未配置时自动降级为离线模式。
- 园艺识图和讯飞听写：在同一个 `.env` 填入 `AI_*` 与 `XFYUN_*`。启动器会把配齐的变量传给 PlantCog（`:8762`）。识图未配置时对比保持 mock；讯飞三项缺任一则园艺语音不启用。护理录音仍用本机 Whisper。交接说明见 [`docs/integration/PlantCog-识图交接.md`](docs/integration/PlantCog-识图交接.md)。
- 本地中文语义向量检索（可选）：运行 `scripts/prepare_embedding.cmd` 下载轻量本地模型 `BAAI/bge-small-zh-v1.5`（ONNX），或在 `.env` 中配置兼容 `/v1/embeddings` 接口。
- 本地语音/图片 OCR 识别：运行 `scripts/prepare_multimodal.cmd` 或 `python apps/portal/setup_multimodal.py --check`。
- 手机端临时 HTTPS 测试：运行 `scripts/start_iphone_test.cmd`（详见 `docs/integration/iPhone-临时测试指南.md`）。

## 目录结构

```text
CareBridge/
  README.md                 # 项目总说明
  package.json              # 统一 Node 依赖清单
  scripts/                  # Windows 准备 / 启动 / 测试脚本
  apps/
    portal/                 # 主平台后端、原生移动端前端、配置与测试
  modules/                  # 四大业务子模块（一等源码，直接开发）
    carememory/             # 照护长期记忆（Python）
    health-plan/            # 健康计划（Node）
    plantcog/               # 园艺共护（Node）
    rhythm-hand-heal/       # 节奏手愈（前端训练模块）
  data/
    datasets/               # 静态基准数据集（受 Git 管理，可多套并存）
    runtime/                # 运行态可变数据（gitignore，按实例隔离）
  contracts/                # 模块边界与 API 契约
  docs/
    changes/                # 按日期管理的修改内容概览（YYYY-MM-DD_1.md ...）
    design/                 # 设计规范与 UI 对比图
    integration/            # 当前有效的运行/规格指南
    archive/v0/             # V0 阶段历史验收与交接记录
  archive/
    deliverables/           # 早期审计与交付物归档
```

## 运行测试

```sh
python -m unittest discover -s apps/portal/tests -t apps/portal -p "test_*.py" -v
```

## 变更记录

每次大的结构或功能修改均记录在 [`docs/changes/`](docs/changes/README.md) 下，按 `YYYY-MM-DD_<序号>.md` 顺延管理。
