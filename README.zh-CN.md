<p align="center">
  <img src="clothosdb/web/streamingtelligence-mark-clean.png" alt="" width="64" align="middle">
  <strong>StreamingTelligence Lab</strong>
</p>

# clothoSDB

[English](README.md) · [架构说明](docs/architecture.zh-CN.md) · [存储格式](docs/storage-format.zh-CN.md) · [MCP 接入](docs/mcp.zh-CN.md)

**clothoSDB** 是面向视频的 Session 数据库原型。名字取自希腊神话中[纺出生命之线的 Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186)：一个 Session 是一条可持续延长的媒体时间线。电影可以一次上传成为一个 Session；直播或监控可以先创建 Session，再不断追加片段或逐秒画面，直到显式封存。

它保存原始媒体、持续追加的时间顺序、分析任务和带时间范围的结构化结果。应用可以在 Session 内提问、跨 Session 检索，并回看答案对应的媒体证据。当前版本是单机实现，使用 SQLite 与本地文件，面向开发和验证。

## 设计原则

- **Workspace 管理项目，Session 管理时间。** 一个 Workspace 包含多个 Session；上传一次文件或追加一帧都是同一条 Session 时间线的写入。
- **原始媒体优先。** 模型结果是带版本和来源的派生索引，可重算；原始媒体与人工标注不能被缓存替代。
- **明确可用边界。** `media_committed_until_ms` 表示已提交的媒体时间，`searchable_until_ms` 表示连续完成分析的时间。两者可以不同。
- **检索应指向证据。** 场景、标注和回答关联 Session 时间范围与原始片段；模型回答不等于经过逐帧验证的事实。
- **模型可替换。** 存储与 API 不绑定某个 VLM。当前只有 Qwen 和 StreamingTelligence 两个适配器：Qwen 可填写支持图片输入的视觉语言模型名，StreamingTelligence 当前固定为 `kairos-v2`。Kairos 的长期视频记忆仍待接入。

组件和读写流程见[架构说明](docs/architecture.zh-CN.md)；磁盘布局、时间约定和兼容边界见[存储格式](docs/storage-format.zh-CN.md)。

## 本地运行

需要 Python 3.11+ 与 `ffmpeg`、`ffprobe`：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

运行数据默认放在源码目录之外：macOS 使用 `~/Library/Application Support/clothoSDB`，其他 Unix 系统使用 `${XDG_DATA_HOME:-~/.local/share}/clothosdb`。需要更改位置时可设置 `CLOTHOSDB_DATA_DIR`。

打开 `http://127.0.0.1:8765/`，在左侧创建或切换 Workspace，拖入视频即可创建其中的 Session；打开它后继续拖入视频会追加到原时间线。点击「接入直播源」并填写 RTSP、RTMP、HLS 或 HTTP 视频地址，服务会持续取流并追加到 Session；详情页显示采集状态和已写入片段数，可随时停止采集。顶部「模型设置」只提供 Qwen 和 StreamingTelligence 两个适配器：前者可填写支持图片输入的 Qwen 模型名，后者目前只用 `kairos-v2`。配置保存后立即生效，适用于本机所有 Workspace；密钥存于运行数据目录中的 `model-settings.json`，仅允许本机修改，读取接口不会返回密钥。环境变量仍可作为初始配置。没有密钥时，媒体仍可保存，分析任务显示 `blocked`；配置后可在 Session 中手动重试。API 文档在 `/docs`。

下游 AI 剪辑软件可通过 [MCP 服务](docs/mcp.zh-CN.md)读取 Session 时间线、场景、检索和问答证据，或创建 Workspace/Session、追加本机视频、控制直播源。

Qwen 模型名不设固定白名单；适配器向所选模型发送带时间戳的图片并读取流式回答。实际可用模型取决于账号和地域，需选择支持图片输入的视觉语言模型；见[阿里云 Model Studio 官方说明](https://help.aliyun.com/en/model-studio/qwen-vl-compatible-with-openai)。

已有 Session 可通过 API 接入直播源；也可以先创建空 Session，再调用相同接口。停止采集不会封存 Session，之后仍可追加。采集时可随时查询已提交的片段，分析进度以 `searchable_until_ms` 为准。

```sh
curl -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live" \
  -H 'Content-Type: application/json' \
  -d '{"url":"rtsp://camera.example/live"}'
curl "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live"
curl -X POST "http://127.0.0.1:8765/v1/sessions/$SESSION_ID/live/stop"
```

## 当前能力与边界

当前实现支持 Workspace 分组、视频片段和图片追加、从直播 URL 持续取流、幂等键与预期起点检查、30 秒分析窗口、默认每秒一帧抽样、持久任务与失败重试、场景缓存、人工标注、SQLite FTS5 文本搜索、按 Session 提问及候选时间证据、可视化上传和回放、MCP 接入。

直播源由本机 FFmpeg 采集，约每 10 秒生成一个 H.264 MP4 片段；采集状态保存在服务进程内，重启后需要重新接入。当前没有自动断线重连、采集时间戳、音频理解、向量索引、Kairos 跨请求持久记忆、账号隔离或多机部署。逐秒图片目前每帧产生一个独立任务；面向长时间直播的跨片段聚合和积压控制仍需实现。当前磁盘布局是**内部格式**，不是已承诺跨版本兼容的可移植导出格式。

代码采用 [Apache License 2.0](LICENSE)。这不授予 Kairos 模型或托管服务的使用权，也不授予 StreamingTelligence 名称与标志的商标使用权。
