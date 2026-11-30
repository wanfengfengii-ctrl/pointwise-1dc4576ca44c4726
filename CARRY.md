# 相邻卡余词接读

控台和屏端沿用 README.md 的启动命令、独立库和 JSON HTTP 入口。本文中 A、B 指开场选定的前卡和后卡。以下字段只用于接读卡对，未选接读的场次仍使用原接口及响应。

| 入口 | 请求和可见结果 |
| --- | --- |
| 控台 `POST /open` | 在原开场请求中可加 `"carry":{"from":"A","to":"B"}`。两卡须在同一段内依次相邻，一场只选一对。成功回包多给 `carry_policy`，`on_accept` 表示以屏端受理接读为界，`on_target` 表示以 B 首次实显或空结为界。 |
| 屏端 `POST /read-word` | 传 `number`、`emission` 和 `word`，其中后两项是已显卡的实显号和封存词身份。成功返回首执，含 `number`、实际 `card`、`emission`、`word` 及 `coverage`。`coverage` 中每项含原 `request` 和原 `card`。 |
| 控台 `POST /carry` | 传 `number`、`from`、`to`。办理选定卡对时，A 须已实显，B 等申请受理后发卡。成功回包含原号、两卡、`status` 为 `accepted` 和 `policy` 为开场公布的口径。在 `on_target` 下，申请受理后仍等待 B 的实际结果确定截点。 |
| 控台 `POST /emit` | B 仍传 `number`、`card`。成功实显沿用 `status` 为 `lit` 及 `emission` 对象，B 的 `coverage` 每项含 `request`、`word` 和原 `card`。无有效词时 `status` 为 `empty`，没有实显号。 |
| 控台 `GET /lookup` | 用原 `number` 查询提请。这对卡的有效提请待实读时为 `pending_read`。履约为 `fulfilled`，`card` 仍是原卡，`emission` 指实读对应的实显，`read` 是上述首执，含实际读词卡。原编辑待查、撤回及拒绝的含义照旧。 |
| 控台 `POST /close` 和 `GET /report` | 已知仍欠接读或实读时闭场返回 409。办妥后，报告的 `emissions` 保留原实显，`requests` 中履约项保留 `read`。报告另有 `carry`，含申请 `number`、`from`、`to`、`policy` 和实际转入 B 的原提请号列表 `transferred`。 |

待核时 HTTP 202。同号同参可续办或复领，已登记号改参返回 409。接读截点后，A 已成首执仍可按原号复领。A 的未确认词在截点后首次确认返回 409。同一实显同一词最多有一张首执。接读卡 B 只把相同词身份合为一行，来源仍逐笔可查。

## 现场例子

用同一封存词版开一个含 A、B 的共读段。P1 在 A 提请慢读，P2 在 A 提请重读，P3 在 B 提请重读。亮 A 并在屏端确认慢读。申请接读后发 B，B 只显一行重读。B 的重读首执覆盖 P2 和 P3，两笔查单返回同一首执。B 只亮过而未读时仍欠两笔，不能闭场。A 原实显仍列 P1 和 P2。

也可让申请成功但扣下回包。B 尚未实显时停控台，在屏端尝试确认 A 的重读。采用 `on_accept` 时应返回 409，之后 B 仍承接 P2。采用 `on_target` 时 A 可确认，之后 B 的这一行只覆盖 P3。B 实显失答后，重开按发卡原号可得同一实显。若 A 两词先已确认且 B 无本卡提请，则可空结，屏端流水只有 A。

`python3 -B carry_fixture.py` 对同一议程运行普通场对照并输出 B 实显和 P2 原归属。接读实现后，`python3 -B carry_fixture.py --feature` 可运行上面的接读场。脚本使用新建的双库，支持在首次实显后扣回包、停控台以及使用原库重开。
