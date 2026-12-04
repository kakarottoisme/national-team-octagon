# 接手说明

给后续任何 AI。**任何看板改动前，先完整阅读本页及 [docs/DESIGN.md](docs/DESIGN.md)**，再读目标文件；涉及数据、策略或调度，再读对应业务规范。小文案改动也不例外，不凭文件名或历史摘要猜。

## 看板修改强制执行入口

- 产品与设计规范以 `docs/DESIGN.md`（design-system-v3）为唯一入口：改版先用「产品与信息架构」确定页面用途，再按「视觉基础」「组件规范」「内容与数据状态」「页面规范」实施，逐项核对「验收清单」。本页负责仓库操作、范围与发布流程；历史改动通过 Git 查询，不写入设计正文。
- 当前视觉合同：仅标题600，正文、表头、控件、Tab、目标数字与建议全部400；默认文本#1f2733、图标底#446b99、重点文字蓝#3f6baf，不加重点底色、下划线或阴影。旧蓝粗及黄色方案已被用户最新授权覆盖，禁止恢复；正文不靠加粗强调。
- 每次开工先记录本次目标、base SHA、授权最小文件集、保留项与验收项；用规范角色对应字体/字号/行高/字重、颜色/Logo、间距/边距/圆角、Tab/标题/表格/控件/图表/弹窗及各状态。不只是“看过规范”，补丁必须按对应条款落地
- 没有现成规格先参照同类组件；确需新增或例外时记录组件、作用域、参数、原因、授权与测试，不把存量CSS偏差变成全局标准。最新用户明确要求优先，未授权不扩改页面、Logo、策略/数据/模拟或真实仓位/历史/调度
- 新增/更改共享项先补 `docs/DESIGN.md` 对应章节并使用共享样式；单页只改局部作用域，禁止复制第二套母版或IC/MO内嵌实现。主页面不放规范/施工说明
- 完成前逐项核授权差异、相关规范与状态、定向测试和发布证据；前端改动同步入口版本并验实际入口，纯文档只核远端文件，不改入口版本、不声称页面重新排版

- 设计与信息表达：[docs/DESIGN.md](docs/DESIGN.md)。副标题独立项统一“ · ”，字号和页眉只改 `dashboard-shell.css`；零、缺失、真实日期、最新/历史选择及ABCD表达均按规范验收。新增共性规则同步补入该规范。
- 前端基础样式只写 `dashboard-base.css`，页眉/字号母版只写 `dashboard-shell.css`；IC/MO面板只写 `ic_mo_panel.js`，页面外链引用，不维护两份实现。旧IC校验/FIFO在`ic_legacy_compat.js`仅留审计测试，生产不加载
- 豆包定时任务：[AUTOMATION.md](AUTOMATION.md)。2026-11-19 主人批准新增三条：盘中刷新自恢复、成交后更新持仓、IC 策略信号变化提醒。2026-11-20另授权期指前台60秒可见刷新与两条既有后台工作流收盘补查；2026-11-23授权归档晚到时仅从已保存Git收盘快照补档，15:12调度与实时抓源窗口不变。除此之外不改规则、窗口和输出。
- 现行IC/MO执行策略：`docs/IC_MO_SIGNAL.md`首节为当前权威，MO买10/卖20分别上限＋滚动退出旧约禁补买；代码、执行链、历史和当前账本必须同版本。用户没有实盘账户，旧手填`holdings.json`不作为组合或提醒差额输入，不再把它称为用户真实账户。旧档案保留，不能按下文旧迁移记录恢复旧参数
- 脚本与字段：[BACKEND.md](BACKEND.md)。

## 这是什么

GitHub Pages 上的捞金自由看板。公开行情写成 JSON，页面只读这些文件。没有下单、没有数据库、没有登录。主人在工位上看，界面保持白底、深黑文本、蓝色图标底与蓝色重点文字，不要做成红绿交易软件。

线上地址：`https://kakarottoisme.github.io/national-team-octagon/`  
`main` 一推，Pages 就重新发布。定时任务也只认 `main` 上的工作流。

## 页面

`dashboard.html` 把下面五个正式视图放进全屏 iframe，地址用 hash，例如 `dashboard.html#margin.html`。`dashboard-tabs.js` 负责切页；单独打开某一页会跳回看板。

