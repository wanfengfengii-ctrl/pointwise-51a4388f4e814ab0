# 单屏双带校屏

校屏单沿用 README.md 的场次、屏位、实显与 P6 RGB8 格式。模拟校屏员依次发出曝光开始、实采结束和交报请求，每笔请求对应一个现场动作。留影请求及交班册保持原有办理方式。

## 请求与回件

`POST /screen-check` 接收 JSON。各动作均传 `action` 和 `check_id`，再附下表字段。标识遵循原服务的文本约定。

| `action` | 追加字段 | 办理 |
| --- | --- | --- |
| `open` | `show_id`、`screen` | 为当前已实显至少两行的场次屏位开单。同场同屏最多一张 `pending` 单。 |
| `start` | `band`、`sample_id` | `band` 为 `top` 或 `bottom`。每带只受理一个采样号，先测哪一带均可。首带开始时以当时实显的任次为准，所测画面须至少有两行。 |
| `finish` | `sample_id`、`rgb_b64` | 实采结束并提交该带实际测得的一行原始 RGB 字节。Base64 内没有 P6 头，解码后恰有原画宽度乘 3 个字节。 |
| `report` | `sample_id` | 交回该单已经实采结束的原报告。允许两带不同时间到达。 |
| `inspect` | 无 | 按号读校屏单进度及结果。 |

成功请求返回 HTTP 200 和单据视图。`check_id` 为校屏单号，`policy` 为 `continuous` 或 `per_band`，全服务择一并维持同一口径。`bands` 按 `top`、`bottom` 各列 `unstarted`、`exposing`、`sampled` 或 `reported`。`status` 为 `pending`、`interrupted`、`mismatch` 或 `issued`。`certificate` 在 `issued` 时返回固定签件，含 `show_id`、`screen`、`frame_id`、`operation_id` 和 `samples`，其中 `samples` 以 `top`、`bottom` 为键给出原采样号。其余状态的 `certificate` 为 `null`。

采样号在校屏业务内唯一。同号同参重投可以读回当前进度或原终局，继续沿同单办理后续动作。重开同库照常。同号改参、同场同屏另开待结单、越过实采交报或为已中断单首次采样返回 409。未知场、单或采样号返回 404。字段、屏位、图像行数、Base64 或实采长度不合格式返回 400，未出画的屏不能开单。含错色但长度正确的 RGB 可实采。收到两带原报告后，按原画首行和末行各自逐字节核对，失配为 `mismatch`。

## 曝光期间的放映

任一带曝光开始后，直至本带实采结束，同场同屏本来可办的新 `/present` 返回 409，保留该请求的首次办理资格及预备位置。原执复领、预备和另一屏的放映按原规则处理。用新操作号再次出画构成新的实显任次，即使帧号和像素相同。

采用 `continuous` 时，自首带开始至双带采完持续保护原画。采用 `per_band` 时，已结束一带且下一带尚未开始的间隙可以翻屏，成功翻屏即中断仍欠实采的旧单。回显旧图仍无法恢复已中断单。已采完的一带可以迟交原报告，单据保持 `interrupted`。

两带均已实采结束时，正常翻屏继续。先后交报如何穿插翻屏都按该单的原实显任次和原采样核定。只有两带均已交报并通过同一任次的逐行核对才签出校屏件。

## 样例与运行

samples/screen_check.json 提供第 8 幕的 Band-A 和 Band-B，两张图各两行两列。Band-A 首行开头含空白像素字节。`python3 -B screen_check_example.py` 将样例录入临时库，经 HTTP 显示辅屏 A→B→A 的三笔独立实显以及主屏原执。

功能接通后，`python3 -B screen_check_example.py --feature` 可直接复演同一场的联动。先在辅屏出 A 并开始上带曝光，阻挡已预备的换 B 请求。曝光中可以复领旧出画原执并办理主屏。补齐两带实采后重试换 B，随后交下带、重开、交上带，签件仍指向出 A 的原执。另一单只采完上带就申请换画，按公布口径继续旧单或报告中断。另用长度正确但来自另一幅画的行核对失配结果。

原回归命令为 `python3 -B check_project.py`，原留影演示为 `python3 -B -m tests.support`。运行清单 .pointwise-runtime.json 使用 `api` 类型，`start` 绑定环回地址，`readiness_path` 为 `/healthz`。`setup` 为准备命令数组，`verify` 和 `demo` 各是一条参数数组命令，分别运行回归和样例。也可用 `python3 -B serve_local.py --port 8080 --db show.sqlite3` 启动服务。
