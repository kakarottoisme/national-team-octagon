# 后台维护地图

## 当前IC/MO预判时间（2026-12-03）

只调整实际采集时点：组合工作流14:30预热、等待14:43采集；源参考时间不得早于14:40，严格同日180秒内，目标约14:45生成/14:46前可读。云任务仍14:30/16:30只协调，不另算。协调器与采集器共享窗口常量，已有当天执行预判不重算不重复派发。策略参数/历史/仓位、开盘/收盘和其他调度不变；页面真实时间不倒填。

## 现行B01执行策略与历史

- `docs/IC_MO_SIGNAL.md`首节与`ic_mo_engine.CFG`为权威：仅把日方向上限调整为买10、卖20；仍共享同日两阶段使用量，单约1%、持仓60张上限、滚动禁补买、尾盘／收盘／开盘流程不变。
- `ic_mo_b01_upgrade.py`按同日官方收盘重放1059日并核对B01逐日和逐笔基准；默认历史`data/ic_mo_archive/b10s20-rx-close-history.json`，状态、成本、现金和风控标记完整衔接。旧档及前向观察旧轮次留存，迁移不产生交易。看板仍合并同版本增量并独立分页。

## 旧版IC/MO执行策略升级（2026-12-03，B30／S60留档）

- B30／S60留档规则：买入30/日、卖出60/日，取消统一额度；单合约1%买卖合计限制保留；≤10天进入滚动退出旧约永不补买。开盘校准及尾盘共用`option_day_usage`，收盘只复核并继承`rolling_exits`；其他IC/Put参数、风控、数据源和时间不改
- `ic_mo_capacity_upgrade.py`从已保存官方快照离线重放至12月2日共1058日，1057日精确复现选定研究后再接当前官方快照；独立现金/价费/FIFO/门槛/容量/禁补买审计。迁移包含`simulation`及`state/history`现行版本，不继续用新引擎推进旧无门槛轨。旧全包、原两历史JSON和原版本库保留，新库复制旧不可变记录并追加第三版
- 默认历史`data/ic_mo_archive/b30s60-rx-close-history.json`，新版库`b30s60-rx-versions.sqlite3`，旧包`before-b30s60-rx-upgrade.json`。完整末态衔接所有成本/现金/D锚点/冷却/退出标记，事件不含交易；旧预判归档不复用。前台历史合并当前同版本`history_live`，两Tab独立分页/日期跳转继续保留
- `ic_mo_update`拒绝引擎/数据版本混跑；旧policy/历史回刷/forward-rebase入口冻结，不允许只改标签或覆写旧档。提醒只读同源close建议，用户没有实盘账户，旧holdings不作为差额来源。这里的对象是连续执行账本和看板


## 架构与数据流
公开源 → Python 采集/计算 → 仓库 JSON → GitHub Pages 同源读取 → 原四页。没有独立服务器、数据库、登录或交易下单服务。`dashboard.html` 与 `dashboard-tabs.js` 只负责缓存四页、提前渲染及导航；不是新的可见页面壳。

### 盘面观察（2026-12-03重构）

原资金观察更名，国家队为既有七组宽基ETF观察名单简称、非已确认机构交易；概览保留原三指标，八格为七ETF＋最近最多30个有效存档日的多日资金图，删除日历/已归档天数显示而保留全部历史与校验。2026-12-03追加接入同花顺全A（沪深京）883957原生金额，见下节；不以沪深/北证50/ETF替代，方向及预测缺项独立保留。其余数据与策略不变。

### 历史ETF一分钟恢复（2026-12-03用户授权全历史回刷）

`backfill_etf_minutes.py`仅离线读取项目中已保存公开历史分时与日K响应；生产仓无SDK、游客认证或二进制，自动实时写入器不变。全部已保存日汇总日期恢复22固定成员，按同日原累计元差分/成员round4后合计/严格a>1的既有权威函数生成大额摘要；已有原生1分钟两日保留。原history、archive-index、旧minutes在`data/archive/etf-before-native-1m/`逐字留档，回补人工CAS与异常回滚，不伪造当日采集时间去走自动修订。

