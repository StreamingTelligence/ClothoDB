# 架构说明

[English](architecture.md) · [返回首页](../README.zh-CN.md) · [存储格式](storage-format.zh-CN.md)

clothoSDB 将连续视频看作**有持久身份、可追加、可查询的 Session**。Workspace 将多个 Session 归入一个项目；文件只是写入 Session 的一种方式，直播可以持续追加，不必预先知道结束时间。这个抽象服务于媒资管理、直播剪辑、长视频审核和 AI 剪辑，但当前实现仍是单机原型。面向下游 AI 软件的工具接口见 [MCP 接入](mcp.zh-CN.md)。

## 设计原则

1. **时间线是主轴。** Session 内的片段按提交顺序获得连续的源时间范围。查询、场景和人工标注都引用这条时间线。
2. **媒体和解释分离。** 原始媒体是可回放的证据；模型输出记录实际模型及版本，可缓存、重算或替换。人工标注单独保留。
3. **写入进度与理解进度分离。** 追加完成后媒体立即可用，分析异步进行。两个水位让调用方判断可回放和可检索范围。
4. **适配模型能力，不把模型当存储引擎。** 存储负责 Session、时间、任务和证据；模型适配器负责描述与问答。未来 Kairos 原生长视频能力可替换适配器，不应重定义 Session ID。
5. **明确证据粒度。** 当前返回的是索引候选窗口和抽样画面，不承诺逐帧精度。回答必须连同时间范围与抽样上限一起理解。

## 当前组件

```text
浏览器工作台 / HTTP 客户端 / MCP 编辑软件
          │
          ▼
 FastAPI API ◄────── MCP 服务 ────────────► 下游工具
     │
     └────────────────► Service ──────────► SQLite
                         │                 Session / Chunk / Job /
                         │                 Artifact / FTS / Scene cache
                         ├───────────────► MediaStore
                         │                 原始媒体 / 抽帧 / 缩略图
                         └───────────────► Qwen 或 StreamingTelligence 适配器
          ▲                       ▲
          │                       │
          └────── 查询结果 ◄── 内置后台任务循环
```

| 组件 | 当前职责 | 源码 |
| --- | --- | --- |
| API 与工作台 | Workspace、Session、模型设置、搜索、提问、回放及进度展示 | [`api.py`](../clothosdb/api.py)、[`web/`](../clothosdb/web/) |
| MCP 服务 | 将时间线、证据、问答和写入操作提供给 AI 编辑软件 | [`mcp_server.py`](../clothosdb/mcp_server.py) |
| Service | 协调写入、任务、缓存、模型调用和证据选择 | [`service.py`](../clothosdb/service.py) |
| Database | SQLite 事务、任务领取、水位、FTS5 和场景缓存 | [`db.py`](../clothosdb/db.py) |
| MediaStore | 文件校验、哈希存储、FFmpeg 抽帧和缩略图 | [`media.py`](../clothosdb/media.py) |
| LiveIngest | 拉取 RTSP/RTMP/HLS/HTTP 视频，切片并追加到开放的 Session | [`live_ingest.py`](../clothosdb/live_ingest.py) |
| 模型适配器 | Qwen 可填写视觉语言模型名；StreamingTelligence 当前只用 `kairos-v2` | [`qwen.py`](../clothosdb/qwen.py)、[`kairos.py`](../clothosdb/kairos.py) |

## 写入与查询路径

**追加：** 客户端上传视频片段或一张图片，可附带 `Idempotency-Key` 与 `expected_start_ms`；也可启动服务端直播源。LiveIngest 用 FFmpeg 把直播源转码成约 10 秒的 H.264 MP4 片段，再通过同一条追加路径写入。服务先校验并保存字节，再在一个 SQLite 事务中确定片段序号、连续时间范围、媒体水位和分析任务。图片当前固定占一秒；视频使用 FFprobe 给出的时长。Session 只有显式调用 `seal` 才停止追加。

**分析：** 内置 worker 领取持久任务。默认每个视频片段按 30 秒窗口切分，以 1 fps 抽帧；模型返回场景描述，系统保存结构化字段、原始输出和实际模型来源。完成连续任务后推进检索水位。重复上传同字节且模型/参数相同的窗口，可命中场景缓存。

**读取：** `/v1/search` 在索引与人工标注上做 FTS5 搜索，并用子串匹配补充；不指定 Session 时可跨 Session 搜索。`/v1/query` 先在指定 Session 找候选片段，再选取带时间戳的画面送给模型回答，附上候选证据。它目前没有向模型发送已存在的整个 Session 记忆。

## 边界与下一步

现在的图片流是“每秒追加一张图、每张图一个任务”。直播采集状态只在进程内，服务重启后需要重新接入；也没有自动断线重连、跨片段聚合或直播背压。Kairos 适配器每次请求创建临时模型会话。要支撑全天直播，需先做**跨追加片段的窗口聚合、持久模型会话/检查点、重试与积压控制**。音频与 OCR 管线、语义/混合检索、精确剪辑、权限和多机存储则是后续层次。

Session 源时间与摄像头采集时间不是一回事。当前只保存从零开始的连续源时间；采集时间、断流空缺与不同轨道的同步尚未纳入格式。见[存储格式](storage-format.zh-CN.md)。
