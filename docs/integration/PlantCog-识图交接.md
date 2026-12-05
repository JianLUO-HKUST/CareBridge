# PlantCog 识图交接

日期：2026-12-05  
分支：`chengwen/plantcog-vision`  
基线：`feat_cyb_1`（`0d7d75e`）  
提交：`8657021` 及本交接文档所在提交  
仓库：https://github.com/JianLUO-HKUST/CareBridge/tree/chengwen/plantcog-vision

`feat_cyb_1` 没有被修改。园艺模块自己的仓库 `ChengwenE/plantcog` 的 `main` 已单独把示例模型改成 `gpt-6.2-sol`（`8c7f8c1`）。密钥只留在各自的本地 `.env`，两处提交都不含 Key。

## 结论

整合后识图不生效，是启动器把园艺服务强制设成了 Mock，不是照片上传或 Supabase 故障。

本分支在仓库根目录 `.env` 配好识图变量后，`python apps/portal/launch.py` 会把这些变量传给 PlantCog（默认 `:8762`）。未配置时仍走 mock，平台可以离线启动。

## 原因

`apps/portal/launch.py` 原来会做两件事：

1. 从子进程环境里删掉 `AI_*`、`GARDEN_AI_*`、`OPENAI_*`。
2. 写入 `AI_PROVIDER=mock`。

PlantCog 只读取 `AI_PROVIDER`、`AI_API_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、`AI_VISION_MODEL`。健康计划用的是 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`，对不上。

`AI_PROVIDER` 一旦被设成 `mock`，`modules/plantcog/server/loadEnv.js` 不会再用模块目录里的 `.env` 覆盖它。因此对比接口仍返回 200，但 `provider` 是 `mock`，没有 `model`，也没有 `visual_findings`。文案来自本地规则，不代表模型看过照片。

## 这次改了什么

| 文件 | 作用 |
|---|---|
| `apps/portal/launch.py` | 根目录 `.env` 或当前环境里同时有识图 Key 和 Base URL 时，传给园艺进程；否则保持 mock |
| `.env.example`、`README.md` | 写出识图要填的变量，示例模型为 `gpt-6.2-sol` |
| `modules/plantcog/.env.example` | 示例模型从 `gpt-5.6-sol` 改为 `gpt-6.2-sol` |
| `apps/portal/tests/test_plantcog_env.py` | 缺密钥、正式配置、`GARDEN_AI_*` 别名 |
| `docs/changes/2026-12-05_1.md` | 变更记录 |

模型从 `gpt-5.6-sol` 换成 `gpt-6.2-sol`，是因为 5.6 Sol 正在下线。智增增当前提供 `gpt-6.2-sol`，它是同档日常模型。供应商仍是 OpenAI 兼容接口，地址是 `https://api.zhizengzeng.com/v1/chat/completions`，不是 OpenAI 官网。

## 接手后怎么配

在 CareBridge 仓库根目录：

```sh
cp .env.example .env
```

`.env` 已被 gitignore。识图至少填这几项，不要把真实 Key 提交进 git：

```bash
AI_PROVIDER=openai_compatible
AI_API_BASE_URL=https://api.zhizengzeng.com/v1
AI_API_KEY=你的_key
AI_MODEL=gpt-6.2-sol
AI_VISION_MODEL=gpt-6.2-sol
```

然后重新启动：

```sh
python apps/portal/launch.py --no-browser
```

需要 Python 3.11 及以上。系统自带的 Python 3.9 导入启动器时会缺少 `tomllib`。

门户是 http://127.0.0.1:8760/ ，园艺页面在 http://127.0.0.1:8760/modules/garden 。门户会把 `/api/v1/garden/` 代理到 `127.0.0.1:8762`。

## 怎么确认是真识图

看健康检查：

```sh
curl -s http://127.0.0.1:8762/api/v1/garden/meta/health
```

接通时应类似：

```json
{
  "ai_provider": "openai_compatible",
  "ai_model": "gpt-6.2-sol",
  "ai_vision_model": "gpt-6.2-sol",
  "openai_configured": true
}
```

如果 `ai_provider` 是 `mock`，`ai_model` 为空，说明根目录 `.env` 没被读到，或者服务还是旧进程。改完 `.env` 必须重启 `launch.py`。

对比接口是 `POST /api/v1/garden/ai/compare-photos`。真实结果同时满足：

- `provider` 为 `openai_compatible`
- `model` 为 `gpt-6.2-sol`
- `care_assessment.visual_findings` 有叶片姿态、颜色和与上一张的比较
- 耗时通常是十几秒到几十秒，不是几毫秒

Mock 结果的 `provider` 是 `mock`，没有 `visual_findings`。候选说明来自规则，不能当成看图结论。

## 已做的验证

1. `python -m unittest tests.test_plantcog_env -v`（目录 `apps/portal`）：3 项通过。覆盖缺密钥仍为 mock、配齐后改为 `openai_compatible` / `gpt-6.2-sol`、以及 `GARDEN_AI_*` 别名。
2. 按启动器同一套环境拉起 `modules/plantcog`。启动日志先被写成 mock，随后被识图配置覆盖。健康检查为 `openai_compatible` / `gpt-6.2-sol`。
3. 使用种子照片 `PHOTO-20260816-001`（较疏）和 `PHOTO-20260819-001`（更密）调用对比接口：HTTP 200，耗时 22.0 秒。返回 `model` 为 `gpt-6.2-sol`，结论是叶子挺立、正常绿、比上一张更茂密，与两张照片一致。

单独运行的 PlantCog（`ChengwenE/plantcog`，端口 8787）也用同一对照片测过 `gpt-6.2-sol`：HTTP 200，耗时 44.5 秒，结论同样是更茂密、挺立、正常绿。

## 接手时注意

- Supabase 连不上只影响云端备份和公开图片 URL。识图读本机文件，失败不会改成 mock。
- 没配 `AI_API_KEY` 或 `AI_API_BASE_URL` 时，整合版继续 mock。这是故意保留的离线路径。
- 多模态护理入口里的照片识别仍是本机 OCR（RapidOCR）。那条链路不走 PlantCog 的植物对比接口。
- 本分支没有合并回 `feat_cyb_1` 或 `main`。