具名合同ths-etf-minute-241-v1原生241点09:30–11:30、13:01–15:00；只在archive_index/前台历史读取中认可，archive.validate_complete的腾讯242点及同日完整指数门禁不放松。每只同日累计元/成交量单调，末累计金额与同日日K精确相等、末价一致；仅0累计成交量且0内外盘同时证明缺额哨兵为零，其余哨兵/倒退/缺点整日拒绝。已存前收盘沿用，新日期用同源未复权前一交易日收盘（不冒称除息校正基准）；已有指数层原样保留，新历史缺指数分钟不反推。SHA/源/实采时间/旧新金额差/零成交证据在分钟包与审计文件中保留。轻量索引增收真正恢复的日期，页面仍仅选日下载分钟，第八图30日上限不变；历史同比取严格前20同源完整日额。不改live/全A/IC/MO/其他页或定时任务。

### 全A主动净买入估算（2026-12-03用户确认）

- market_direction.py → data/market_direction.json，新浪hs_a完整分页清单（条数/唯一代码/沪深京市场/分页前后总数），腾讯每批100只、4并发读取。逐股金额（万元→元）×(外盘−内盘)/(外盘+内盘)后求和，不跨股相加股数；字段有限/非负、同日和盘中660秒以内、总量方向勾稽，不用主力资金代替。真实无成交需独立清单零额与零量才认0
- 范围为沪深京全部可取A股，未验证为883957专属成分。完整覆盖时与同花顺总额核对，超过1%拒绝（范围核验门槛不是估算精度保证），不缩放补齐；部分值只标已采集部分，不放大成全市场，已有完整估算不被不完整刷新覆盖。每股输入、源时间、覆盖/缺项、耗时均保存可复算
- 原live_runner同300秒/原窗口新增并行方向构建、独立失败和写前字节保护，明确stage此文件并走已有Pages门禁。不新增任务、不改ETF/IC/MO。现有日内/日更巡检顺带核方向日期/覆盖和Pages；历史只从接入日起保存真实估算，没有旧方向数据不反推历史
- index原大盘主动净买入卡标“估算”，最新/选日同规则，缺日不借最近估算；保留其他模块与数值。日额883957精确口径不因方向估算变更
- 2026-12-03用户要求补全部历史：`market_direction_history.py`离线读取已取THSDK公开问财日期明确的逐股成交额/内外盘/成交量/上市日期，输出独立`data/market_direction_history.json`轻量摘要；不改`market_direction.py`、现有实时完整包或live_runner工作流。先逐股同公式求和，未上市剔除，缺项不补0、不放大，金额对同源883957日额误差>1%拒绝。历史退市池未全核验，complete固定false；主屏在“主动净买入（估算）”下只展示金额，样本范围与数据限制保留在数值提示及口径说明；既有同日实时记录优先。全部原响应/字段日期/查询/SHA与独立复算审计留项目目录，摘要记录引用SHA；不将临时只读会话或第三方二进制放生产仓，不新建自动任务。

### 同花顺全A金额接入（2026-12-03）

