<h1 align="left"><img src="docs/assets/clothodb-lockup.svg" width="380" alt="ClothoDB"></h1>

<p><strong>一个可以边录、边查，随时回看原片的视频数据库。</strong></p>
<p><a href="README.md">English</a> · <strong>简体中文</strong> · <a href="https://streamingtelligence.com/zh/products/clothodb">产品主页</a> · <a href="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/StreamingTelligence/ClothoDB/actions/workflows/ci.yml/badge.svg" align="middle"></a></p>

<p><img src="docs/assets/clotho-cover.jpg" width="900" alt="Clotho 纺出的蓝线逐渐展开成一条胶片。"></p>

项目名取自希腊神话中纺出生命之线的 [Clotho](https://www.getty.edu/cona/CONAIconographyRecord.aspx?iconid=901002186)。在 ClothoDB 里，这根线就是贯穿整次拍摄的 Session 时间线。

<p>
  <a href="https://streamingtelligence.com"><img alt="官网" src="https://img.shields.io/badge/Website-streamingtelligence.com-111111?style=flat-square&amp;logo=googlechrome&amp;logoColor=white"></a>
  <a href="https://discord.gg/MpjcJE54dc"><img alt="Discord" src="https://img.shields.io/badge/Discord-Community-5865F2?style=flat-square&amp;logo=discord&amp;logoColor=white"></a>
  <a href="https://x.com/StreamingTLab"><img alt="X" src="https://img.shields.io/badge/X-%40StreamingTLab-000000?style=flat-square&amp;logo=x&amp;logoColor=white"></a>
</p>

## 演示视频

[![播放 ClothoDB 产品演示（中文字幕）](https://streamingtelligence.com/assets/videos/clothodb/v1/poster.jpg)](https://streamingtelligence.com/zh/products/clothodb#clothodb-demo)

[▶ 观看完整演示 · 中文字幕 · 1 分 51 秒](https://streamingtelligence.com/zh/products/clothodb#clothodb-demo) — 跟着头盔相机看一场山地速降，再从时间线上的精彩片段跳回骑手落地的那一刻。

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

## 试用五秒钟的示例

把两段录像追加到同一个 **Session**：先是两秒的测试画面，再是三秒的彩条。在第二段写下标注 `Signal check: SMPTE color bars appear.`，然后搜索 `SMPTE`。

**结果：命中 00:02–00:05，点开后从 `bars.mp4` 的第 0 秒开始播放。** 搜索结果里的时间从整次录制的起点算起，播放器打开的是这段标注对应的源文件。

保持服务运行，在第二个终端进入仓库根目录，运行[五秒示例](examples/first_session.py)。它会生成两段视频、追加到新 Session、写入标注并执行搜索，无需模型密钥。

```sh
.venv/bin/python examples/first_session.py
```

终端输出中应包含以下三行：

```text
test-pattern.mp4: [0, 2000) ms
bars.mp4: [2000, 5000) ms
Found: Signal check: SMPTE color bars appear. [2000, 5000) ms
```

打开终端输出的 Session 链接，点时间线下方的 SMPTE 标注。播放器会选中第二段彩条，Session 时钟显示 00:02 / 00:05。

![本机工作台中选中的彩条原片、两段时间线，以及位于 00:02–00:05 的人工标注](docs/assets/session-workspace.png)

## 在工作台和编辑器中使用

### 直播还在录，能回看哪一段？

把 RTSP、RTMP、HLS 或 HTTP 视频源接入一个开放的 Session。FFmpeg 大约每十秒写入一段。上一段写入后，就能在时间线上选中并回放，同时继续采集下一段。停止采集后，还可以追加相机里的文件；素材齐全后再封存 Session。服务重启后需要重新接入直播源。

Session 详情分别显示录像和索引进度。新录像已经能播放时，场景描述可能仍在生成。人工标注保存后即可检索，可按 Session、Workspace 或整个资料库搜索。

### 怎样核对模型给出的时段？

在顶部的模型设置中配置 Kairos v2 或支持图像输入的 Qwen 模型，然后针对当前 Session 提问，例如“骑手在哪一段落地？”。模型会收到抽样画面。回答旁的证据卡和时间线上对应的引用都能打开同一段原片，可回放核对落地的确切时刻。

检索有命中时，证据指向候选时段；没有命中时，回答列出实际提供抽样画面的参考片段。分析任务若因缺少密钥显示 `blocked`，补好密钥后可在详情页重试。[模型配置与证据字段](docs/http.zh-CN.md)

### 编辑器怎样取回原片？

支持 MCP 的编辑器通过 stdio 或本机 Streamable HTTP 接入后，可调用 `get_timeline` 读取一个 Session 的指定时段。在五秒示例中，读取 `[2000, 5000)` 毫秒就能定位彩条片段，再用返回的 `download_url` 读取原片。编辑器也可以追加本机文件或控制直播采集。[MCP 工具与接入示例](docs/mcp.zh-CN.md)

用一段录像创建 **Session**，再追加文件或接入直播。每段素材都在同一条时间线上占据自己的位置。搜索一条标注，或针对场景提问，点击结果就能跳回对应的原片。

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
