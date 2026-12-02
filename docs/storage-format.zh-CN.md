# 存储格式与时间约定

[English](storage-format.md) · [返回首页](../README.zh-CN.md) · [架构说明](architecture.zh-CN.md)

**当前状态：内部磁盘格式 v3。** 这份文档描述现有代码实际写入的布局和逻辑约定；SQLite `PRAGMA user_version` 为 `3`。它不是跨实现的交换协议，也尚无导出/导入工具。未来改变物理布局时，可以保持下述 Session 时间语义，并另行定义可移植的 manifest。

## 磁盘布局

运行数据目录在 macOS 上默认为 `~/Library/Application Support/clothoSDB`，其他 Unix 系统默认为 `$XDG_DATA_HOME/clothosdb`（未设置时为 `~/.local/share/clothosdb`）。可用 `CLOTHOSDB_DATA_DIR` 覆盖：

```text
<data_dir>/
  clothosdb.sqlite3          # 元数据、任务、索引、场景缓存；SQLite WAL
  model-settings.json         # 本机模型配置和密钥；权限 0600
  media/<session_id>/<sha256>.<原扩展名>   # 原始上传字节
  samples/<sha256>/00000001.jpg ...     # 默认 1 fps 的抽帧缓存
  samples/<sha256>/fps-<fps>/...        # 非 1 fps 的抽帧缓存
  previews/<chunk_id>-<秒桶>.jpg        # 缩略图缓存
  tmp/                       # 上传临时文件
```

已有早期安装使用 `clotosdb.sqlite3`：如果新文件不存在，程序仍会打开旧文件；本机现有数据已改名为新文件。`chunks.path` 新写入值是相对于运行数据目录的路径；旧版绝对路径若能在当前 `media/` 下找到对应哈希文件，启动时会改为相对路径。因此可以整体移动运行数据目录。`media/` 内的文件按 Session 存储，同一视频跨 Session 上传会各存一份；同一抽帧 FPS 下的 `samples/` 和场景缓存才跨 Session 复用。原始文件与 SQLite 记录共同组成可回放数据；抽帧和缩略图可重建。**不要只备份 SQLite 文件。**

## 逻辑记录

| 记录 | 关键字段 | 约定 |
| --- | --- | --- |
| `workspaces` | `id`, `name`, `created_at` | 项目分组；`default` 为迁移旧 Session 的默认 Workspace |
| `sessions` | `id`, `workspace_id`, `status`, `media_committed_until_ms`, `searchable_until_ms`, `metadata_json` | Session ID 为随机十六进制标识；状态 `open` 或 `sealed` |
| `chunks` | `session_id`, `sequence`, `start_ms`, `end_ms`, `media_type`, `path`, `sha256`, `idempotency_key` | 一次提交的媒体片段；`sequence` 在 Session 内递增；`path` 相对于运行数据目录 |
| `jobs` | `chunk_id`, `start_ms`, `end_ms`, `state`, `attempts` | 某个片段内的分析窗口；状态为 `queued`、`processing`、`blocked`、`failed` 或 `done` |
| `artifacts` | `session_id`, `chunk_id`, 时间范围, `kind`, `text`, `payload_json`, `model`, `model_version` | 场景或人工标注；`model` 保留实际后端模型来源 |
| `artifact_fts` | artifact ID 与文本 | SQLite FTS5 派生索引；可由 artifacts 重建 |
| `scene_cache` | 文件 SHA-256、片段内窗口、模型/版本、FPS、prompt 版本 | 同字节、同参数的场景描述缓存 |

`scene` 的 `payload_json` 包含 `summary` 字符串，以及 `people`、`objects`、`actions`、`on_screen_text` 字符串数组，并保留 `raw_model_output`。模型没有返回合法 JSON 时，原始输出成为 `summary`，数组为空。`annotation` 由人工提交，`model` 记为 `human`。

## 时间与提交语义

- 所有 `*_ms` 是**相对于 Session 起点的源时间**，单位毫秒；区间采用 `[start_ms, end_ms)`。它们不是 UTC、文件创建时间或摄像头采集时间。
- 第一个片段从 `0` 开始；新片段从前一个片段的 `end_ms` 开始。`expected_start_ms` 可作为乐观并发前置条件。当前格式不表示断流空缺、重叠轨道或源文件内部的原始 PTS。
- 视频时长优先取 FFprobe 的首条视频流时长，否则使用容器时长；图片固定占 `1000 ms`。这是索引用的时间范围，不承诺逐帧剪辑精度。
- 保存媒体文件之后，SQLite 事务原子提交片段、任务和 `media_committed_until_ms`。`searchable_until_ms` 只跨越从零开始连续完成的任务，可落后于媒体水位。任务 `done` 表示处理完成，即使该窗口没有可用场景文本。
- 同一 Session 内，相同 `Idempotency-Key` 搭配相同 SHA-256 返回原片段；搭配不同内容会冲突。未提供键时，每次请求都是一次新追加。
- 场景缓存键包含源文件 SHA-256、**片段内**窗口起止、实际模型及版本、抽帧 FPS 和 prompt 版本。它不代表跨请求的模型记忆。

## 兼容边界

`user_version=3` 标识当前 SQLite 表布局、Workspace 分组和相对媒体路径约定。早期未标版本的数据库会执行现有迁移并标为 3；版本高于程序支持值时拒绝打开。表名和缓存目录当前都是**实现细节**，不保证外部程序直接读取后能跨版本工作；稳定的读写入口是 `/v1` API。

真正可移植的 `clothoSDB.session.v1` 导出格式仍待实现。它至少需要版本号、Session/片段顺序、源时间区间、媒体内容哈希与相对 blob 路径、派生结果及实际模型来源，并定义采集时间与断流空缺的表示法。现在不要把运行数据目录当成已发布的交换格式。