- market_turnover.py → data/market_turnover.json，唯一口径883957，源名/回调代码/日期严格核对。time原第3列和minute K第7列均为元，241个原生交易分钟（无13:00）；逐分钟累计后仅取5分钟真实端点展示，缺分钟不插值、不截零。完整分时总额与同源日K金额误差不得大于0.05亿元，日K是已收盘日，不用执行日期冒充
- 一次接入回补源实际可得且完整勾稽的历史，未齐日不存成完整分时。保留所有已验证完整分钟档，日度/分钟/各独立字段失败保留原值与原日期；不因抓取成功刷新旧行情日期。没有全市场方向与同花顺预测算法时保留null，不用主力净流入或自制预测冒充
- live_runner复用原300秒单实例和原采集窗口，ETF与全A并行构建、独立校验与保留，同次明确stage live.json和market_turnover.json中的实际变化；ETF失败不卡已核验全A，全A失败不影响ETF。写前同步main并核全A前置文件字节，冲突/未知发布停止。live.yml仅补既有Pages构建权限和环境令牌引用，推送后复用futures_pages_sync核验实际数据文件，未确认不重复提交。不改原定时节点或其他写入器。两类现有巡检顺带检查全A字段、日期/分钟和Pages字节，失败仍按原静默/去重
- 前台选中日与前一日同刻曲线；日柱只最近30个已收盘日。20日同时点倍数严格使用所选日之前20个完整同刻累计额，不足不缩分母。最新与历史选择/刷新保留已有结果，技术源和完整性解释在口径弹窗，主屏只真实日期/金额/简短缺数
`index.html` 读 `data/live.json`、`data/history.json`、`data/minutes/YYYY-MM-DD.json`，以及 `preview-data/turnover-baseline.json` / `turnover-history.json`。ETF 列表固定为上证50、沪深300、中证A500、中证500、中证1000、创业板、科创50。
- `fetch_live.py`：七固定成分组共22只ETF。`etf_groups.py`双腾讯minute入口（web失败用ifzq同路径），不使用不明单位的m1字段；全部同日、同分钟严格对齐后合计。上证180不并上证50；创业板50纳入创业板，仅说明中写。价格/涨跌幅/MACD保持主ETF，成交额/分钟大额为成分合计。net_buy必须组内全部可得才相加，否则null。成员原序列随live及新归档保存。原调度和其他Tab不变。
- `index_quotes.py`：仅供悬浮展示的七个对应指数分时。`fetch_live.main` 可选附加 `index_minutes`，8秒超时并行、单源失败不阻断ETF。前端严格同日同分钟匹配，不反推指数
- `archive.py`：收盘后抓取当天ETF分时，追加 history；默认一起保存同日完整指数1分钟记录，来源失败时保留已存完整指数或同日live缓存，不拿其他日期替代。`include_indices=False`保留旧字节输出
- `backend_common.large_minute_summary` 为大额分钟成交额唯一汇总函数：每组严格a>1、round2后加总round2，阈值/旧数值不变。live、归档、Git恢复共用；前台只读live.estimates/history摘要，七图大额与总卡同源，不再用round3合计覆盖。loadBaseline不渲染中间历史值，整批输入就绪才同步更新
- 同日归档修订共用 `archive.apply_complete`：新旧均验证完整，快照日期相同且新观测时间严格更晚、内容实际变化才替换。缺旧时间时用同日Git归档提交时间作保守界限，无证据不覆盖。旧摘要+完整明细保存 `data/archive_revisions/YYYY-MM-DD/<SHA256>.json`，新明细和新摘要同次提交。采集前后与写前CAS，写入异常回滚；单边/旧档无效/新档不完整拒绝。进程崩溃与未知push仍停写待核，不把多文件rename冒称系统级事务
- `restore_archive_snapshot.py`：可选较新修订查找中的 `ArchiveSnapshotUnavailable` 只表示无完整候选，已存档仍由原完整性门禁独立验证；缺档所需恢复仍抛出该错误，认证/传输/结构异常不吞掉。不修改既有数据或日期。
- `restore_archive_snapshot.py`：人工恢复工具及2026-11-23授权的日终晚到兜底共用门禁，不抓行情。指定已存在的Git提交或 `from_git(root,date)` 自动发现当日最新完整快照；浅克隆仅补目标日历史。严格验证同日15:00后快照、七ETF完整原始分钟/非负成交额、七指数完整1分钟端点及上证同日收盘/前日基准；日度估算现算并与原快照一致后才允许追加。已有日期不覆盖，保存来源提交与SHA256；原ETF t/p/a/pre及指数端点不改、不插值。人工用法 `python3 restore_archive_snapshot.py --snapshot-commit <SHA> --date <YYYY-MM-DD>` 先检查，明确恢复后加 `--apply`。只写history.json和该日期minutes。日更由ashare_tasks.archive_mode区分原15:10–15:30实时源和同日15:30后Git快照；晚到成功经Pages文件核验后静默。不改15:12调度和其他采集权限。
  - 2026-11-20缺档恢复：当日实时数据曾发布，最后完整收盘快照提交为 `5c90371d067a575d37aecda16e3f41b8bbca9c14`（15:01:29）；此前history止于11-19且没有11-20的minute文件，从该原始快照追加恢复，七ETF/七指数各242个原生点。排查时定时工具显示八宫格日终存档最近运行时间为11-20 15:35:36，已超过任务与脚本共同限定的15:30，但这个字段未区分开始/结束，不能断言是平台排队23分钟。任务状态执行成功不代表归档业务成功；缺档与过窗规则已核实，20日完整分段记录不可得。11-18归档提交15:28，11-19先在窗口内因累计额倒退失败、后来15:48人工补救，并非以往未出现故障。11-23授权的兜底与阶段日志见AUTOMATION.md。
