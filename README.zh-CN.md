<h1 align="center"><img src="docs/assets/clothodb-logo.png" width="56" height="56" align="middle" alt=""> ClothoDB</h1>

<p align="center"><strong>一个可以边录、边查，随时回看原片的视频数据库。</strong></p>
<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong> · <a href="https://streamingtelligence.com/zh/products/clothodb">产品主页</a> · <a href="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg" align="middle"></a></p>

<p align="center"><img src="docs/assets/clotho-cover.jpg" width="900" alt="Clotho 纺出的蓝线逐渐展开成一条胶片。"></p>

用一段录像创建 **Session**，再追加文件或接入直播。每段素材都在同一条时间线上占据自己的位置。搜索一条标注，或针对场景提问，点击结果就能跳回对应的原片。

[演示视频](#演示视频) · [本地运行](#本地运行) · [五秒示例](#试用五秒钟的示例) · [开发者指南](#开发者指南)

## 演示视频

[![播放 ClothoDB 产品演示（中文字幕）](https://streamingtelligence.com/assets/videos/clothodb/v1/poster.jpg)](https://streamingtelligence.com/zh/products/clothodb#clothodb-demo)

[▶ 观看完整演示 · 中文字幕 · 1 分 51 秒](https://streamingtelligence.com/zh/products/clothodb#clothodb-demo) — 跟着头盔相机看一场山地速降，再从时间线上的精彩片段跳回骑手落地的那一刻。

## 可以用它做什么

| 任务 | 在 ClothoDB 中怎么做 |
| --- | --- |
| 采集直播 | 接入 RTSP、RTMP、HLS 或 HTTP 视频源。FFmpeg 大约每十秒写入一段，采集期间就能回看前面的录像。 |
| 跨录像找画面 | 搜索场景描述和带时间戳的人工标注。可以查整个资料库，也可以限定到某个 Workspace 或 Session。人工标注保存后即可检索。 |
| 核对视觉问答 | 针对一个 Session 提问。点回答旁的证据卡，或选中时间线上对应的区间，都能回到同一段原片。 |
| 接入 AI 编辑器 | 通过 MCP 读取时间线、获取原片链接、追加本机文件或控制直播采集。支持 stdio 和本机 Streamable HTTP。 |

## 本地运行

准备 **Python 3.11 或更高版本**，并确认终端能运行 **ffmpeg** 和 **ffprobe**。采集、回放和搜索人工标注都无需模型密钥。

```sh
git clone https://github.com/StreamingTelligence/ClothoDB.git
cd ClothoDB
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/uvicorn clothosdb.api:app --host 127.0.0.1 --port 8765
```

打开[本机工作台](http://127.0.0.1:8765/)。把第一段视频拖进资料库即可创建 Session，再把第二段拖进详情页就能追加。同一服务也提供[可直接试调的 API 文档](http://127.0.0.1:8765/docs)。

### 试用五秒钟的示例

保持服务运行，在第二个终端进入仓库根目录，运行[示例脚本](examples/first_session.py)。脚本会自行生成测试视频。

```sh
.venv/bin/python examples/first_session.py
```

脚本先写入两秒测试画面，再追加三秒彩条，给第二段添加标注，然后搜索 `SMPTE`。**命中区间是整条时间线的 00:02–00:05。** 打开终端输出的 Session 链接，点击标注，就会从第二个源文件 `bars.mp4` 的第一帧开始回放。

![本机工作台中选中的彩条原片、两段时间线，以及位于 00:02–00:05 的人工标注](docs/assets/session-workspace.png)

## Session 的工作方式

- **追加与封存。** Workspace 用于归拢同一项目的多个 Session。每个 Session 在封存前都可以追加素材。停止直播采集后，可以追加文件或封存。服务重启后需要重新接入直播源。
- **保存与索引。** SQLite 保存元数据和标注，原片存在本机磁盘上。`media_committed_until_ms` 表示视频存到了哪一毫秒，`searchable_until_ms` 表示从起点连续完成索引的位置。
- **模型分析。** 要自动描述场景或针对画面提问，在工作台顶部的模型设置中选择 Kairos v2 或支持图像输入的 Qwen 模型。默认每秒抽一帧，在每段素材内按最长三十秒的窗口送入模型。缺少密钥时任务显示 `blocked`，配置后可在详情页重试。

项目名取自希腊神话中纺出生命之线的 [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186)。在 ClothoDB 里，这根线就是贯穿整次拍摄的 Session 时间线。

## 开发者指南

| 指南 | 内容 |
| --- | --- |
| [HTTP API 与模型配置](docs/http.zh-CN.md) | 追加起点、幂等键、直播采集、检索、提问和模型设置 |
| [MCP 接入](docs/mcp.zh-CN.md) | 编辑器配置、工具和 Session 资源 |
| [架构说明](docs/architecture.zh-CN.md) | 后台任务、场景缓存和模型适配器 |
| [存储格式与时间](docs/storage-format.zh-CN.md) | 源时间区间、本机文件与备份 |

0.3.0 版 API 使用名称 `clothoSDB`，Python 包名为 `clothosdb`。当前版本是单机单用户服务，各 Workspace 共享模型配置，服务没有账号鉴权。

在同一环境中安装测试依赖后，可运行仓库测试。

```sh
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
```

## 许可证

ClothoDB 由[源流智能实验室](https://streamingtelligence.com/zh)开源，采用 [Apache 2.0 许可证](LICENSE)。托管模型的访问权与 StreamingTelligence 商标的使用许可需另行取得。

## Star 增长趋势

<p align="center">
  <a href="https://www.star-history.com/#StreamingTelligence/ClothoDB&amp;Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=StreamingTelligence/ClothoDB&amp;type=Date&amp;theme=dark">
      <img alt="ClothoDB 的 GitHub Star 数量随时间的变化" src="https://api.star-history.com/svg?repos=StreamingTelligence/ClothoDB&amp;type=Date">
    </picture>
  </a>
</p>
