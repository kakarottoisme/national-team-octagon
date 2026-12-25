import json,sqlite3,tempfile,unittest,subprocess,zlib,hashlib
from pathlib import Path
import ic_mo_history as h
ROOT=Path(__file__).resolve().parents[1]
class History(unittest.TestCase):
 def test_active_archive_and_predecessor_are_preserved(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());m=p['history_refresh'];raw=(ROOT/m['before_packet']).read_bytes();old=json.loads(raw)
  self.assertEqual(hashlib.sha256(raw).hexdigest(),m['before_sha256']);self.assertEqual(m['rule_version'],p['rule_version'])
  self.assertEqual(raw,subprocess.check_output(['git','show','0f9aac8:data/ic_mo_strategy.json'],cwd=ROOT))
  self.assertEqual(m['old_path'],old['history_refresh']['path'])
  with sqlite3.connect(ROOT/m['database']) as db:
   self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
   saved=db.execute("SELECT body FROM snapshots WHERE kind='published_packet' AND key='before-roll20-history'").fetchone()[0]
   self.assertEqual(zlib.decompress(saved),raw)
   for path in (m['path'],m['old_path']):
    arc=json.loads((ROOT/path).read_bytes());rows=arc['rows']
    self.assertEqual(len(rows),m['days']);self.assertEqual(len({r['date'] for r in rows}),len(rows))
    self.assertTrue(all(r['phase']=='backtest_close' for r in rows))
    self.assertEqual([json.loads(r[0]) for r in db.execute('SELECT body_json FROM history WHERE version=? ORDER BY data_date',(arc['rule_version'],))],rows)
   arc=json.loads((ROOT/m['path']).read_bytes());self.assertEqual(arc['metrics'],m['metrics'])
   self.assertEqual(arc['rows'][-1]['equity'],m['terminal_state']['equity'])
 def test_immutable_rule_and_row(self):
  with tempfile.TemporaryDirectory() as d:
   db=h.open_db(Path(d)/'history.db');h.register(db,'V','now',{'iv':.3},b'code')
   with self.assertRaises(ValueError):h.register(db,'V','later',{'iv':.4},b'code')
   row={'date':'2022-07-22','phase':'close','equity':4e6};h.put_row(db,'V',row);h.put_row(db,'V',row)
   with self.assertRaises(ValueError):h.put_row(db,'V',row|{'equity':5e6})
 def test_live_append_idempotent(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());p['history_live']=[];snap=p['previous_signal'];h.append_live(p,snap);h.append_live(p,snap);self.assertEqual(len(p['history_live']),1);self.assertEqual(p['history_live'][0]['equity'],p['simulation']['state']['equity'])
 def test_current_rule_tabs_independent_paging_and_date_jump(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,versionedHistory,state:()=>HISTORY_VIEW};');const elements={},calls=[],c={Intl,Date,console,document:{getElementById:id=>elements[id]||(elements[id]={})},window:{uiEsc:s=>String(s??''),readJSON:async p=>{calls.push(p);return JSON.parse(fs.readFileSync(p.split('?')[0],'utf8'))}}};vm.createContext(c);vm.runInContext(src,c);(async()=>{const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),before=JSON.stringify(p),f=c.test;f.set(p);await f.versionedHistory();let t=elements.expectedHistoryBody.innerHTML;assert(t.includes('逐日净资产与持仓'));assert(t.includes('变仓记录'));assert(!t.includes('旧规则无门槛'));assert(!t.includes('<details>'));assert.equal((t.match(/<table /g)||[]).length,1);assert(t.includes('aria-label="变仓记录"'));assert(t.includes('第 1/10页'));c.window.icmoHistoryPage('trades',1);assert(elements.expectedHistoryBody.innerHTML.includes('第 2/10页'));c.window.icmoHistoryTab('daily');assert(elements.expectedHistoryBody.innerHTML.includes('第 1/11页'));c.window.icmoHistoryPage('daily',3);assert(elements.expectedHistoryBody.innerHTML.includes('第 4/11页'));c.window.icmoHistoryTab('trades');assert(elements.expectedHistoryBody.innerHTML.includes('第 2/10页'));c.window.icmoHistoryTab('daily');assert(elements.expectedHistoryBody.innerHTML.includes('第 4/11页'));c.window.icmoHistoryDate('2022-07-22');t=elements.expectedHistoryBody.innerHTML;assert(t.includes('第 11/11页'));assert(t.includes('data-date="2022-07-22" class="history-selected"'));const archive=JSON.parse(fs.readFileSync(p.history_refresh.path));const initialDisplay=new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}).format(archive.rows[0].equity/1e4)+' 万';assert(t.includes(initialDisplay));assert(t.includes('官方同日收盘代理'));assert(!/C95|R7520|B01/.test(t));assert(t.includes(archive.rows[0].futures?Object.keys(archive.rows[0].futures)[0]:''));c.window.icmoHistoryTab('trades');assert(elements.expectedHistoryBody.innerHTML.includes('第 2/10页'));await f.versionedHistory();assert(elements.expectedHistoryBody.innerHTML.includes('第 2/10页'));assert.equal(calls.filter(path=>path.startsWith(p.history_refresh.path)).length,1);assert(calls[0].startsWith(p.history_refresh.path));assert(!calls[0].includes('ungated'));const state=JSON.stringify(f.state());c.window.icmoHistoryPage('daily',0);assert.equal(JSON.stringify(f.state()),state);c.window.icmoHistoryTab('daily');c.window.icmoHistoryPage('daily',999);assert(elements.expectedHistoryBody.innerHTML.includes('第 11/11页'));c.window.icmoHistoryPage('daily',-99);assert(elements.expectedHistoryBody.innerHTML.includes('第 1/11页'));assert.equal(JSON.stringify(p),before);p.history_refresh={...p.history_refresh,path:'missing.json'};c.window.readJSON=async()=>{throw Error('offline')};await f.versionedHistory();assert(elements.expectedHistoryBody.innerHTML.includes('历史读取失败'));assert(!elements.expectedHistoryBody.innerHTML.includes('<table'));console.log('current archive, independent pages, date jump, cache, bounds, failure and immutable inputs verified')})().catch(e=>{console.error(e);process.exitCode=1})'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
 def test_daily_index_close_and_capital_use_next_to_equity(self):
  child=(ROOT/'futures-preview.html').read_text();entry=(ROOT/'dashboard.html').read_text()
  revision=child.split('src="ic_mo_panel.js?v=',1)[1].split('"',1)[0]
  self.assertIn(f"'futures-preview.html':'{revision}'",entry)
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,versionedHistory,historyMargin,historyIndexText};');
const el={},calls=[],oldCell={dataset:{historyIndex:'2022-07-22'}},contexts={Intl,Date,document:{getElementById:id=>(el[id]??={}),querySelectorAll:()=>[oldCell]},window:{uiEsc:s=>String(s??''),readJSON:async p=>{calls.push(p);return JSON.parse(fs.readFileSync(p.split('?')[0]));}}};
vm.createContext(contexts);vm.runInContext(src,contexts);
(async()=>{
 const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),f=contexts.test;
 const history=JSON.parse(fs.readFileSync(p.history_refresh.path));
 const rows=new Map(history.rows.map(r=>[r.date,r]));
 for(const r of p.history_live||[])if(r.rule_version===p.rule_version&&r.phase==='forward_close'&&r.date>history.metrics.end)rows.set(r.date,r);
 const recent=new Map(p.index_history.map(r=>[r.date,r.close]));
 const old=JSON.parse(fs.readFileSync('data/margin_balance.json')).index['中证500'];
 const format=value=>new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}).format(value);
 f.set(p);await f.versionedHistory();const render=()=>el.expectedHistoryBody.innerHTML;
 assert(!render().includes('占用保证金'));assert(!render().includes('中证500指数'));assert.equal(calls.length,1);
 const headings=[...render().matchAll(/<th><span>(.*?)<\/span><\/th>/g)].map(x=>x[1]);
 assert.deepEqual(headings,['日期','合约','操作数量','参考价','费用（元）']);
 const trades=[...rows.values()].sort((a,b)=>a.date.localeCompare(b.date)).flatMap(r=>(r.trades||[]).map(t=>({...t,date:t.date||r.date}))).reverse();
 for(let page=0;page<Math.ceil(trades.length/100);page++){
  contexts.window.icmoHistoryPage('trades',page);
  const body=render().split('<tbody>')[1].split('</tbody>')[0];
  const visible=[...body.matchAll(/<tr>(.*?)<\/tr>/g)].map(r=>[...r[1].matchAll(/<td><span>(.*?)<\/span><\/td>/g)].map(x=>x[1]));
  assert.deepEqual(visible,trades.slice(page*100,(page+1)*100).map(t=>[t.date,t.code,`${t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)}`,format(t.price),format(t.fee)]));
 }
 contexts.window.icmoHistoryTab('daily');
 assert(render().includes('<th><span>日期</span></th><th><span>中证500指数（点）</span></th><th><span>净资产</span></th><th><span>占用保证金</span></th><th><span>IC</span></th>'));
 contexts.window.icmoHistoryDate('2022-07-22');
 await new Promise(setImmediate);
 assert.equal(oldCell.textContent,format(old['2022-07-22']));
 const allShown=new Set();
 for(let page=0;page<Math.ceil(rows.size/100);page++){
  contexts.window.icmoHistoryPage('daily',page);
  for(const match of render().matchAll(/<tr data-date="([\d-]+)"[^>]*>(.*?)<\/tr>/g)){
   const [,date,html]=match,r=rows.get(date),point=recent.get(date)??old[date];
   assert(r&&!allShown.has(date));allShown.add(date);
   const cells=[...html.matchAll(/<td><span(?: data-history-index="[\d-]+")?>(.*?)<\/span><\/td>/g)].map(x=>x[1]);
   assert.equal(cells.length,7);
   assert.equal(cells[1],Number.isFinite(point)&&point>0?format(point):'—',date);
   assert.equal(cells[3],new Intl.NumberFormat('zh-CN',{minimumFractionDigits:1,maximumFractionDigits:1}).format((r.margin+r.option_value)/10000)+' 万',date);
  }
 }
 assert.equal(allShown.size,rows.size);assert.equal(calls.filter(path=>path==='data/margin_balance.json').length,1);
 assert.equal(f.historyIndexText('1900-01-01',recent),'—');
 assert.equal(f.historyMargin({equity:100,margin:0,option_value:0}),'0.0 万');
 for(const bad of [{equity:0,margin:0,option_value:0},{equity:100,option_value:0},{equity:100,margin:0,option_value:null}])assert.equal(f.historyMargin(bad),'—');
})().catch(e=>{console.error(e);process.exitCode=1});'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
