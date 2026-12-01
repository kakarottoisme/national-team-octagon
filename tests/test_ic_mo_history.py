import json,sqlite3,tempfile,unittest,subprocess,zlib,hashlib
from pathlib import Path
import ic_mo_history as h
ROOT=Path(__file__).resolve().parents[1]
class History(unittest.TestCase):
 def test_archive_complete_and_forward_unchanged(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());m=p['history_refresh'];old=json.loads((ROOT/m['before_packet']).read_bytes());self.assertEqual(hashlib.sha256((ROOT/m['before_packet']).read_bytes()).hexdigest(),m['before_sha256'])
  compare=json.loads((ROOT/'data/ic_mo_archive/before-forward-rebase-20261201.json').read_bytes()) if p.get('forward_rebase') else p
  for k in ['simulation','state','history','preview','close','signal_history']:self.assertEqual(compare[k],old[k],k)
  db=sqlite3.connect(ROOT/m['database']);self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(db.execute('SELECT count(*) FROM rule_versions').fetchone()[0],2)
  raw=db.execute("SELECT body FROM snapshots WHERE kind='published_packet' AND key='before-iv30-refresh-20261201'").fetchone()[0];self.assertEqual(zlib.decompress(raw),(ROOT/m['before_packet']).read_bytes())
  for path in [m['path'],m['old_path']]:
   x=json.loads((ROOT/path).read_bytes());self.assertEqual(len(x['rows']),1057);self.assertEqual(len({r['date'] for r in x['rows']}),1057);self.assertTrue(all(r['phase']=='backtest_close' for r in x['rows']));self.assertEqual(db.execute('SELECT count(*) FROM history WHERE version=?',(x['rule_version'],)).fetchone()[0],1057)
 def test_immutable_rule_and_row(self):
  with tempfile.TemporaryDirectory() as d:
   db=h.open_db(Path(d)/'history.db');h.register(db,'V','now',{'iv':.3},b'code')
   with self.assertRaises(ValueError):h.register(db,'V','later',{'iv':.4},b'code')
   row={'date':'2022-07-22','phase':'close','equity':4e6};h.put_row(db,'V',row);h.put_row(db,'V',row)
   with self.assertRaises(ValueError):h.put_row(db,'V',row|{'equity':5e6})
 def test_live_append_idempotent(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());p['history_live']=[];snap=p['previous_signal'];h.append_live(p,snap);h.append_live(p,snap);self.assertEqual(len(p['history_live']),1);self.assertEqual(p['history_live'][0]['equity'],p['simulation']['state']['equity'])
 def test_async_new_default_old_switch_and_paging(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,versionedHistory};');const elements={},c={Intl,Date,console,document:{getElementById:id=>elements[id]||(elements[id]={})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0],'utf8'))}};vm.createContext(c);vm.runInContext(src,c);(async()=>{const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));c.test.set(p);await c.test.versionedHistory();let t=elements.expectedHistoryBody.innerHTML;assert(t.includes('IV30'));assert(t.includes('收盘代理回测'));assert(t.includes('上一页'));await c.test.versionedHistory('old',0);t=elements.expectedHistoryBody.innerHTML;assert(t.includes('当前 · 旧规则无门槛'));assert(!t.includes('当前 · 新规则IV30'));await c.test.versionedHistory('new',1);assert(elements.expectedHistoryBody.innerHTML.includes('第 2/'));console.log('history new/old/paging verified')})().catch(e=>{console.error(e);process.exitCode=1})'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
