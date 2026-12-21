import copy
import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.error
from collections import Counter
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import ic_mo_update as u

ROOT = Path(__file__).resolve().parents[1]


class MOCollection(unittest.TestCase):
 def setUp(self):
  self.packet = json.loads((ROOT / 'data/ic_mo_strategy.json').read_bytes())
  # New collection cases start before the day's saved preview execution.
  if self.packet.get('simulation',{}).get('before_day'):
   sim=self.packet['simulation'];sim['state']=copy.deepcopy(sim['before_day']['state']);sim['preview_executed']=None;sim['events']=[];sim['before_day']=None;sim['pending']=None
  self.now = dt.datetime.combine(u.next_session(dt.date.fromisoformat(self.packet['state']['date'])), dt.time(14,45,25), tzinfo=u.TZ)
  expiry = (self.now.date()+dt.timedelta(days=46)).isoformat()
  self.base = {'date':self.packet['previous_signal']['date'],'delta_kind':'official','futures': {'IC2612': {'expiry': expiry, 'close': 6100, 'settle': 6100, 'volume': 1000}}, 'options': {}}
  for i in range(61):
   self.base['options'][f'MO2701-P-{5400+i*10}'] = {'days': 50, 'expiry': expiry, 'strike': 5400+i*10, 'close': 500, 'settle': 500, 'volume': 1000, 'oi': 200, 'delta': -.4}

 def response(self, url, stamp=None, bad=None):
  stamp = stamp or self.now
  records = []
  for s in url.split('=', 1)[1].split(','):
   if s.startswith('sh'):
    a = ['0']*33; a[3] = '6300' if s == 'sh000905' else '6000'; a[30] = stamp.date().isoformat(); a[31] = stamp.time().strftime('%H:%M:%S')
   elif s.startswith('nf_'):
    a = ['0']*38; a[3] = '6100'; a[4]='100'; a[6]='80'; a[14]='6090'; a[36] = stamp.date().isoformat(); a[37] = stamp.time().strftime('%H:%M:%S')
   else:
    a = ['0']*42; a[2] = '500'; a[5] = '200'; a[41] = '1000'; a[32] = stamp.strftime('%Y-%m-%d %H:%M:%S')
    if bad and s == bad[0]: a[bad[1]] = bad[2]
   records.append('var hq_str_'+s+'="'+','.join(a)+'";')
  return '\n'.join(records).encode('gb18030')

 def test_split_25_without_strategy_mutation(self):
  calls=[]; saved=copy.deepcopy(self.base)
  def get(url, **kw):
   calls.append((url, kw)); return self.response(url)
  with patch.object(u,'EFFECTIVE_DATE','2099-01-01'):snapshot=u.live_snapshot(self.base, self.now, get=get)
  batches=calls[1:]
  self.assertEqual([len(z[0].split('=', 1)[1].split(',')) for z in batches], [25,25,11])
  self.assertEqual([z[1]['timeout'] for z in batches], [5,5,5])
  self.assertTrue(all(s.startswith('P_OP_mo') for z in batches for s in z[0].split('=',1)[1].split(',')))
  self.assertEqual(len(snapshot['options']),61)
  self.assertEqual(snapshot['delta_kind'],'implied-intraday')
  self.assertEqual(saved,self.base)

 def test_expiry_roll_and_fresh_new_contract(self):
  day=dt.date(2026,12,21); base=copy.deepcopy(self.base);base['date']='2026-12-18'
  base['futures']={k:{'expiry':v,'close':6100,'volume':1000,'settle':6100} for k,v in [('IC2612','2026-12-18'),('IC2701','2027-01-15'),('IC2703','2027-03-19'),('IC2706','2027-06-18')]}
  base['options']['MO2612-P-6000']={**next(iter(base['options'].values())),'expiry':'2026-12-18','days':0}
  self.assertEqual(set(u.preview_ic_contracts(base['futures'],dt.date(2026,12,18))),set(base['futures']))
  now=dt.datetime.combine(day,dt.time(14,45),tzinfo=u.TZ);calls=[]
  def get(url,**kw):calls.append(url);return self.response(url,now)
  with patch.object(u,'EFFECTIVE_DATE','2099-01-01'):snap=u.live_snapshot(base,now,get=get)
  self.assertEqual(set(snap['futures']),{'IC2701','IC2702','IC2703','IC2706'});self.assertEqual(snap['futures']['IC2702']['settle'],6090)
  self.assertNotIn('nf_IC2612',calls[0]);self.assertNotIn('P_OP_mo2612P6000',','.join(calls))

 def test_retry_only_failed_batch(self):
  calls=[];counts=Counter();log=io.StringIO()
  def get(url,**kw):
   calls.append(url); counts[url]+=1
   if 'P_OP_mo2701P5650' in url and counts[url]==1: raise TimeoutError('read timed out')
   return self.response(url)
  with patch.object(u,'EFFECTIVE_DATE','2099-01-01'),patch.object(u.time,'sleep') as sleep, redirect_stderr(log): snapshot=u.live_snapshot(self.base,self.now,get=get)
  self.assertEqual(len(snapshot['options']),61)
  self.assertEqual(sorted(counts.values()),[1,1,1,2])
  self.assertEqual(calls[2],calls[3])
  self.assertIn('2/3',log.getvalue()); self.assertIn('TimeoutError',log.getvalue()); self.assertIn('仅重试本批',log.getvalue())
  sleep.assert_called_once_with(.5)

 def test_http_502_and_empty_gateway_are_retried_once(self):
  for failure in (urllib.error.HTTPError(u.LIVE_URL,502,'Bad Gateway',{},None), b'<html>Bad Gateway</html>'):
   attempts=0
   def get(url,**kw):
    nonlocal attempts
    attempts+=1
    if attempts==1:
     if isinstance(failure,Exception): raise failure
     return failure
    return b'var hq_str_P_OP_mo2701P5700="1";'
   with patch.object(u.time,'sleep'),redirect_stderr(io.StringIO()): out=u.fetch_mo_batch({'MO2701-P-5700':'P_OP_mo2701P5700'},1,1,get)
   self.assertIn(b'hq_str',out);self.assertEqual(attempts,2)

 def test_http_403_not_retried(self):
  counts=0
  def get(url,**kw):
   nonlocal counts
   counts+=1;raise urllib.error.HTTPError(url,403,'Forbidden',{},None)
  with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'HTTP 403'): u.fetch_mo_batch({'MO2701-P-5700':'P_OP_mo2701P5700'},1,1,get)
  self.assertEqual(counts,1)

 def test_final_batch_failure_preserves_entire_packet(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';before=json.dumps(self.packet).encode();target.write_bytes(before)
   calls=Counter();log=io.StringIO()
   def get(url,**kw):
    calls[url]+=1
    if 'P_OP_' in url: raise TimeoutError('read timed out')
    return self.response(url)
   with patch.object(u.time,'sleep'),redirect_stderr(log),self.assertRaisesRegex(ValueError,'第 2 次失败'):
    u.run(root,'preview',now=self.now,get=get)
   self.assertEqual(target.read_bytes(),before)
   self.assertEqual(sorted(calls.values()),[1,2])
   batches=(sum(q['expiry']>=self.now.date().isoformat() for q in self.packet['previous_signal']['options'].values())+24)//25
   self.assertIn(f'1/{batches}',log.getvalue());self.assertIn('停止盘中采集',log.getvalue())

 def test_valid_preview_publishes_without_advancing_account(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';target.write_text(json.dumps(self.packet))
   result=u.run(root,'preview',now=self.now,get=lambda url,**kw:self.response(url))
   saved=json.loads(target.read_bytes())
   self.assertEqual(result['state'],'updated');self.assertEqual(saved['state'],self.packet['state'])
   self.assertEqual(saved['close'],self.packet['close']);self.assertEqual(saved['preview']['date'],self.now.date().isoformat())
   self.assertEqual(saved['preview']['delta_kind'],'implied-intraday')
   self.assertTrue(all(k in saved['preview']['snapshot']['options'] for k in saved['state']['options']))

 def test_freshness_checked_at_collection_end(self):
  for stamp in (self.now-dt.timedelta(seconds=181), self.now-dt.timedelta(days=1), self.now+dt.timedelta(seconds=11)):
   with self.subTest(stamp=stamp),self.assertRaisesRegex(ValueError,'盘中报价过时'):
    u.live_snapshot(self.base,self.now,get=lambda url,**kw:self.response(url,stamp))
  with self.assertRaisesRegex(ValueError,'盘中报价过时'):
   u.live_snapshot(self.base,self.now,get=lambda url,**kw:self.response(url),clock=lambda:self.now+dt.timedelta(seconds=181))

 def test_no_late_preview(self):
  with self.assertRaisesRegex(ValueError,'超出有效窗口'):
   u.live_snapshot(self.base,self.now,get=lambda url,**kw:self.response(url),clock=lambda:self.now.replace(hour=15,minute=0))
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';before=json.dumps(self.packet).encode();target.write_bytes(before)
   with patch.object(u,'live_snapshot') as live:
    self.assertEqual(u.run(root,'preview',now=self.now.replace(hour=15,minute=1))['state'],'skip_window');live.assert_not_called()
   self.assertEqual(target.read_bytes(),before)

 def test_early_preview_window_and_actual_timestamp(self):
  now=self.now.replace(hour=14,minute=43,second=0)
  with patch.object(u,'EFFECTIVE_DATE','2099-01-01'):
   snap=u.live_snapshot(self.base,now,get=lambda url,**kw:self.response(url,now))
  self.assertEqual(snap['asof'],now.isoformat(timespec='seconds'))
  for early in (now.replace(minute=42,second=59),now.replace(hour=13)):
   with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);(root/'data').mkdir();f=root/'data/ic_mo_strategy.json';f.write_text(json.dumps(self.packet));before=f.read_bytes()
    with patch.object(u,'live_snapshot') as live:
     self.assertEqual(u.run(root,'preview',now=early)['state'],'skip_window');live.assert_not_called()
    self.assertEqual(f.read_bytes(),before)

 def test_preview_reference_not_before_1440_and_no_faked_time(self):
  now=self.now.replace(hour=14,minute=43,second=0);stamp=now.replace(minute=40)
  with patch.object(u,'EFFECTIVE_DATE','2099-01-01'):
   snap=u.live_snapshot(self.base,now,get=lambda url,**kw:self.response(url,stamp))
  self.assertEqual(snap['asof'],stamp.isoformat(timespec='seconds'))
  early=stamp-dt.timedelta(seconds=1)
  with self.assertRaisesRegex(ValueError,'早于14:40'):
   u.live_snapshot(self.base,now,get=lambda url,**kw:self.response(url,early))

 def test_scheduled_intent_survives_delayed_runner(self):
  late=self.now.replace(hour=16,minute=40)
  self.assertEqual(u.workflow_mode('',u.PREVIEW_SCHEDULE,late),'preview')
  self.assertEqual(u.workflow_mode('',u.OPEN_SCHEDULE,late),'open')
  for schedule in u.CLOSE_SCHEDULES:
   self.assertEqual(u.workflow_mode('',schedule,self.now),'close')
   self.assertEqual(u.workflow_mode('preview',schedule,late),'preview')
  with self.assertRaises(ValueError):u.workflow_mode('','unknown',late)
  workflow=(ROOT/'.github/workflows/ic-mo-signal.yml').read_text()
  self.assertIn("cron: '30 6 * * 1-5'",workflow)
  for schedule in ('41 6 * * 1-5', '48 6 * * 1-5'):
   self.assertEqual(u.workflow_mode('',schedule,late),'preview')
   self.assertIn(f"cron: '{schedule}'",workflow)
  self.assertIn('github.event.schedule',workflow)
  self.assertNotIn('--request-build',workflow)
  self.assertIn('today preview not produced',workflow)

 def test_preview_ui_keeps_name_and_real_reference(self):
  js=(ROOT/'ic_mo_panel.js').read_text();html=(ROOT/'futures-preview.html').read_text()
  self.assertIn('<h2>策略信号</h2>',html);self.assertNotIn('<h2>14:45预判信号</h2>',js)
  self.assertIn("adviceTime(r?.reference_time||r?.snapshot?.asof)",js)
  self.assertIn('14:43起采集计算，建议目标14:45左右生成',html)

 def test_missing_held_quote_does_not_publish_partial_signal(self):
  opts=self.packet['simulation']['state']['options']
  if not opts:opts[next(k for k,v in self.packet['previous_signal']['options'].items() if v['expiry']>self.now.date().isoformat())]=1
  held=next(iter(opts));sym='P_OP_'+held[:2].lower()+held[2:6]+held[7]+held[9:]
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';before=json.dumps(self.packet).encode();target.write_bytes(before)
   def get(url,**kw):return self.response(url,bad=(sym,32,'2026-11-27 15:00:00'))
   with self.assertRaisesRegex(ValueError,'held_option_missing|held MO live quote unavailable'):u.run(root,'preview',now=self.now,get=get)
   self.assertEqual(target.read_bytes(),before)


if __name__=='__main__':unittest.main()
