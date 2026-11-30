# 河畔朗读会提示服务

主持人从纸面校样发布词表，按当天议程开场。参与者按具名卡提请或撤回，带读员预览合卡并发卡。主持人根据实际亮屏及逐笔结论归档。服务使用 Python 3.11 标准库，在本机以两个独立 SQLite 文件保存控台和屏端事实。

## 运行

```text
python3 -B check_project.py
python3 -B demo.py
```

`check_project.py` 由控制台物化，运行 `tests` 包的完整回归。演示读取 `samples/saturday.json`，启动两个环回 HTTP 服务，把两份库放入独立临时目录，并输出预览、实显、逐笔查单和报告。可以编辑样例或通过 `python3 -B demo.py --sample samples/saturday.json` 指定项目内样例。每次演示使用新库。

手动运行时分别在两个终端启动，随后向 `127.0.0.1:8090` 提交控台业务请求。

```text
python3 -B -m display.http_screen --db screen.sqlite3 --port 8091
python3 -B -m sessions.http_api --db console.sqlite3 --port 8090 --screen-port 8091
```

一套控台使用一套配对的屏端。使用原路径重启，初始化只补齐缺失的表和索引，已经保存的事实与报告仍可查。屏端记录即本地应用的实显事实。服务监听环回地址，屏端交接供配对控台使用。

## 控台 JSON HTTP

标识由字母、数字及 `._:-` 组成，以字母或数字开头。POST 传 JSON 对象，字段如下。查询参数需按通常的 URL 编码传入。

| 方法与路径 | 输入 | 业务返回 |
| --- | --- | --- |
| `POST /publish` | `proof`、`words`，每项含 `word`、`text`、`position` | `published` 和封存 `version`。同校样同参复领，异参冲突 |
| `GET /wordbook?version=V-saturday` | `version` | 该封存版的校样号、词文和顺位 |
| `POST /open` | `session`、`version`、`segments`，每段含 `segment`、`cards` | `open`、场次、绑定版及从 1 开始的段序。卡号在这套控台内唯一 |
| `POST /request` | `number`、`card`、`word` | 提请编辑记录，首次正式受理为 `accepted` |
| `POST /withdraw` | `number`、`request` | 成功为 `withdrawn`，`request` 指原提请号 |
| `POST /preview` | `card` | `preview`、绑定版、当前 `gate`、暂定词列与逐笔来源 |
| `POST /emit` | `number`、`card` | `lit` 和 `emission`，或 `empty`、`pending`、`retryable` 状态 |
| `GET /lookup?number=P-B` | 提请、撤回或发卡 `number` | 对应业务记录。逐笔履约返回 `fulfilled` 和实显号 |
| `POST /close` | `session`、闭场 `number` | `closed` 和 `report` 领取号 |
| `GET /report?report=R-close-saturday` | `report` | 冻结的场次、词版、实显、逐笔提请及撤回记录 |

例如 `POST /request` 的请求体可以是 `{"number":"P-A","card":"K1","word":"slow"}`。样例展示了可依次提交的完整输入。

词列按正整数 `position` 严格升序录入，允许顺位留空档。词身份及位置在同一版内唯一，文字须含可见内容。场次固定绑定已封存版。每段至少包含一张卡，一次开场共同保存段与卡，验证失败会回滚整个开场。

提请、撤回、发卡共用一个号码域。校样号与闭场号各有自己的号码域。已登记的同号异参返回 `409 number_conflict`，同参返回对应动作的当前结局。提请的当前履约以 `/lookup` 为准，`/request` 复领本次提请的编辑记录。待查返回 HTTP 202，暂未正式生效。待查编辑重新核验后如被拒绝，按原号返回 `rejected` 和 `reason`。即时输入错误返回 400，未找到返回 404，业务冲突返回 409。错误体含 `error` 和 `detail`。提交后被拒绝的待查操作仍可按原号查询。

## 合卡、失答和闭场

1. 主持人发布校样中按顺位排列的「重读」「放慢」，用本版开出齐读段 K1 和复读段 K2。
2. 甲向 K1 提请「放慢」，乙和丙分别提请「重读」，另一位参与者向 K2 提请「放慢」。
3. 带读员预览 K1，看到「重读、放慢」，逐笔来源仍有三条。
4. 甲正式撤回，丁另行正式提请「重读」。
5. 带读员发 K1 和 K2。K1 只亮「重读」，对应乙、丙、丁。K2 亮「放慢」。
6. 参与者按原号查单。甲为 `withdrawn`，乙、丙、丁各自为 `fulfilled`。实显回包失落时带读员也可按发卡原号查回。
7. 主持人提交闭场号。未结业务已清空时取得领取号。
8. 主持人凭号领取按屏端实际顺位排列的实显和逐笔结论。重开后领取同一结果。

合卡的输入是本版词身份、文字、整数顺位及本卡正式有效原请求。词列按词身份去重，覆盖则保留每笔原号与词身份。预览只使用当次读取的成员。发卡在本地事务中确定本次成员，屏端在独立事务中共同保存卡面、覆盖、实显号、尝试终局和递增的实际实显顺位。该顺位与控台发起和确认顺序无关。

在途同卡编辑随原号登记为 `pending`，暂时保持原有效集合。不同卡继续办理。另一发卡号竞争同一卡的在途尝试时收到 `409 card_busy`，可稍后重试。对待查发卡号执行 `/lookup` 会查结该尝试。屏端查到已亮会返回原回执。能确定未亮时会先持久封止旧尝试，控台结清暂缓编辑并返回 `retryable`，此后可用原号及原卡续办。传输失答继续待查。原号重投 `/emit` 也可查结和续办。已亮卡复领原实显。空卡返回 `empty` 且无实显号，后来有有效请求时可用新发卡号办理。

闭场要求本场待查和待办业务均结清，包含仍可续办的发卡单及正式受理但尚未处理的提请。失败保留开场状态，无报告或领取号。闭场事务冻结报告并登记原号回执，随后按同一领取号返回冻结内容。

屏端 `GET /history?session=riverbank` 返回实际实显顺位，`GET /emission?emission=E-1` 返回指定实显。控台通过本机 `POST /deliver` 和 `POST /settle` 交接同一份尝试输入。两端的测试经实际 HTTP 连接，按提交前后两个位置控制回复，并以原库重开核对流水、查单和报告。