| 文件 | 名称 | 读什么 |
|---|---|---|
| `index.html` | 盘面观察 | 国家队七组ETF概览/八格历史读原live、archive-index、minutes及成交基准；大盘只读data/market_turnover.json的同花顺全A（沪深京）883957真实金额/同刻基准；缺方向独立保留，不用沪深/ETF/单指数代理 |
| `margin.html` | 盘后速览 | ETF 份额申赎、两融余额、中信期货代客上榜持仓，分别读 `data/etf_share_flows.json`、`data/margin_balance.json`、`preview-data/official/futures/{IH,IF,IC,IM}.json`；三块日期与筛选独立 |
| `futures-preview.html` | 期指持仓 | `data/ic_mo_strategy.json`（IV30＋B01（B10/S20）＋滚动禁补买的收盘/预判及执行仓）、`data/ic_mo_archive/`（当前默认/旧版留档历史）；旧`ic_strategy.json`与手填`holdings.json`保留，不作为当前组合或提醒差额输入 |
| `risk-preview.html` | 全球风险 | `preview-data/global.json` |
| `market-cycle.html` | 市场顶底 | `data/market_cycle.json`；A股/美股分开，1–3个月价格观察规则，不联动持仓或 IC |

新增独立采集器 `market_cycle.py`（计算模块 `market_factors.py`）与工作流 `market-cycle.yml`：北京官方A股交易日08:20、17:10，只写 `data/market_cycle.json`。factor-v2 顶部/底部各4组8项固定分母，满足比例不叫概率、不映射仓位。先读 `docs/MARKET_FACTORS.md`；固定分箱历史检验与上线后版本留痕分开，旧v1观察不删除。现有六项豆包定时任务及四页数据写入器不变。当前仅价格衍生证据，不把实现波动当VIX，不复制受限MOVE/CDS/GEX。

`etf-flows.html` 只保留旧链接跳转到申赎两融的份额申赎段，不再是第五个 Tab。国家队官方持仓与 ETF 明细已按主人要求从界面移除；已核验数据文件保留，不再由页面读取。

文件名带 preview 的期指页和风险页就是正式 Tab，不是草稿。

`preview.html`、`margin-preview.html`、`flows-preview.html` 仅保留旧URL跳转正式看板；旧UI、直接抓数和本地缓存实现已清理。历史数据与研究/恢复工具保留。

## 谁写数据

| 文件 | 谁写 | 不要做什么 |
|---|---|---|
| `data/live.json` | `.github/workflows/live.yml` 里的 `live_runner.py`，内部调用 `fetch_live.py` | 不要停用这个工作流，也不要再做一个写 live 的定时任务 |
| `data/history.json`、`data/minutes/` | `archive.py`；云端入口见 AUTOMATION.md 的八宫格归档 | 腾讯分时补不了错过的ETF日期；用户授权全历史一分钟恢复使用`backfill_etf_minutes.py`离线读已保存公开历史输入、具名241点合同与旧版留档，不放松自动腾讯242点门禁；指数只取真实端点、不插值 |
| `data/margin_balance.json` | `margin.py`；云端窗口见 AUTOMATION.md | 不要用各自最近日期拼成同一天 |
| `data/ic_strategy.json` | 原 `ic_strategy.py` 计算，`futures_close_update.py --mode strategy` 增量门禁；`ic-strategy.yml` 收盘后补查（详见 AUTOMATION.md） | 2026-11-25授权从11-26信号日起下季纳入选约，历史不倒改；除此之外未获授权不改 A/B/C/D、选约、换仓 |
| `data/holdings.json` | 主人在对话里给齐 contract、direction、lots、entry_price、entry_date 后可改；换仓再写 rolls（close_price、open_price、realized_pnl=(平仓价−原开仓价)×lots×200，空头符号相反）并累加 d_realized_net_pnl | 缺任一项先问。account_balance 只用主人报的数。成交价不写入 last_price。除此之外不改、不删、不模拟 |
| `preview-data/official/`、`preview-data/status.json` | `preview-data.yml` 收盘补查只运行 `futures_close_update.py --mode members`；23:30保留 `collect_preview.py` 全量 | 不写 `data/`；会员持仓不等待ETF/全球源 |
| `preview-data/global.json` | 同上采集里的全球风险更新 | 受限源不要填造数值 |
| `preview-data/turnover-*.json` | `preview-tools/turnover_baseline.py`、`turnover_history.py` | |
| `data/etf_share_history.json`、`data/etf_share_flows.json`、`data/etf_szse_snapshot.json` | `etf_share_flows.py`；工作流 `etf-share-flows.yml`（北京 23:40，次日 00:10 再试） | 深市只认 fund_jjgm 的 size_date；失败降级的无日期快照不得写成交易日。缺份额或成交均价保持 null。不改 live.yml |
| `data/etf_official_holdings.json` | 每年 4 月年报、9 月中期报告后按基金原文核对。schema v2 分 `annual_2025`（2025 年报前十名具名份额，17 只全量核对）与 `interim_2026`（新规后无前十名，rows 留空并附法规依据）；未在原文具名的持有人不写 | 不用媒体或 Wind 汇总；2026-05-01 后年报中报均不强制前十名，以证监会公告〔2026〕5 号第三十一条为准 |

