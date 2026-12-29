# 后台维护手册

## 从页面查数据

公开行情和交易所披露 → Python 采集或计算 → `main` 上的 JSON → GitHub Pages。`dashboard.html` 和 `dashboard-tabs.js` 负责导航、预读和可见状态，不是数据生产者。后台没有独立数据库、行情 HTTP 服务或下单接口。计划时刻、写入权限和补跑规则见[自动化运行手册](AUTOMATION.md)。

| 消费者 | 正式文件 | 日常生成入口 |
|---|---|---|
| 盘面观察 · ETF 实时 | `data/live.json` | `live.yml` → `live_runner.py` → `fetch_live.py`、`etf_groups.py`、`index_quotes.py` |
| 盘面观察 · ETF 历史 | `data/history.json`、`data/minutes/YYYY-MM-DD.json`、`data/archive-index.json` | `run_ashare_task.sh archive` → `ashare_tasks.py`、`archive.py`、`archive_index.py`；符合条件时从 `restore_archive_snapshot.py` 恢复 |
| 盘面观察 · 历史概览与基准 | `data/historical_overview.json`、`preview-data/turnover-baseline.json`、`preview-data/turnover-history.json` | 份额工作流中的 `backfill_historical_overview.py`；预览全量工作流中的 `preview-tools/turnover_update.py` |
| 盘面观察 · 全A成交额及方向 | `data/market_turnover.json`、`data/market_direction_summary.json`（页面摘要）、`data/market_direction.json`（逐股核对）；历史方向 `data/market_direction_history.json` | `live_runner.py` 分别调用 `market_turnover.py`、`market_direction.py`；方向摘要从同一份已校验数据摘取并随实时链同次提交；旧日方向由授权离线 `market_direction_history.py` 生成，不由实时链回造 |
| 期指持仓 | `data/ic_mo_strategy.json`、`history_refresh.path` 所指归档；归档清单 `data/ic_mo_archive/MANIFEST.json`（`ic_mo_archive_manifest.py` 生成，`--check` 校验指针与账本一致） | `ic-mo-signal.yml` → `ic_mo_update.py`、`ic_mo_engine.py`、`ic_mo_simulation.py`；云端协调器不写组合 |
| 盘后速览 · ETF | `data/etf_share_flows.json`；份额史 `data/etf_share_history.json` 与无日期留痕 `data/etf_szse_snapshot.json` | `etf-share-flows.yml` → `etf_share_flows.py`；同工作流另补指数参考和历史概览 |
| 盘后速览 · 两融 | `data/margin_balance.json`、`data/margin_collateral.json` | 云任务 `margin` → `ashare_tasks.py`。余额按原有沪深同日口径增量补缺；平均维持担保比例由 `margin_collateral.py` 直接读取中证数据日报同名字段，保存报告日期及链接，缺失不填、不阻塞余额 |
| 盘后速览 · 会员持仓 | `preview-data/official/futures/{IH,IF,IC,IM}.json` | `preview-data.yml` → `futures_close_update.py --mode members`；全量节点另有旧官方快照采集 |
| 全球风险 | `preview-data/global.json` | `preview-data.yml` → `preview-tools/collect_preview.py` → `global_sources.py`、`public_macro.py`；独立恢复用 `global_only` |
| 市场顶底 | `data/market_cycle.json` | `market-cycle.yml` → `market_cycle.py`；A股首页消费 `markets.cn.phase_match`，美股消费 `factor-v2` |

原 `ic-strategy.yml` → `futures_close_update.py --mode strategy` → `ic_strategy.py` 仍写 `data/ic_strategy.json`，与现行 IC＋MO 分开。旧 IC 收盘链校验同日指数、MA250 与四挂牌官方今收盘；按信号日的原规则保留历史，不作为当前组合信号、FIFO 或 20:30 提醒的回退输入。`data/holdings.json` 是另存的旧手填档，仅旧换仓提醒读取，不是现行组合仓。

## 盘面观察的数据契约

