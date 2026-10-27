# 多模态护理采集契约 V0

单一老人UUID沿用王桂芳共享画像。本契约增加原材料采集层，不替代现有护理版本校验、人工确认与CareMemory事务。

## 状态与数据边界

采集稿 `open → committing → committed`；材料 `uploaded → recognizing → ready / failed`。材料识别成功不等于正式观察已确认。采集提交仅产生一条护理原文，后续仍为 `saved / extracting / draft_ready → confirmed`。

- `v0_captures`：采集草稿、版本、冻结提交快照、关联observation_id。
- `v0_capture_media`：原始文件元数据、SHA-256、受控路径、当前识别状态。
- `v0_media_versions`：不可变识别版本、错误状态与时间；重试失败仍保留以前的识别稿。人工修订单独在采集稿和冻结快照内保留。
- 文件位于当前业务库旁的 `media/`，不进入Git。读取和提交时核对原始文件摘要，变更文件不冒充原件。

## API

| 方法与路径 | 内容 |
|---|---|
| GET `/api/v0/captures` | 本地识别配置状态、上传和录音长度限制 |
| POST `/api/v0/captures` | `{request_key:UUID,resident_id}`，同键返回同一采集稿 |
| GET `/api/v0/captures/{id}` | 草稿、材料、识别稿及版本、已关联护理ID；不返回实际文件系统路径 |
| POST `/api/v0/captures/{id}/draft` | `{revision,draft}`，保存采集稿，未入正式记忆 |
| POST `/api/v0/captures/{id}/files` | 原始二进制；Content-Type；X-Upload-Key UUID；X-File-Name为URI编码文件名 |
| POST `/api/v0/captures/{id}/media/{media_id}/recognize` | `{revision}`，异步本地识别；原文先落盘，不在请求内等待模型 |
| POST `/api/v0/captures/{id}/commit` | `{revision,draft,generate_draft:boolean}`，冻结来源与文字并创建/回读护理原文 |
| GET/HEAD `/api/v0/media/{media_id}` | 受控原件；支持单段字节Range以加载和定位音频 |

所有写请求拒绝其他Origin；普通JSON仍为64KiB，采集JSON最多128KiB。单文件最多20MiB，每采集稿最多5文件、总计50MiB；静态JPEG/PNG/WebP图片，本地识别像素上限1600万；WAV/MP3/M4A/WebM/Ogg/FLAC音频，解码上限180秒。拒绝SVG/HTML/PDF等不支持的上传类型，不把它们当图片执行。文件名只做显示，实际保存名由服务端生成。

`draft` 字段：

```json
{
  "caregiver_label": "演示护工",
  "observed_at": "2026-10-27T10:00:00+08:00",
  "note": "本次实际观察",
  "quick": {"water_ml":"200","meal":"午餐","meal_pct":"80","activity_min":"15","mood":"平稳"},
  "sources": {"材料UUID":{"text":"护工核对后的文字","exclude":false}},
  "reviewed": true
}
```

便捷卡留空不会变成零；进食比例0–100，填写比例时必须选择餐次。材料`exclude=true`表示只留原始附件，不以其文字整理事件。使用材料文字时必须显式核对；识别失败可人工转写，但不能伪称机器已识别成功。最终合并护理原文限制5000字，支持历史补录；新建观察时间默认今天当前时间。

## 证据与重试

同一采集稿相同文件摘要返回已有材料，不重复识别或入库；同上传键不同文件返回409。草稿及识别操作需要当前整数revision。采集提交先保存不可变意图，再以确定性幂等键写既有护理入口；未知回执可用同一内容重试，不重复创建intake。提交后不能替换原件或重新识别，也不能覆盖原文。

冻结快照保存每段合并文字的来源类型、材料ID、字符范围、识别版本以及材料摘要。来源摘录来自**护工核对文字**，不是未经核对的声学真值。AI原稿和人工调整的护理要点继续保存在原护理版本表。

原图位置框来自OCR行；只有摘录与该行直接匹配时才定位，否则展示整张图，不伪造精确框。录音按识别片段起止时间定位；修订文字未直接匹配时从开头回听，不宣称逐字强制对齐。CareMemory来源增加capture_id，可从正式事件返回原始音图和修订稿。

## 模型与权限

本地RapidOCR ONNX识字；faster-whisper base/int8 CPU转写，语言zh，带片段时间。不上传原音、原图到模型服务。预先下载权重固定为官方仓库commit `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`，文件大小/摘要见配置清单；识别工作进程强制离线、有超时并由父进程管理生命周期。

用户选择AI整理时，核对后的合并文字进入已有DeepSeek文字接口。麦克风只在用户点击录音后请求权限，结束/离开页面释放；录音未保存、上传失败或草稿未保存时提示离开风险。没有录音权限可上传音频。本轮仍为本机合成画像V0，没有生产账户权限；手机远程访问需HTTPS。
