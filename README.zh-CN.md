# ClothoDB

[StreamingTelligence Lab](https://streamingtelligence.com) · [English](README.md) / **简体中文** · [![CI](https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg)](https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml)

![Clotho 手中的蓝线从纺锤延伸，逐渐展开成一条胶片](docs/assets/clotho-cover.jpg)

**ClothoDB 是一个可以边写入、边检索的视频数据库。** 用一段录像创建 Session，再把下一段素材或直播接进来，所有片段都排在同一条时间线上。搜索一条标注，或针对画面提问，就能拿到相关时段和原片链接，回看当时发生了什么。

名字取自希腊神话中纺出生命之线的 [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186)。在这里，这根线就是 Session，直到主动封存才停止追加。0.3.0 版 API 使用名称 `clothoSDB`，Python 包名为 `clothosdb`。

[观看产品演示（中文字幕，1 分 51 秒）](https://streamingtelligence.com/zh/products/clothodb#clothodb-demo) · [本地运行](#本地运行) · [试用五秒钟的示例](#试用五秒钟的示例) · [HTTP 使用指南](docs/http.zh-CN.md) · [MCP 编辑器接入](docs/mcp.zh-CN.md)

## 本地运行

准备 Python 3.11 或更高版本，并确认终端能运行 `ffmpeg` 和 `ffprobe`。以下命令会在本机启动单用户服务。

```sh
git clone https://github.com/StreamingTelligence/ClothoDB.git
cd ClothoDB
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

打开[网页工作台](http://127.0.0.1:8765/)，把视频拖进资料库即可创建 Session。进入详情页后再拖入一段视频，它会接在前一段的末尾。左侧的 Workspace 用来按项目整理 Session。服务也提供可直接试调接口的 [API 文档](http://127.0.0.1:8765/docs)。

## 试用五秒钟的示例

保持服务运行，在第二个终端进入仓库根目录。示例用 FFmpeg 生成素材，无需准备视频或模型密钥。

```sh
.venv/bin/python examples/first_session.py
```

脚本先写入 2 秒测试画面，再追加 3 秒彩条。它给第二段添加人工标注，然后搜索 `SMPTE`。命中结果落在 **Session 的第 2 至 5 秒**，原片链接指向第二段 `bars.mp4`。打开终端输出的 Session 链接，即可看到两个片段和这条标注。每次运行都会创建一个新 Session。[查看示例源码](examples/first_session.py)

![本机工作台中的五秒示例，可见原片、Session 时间线以及带起止时间的人工标注](docs/assets/session-workspace.png)

## 使用持续增长的时间线

| 要做的事 | 实际行为 |
| --- | --- |
| 接入直播 | 支持 RTSP、RTMP、HLS 和 HTTP 视频地址。FFmpeg 大约每 10 秒写入一个视频片段。停止采集后可以手动追加或封存 Session。服务重启后需要重新接入直播源。 |
| 查看分析进度 | `media_committed_until_ms` 表示已存到哪一毫秒，`searchable_until_ms` 表示从起点连续完成分析的位置。人工标注保存后即可搜索。 |
| 找到一段画面 | 文本检索覆盖场景描述和人工标注，可以跨 Session，也可以限定 Workspace 或 Session。视觉问答针对单个 Session，返回候选时段和可回看的原片链接。 |
| 接入 AI 编辑器 | MCP 客户端可以读取同一条时间线、获取媒体链接、追加本机文件和控制直播采集，支持 stdio 和本机 Streamable HTTP。 |

需要自动描述场景或针对画面提问时，在顶部「设置」中选择 StreamingTelligence 的 `kairos-v2` 或支持图片输入的 Qwen 模型。服务将抽取的画面发送给所选模型。默认每秒抽一帧，在每个片段内按最长 30 秒的窗口分析。需要确定事件发生的精确时刻时，可以沿返回的区间回看原片。未配置密钥时，分析任务显示 `blocked`，配置后可在 Session 详情页重试。

## 开发者指南

| 文档 | 内容 |
| --- | --- |
| [HTTP 与模型配置](docs/http.zh-CN.md) | 追加起点、幂等键、直播采集、搜索、提问和模型设置 |
| [架构说明](docs/architecture.zh-CN.md) | API、后台任务、场景缓存、模型适配器与当前能力边界 |
| [存储格式与时间](docs/storage-format.zh-CN.md) | 源时间区间、SQLite 记录、媒体文件与备份 |
| [MCP 接入](docs/mcp.zh-CN.md) | 编辑器配置、工具和 Session 资源 |

当前版本使用单机 SQLite 和本地文件。Workspace 用于分组，共享这台服务的模型配置。服务目前没有账号鉴权。需要运行仓库测试时，安装测试依赖后执行 pytest。

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
```

## 许可证

源码采用 [Apache License 2.0](LICENSE)。托管模型与服务的访问权另行提供。使用 StreamingTelligence 名称和标志作为商标须另行取得许可。