- **ETF 组与源数据**：`backend_common.ETF_GROUPS` 固定七组共 22 只。价格与涨跌用主 ETF，实际成交额按组成员合计。原生分钟金额以累计额差分，亿元、四位小数。原固定门槛全额摘要保留在归档兼容字段，用于核对原观察，不作为异常额。原始分钟、成交总额和交易方向不改。
- **ETF 异常成交额**：`etf_abnormal` 供 `fetch_live` 和 `archive_index.build` 共用。先按组、按分钟合计成员实际额，仅统计严格超过固定门槛的分钟（创业板 3 亿、科创50 2 亿、其余五组 1 亿，门槛共用 `LARGE_MINUTE_EXCEPTIONS`）。每个达标分钟计实际额减去该组此前 20 个归档交易日同一分钟组总额的中位数，带符号相加；不另用 2 倍规则。差额为正的分钟整根实际成交柱标蓝，颜色不改变异常额统计。开盘和收盘分钟同样参与判定，仅剔除不可比的北京时间 13:00 点。盘中按全成分齐备的共同分钟累计；归档只用完整日，缺样本不补零。当日归档可用后页面以归档为准。日总、组总和分钟明细同次计算；`minutes_deflate` 是压缩后的组级分钟明细，按选中日期解码，不另抓原始成分。所有历史派生值用 `python3 -m archive_index` 从既有原始分钟档重建，原日摘要与分钟哈希保留。异常额不是方向、资金净流入或机构身份识别。
- **实时与存档**：实时 `date` 用 `YYYYMMDD`，日度键和历史分钟 `date` 用 `YYYY-MM-DD`。`t/p/a` 原点对齐；日级历史先读轻量索引，选日才读分钟明细。自动腾讯归档须核完整 242 个交易分钟端点、价格、前收、上证摘要及七指数原生 1 分钟层。同日 Git 收盘恢复须能和原估算重算勾稽；错日或不完整不回填。
- **历史粒度**：已核同花顺 ETF 原生 241 点历史按 `ths-etf-minute-241-v1` 识别（午后从 13:01 开始）；离线回补要求同日末累计额及末价与日K勾稽，异常哨兵只有独立零成交证据才认零。已有指数层保留，历史指数的真实 5 分钟数据仅认原端点，不插值，不替代自动归档的 1 分钟门禁。`backfill_etf_minutes.py`、`backfill_index_minutes.py` 和 `etf_group_backfill.py` 是独立回补工具，非日常运行入口；原档及来源证据保留。
- **同日修订**：`archive.apply_complete` 只在新旧双方完整、数据日相同、新观测时间严格更晚、内容变化且写前未并发改动时修订，保留旧摘要和分钟至 `data/archive_revisions/`。摘要、目标分钟、派生索引及必要旧版本同提交发布。可选修订无新候选不等于已存档缺失；认证、传输、结构错误不是“无候选”。日终、日更自动入口只追加缺日，并拒绝改变旧索引记录；独立授权的修订仍可用，不用修订替代补缺。
- **全A金额**：同花顺沪深京全A `883957`，不拿单个指数、沪深子集或 ETF 垫数。原始金额为元，完整交易日 241 个原生分钟，图上只取实际 5 分钟端点；不插值、不截零。完整分时末端累计与同源日K差不超过 0.05 亿元。近 20 日同点倍数使用选定日前完整同刻样本，不足不缩分母，不用当前滚动基准回算旧日。
- **全A完整性与日志**：每轮在 Actions 输出结构化请求与模块审计日志，含尝试时间、源 URL、耗时、重试次数、响应哈希、数据日期、源时刻、末分钟、实际/应有点数、金额、错误原因及近20个已收盘交易日缺档清单；不为日志单独刷新行情时间或提交 JSON。新增完整日必须有241个原生连续分钟，并与同源日成交额差不超过0.05亿元；当日实时分时已齐 241 点且 15:00 原生金额为正、与已存分钟前缀一致，但日成交额尚未发布时，先保留“待日线核验”的分时，不计入已核验日额；15:00 占位零仍不认。常规日线列表未含当日时，复用同花顺同代码单日 K 线，要求当日、源时钟已到收盘、明确闭市且金额与分时勾稽。旧完整日金额不符单列降级，不自动改写。独立授权的收盘零值修复调用 `repair_close_zero`，须证明原生前240分钟逐项一致、原15:00为零、真实末分钟金额与日额差额一致，并保留原源地址、金额与哈希；不能用日额倒推末分钟。15:00后既有实时链对近20日缺档或不完整日按年份有界请求原生1分钟历史，每个请求最多两次；回补须与旧分钟前缀逐项一致，仅补缺日及不完整日，完整旧档不修订，不增加定时器、不插值。仍缺档时记录 `degraded`，不以ETF模块成功冒充全A完整。
- **全A核验状态**：`complete` 仅表示原生分钟端点齐全，不等于日额已核验。页面和采集审计分开识别分钟未齐、待日线核验、已核验、金额不一致；当天日线未发布保留真实分时及原时刻，主屏明确标「待日线核验」，不把分时合计冒充已核验日额。近20日倍数分母只纳入同日分钟与日额勾稽通过的样本，不缩分母；当日分子待核时标注，金额冲突不算。采集审计对最新完整分钟但缺日额同样降级，下一轮既有采集读取真实日线后自动转为已核验，不构造日额，不加定时器。
- **全A全天成交额估算**：`index.html` 的 `marketEstimateTurnover` 用当日累计额加预计剩余额。基础剩余额＝当前累计额除以历史同刻成交进度中位数，再减当前累计额。10:00 起，用最近 15 个交易分钟成交额占已成交额的比例除以历史同窗比例中位数，限制在 0.5–1.5，只取偏离 1 的 25% 修正基础剩余额；缺节奏数据不修正。10:00–11:30 再将修正剩余额与历史同刻剩余成交额中位数等权平均。午休不计分钟，不把指数涨跌当成交节奏。仅使用早于行情日、分时完整且与日K勾稽的最近 20 个样本；不足不估，不改存档。实际日额或完整收盘分时优先，历史只显示实际总额。今昨累计成交额卡只显示两日总额与累计曲线，不显示午后成交与历史同期的差异提示；全天估算和原始存档口径不变。
- **全A主动方向**：按股票计算成交额乘以外盘与内盘的差占两者和的比例，再求和，不跨股累加股数。新浪清单与腾讯方向字段的可用范围不声明为 `883957` 精确成分；完整覆盖时对照同花顺总额，金额差超过 1% 拒绝，不缩放冒充全市场。部分估算不覆盖完整实时值；旧日离线历史另存、覆盖未完全核验，同日实时记录优先。方向与总金额独立缺失，不能互相借值。