- `backfill_index_minutes.py`：只给已存在的ETF日期档补充顶层`index_minutes`，不改ETF、日汇总、持仓或策略。新浪历史1分钟必须完整才采用，否则取完整5分钟端点（48点/日）；不插值。每只附`date/interval_minutes/price_type/source/source_url/collected_at/interpolated`，回补全部覆盖后才写入；命令`python3 backfill_index_minutes.py --staging-dir <目录> --apply`。悬浮标签明示1/5分钟，5分钟非端点显示“无5分钟点”
- `index.html` 七ETF涨跌幅图使用 `sharedPctAxis`：同日七只最大绝对涨跌幅、10%留白、向外取整，最小±0.5%，上下对称，五刻度；实时及历史各计算一次再传七图。`etfPercentSeries`保留原三位小数，缺值为null。删除隐藏价格序列，悬浮框仍从原p读取价格；不改成交额、MACD、数据或任务。
- `preview-tools/turnover_baseline.py`：20 完整交易日、48 个同时点均值，供盘中成交额比较
- `preview-tools/turnover_history.py`：新浪60分钟K按日累加、配合本地 live 进行一致性检查
- `backfill_historical_overview.py`：只读Git中已保存同日完整收盘live快照及严格早于观察日的20日基线，生成`data/historical_overview.json`。仅补有原始值的历史概览，不改既有分钟档或history；日期/来源提交/SHA留在数据文件。资金观察历史页读取该包，或同日完整minute档的七只net_buy；无数据显示横杠、说明留空，不用当前滚动基线回算旧日。

### 两融余额
`margin.html` 读 `data/margin_balance.json`。
`margin.py` 通过 akshare/pandas 取沪深融资融券余额及六个指数日收盘；深市缺失日按交易所接口补齐。手工全量入口保留，云端`ashare_tasks.py`日更只追加缺日期，既有历史逐值不覆盖。2026-11-23授权改为次一交易日09:05/15/25核对前一交易日，SSE信用交易日期+SZSE metadata.subname同日验证，成功标记为数据日。18:05只读data-audit核对前日两融和当日八宫格缺档；窗口迟到/最终缺日不再静默。两融值亿元，指数点位；缺少同日值不能当零或用各自最近日期拼成比较。