工作流文件：

- `live.yml`：名称 Refresh live.json。北京 08:53 / 12:43 预热，`*/5 1-7 * * 1-5`（UTC）是重启机会。真正采集只在 09:15–11:35 和 12:55–15:05。
- `ic-strategy.yml`：只提交 `data/ic_strategy.json`，当前日已有时不重算、不提交；北京15:35–17:55每10分钟，保留17:40，20:10/22:10/23:30兜底。
- `preview-data.yml`：同一收盘补查窗口只提交新增四会员shard；20:10/22:10兜底，23:30保留原ETF/全球/成交额全量路径。手动默认期指only，`full_refresh=true`明确选择全量。
- 期指页可见时每60秒读取；切回Tab/浏览器可见立即读，隐藏暂停，网络失败保留原日期。后台schedule不是精确实时保证，可能排队。

`live_daemon.sh` 是电脑醒着时的可选补充，不是云端定时。`run_ashare_task.sh` 配 `ashare_tasks.py`，给 AUTOMATION.md 里的豆包任务用。

## 本地与发布

仓库根目录：

```sh
python3 -m http.server 8765
# 打开 http://127.0.0.1:8765/dashboard.html
```

单独打开某个 Tab 会跳回看板。要看单页本身，加 `?view=embedded`。

离线检查（不抓数、不改生产 JSON）：

```sh
python3 check_backend.py
python3 -m unittest tests.test_dashboard_ui tests.test_ic_strategy
```

真实采集会写文件，不要当成测试跑：`fetch_live.py`、`archive.py`、`margin.py`、`ic_strategy.py`、`preview-tools/collect_preview.py`。

发布就是把核对过的提交推到 `main`。Pages 随后构建。不要 force push，不要为了发布再跑一遍全量抓取。

## 小修改快速路径

文案、颜色、间距、单页图表显示使用本节，不套全库排障。数据源、公式、账户、权限和工作流变更不属小改，仍按各自门禁执行。

1. 一次同步main；先完整阅读本页和 `docs/DESIGN.md`，再读当前目标文件及业务必需规范；不重复全量读取无关文件。先确认这次保留/改动范围，再一次完成补丁。
2. 保存本次base SHA，执行 `python3 check_ui_patch.py check --base <base>`。入口只选择改动相关测试；遇到data/、后台脚本或workflow变更立即拒绝快路。禁止为让旧冻结基线通过而重录fixture。
3. 真实入口 `dashboard.html#目标页` 验证一个关键交互；纯文案无需四Tab巡检。图表/布局才加桌面与390窄屏，同一浏览器调用一次完成同一状态的读数与截图。跨导航/交互仍先观察再行动。
4. 确认后一次commit→fetch/rebase→push（不用force）；只stage本次文件。`python3 check_ui_patch.py verify --commit <发布SHA>` 合并等待Pages和线上文件逐字核验，不再单独反复list/watch/API。后续行情提交已包含本次代码时接受后代部署，不等待被取消的旧run，也不再触发额外build。
5. 已发布后只验线上原入口一次，不重复本地已完成的历史与手机全套；无新增界面或运行逻辑的文档/检查器修改不打开浏览器、不另给预览链接。交付一句改动+入口，阻塞才汇报。

