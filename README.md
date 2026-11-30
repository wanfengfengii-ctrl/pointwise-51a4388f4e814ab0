# 青禾社区影展双屏留影服务

青禾影展值班组用这项服务核定场册、独立推屏、记录讲解员按键时的双屏画面，并在收场后冻结交班册。服务使用 Python 3.11 标准库、SQLite 和本机模拟屏幕。

## 运行

在项目目录中执行以下命令。`--db` 指定 SQLite 文件，`--port` 指定环回服务端口。端口为 0 时系统分配空闲端口，启动行会显示实际端口。重复打开同一数据库保留已登记素材、实显记录、留影和册面。服务启动时不导入样例。

```text
python3 -B -m display.server --db show.sqlite3 --port 8080
```

完整正常回归入口由控制台物化。

```text
python3 -B check_project.py
```

演示命令在临时数据库中显式导入 `samples/show.json`，走真实 HTTP 请求，核对待核、异幕、同幕原图和交班册后输出场景结果。也可在项目目录中直接运行测试发现入口。

```text
python3 -B -m tests.support
python3 -B -m unittest discover -s tests -t .
```

## JSON HTTP 契约

所有已列出的成功响应为 HTTP 200。POST 接收 UTF-8 JSON 对象。GET 的参数通过 URL 查询串传入。同一字段只传一次。失败返回 `{"error":"业务错误码"}`。请求格式或取值无效为 400，记录不存在或不可取件为 404，复用同一业务号提交不同参数为 409。标识和来源为非空 UTF-8 字符串，首尾不留空白。屏位为 `main`（主屏）或 `aux`（辅屏）。

| 方法和路径 | 字段 | 响应 |
| --- | --- | --- |
| `POST /intake` | `frame_id`, `source`, `width`, `height`, `content_b64` | 帧号、来源、尺寸和原图摘要 |
| `POST /release` | `show_id`, `scenes` | 固定场册，`showbook_id` 等于 `show_id` |
| `GET /release` | `show_id` | 固定场册和逐幕屏位候选 |
| `POST /stage` | `show_id`, `screen`, `frame_id` | 此屏预备的帧号和幕号 |
| `POST /present` | `show_id`, `screen`, `frame_id`, `operation_id` | 原实显回执，包括 `scene` 和 `sequence` |
| `GET /current` | `show_id`, `screen` | 当前实显帧、幕号、序号，未开屏返回 `null` |
| `POST /request` | `show_id`, `capture_id` | 首次按键或原留影状态 |
| `GET /status` | `capture_id` | 核验原留影并返回状态 |
| `GET /download` | `capture_id`, `screen` | 已签留影的逐屏原件，含 `content_b64`、`sha256`、尺寸、来源和实显出处 |
| `POST /close` | `show_id`, `book_id` | `pending` 和待结号列表，或 `sealed` 和固定册面 |
| `GET /book` | `book_id` | 已封册面的 `display`、`issued`、`mixed` 和册面标识 |
| `POST /device/hold` | `operation_id` | 模拟暂扣已有实显报告，响应 `available: false` |
| `POST /device/release` | `operation_id` | 模拟交还指定原报告，响应 `available: true` |

`POST /intake` 接收 Base64 编码的单幅 P6 RGB8 原文件。无注释头依次为 `P6\n`、十进制宽和高（以一个空格分隔并以换行终止）、`255\n`。像素从上到下逐行排列，每行从左到右，每像素依次为红、绿、蓝三个单字节通道。宽高必须为正整数像素，头部尺寸须与申报逐维一致，后续栅格恰为 `width * height * 3` 字节。第一个像素字节可为空白。摘要覆盖头部和全部栅格。相同帧号重复提交相同来源、尺寸和字节时返回原登记。替换素材使用新帧号。

场册 `scenes` 按输入编排顺序返回。幕号是正整数且在本册唯一。每幕两屏各至少有一个已登记帧号。一个帧号可供两屏各自引用，同一屏在同一场册内只有一个候选位置。样例第 8 幕辅屏有两个换画候选。以下是该样例的场册请求体，使用前须先登记样例五张图。

```json
{
  "show_id": "qinghe-78",
  "scenes": [
    {"scene": 7, "screens": {"main": ["M7"], "aux": ["A7"]}},
    {"scene": 8, "screens": {"main": ["Z8"], "aux": ["A8", "A8-new"]}}
  ]
}
```

一个新的实显操作消费指定屏的预备位置。模拟翻转以服务事务提交为可见边界。每屏序号从 1 独立递增，重放同号同参的原操作直接返回原执，保留后来实显和预备。成功实显默认使对应报告可用。演示通过扣留和交还接口确定性地调整指定实显报告的可用性，当前画面不受影响。

留影状态为 `pending`、`issued` 或 `mixed`。待核记录可经查单、同号同场重投或结册继续核验，在原按键取得两屏证据后才能进入终局。终局响应的 `screens` 按屏位给出原帧号、序号、幕号和实显操作号，只有 `issued` 允许取图。如果按键时一屏尚未实显，本次留影保持待核。留影号固定首次有效按键，实显、留影和结册的操作号各在其入口内全局唯一。

结册在同一事务中续办本场待核留影并检查待结。待结册号可按原号重试，期间经 `GET /book` 返回 404。正式册按屏位和整数序号保留实显，并分别列出 `issued` 和 `mixed` 留影的原出处。已封册按原号重投和查询始终返回原册，后续发生的放映可以用新的册号另行汇总。

## 模块与样例

`frames` 管原始素材，`program` 管冻结场册及屏位归属，`display` 管实显账、当前画面和按键依据，`capture` 管待核与签件，`handover` 冻结交班读本。样例图由 `samples/show.json` 的整数尺寸与 RGB 十六进制数据构成，`tests/support.py` 通过公开登记入口导入。原回归包含尺寸互换拒绝、预备与实显分离、操作原执、迟到报告、重开续办、按屏原图及 11 笔实显的整数册目顺序。
