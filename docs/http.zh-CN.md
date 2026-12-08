# HTTP 使用指南

[English](http.md) · [仓库首页](../README.zh-CN.md) · [MCP 接入](mcp.zh-CN.md)

按首页说明启动服务，在同一终端、仓库根目录下依次执行命令。上传示例使用你自己的 `initial.mp4`、`next.mp4` 和 `frame.jpg`。也可以直接运行[自带测试素材的示例](../examples/first_session.py)。本机的 [API 文档](http://127.0.0.1:8765/docs)列出了请求和响应字段。

## 创建并延长 Session

先在默认 Workspace 创建 Session，再写入第一段视频。上传接口返回片段 ID、起止时间和原片地址 `media_url`。时间单位为毫秒，以 Session 起点为零。

```sh
API=http://127.0.0.1:8765
SID=$(curl -fsS "$API/v1/sessions" -H 'Content-Type: application/json' \
  -d '{"title":"Review session"}' | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["id"])')
SESSION="$API/v1/sessions/$SID"
curl -fsS "$SESSION/media?expected_start_ms=0" \
  -H 'Idempotency-Key: initial-video' -F 'file=@initial.mp4'
```

`/media` 和 `/chunks` 都可以追加视频。下一段的起点可以取上一次响应中的 `end_ms`，也可以从 Session 读取已提交的位置。若其他写入方已推进时间线，起点检查会返回 HTTP 409。同一 Session 内，用相同幂等键重传相同内容会返回原片段。

```sh
committed_end() {
  curl -fsS "$SESSION" | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["media_committed_until_ms"])'
}
curl -fsS "$SESSION/chunks?expected_start_ms=$(committed_end)" \
  -H 'Idempotency-Key: second-video' -F 'file=@next.mp4'
curl -fsS "$SESSION/frames?expected_start_ms=$(committed_end)" \
  -H 'Idempotency-Key: first-frame' -F 'file=@frame.jpg'
```

每张图片占一秒，追加时必须提供 `expected_start_ms`。素材全部写完后，可调用 `POST /v1/sessions/{id}/seal` 封存。

## 接入直播源

在服务所在机器上调用以下接口，把示例地址换成可访问的直播源。采集在后台运行，可以读取状态和已写入的片段数，素材足够后再请求停止。

```sh
curl -fsS "$SESSION/live" -H 'Content-Type: application/json' \
  -d '{"url":"rtsp://camera.example/live"}'
curl -fsS "$SESSION/live"
curl -fsS -X POST "$SESSION/live/stop"
```

等待采集结束后，再手动追加文件或封存。停止采集后 Session 仍然开放。采集状态保存在服务进程中，重启后需要重新接入视频源。

## 搜索和提问

`GET /v1/search` 检索场景文本和人工标注，可用 `session_id` 或 `workspace_id` 限定范围。命中记录包含 Session、片段、源时间区间和原片地址。要写入审片笔记或转录文本，可向 `$SESSION/annotations` 提交 `chunk_id`、`start_ms`、`end_ms` 和 `text`。标注起止时间必须位于该片段内。

```sh
curl -fsS -G "$API/v1/search" --data-urlencode 'query=红色汽车' --data-urlencode "session_id=$SID"
curl -fsS "$SESSION/jobs"
curl -fsS "$API/v1/query" -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"$SID\",\"question\":\"红色汽车在什么时候出现？\"}"
```

针对画面提问需要先配置模型。响应中的 `indexed_candidate` 指向检索命中的候选区间。检索没有命中时，`sampled_context` 指向实际提供了抽样画面的片段。默认每次最多向模型发送 120 帧，`sampling_capped` 表示是否进一步降采样。可打开原片链接核对答案。

## 模型与存储配置

| 设置 | 作用 |
| --- | --- |
| `CLOTHOSDB_MODEL_PROVIDER` | 可选 `qwen` 或 `streamingtelligence`。新安装在环境中同时找到两种密钥时会优先选择 Qwen。 |
| `DASHSCOPE_API_KEY` | 启用 Qwen 适配器。默认使用北京端点的 `qwen3.8-flash`。用 `CLOTHOSDB_QWEN_MODEL` 和 `CLOTHOSDB_QWEN_BASE_URL` 更换支持图片输入的模型或地域。 |
| `STREAMINGTELLIGENCE_API_KEY` | 启用 StreamingTelligence 适配器，当前固定为 `kairos-v2`。 |
| `CLOTHOSDB_WORKERS` | 并发分析任务数，可设为 1–4，默认 2。 |
| `CLOTHOSDB_DATA_DIR` | 指定 SQLite、媒体、抽帧缓存与私有配置的运行目录。默认位置与备份要求见[存储格式](storage-format.zh-CN.md)。 |

网页工作台保存的配置立即生效，适用于本机全部 Workspace。密钥存入运行目录中的 `model-settings.json`，设置接口只回传密钥配置状态。配置适配器后，界面统一显示「Kairos v2」。可通过 `/healthz` 查看当前提供方和模型，在每条场景记录中查看实际生成它的模型。Qwen 的模型可用性取决于地域和账号。[Model Studio 视觉模型说明](https://help.aliyun.com/en/model-studio/qwen-vl-compatible-with-openai)

如果任务因缺少密钥而阻塞，配置好模型后，可以点击详情页的重试按钮，或调用 `POST /v1/sessions/{id}/index/retry`。刷新资料库会隐藏此前已完成分析的 Session，仍可通过保存的 Session 链接或 API 打开。