### 期指持仓
`futures-preview.html` 读 `data/ic_strategy.json`（信号与FIFO预计持仓）、`preview-data/official/snapshot-latest.json`、`preview-data/official/futures/{IH,IF,IC,IM}.json` 等官方历史；本人 `data/holdings.json` 保留但不混入预计持仓。
- `ic_strategy.py`：新浪中证500和 IC 收盘、中金所今收盘核对，生成原策略信号及模型历史。2026-11-25用户授权纳入下季：`FAR_FROM=2026-11-26`，按各信号日生效，不按运行日期。生效前仍三合约，生效后四挂牌合约；3pp开仓/2pp换仓/10自然日及ABC/D不变，`selection_policy`元数据留痕。原772日历史及FIFO成本不倒改，前端当前日以四合约重算比较列展示，历史日仍旧规则。
- `preview-tools/collect_preview.py`：SSE ETF 份额及 CFFEX 会员排名、快照、状态、四品种日更
- `preview-tools/futures_history.py`：CFFEX 原始 CSV 严格验日期、前20会员并集、独立品种历史；兼容旧文件开头的全市场汇总段，只按后面的会员列计算，不把总持仓误作会员持仓。
- `preview-tools/futures_full_backfill.py`：2026-11-25授权全量前补，IF从2010-04-16，IH/IC从2015-04-16，IM从2022-07-22上市首日逐工作日取官方文件。只写指定staging目录，checkpoint可续跑；原CSV与SHA逐日保留。HTTP200官方404模板只记源文件不可用，不推断休市，其他HTML仍报源错误。`audit_futures_full_history.py`独立逐CSV按会员精确名称、列位置、日期重算多/空/变动/排名/净空并核SHA。当前四shard既有233条记录保留，日更仍只增量追加；页面「全部历史」展示所选品种可取全部发布日，未上市/未上榜为null，不補零。
- `holdings.json`：本人配置，非模型仓位。采集器不应写它；缺净账本时不硬算真实账户 D。2026-11-25用户授权将原当前持仓展示改为「预计当前持仓」：页面不再读取该账户文件，但原记录完整保留。
- 「预计当前持仓」由前端纯函数 `replayExpectedHoldings` 回放完整已发布 `ic_strategy.days`，使用各日 `contract` / `total`（含原模型D）与同合约收盘价。加仓按日期记录批次、减仓FIFO扣最早批次、换月/切换全部平旧仓再建新成本；剩余批次按手数加权，历史选择只使用截至当日输入。首条若已持仓且动作为hold则成本未知，不伪造首日成交；缺价不补零、不借其他合约/指数、清仓或换月后恢复已知成本。持仓损益非账户当日浮盈，保证金为12%估算，不显示旧余额/权益或真实持仓差异。变仓记录仅展示当前连续持仓周期；A/B/C/D、选约、采集与真实账户写入权限不变。收盘价仅代理收盘前成交，未扣费用/滑点，盘末跨线可能与实际操作不同。验收 `tests.test_expected_holdings` 包含FIFO边界、同日换月调仓、缺价/期初未知、全部已发布历史Decimal独立回放及历史前缀一致性。
- 会员持仓观察日与顶部 IC 信号日是两套独立日期；验证发布必须打开 `dashboard.html#futures-preview.html` 核对两处，不以四个会员 shard 更新代替信号更新。日期选择停在上一次最新日时，刷新跟随新最新日；明确选择的历史日仍保留。
- `futures_close_update.py`：两种增量入口，members仍按原收盘窗口只追加已严格验日期的缺失四会员shard。strategy在2026-11-24授权后按北京时间最近已收盘官方交易日补齐，延迟到凌晨/上午仍处理前日，过滤未收盘新日K；每个新增日验指数、MA250与四挂牌官方今收盘，再调用原引擎候选，仅追加新日且保留旧历史，已有目标日不重算。`ic-strategy.yml` checkout显式main；pending非零，不把旧数据已上线当成功；`--verify-date`只读验收预期数据日，Pages逐字一致后才完成。原schedule、members路径、SSE/全球任务、账户与策略公式不改。前台60秒可见重读及Tab恢复由dashboard可见消息驱动。

