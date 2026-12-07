# PlantCog 识图与听写交接

日期：2026-12-05  
分支：`chengwen/plantcog-vision`  
基线：`feat_cyb_1`（`0d7d75e`）  
仓库：https://github.com/JianLUO-HKUST/CareBridge/tree/chengwen/plantcog-vision

`feat_cyb_1` 没有被修改。园艺模块自己的仓库 `ChengwenE/plantcog` 的 `main` 已单独把示例模型改成 `gpt-6.2-sol`（`8c7f8c1`）。密钥只留在各自的本地 `.env`，提交里不含 Key。

## 结论

整合后识图不生效，是启动器把园艺服务强制设成了 Mock，不是照片上传或 Supabase 故障。园艺活动里的讯飞听写也被同一段逻辑丢掉了。

本分支在仓库根目录 `.env` 配好之后，`python apps/portal/launch.py` 会把识图变量和讯飞三项传给 PlantCog（默认 `:8762`）。识图缺 Key 或 Base URL 时仍走 mock。讯飞缺任一项时园艺语音不启用。平台可以离线启动。

护理记录里的录音仍走本机 Whisper，不改成讯飞。

## 原因

`apps/portal/launch.py` 原来会做两件事：

1. 从子进程环境里删掉 `AI_*`、`GARDEN_AI_*`、`OPENAI_*`、`XFYUN_*`。
2. 写入 `AI_PROVIDER=mock`。

PlantCog 识图只读取 `AI_PROVIDER`、`AI_API_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、`AI_VISION_MODEL`。听写只读取 `XFYUN_APP_ID`、`XFYUN_API_KEY`、`XFYUN_API_SECRET`。健康计划用的是 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`，对不上。

`AI_PROVIDER` 一旦被设成 `mock`，`modules/plantcog/server/loadEnv.js` 不会再用模块目录里的 `.env` 覆盖它。因此对比接口仍返回 200，但 `provider` 是 `mock`，没有 `model`，也没有 `visual_findings`。文案来自本地规则，不代表模型看过照片。听写接口则会返回 503 `XFYUN_CREDENTIALS_MISSING`。

## 这次改了什么

| 文件 | 作用 |
|---|---|
| `apps/portal/launch.py` | 识图 Key 和 Base URL 都在时，传给园艺进程；否则保持 mock。讯飞三项都在时一并传入 |
| `.env.example`、`README.md` | 写出识图和讯飞要填的变量，示例模型为 `gpt-6.2-sol` |
| `modules/plantcog/.env.example` | 示例模型从 `gpt-5.6-sol` 改为 `gpt-6.2-sol` |
| `apps/portal/tests/test_plantcog_env.py` | 缺密钥、正式配置、`GARDEN_AI_*` 别名、讯飞缺项不传入、讯飞配齐且不改动识图模式 |
| `docs/changes/2026-12-05_1.md` | 识图接通的变更记录 |
| `docs/changes/2026-12-05_2.md` | 讯飞听写传入，以及各外部接口的实测范围 |

模型从 `gpt-5.6-sol` 换成 `gpt-6.2-sol`，是因为 5.6 Sol 正在下线。智增增当前提供 `gpt-6.2-sol`，它是同档日常模型。供应商仍是 OpenAI 兼容接口，地址是 `https://api.zhizengzeng.com/v1/chat/completions`，不是 OpenAI 官网。

听写走讯飞语音听写（流式版）IAT，地址是 `wss://iat-api.xfyun.cn/v2/iat`。前端入口是园艺活动里的语音按钮，请求 `POST /api/v1/garden/speech/iat`，音频为 16 kHz、16-bit、单声道 PCM。

## 接手后怎么配

在 CareBridge 仓库根目录：

```sh
cp .env.example .env
```

`.env` 已被 gitignore。不要把真实 Key 提交进 git。

识图：

```bash
AI_PROVIDER=openai_compatible
AI_API_BASE_URL=https://api.zhizengzeng.com/v1
AI_API_KEY=你的_key
AI_MODEL=gpt-6.2-sol
AI_VISION_MODEL=gpt-6.2-sol
```

园艺听写，三项都要有：

```bash
XFYUN_APP_ID=
XFYUN_API_KEY=
XFYUN_API_SECRET=
```

然后重新启动：

```sh
python apps/portal/launch.py --no-browser
```

需要 Python 3.11 及以上。系统自带的 Python 3.9 导入启动器时会缺少 `tomllib`。

门户是 http://127.0.0.1:8760/ ，园艺页面在 http://127.0.0.1:8760/modules/garden 。门户会把 `/api/v1/garden/` 代理到 `127.0.0.1:8762`。

护理对话、交班摘要和健康计划另需 `DEEPSEEK_API_KEY`。那一项不归这次的园艺接通负责。