## 盘后、组合与风险数据

- **ETF 申赎**：覆盖盘面观察的 22 只 ETF，并保留上证180（510180），共 23 只。沪市用上交所 `STAT_DATE`，深市用 `fund_jjgm` 每条 `size_date`，份额差乘同日成交均价。全部标的日常如缺东财当日成交额和成交量，可用日期、收盘时间和日内高低价校验通过的腾讯报价；已存档的过往日缺均价时，读取同代码同花顺原生日K成交额，以新浪同日OHLC和成交量独立交叉核验，原生股数除100转手数，金额仍为元；价格不一致、量差超过100股或百万分之一、均价不在日内高低区间均拒绝，仅补缺不覆盖已有有效均价。无日期 `1000_lf` 快照只留痕，不补日期。窗口缺有效份额或均价不硬算；确认拆分或合并的生效日保留原始份额、不计入净申赎。合计只加当日有效标的，历史覆盖数逐日变化。`etf_official_holdings.json` 是披露证据档，不是申赎估算输入；市场顶底沿用自己的固定 ETF 名单。
- **两融**：沪深官方同数据日相加，亿元；同时维护六指数日收盘。上交所信用交易日期和深交所 `metadata.subname` 都须匹配目标日，不能拼各自最新日。采集只补缺值，固定环境 `akshare==1.18.97` 与 pandas，前一官方交易日及最近 20 自然日内部应有数据须验齐。
- **中信期货代客上榜持仓**：四品种各自的 `futures-history-2.0` shard，日期证据来自中金所原 CSV。只聚合前 20 名中具名上榜合约；缺席不等于零，单边缺失不算净空，不能拿全市场汇总行充会员持仓。各品种可分别发布有效增量，但不能用部分品种成功冒充全部齐备。
- **IC＋MO**：`close`、`preview` 与 `simulation` 是三种不同数据；切 Tab 或可见时重读不是重算。仓位规则、容量、模拟执行、估值和历史代理见 [IC＋MO 业务规则](docs/IC_MO_SIGNAL.md)。采集源日期或版本不符保留旧包；历史不拿收盘数据冒充真实尾盘快照。
- **全球风险**：财政部名义、实际收益率取当年年度 CSV 归档，按同日、同单位接入，与 ACM、SOFR/IORB 等独立更新。`2.1-safe` 能区分数值、来源日期、采集时间和状态；单源失败继承最后有效值的原 `as_of`，只变更尝试时间/状态。`link_only`、受限和未发布的指标不能用别的量填满，也不按A股日历要求海外日频、周频或月频都更新。
- **市场顶底**：外层 schema 为 `market-factor-2`，A股 `phase-match-v1` 仅按相同指数的三因子完整状态做历史匹配；美股 `factor-v2` 仍是市场评分。旧 A 股评分和 `index_observation` 可留在包内，不作为现行主屏依据。见[市场顶底业务规则](docs/MARKET_FACTORS.md)。

## 性能与巡检