### 份额与申赎
`margin.html` 中的独立 `etfFlows` 组件读 `data/etf_share_flows.json`，并入申赎两融 Tab，先申赎后两融。名单仍为 17 只宽基，包含 159352；概览、合计申赎柱/累计线、单只份额线按独立截止日展示，不与盘中成交混算。国家队持仓、ETF 明细从界面移除，原核验文件保留但页面不读。`etf-flows.html` 仅兼容旧链接跳转。
- `etf_share_flows.py`：上交所按日份额（STAT_DATE）、深交所 fund_jjgm 逐基金历史规模（每行自带 size_date，万份）、东财日 K 成交均价。估算净流入 = 份额差 × 成交均价。窗口内缺一天则为 null。
- 深市主源 `CATALOGID=fund_jjgm` 失败时，才降级抓取 1000_lf 无日期当前规模，写入 `data/etf_szse_snapshot.json`（`date_status=undated_fallback`），仅留痕不参与计算；成功时 flows 内标 `dated_via_fund_jjgm`。长跨度查询按 28 自然日分段（接口 pageno 不翻历史，每段至多 20 个交易日），单页步行回退保证无缺口。
- 官方持仓文件 `data/etf_official_holdings.json`（schema `etf-official-holdings-2`）分两个口径：`annual_2025` 存 2025 年年报（截止 2025-12-31）前十名中的国家队具名份额，17 只逐份核对自交易所/巨潮原始 PDF；`interim_2026` 保留 17 份中报核对痕迹且 `rows` 为空。证监会公告〔2026〕5 号（2026-05-01 施行）第三十一条后年报与中报均不再强制披露前十名持有人，法规原文链接写在 `regulation_notes`，媒体和 Wind 汇总不写入。
- 云端由 `.github/workflows/etf-share-flows.yml` 在北京 23:40 和次日 00:10 运行，无变化不提交。不碰 `live.yml`。
- 失败重读不能抹掉已有完整同日沪市官方份额的可用性：`effective_blocked_dates`仅忽略这类旧错误标记；真实未确认日与单标的缺口仍为null，不跨缺口。`--check-freshness`不联网不写入，按官方交易日检查应披露日份额/均价；工作流先保存抓到的数据，再执行该检查，缺项或截止日落后返回失败，不能把进程成功等同于数据新鲜。

### 全球风险
`risk-preview.html` 读 `preview-data/global.json`。
2026-12-04日更巡检实证：Treasury旧`daily-treasury-rates.csv`路径返回404，官网TextView自身改读`daily-treasury-rate-archives/par-yield-curve-rates-{year}.csv`与`par-real-yield-curve-rates-{year}.csv`。两采集入口只更新同一美国财政部年度CSV路径，日期列、名义/实际期限、单位、同日交集公式、缓存与静默门禁不变；不把美国未收盘日或抓取时间当数据日。相关离线测试覆盖新路径、真实日期解析及失败不造值。
`collect_preview.maybe_collect_global()` 调 `global_sources.update_global()`；后者合并 Treasury、public_macro 与上次缓存。`public_macro.py` 管理名义/实际曲线、ACM、SOFR/IORB 同日差等。现有 Cboe/ICE/FINRA 等受限指标不自动复制成数值，保留现有 link_only/restricted/pending 处理；不要因清理代码绕开这些限制。文件里的历史注释曾描述旧接入状态，以当前函数和状态字段为准。

### 市场顶底（独立新增）
`market_cycle.py` + `market_factors.py` → `data/market_cycle.json` → `market-cycle.html`。schema=`market-factor-2`，规则=`factor-v2`，先读 `docs/MARKET_FACTORS.md`。A股六宽基、美股三宽基分开；顶部/底部各4组×2项固定8项分母，组内组间等权。`latest.scores`含score/met/total/missing/groups/factors，各项当前值、阈值和数据日可追溯。任何必需缺项不给总分，不缩分母；底部改善6项与超跌2项分别展示。`history`保存252日评分，`evaluation`固定4分箱、21/63日非重叠观察、方向/严格命中、均值/最低/基准/年份匹配/分段/次日敏感性及观察点。仅价格衍生评分，比例不等于概率；没有信用/估值/期权实质接入。两融不参与评分。`observations`按日期+rule_version保留首次留痕，旧v1不覆盖也不冒充v2前向结果。缺源保留旧日stale；旧包版本不显示新评分。不联动原六任务、持仓、IC或live。既有market-cycle工作流及更新时间保持不变，美国在A股长假不更新的限制尚未改变。测试 `python3 -m unittest tests.test_market_cycle tests.test_market_factors tests.test_dashboard_ui`。

## 本轮整理后的模块
- `backend_common.py`：ETF 常量、分时累计额差分、方向估算及旧日期转换；纯函数，无抓取与写入
- `backend_io.py`：原子文本/JSON 替换，先序列化，再写同目录临时文件、flush/fsync、rename；异常不覆盖旧文件，清理临时文件
- `fetch_live.py`：`build_payload(fetch=None, now=None)` 构建；`main(output=None, fetch=None, now=None, include_indices=True)` 写入，可选附加指数分时；关闭附加时保留原字节输出
- `archive.py`：`build_archive(fetch=None)` 构建；`main(data_dir=None, fetch=None)` 更新归档
- `margin.py` / `ic_strategy.py`：数值逻辑保留，只复用完整文件写入
- preview 模块未迁包、未统一请求策略；`futures_history` 只关闭读取句柄，保持 published 才写的语义