## 怎么确认是真识图、真听写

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
  "openai_configured": true,
  "xfyun_iat_configured": true
}
```

如果 `ai_provider` 是 `mock`，`ai_model` 为空，说明根目录 `.env` 没被读到，或者服务还是旧进程。`xfyun_iat_configured` 为 false 表示讯飞三项没有齐。改完 `.env` 必须重启 `launch.py`。

对比接口是 `POST /api/v1/garden/ai/compare-photos`。真实结果同时满足：

- `provider` 为 `openai_compatible`
- `model` 为 `gpt-6.2-sol`
- `care_assessment.visual_findings` 有叶片姿态、颜色和与上一张的比较
- 耗时通常是十几秒到几十秒，不是几毫秒

Mock 结果的 `provider` 是 `mock`，没有 `visual_findings`。候选说明来自规则，不能当成看图结论。

听写成功时 `provider` 为 `xfyun_iat`，响应里有 `text` 和 `sid`。未配置是 503。

## 外部接口实测

2026-12-05 用启动器同一套环境拉起 `modules/plantcog`（先剥掉 `AI_*` / `XFYUN_*` 再按 `apply_plantcog_vision_env` 写回）。启动日志为 `openai_compatible` / `gpt-6.2-sol`，`Xunfei IAT: configured`，`Supabase: not configured · local JSON`。

| 调用 | 去向 | 这次结果 |
|---|---|---|
| `POST /api/v1/garden/ai/compare-photos` | 智增增 `chat/completions`，模型 `gpt-6.2-sol` | HTTP 200，11.7 秒。叶子挺立、正常绿、比上一张更茂密 |
| `POST /api/v1/garden/ai/identify-plant` | 同一视觉接口 | HTTP 200，58.5 秒。识别为薄荷，分数 0.94 |
| `POST /api/v1/garden/speech/iat` | 讯飞 `wss://iat-api.xfyun.cn/v2/iat` | HTTP 200，2.1 秒。`provider` 为 `xfyun_iat`，文本为「今天叶子更茂密。」，有 `sid` |
| 百度植物识别 | `aip.baidubce.com` | 未调用。只有 `AI_PROVIDER=baidu` 才走这条，当前是 `openai_compatible`，也没有百度密钥 |
| Supabase | 云端存储 | 未调用。启动器仍剥掉 `SUPABASE_*`，进程使用本地 JSON。不影响识图和听写 |
| DeepSeek 护理对话、交班摘要、健康计划 | `https://api.deepseek.com` | 未调用。本机 CareBridge `.env` 没有 `DEEPSEEK_API_KEY` |
| 语义向量 | 本机 ONNX，或可选的 `/v1/embeddings` | 未调用。与这次园艺接通无关 |
| 护理录音 | 本机 Whisper | 未调用。配置指向 Windows 虚拟环境和模型目录，这台 Mac 上没有那套文件。不要用它替换园艺讯飞 |
| 护理照片文字识别 | 本机 RapidOCR | 未调用。那条链路不走植物对比接口 |

单测：在 `apps/portal` 运行 `python -m unittest tests.test_plantcog_env -v`，5 项通过。覆盖缺识图密钥仍为 mock、配齐后改为 `openai_compatible` / `gpt-6.2-sol`、`GARDEN_AI_*` 别名、讯飞缺一项不传入、讯飞三项配齐且不改变识图模式。

上一轮只测识图时，同一对照片对比也曾返回 200，耗时 22.0 秒，结论一致。单独运行的 PlantCog（`ChengwenE/plantcog`，端口 8787）用 `gpt-6.2-sol` 对比过同一对照片：HTTP 200，耗时 44.5 秒。

这次没有启动完整的三进程门户，也没有在浏览器里点园艺页面。上面三笔是直接打到园艺进程的真实外部请求。

## 接手时注意

- 2026-12-07 起，根目录 `.env` 里 `SUPABASE_URL` 和 `SUPABASE_SERVICE_ROLE_KEY` 都有值时，启动器只把这两项传给园艺进程。缺任何一项仍用本机 JSON。云端连不上时，识图仍读本机文件，不会改成 mock。密钥不要提交。照片桶是公开读。12 月 5 日那次实测时启动器还在清空 Supabase，所以上表写的是未调用。
- 没配 `AI_API_KEY` 或 `AI_API_BASE_URL` 时，整合版继续 mock。这是故意保留的离线路径。
- 讯飞三项缺任一，园艺语音保持关闭。前端在健康检查看到未配置时，会退回浏览器自带识别。
- 多模态护理入口里的照片识别仍是本机 OCR（RapidOCR）。那条链路不走 PlantCog 的植物对比接口。
- 本分支没有合并回 `feat_cyb_1` 或 `main`。
