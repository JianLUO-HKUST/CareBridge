# CareBridge 现场部署说明

日期：2026-12-05  
分支：`chengwen/plantcog-vision`  
用途：其他组员的电脑从 GitHub 拉下这个分支后，能在 12 月 8 日养老院现场启动。园艺识图和听写不接 Supabase。

这份说明只覆盖「把当前分支跑起来，并用上真实识图和讯飞听写」。护理对话用的 DeepSeek、护理录音用的本机 Whisper，不在这次现场园艺演示的必做项里。

## 这次实际验证了什么

在这台 macOS 上，用一个空目录重新克隆 `chengwen/plantcog-vision`，不带原来的 `node_modules` 和运行数据，然后安装依赖并启动。

| 项目 | 结果 |
|---|---|
| `git clone` 当前分支 | 成功，工作区里没有 `.env`，也没有 `node_modules` |
| `npm ci` | 成功，装上 98 个包。本机 Node 是 v22.23.1 |
| 只用标准库的新 Python 虚拟环境导入启动器 | 成功。启动本身不需要再 `pip install` |
| macOS 自带 Python 3.9 | 失败，报 `No module named tomllib` |
| 不填写 Supabase，启动园艺 | 成功。日志是 `Supabase: not configured · local JSON` |
| 门户代理下的健康检查 | `openai_compatible` / `gpt-6.2-sol`，讯飞为已配置 |
| 历史照片 | 相册里有种子照片 `PHOTO-20260816-001`、`PHOTO-20260819-001`，图片地址返回 200 |
| 上传新照片 | HTTP 201，`public_url` 为空，文件随后还能读到 |
| 新建园艺会话 | HTTP 201，会话号 `GA_20261205_002` |
| 照片对比 | 经门户转发，HTTP 200，19.8 秒，模型 `gpt-6.2-sol` |
| 植物识种 | 经门户转发，HTTP 200，46.1 秒，识别为薄荷 |
| 语音转文字 | 经门户转发，HTTP 200，1.9 秒，讯飞返回「今天叶子更茂密。」 |
| 停掉服务再启动 | 刚上传的照片、相册和会话都还在。启动日志没有再次清空数据库 |

Windows 没有在这台机器上跑过。下面凡是写着「未在 Windows 上验证」的，都还需要到 Windows 电脑上再确认一次。

没有在浏览器里逐页点击。上面的园艺请求都是通过门户地址打进去的，和页面使用的是同一组接口。

## 环境要求

- Git
- Node.js 18 或更新。启动器会在 PATH 里找 `node`
- Python 3.11 或更新。用 `python --version` 看，不要用 macOS 自带的 `/usr/bin/python3`（这台机器上是 3.9.6，无法启动）
- 能访问 GitHub、`https://api.zhizengzeng.com` 和讯飞 `iat-api.xfyun.cn`
- 浏览器开在运行服务的那台电脑上。服务只监听 `127.0.0.1`，同一 Wi-Fi 下的手机不能直接打开这个地址。手机访问方式见 `docs/integration/iPhone-临时测试指南.md`，本次没有验证

不需要单独安装 Python 第三方包才能把三个服务拉起来。CareMemory 的 `pyproject.toml` 里列出的 Flask、LangChain 等，是那个模块自己的开发依赖，本次启动没有装它们。

## 安装和启动

```sh
git clone --branch chengwen/plantcog-vision --single-branch https://github.com/JianLUO-HKUST/CareBridge.git
cd CareBridge
npm ci
cp .env.example .env
```

编辑根目录 `.env`，只填下面「必须手填」的项。然后：

```sh
python apps/portal/launch.py --no-browser
```

看到 `CareBridge 已启动：http://127.0.0.1:8760/` 后，用浏览器打开：

- 门户：http://127.0.0.1:8760/
- 园艺页面：http://127.0.0.1:8760/modules/garden

三个端口必须连续空着：

| 端口 | 服务 |
|---|---|
| 8760 | 门户 |
| 8761 | 健康计划 |
| 8762 | 园艺 |

端口被占用时，启动会直接失败。先关掉上一次的窗口，或改用 `python apps/portal/launch.py --no-browser --port 8770`。改端口后，健康计划和园艺会跟着变成 8771、8772。刚关掉马上再开，有时端口还没释放，等一两秒再启动。

Windows 可以双击 `scripts/prepare.cmd` 安装依赖，再双击 `scripts/start.cmd`。这两个脚本调用的命令是 `python` 和 `npm`。未在 Windows 上验证。

## 环境变量

只使用仓库根目录的 `.env`。这个文件被 git 忽略，每台电脑都要自己放一份，不能提交。

Supabase 是可选镜像。`SUPABASE_URL` 和 `SUPABASE_SERVICE_ROLE_KEY` 两项都填时，启动器只把它们传给园艺进程。缺任何一项时，这两项保持为空，园艺只写本机 JSON。云端连不上时，本机文件仍然先写好，启动不会因此失败。

| 变量 | 是否要手填 | 作用 |
|---|---|---|
| `AI_API_KEY` | 必须手填 | 识图密钥。空着时对比和识种走本地 mock |
| `XFYUN_APP_ID` | 必须手填 | 讯飞听写。三项必须同时有 |
| `XFYUN_API_KEY` | 必须手填 | 同上 |
| `XFYUN_API_SECRET` | 必须手填 | 同上 |
| `AI_PROVIDER` | 有默认值，保持 `openai_compatible` | 识图供应商 |
| `AI_API_BASE_URL` | 有默认值 `https://api.zhizengzeng.com/v1` | 识图接口地址 |
| `AI_MODEL` | 有默认值 `gpt-6.2-sol` | 文本模型名 |
| `AI_VISION_MODEL` | 有默认值 `gpt-6.2-sol` | 看图模型名 |
| `DEEPSEEK_API_KEY` | 园艺可以留空 | 只给护理对话、交班摘要和健康计划 |
| `SUPABASE_URL` | 可选，和下面一项一起填 | 新项目地址。缺一项就不连云端 |
| `SUPABASE_SERVICE_ROLE_KEY` | 可选，和上面一项一起填 | 服务端密钥。不要提交到 git |