根脚本默认输出基于自身所在仓库目录，避免 AI 换工作目录后把 data 写错地方。各工作流和 `live_daemon.sh` 都在仓库根运行，原命令不变。

## 运行入口
在仓库根目录：
```sh
# 安全验收：不联网，不采集，不改变生产数据
python3 check_backend.py

# 以下是真实采集，会写正式/预览数据；不要当作单元测试运行
python3 fetch_live.py
python3 archive.py
python3 margin.py
python3 ic_strategy.py
python3 preview-tools/collect_preview.py
python3 preview-tools/turnover_baseline.py
python3 preview-tools/turnover_history.py
python3 etf_share_flows.py
```
`fetch_live/archive/ic_strategy` 用标准库；`margin` 需 akshare/pandas；preview 全量依赖按 `preview-tools/requirements.txt` 安装，期指收盘补查只用标准库。2026-11-20用户授权追加期指收盘补查，不改依赖或其他调度。

现有调度：live 保留 UTC `*/5 1-7 * * 1-5` 作为重启机会，另于北京08:53/12:43预热；同一concurrency组仅一个`live_runner.py`实例运行，每300秒复用原采集器，仅北京09:15–11:35、12:55–15:05采集，午休/收盘结束，周末/未确认日历关闭。首次GitHub启动仍可能排队延迟。IC与会员期指 北京15:35–17:55每10分钟，IC额外保留17:40，两者20:10/22:10/23:30兜底；preview全量仍23:30。`archive/margin`云端任务与去重见`AUTOMATION.md`；`live_daemon.sh` 是机器醒着时的可选补充，不属于云端定时。

## 关键数据契约
### live / archive
- `live.date` 腾讯 `YYYYMMDD`；history 日期键与 minutes.date 为 `YYYY-MM-DD`
- `t/p/a` 逐点对齐；a = 本分钟累计成交额差 / 1e8，round 4，单位亿元
- 估算只计 `a > 1`，每只先 round 2，再相加 round 2；阈值本身不能改成 `>=`
- `amt` 累计额 round 4；`net_buy`=(外盘−内盘)/(外盘+内盘)×amt，round 3；不是净流入、申赎或机构身份
- 外内盘不可用则 net_buy=null；0 与 null 不同；汇总 covered 只计非 null 的方向值
- live JSON：UTF-8、紧凑 separators；history：ensure_ascii=False/indent1/日期升序；minutes：保留原默认 ASCII 转义及紧凑格式
- live 上证只在匹配日且有前日时写涨跌；archive 保留原匹配首日索引行为，不在本轮改业务
- 任一 ETF 抓取/解析抛异常，不写新的 live 或归档；原子化不等于跨 history/minutes 的事务

### IC
`schema/latest/days` 及每一天原有字段由 `build_payload`、`make_day` 和 `dump_payload` 定义；dump 保留每个 day 一行、末尾换行。2026-11-25授权仅将下季按信号日纳入选约，见上文；其余非I/O函数与发布前版本AST一致。A/B/C/D、MA250、0–10手、D最多4手、乘数200、12%保证金、3pp开仓/2pp换仓/最少10自然日等均是现行模型，未重新回测认证。模型历史与本人账户是不同层。

### 官方期指 / 风险
- futures schema=`futures-history-2.0`，records日期键；日期来自 CSV 交易日，不能拿快照日期推断
- 缺榜不是0，单边缺榜 long/short=null；net_short=short−long，仅双方完整可观测时算
- `collect_daily` 源失败/未发布保留盘上历史，不写该次伪记录；已发布才写回完整 shard
- global schema=`2.1-safe`；每个 metric 有 id/status/value/as_of/history/stale/source/license，保留 metadata
- global 文件 run_state 是 `ok/degraded_cached/partial/failed`；函数返回摘要 state 是 `ok/degraded_partial/failed_no_cache`，二者不同，不可混用
- stale 继承旧数值、原 as_of/collected_at，last_attempt_at 才是本次尝试；失败不把旧日期改成今日

