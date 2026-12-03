import copy,json,subprocess,unittest
from pathlib import Path
import ic_mo_simulation as sim
ROOT=Path(__file__).resolve().parents[1]
class SignalClock(unittest.TestCase):
 def test_rebuild_keeps_original_display_and_real_generation(self):
  old={'phase':'close','snapshot':{'date':'2026-12-02','asof':'2026-12-02T15:00:00+08:00'},'reference_time':'2026-12-02T15:00:00+08:00','published_at':'2026-12-02T16:38:08+08:00','rule_version':'old'}
  rec=copy.deepcopy(old);rec.update(rule_version='new',published_at='2026-12-03T12:11:43+08:00');sim.preserve_signal_time(rec,old,rec['published_at'])
  self.assertEqual(rec['display_published_at'],old['published_at']);self.assertEqual(rec['published_at'],'2026-12-03T12:11:43+08:00');self.assertEqual(rec['strategy_recomputed_at'],rec['published_at'])
  newer=copy.deepcopy(rec);newer['published_at']='2026-12-04T12:00:00+08:00';sim.preserve_signal_time(newer,rec,newer['published_at']);self.assertEqual(newer['display_published_at'],old['published_at'])
 def test_different_day_phase_reference_or_missing_time_never_inherited(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());old=p['close']
  for change in [None,{'phase':'preview'},{'reference_time':'2026-12-02T14:45:00+08:00'},{'display_published_at':None},{'display_published_at':'invalid'}]:
   prior=None if change is None else copy.deepcopy(old)|change;new=copy.deepcopy(old);sim.preserve_signal_time(new,prior,new['published_at']);self.assertIsNone(new['display_published_at'])
 def test_current_packet_and_ui_no_rebuild_time_on_screen(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());r=p['close'];self.assertEqual(r['display_published_at'],'2026-12-02T16:38:08+08:00');self.assertEqual(r['published_at'],'2026-12-03T12:11:43+08:00')
  h=next(x for x in p['signal_history'] if x['phase']=='close' and x['reference_time']==r['reference_time']);self.assertEqual(h['display_published_at'],r['display_published_at'])
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,orderTable};');let c={Intl,Date,document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'')}};vm.createContext(c);vm.runInContext(src,c);let p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));c.test.set(p);let html=c.test.orderTable(p.close,'close');assert(html.includes('2026-12-02 16:38:08'));assert(!html.includes('2026-12-03 12:11:43'));let next=JSON.parse(JSON.stringify(p.preview));delete next.display_published_at;assert(c.test.orderTable(next,'preview').includes(next.published_at.slice(0,19).replace('T',' ')));next.display_published_at=null;assert(c.test.orderTable(next,'preview').includes('建议时间 待确认'));console.log('original signal clock, real new signal clock and missing display clock verified')'''
  out=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(out.returncode,0,out.stdout+out.stderr)
if __name__=='__main__':unittest.main()