改完 `.env` 必须关掉启动窗口再开一次。可以用下面这条确认园艺已经接到真实接口，而不是 mock：

```sh
curl -s http://127.0.0.1:8762/api/v1/garden/meta/health
```

期望里有 `"ai_provider": "openai_compatible"`、`"ai_model": "gpt-6.2-sol"`、`"xfyun_iat_configured": true`。没填 Supabase 时 `"supabase_configured": false`；两项都填上并且进程已经重启时为 `true`。

## 不接 Supabase 时数据放在哪里

启动器把园艺数据放到仓库里的运行目录，不写死某台电脑的绝对路径：

```text
data/runtime/default/plantcog/db/store.json    植物、照片索引、会话和活动记录
data/runtime/default/plantcog/uploads/        现场新拍的照片文件
data/datasets/wang-grandma-v2.1/plantcog_seed/media/   仓库里自带的两张历史照片
```

`data/runtime/` 被 git 忽略。第一次启动时，如果 `store.json` 还不存在，会从数据集里的种子抄一份进来，包括两张历史照片的索引。之后再启动不会清空这份文件。本次重启后，新照片和新会话都还在。

照片上传上限是 8MB。门户转发时另外限制单次请求大约 12MB。再大的照片会被拒绝。

种子照片大约 1.9MB 和 2.0MB。macOS 上，超过 700KB 的图在送给识图接口前，会用系统自带的 `sips` 压到长边 1024。Windows 没有 `sips`，代码会改为发送原图。原图更慢，也更容易碰到等待上限。未在 Windows 上验证。

门户等待园艺或健康计划响应的时间是 120 秒。本次识种走门户用了 46 秒，对比用了 20 秒，都在这个限度内。更早一次直接打园艺进程的识种用了 58 秒。

## 换到另一台电脑

1. 在新电脑上按上面的步骤克隆、`npm ci`、新建 `.env` 并手填那四项密钥。
2. 在旧电脑上先关掉启动窗口。
3. 把整个目录 `data/runtime/default/plantcog/` 拷过去，覆盖新电脑上的同名目录。里面要同时有 `db/store.json` 和 `uploads/`。只拷其中一个，照片索引会指向一个不存在的文件。
4. 历史种子照片不用拷，它们已经在 Git 仓库里。
5. `.env` 单独拷，或者在新电脑上重新填写。不要把 `.env` 放进 git。
6. 再启动。相册、上传过的照片和会话会从这份本地 JSON 读出来。

如果还要带走护理记录和健康计划状态，连同 `data/runtime/default/` 整份一起拷。那些不是园艺演示所必需的。

## 常见问题

**启动立刻说 `No module named tomllib`。**  
当前 `python` 低于 3.11。macOS 上改用已安装的 3.11 以上版本，例如 `python3.11 apps/portal/launch.py --no-browser` 或 conda 里的 `python`。本次用 Python 3.14 启动成功，用 3.9 失败。

**启动说 `Dataset file changed`，并点名某个 csv。**  
仓库里有 10 个数据集 csv 以 LF 保存，校验清单却按 CRLF 计算。旧代码在全新克隆上会因此拒绝启动，macOS 上已经复现。现在的启动校验接受「只差换行」的文件，内容有别的改动仍会拒绝。本次修复后，同一份全新克隆可以启动。

**启动说端口已被占用。**  
关掉之前的窗口，等一两秒，或加 `--port` 换一组端口。

**健康检查里 `ai_provider` 是 `mock`，或者 `xfyun_iat_configured` 是 false。**  
根目录 `.env` 里 `AI_API_KEY` 为空，或讯飞三项不齐，或改完后没有重启。

**对比结果几毫秒就回来，而且没有叶片姿态和颜色。**  
这是 mock。按上一条检查密钥和重启。

**页面上识图或听写一直转，最后说模块暂时无法连接。**  
请求超过门户的 120 秒，或园艺进程已经退出。看 `data/runtime/default/logs/plantcog.log`。

**Windows 上大图对比很慢或失败。**  
Windows 不会做 macOS 那种 `sips` 压缩。未在 Windows 上验证。现场如果原图超过几 MB，先在手机里把照片长边压到大约 1024，再上传。

**护理录音没有识别。**  
那条链路用本机 Whisper，配置文件 `apps/portal/config/multimodal.json` 里的解释器路径是 Windows 虚拟环境 `data/runtime/multimodal-venv/Scripts/python.exe`。它和园艺讯飞不是一回事。本次没有安装，也没有验证。

## 不依赖某一台电脑的部分

启动路径由仓库位置推出来，不写死 `/Users/...` 或某块盘符。Node 依赖来自提交里的 `package-lock.json`。园艺代码、种子照片和数据集都在这个分支里。

仍然必须每台电脑自备、不能从 GitHub 得到的只有：

- 根目录 `.env` 里的识图密钥和讯飞三项
- `data/runtime/` 里现场产生的照片和记录
- 本机已安装的 Node.js 18+ 和 Python 3.11+

幻灯片脚本 `modules/plantcog/docs/build_pptx.py` 里有一台旧电脑的绝对路径。启动和现场演示不会运行它。