浏览器窄屏参数已确认：`bu.cdp('Emulation.setDeviceMetricsOverride',width=390,height=844,deviceScaleFactor=1,mobile=False)`，同次等待1秒再读布局/截图；不要传参数对象当session_id、不要尝试多种猜测签名。导航可能恢复默认尺寸，需要时重新设一次。截图工具结果不是自动展示，查看真实截图后再判断。

快路只减少重复检查，不降低数值真实性、历史保留、用户实际入口验证、并发保护和部署完成标准。目标是减少工具往返与重复发布。

### 小改时间与范围闸门（强制执行）

- 计时从本轮第一次仓库命令开始：目标 **15 分钟内 push**；**20 分钟仍未 push，立即停止扩展和自查**，只报告已完成项、剩余项与卡点。Pages 等待另计，但最多 3 次核验。
- 开工先 `git fetch` 并锁定本次最小文件集。只改需求直接涉及的文件；需要新增派生资源、重做资源或把改动扩散到额外页面时，先停并说明必要性，不自行扩围。
- 验收只跑 1 次 `check_ui_patch` 定向测试 + 1 次真实入口冒烟。旧基线失败只与 base 比对并记录，不追绿、不跑全库、不补旧 fixture。
- 同一状态只截图或读数 1 次。共享母版或用户点名全部页面时才巡检全部 Tab；其余抽 1 页，不把“更放心”当扩检理由。
- push 被拒只做 1 次 `fetch` + `rebase`；仍有冲突、需改无关文件或部署未完成，即停并报告。
- 发布后只用 `check_ui_patch verify` 核验 1 次；超时或 Pages 未更新直接报卡点，不追加优化、不重复等待。

### 防重复与收尾约束（小改必守）

- 锁定本次对象、改动、保留项；不把文案、样式、策略或顺手优化混成同一任务。用户连续追加的已授权要求可合并，但不要自行扩展
- Read的offset是行号，不是字符位置。先Grep定位；一次越界立即按工具返回行数纠正，禁止继续猜大数。同一错误第二次出现必须换定位方式
- 同一版本已完整读取的规范和同一代码段直接复用；文件确实变化才重读变化段。压缩后丢失正文或工具要求重读除外
- 验收前固定最小清单：纯文案查目标文案和相关回归；单页布局查目标页桌面与390窄屏；只有共享母版或用户要求全部页面时才巡检全部Tab。小改不跑全库测试、不抓行情、不重算策略
- 每项验证保存已验证版本和结果；目标代码未变就不重复。改动后只重验受影响项；发现真实反例才扩大检查，不为了“更放心”重复截图和回归
- 发布保留最新远端的无关修改，只移植本次最小差异；不要手动合并无关长文。发生冲突时核对冲突文件而非重查全部仓库；禁止force push
- 推送中断或结果未知先查本地提交、远端SHA和部署状态。已经推送不再提交；构建由包含补丁的后代接管时核验当前补丁是否存在，不因旧文件全文变化而重复等待或重发
- 验证通过后进入发布收尾，不再增加其他优化。等待部署只使用一个核验入口；只改规范/检查器不访问页面、不新建预览、不交付无关文件

## 硬规则

- 不编造数字、日期、价格或成交。
- 不空提交。
- 不下单。持仓只按主人明确给出的成交修改 `data/holdings.json`。
- 不关闭、不改写 `Refresh live.json` 的采集窗口和写入范围。只改文档时，工作流 YAML 保持原样。
- 不把单笔浮盈当成完整 D 净盈利，也不补造账户余额。
- 任何看板改动先完整阅读 [docs/DESIGN.md](docs/DESIGN.md)。涉及母版样式时按规范核验五页1440和390；仅单页文案时执行相关验收。
- `tests/fixtures/backend_compatibility.json` 不要为了让测试通过就重录。

## 旧文件，先留着

没有被四页或工作流引用，但是公开地址或数据快照，这次没有移动：

- `preview.html`、`margin-preview.html`、`flows-preview.html`（仅兼容跳转，不能恢复旧实现）
- `preview-data/domestic.json`（文档写明的旧快照路径）
- `preview-data/official/futures/_quarantine_wrong_index.json`
- `favicon.ico`（浏览器会直接请求这个路径）

`logo.png` 没有任何引用，已放到 `archive/`。