- `dashboard.html` 只安排一轮后台预加载；盘后速览在首次进入时才加载四份会员持仓历史，离开后仍保留页面与筛选状态。直接打开盘后速览或旧申赎链接仍立即加载对应页面。子页变化时更新入口的 `pageRevisions`。
- `index.html` 的七组 ETF 图只在图形输入变化时重绘；状态和概览照常更新，从历史回到实时会重绘。避免把采集时间变化当成图形内容变化。
- `dashboard_watchdog.py` 无待查目标时不重复同步 Git；有目标时在锁内同步后重验窗口。晚间正常检查不再追加 15 分钟复核；失败和异常仍复核，官方休市不启动复核循环。不改变任务中心配置或写入职责。当日17:20起组合收盘未就绪时，日内巡检复用`ic_mo_coordinator`的唯一工作流、共享锁及日期级预留补启动；有运行中实例、已预留或受理不明不重派，旧包或不完整账本不重算。补启动后仍记未解决，只有对应阶段同日同版本并且Pages一致才清除；巡检输出有缺项时为`unresolved`，不以执行完检查冒充业务成功。
- 稳定性闭环：独立组合协调器每次执行先在锁内同步最新`main`，拒绝脏工作区和未推送提交，记录同步前后SHA；不以旧工作区和旧Pages相同判断最新完成。实时链已确认push但Pages未核验时，后续原5分钟轮次只同步和验发布，不重新采集或重复提交；发布恢复后再恢复采集，至窗口结束仍待发布则失败。方向模块失败输出结构化原因，保留旧值。巡检按模块＋业务日持久记录`incidents`的首次发现、累计检查、最后原因和核验恢复时间；重复检查不当成多个事故，派发和传输成功不关闭事故。
- 修改上述路径，优先执行 `tests.test_loading_performance` 中对应前端行为测试与 `tests.test_dashboard_watchdog`，并从真实入口验证选日和切页；不要跑采集脚本代替测试。

## 数据缺失时怎么查

1. 按上表锁定消费者、目标数据日与唯一日常写入路径。先看 JSON 的真实 `date`／`as_of`／`reference_time`、完整性和源状态；不能只看文件更新时间或任务绿色。
2. 对照来源的日期、合约、字段和完整性，再从运行日志判断未启动、采集拒绝、并发或发布延迟。已有正确 `main` 文件而线上仍旧，按[自动化手册](AUTOMATION.md)查 Pages，不重抓、不空提交。缺数据保留真实旧日或空值，不借别日、不编造。
3. 离线验收选直接相关的 `tests/`。`check_backend.py` 是禁联网兼容回归入口，会核保护文件未被测试改写；不能重录冻结 fixtures 掩盖失败。直接运行 `fetch_live.py`、`archive.py`、`margin.py`、`ic_strategy.py` 或 `collect_preview.py` 会写文件，不当作只读测试。归档、回补和迁移的写入参数只在有明确授权时使用；[旧预览 schema](preview-tools/SCHEMA.md) 与 [archive 目录说明](archive/README.md) 仅帮助追溯历史。

## 根目录文件速查（主链 vs 历史留档）

为降低排查成本，根目录文件按职责分为以下五类；**引用仍在的历史升级脚本与兼容跳转页不得随手删除**：

| 分类 | 代表文件 | 说明 |
|---|---|---|
| 现行前端与母版 | `dashboard.html`、`dashboard-tabs.js`、`dashboard-base.css`、`dashboard-shell.css`、`index.html`、`futures-preview.html`、`margin.html`、`risk-preview.html`、`market-cycle.html`、`ic_mo_panel.js` | 正式入口与五个 Tab |
| 现行日常后端 | `live_runner.py`、`fetch_live.py`、`etf_groups.py`、`index_quotes.py`、`market_turnover.py`、`market_direction.py`、`etf_share_flows.py`、`margin.py`、`margin_collateral.py`、`futures_close_update.py`、`futures_pages_sync.py`、`ic_mo_update.py`、`ic_mo_engine.py`、`ic_mo_simulation.py`、`ic_mo_iv.py`、`ic_mo_fees.py`、`ic_mo_coordinator.py`、`ic_mo_archive_manifest.py`、`market_cycle.py`、`market_phase.py`、`market_factors.py`、`ashare_tasks.py`、`ashare_observers.py`、`dashboard_watchdog.py`、`run_ashare_task.sh` | 日常自动采集、计算、巡检与发布同步 |
| 历史升级／回补／重放 | `ic_mo_*upgrade*.py`、`ic_mo_*rebase*.py`、`ic_mo_close_replay.py`、`ic_mo_roll20*.py`、`ic_mo_rolln6_history.py`、`backfill_*.py`、`etf_group_backfill.py`、`restore_archive_snapshot.py` | 仅用于历史追溯、授权回补或验收；部分被 `ic_mo_update.py`／`ic_mo_simulation.py`／`ic_mo_history_refresh.py` 引用 |
| 兼容跳转页 | `preview.html`、`flows-preview.html`、`margin-preview.html`、`etf-flows.html` | 1–3 行旧链接跳转，保留以防书签失效 |
| 旧回测归档 | `archive/factor-v2-backtest.json`（自 `docs/` 移入，原样保留） | 未被代码或文档引用的历史顶底回测快照 |