## 验收与发布
`check_backend.py` 汇集根兼容测试、IC、页面静态/JS回归、preview 采集/期指/macro和global测试；阻止 HTTP/socket，检查测试前后前端/生产JSON/workflow哈希。
`tests/fixtures/backend_compatibility.json` 从整理前脚本录制11场景（正常、空分钟、缺 quote、零外内盘、负方向、坏quote、错日期、无匹配日、qfqday、首日、兜底），逐字节锁定 JSON。兼容文件也锁定 IC 非 I/O 函数、六个核心前端哈希。

本地单文件预览及其包装测试不是线上仓库依赖，后台发布不带它。发布只包含明确的脚本/共享模块/文档/测试，不能把账户、数据快照、备份、缓存或测试素材一起上传。当前公开站点是 GitHub Pages，不另部署到其他域名。

## 2026-12-02 采集去重与执行分工

- `preview-tools/turnover_update.py`一次调用原`generate`，同批次原校验生成基准/成交额历史；工作流只运行一次，保留原两个输出/序列化/独立失败发布门禁。原两个CLI为单输出兼容适配；合并步骤4分钟为旧两步骤2+2分钟总预算，不增加重试
- `etf_group_backfill.generate`日期查找表只构建一次，不逐日反复构建同一字典；数值公式、求和顺序、日期筛选和来源不变
- 组合计算与写入只由既有`ic-mo-signal.yml`承担，原节点/concurrency/窗口/策略不变。云端一日两算调用`ic_mo_coordinator.py`只读最新包与Pages，已有运行/排队不重复请求，无实例才在仓库外按日+mode预留最多一次dispatch；未知请求不重放，不能本地并行计算。notify与独立影子仍由原任务规则处理
- 前端旧IC纯校验/比较/FIFO函数原样保存在`ic_legacy_compat.js`，生产不加载；数值回归改测试该文件。旧IC计算与换仓提醒保留，真实账户与模型仍分开。2026-12-02用户要求修复20:30提醒与看板冲突：`ashare_observers.ic_signal`只读当前组合close的ABCD和最终ic_target，校验同日/当前版本/末条信号及Pages字节；旧源/版本静默迁移基线，保留迁移前通知记录与当日去重。差额仍相对真实holdings，不重算策略、不改数据或后台风控（15%）、不变更其他任务。

## 2026-12-02 ETF固定成分合计

权威清单 `backend_common.ETF_GROUPS`：上证50 1、沪深300 4、A500 3、中证500 4、中证1000 4（含原名单159629）、创业板4、科创50 2，总22。不是全市场ETF全集，不按当天占比动态增删。

`etf_group_backfill.py`恢复完整60分钟的逐日成交额；5分钟只作历史端点成交额，不伪造1分钟大额/方向；5分钟缺bar仅当独立同日60分钟总额精确核至1元以内才认零成交，价格不插值。原22日期单ETF数据和基准字节留于`archive/etf-single-v1/`。同日前20个完整共同日期合计构建历史日倍数，滚动5分钟基准不能用于之前的观察日。

`preview-tools/turnover_baseline.py`、`turnover_history.py`调用统一生成器，仅各写原授权文件，其他任务窗口不动。正式 `index.html`使用7组合计，历史日表改展示总成交额；没有可复原1分钟的历史大额保持null。单ETF主图价格不与成分价格求和。

## 2026-12-02 归档轻量索引

`archive_index.py`只读真实history/minutes，从实际完整七组成分/时段/价格/前收/分钟额生成`data/archive-index.json`，每条保留原摘要、文件SHA256和原1/5分钟粒度。首屏直接读取索引，原分钟只选日时加载；不联网、不重算或篡改原汇总。`archive.apply_complete`在写前生成候选索引并将history/minute/index一起CAS保护和异常回滚，返回三路径同commit发布；Git恢复沿相同路径，不新增调度。已有1/5分钟历史标准与原前端完整性核验一致，不因索引生成补零或扩大多日图。
