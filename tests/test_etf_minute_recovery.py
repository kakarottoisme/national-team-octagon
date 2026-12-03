"""Named real-minute recovery never relaxes the live/automatic archive gate."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import backfill_etf_minutes as b
import archive
import archive_index
from backend_common import ETF_GROUPS, large_minute_summary
from etf_groups import aggregate

ROOT=Path(__file__).resolve().parents[1]

class Recovery(unittest.TestCase):
    def sample(self):
        date='2026-11-30';rows=[]
        for i,t in enumerate(b.TIMES):
            stamp=dt.datetime.fromisoformat(date+'T'+t[:2]+':'+t[2:]+':00+08:00')
            rows.append({'时间':int(stamp.timestamp()),'价格':2.9,'总金额':i*1000,
                         '成交量':i*1000,'外盘成交量':i*600,'内盘成交量':i*400})
        raw=json.dumps(rows).encode();meta={'date':date,'code':'sh510050','native_code':'USHJ510050','sha256':b.digest(raw),'collected_at':'2026-12-03T21:00:00+08:00'}
        daily={'2026-11-27':{'收盘价':2.8,'总金额':200000},date:{'收盘价':2.9,'总金额':240000}}
        return date,rows,raw,meta,daily

    def test_exact_native_session_and_differences(self):
        day,rows,raw,meta,daily=self.sample();r=b.parse_leg(raw,day,'sh510050',daily,meta)
        self.assertEqual(len(r['t']),241);self.assertNotIn('1300',r['t']);self.assertEqual(r['a'],[0]+[round(.00001,4)]*240)
        self.assertEqual(r['pre'],2.8);self.assertEqual(r['pre_date'],'2026-11-27')
        self.assertEqual(b.parse_leg(raw,day,'sh510050',daily,meta,2.7)['pre'],2.7)

    def test_only_proven_no_trade_sentinel_is_zero(self):
        day,rows,_,meta,daily=self.sample();rows[0]['总金额']=4294967295
        raw=json.dumps(rows).encode();meta['sha256']=b.digest(raw)
        r=b.parse_leg(raw,day,'sh510050',daily,meta);self.assertEqual(r['a'][0],0);self.assertEqual(r['proven_no_trade_amount_sentinels'],['0930'])
        rows[0]['成交量']=1;raw=json.dumps(rows).encode();meta['sha256']=b.digest(raw)
        with self.assertRaises(ValueError):b.parse_leg(raw,day,'sh510050',daily,meta)

    def test_wrong_date_missing_point_decrease_bad_daily_or_hash_rejected(self):
        day,rows,raw,meta,daily=self.sample()
        for mutate in (lambda r:r.pop(5),lambda r:r[2].__setitem__('总金额',0),lambda r:r[3].__setitem__('时间',r[3]['时间']-86400),lambda r:r[4].__setitem__('价格',0)):
            bad=copy.deepcopy(rows);mutate(bad);data=json.dumps(bad).encode();m={**meta,'sha256':b.digest(data)}
            with self.assertRaises(ValueError):b.parse_leg(data,day,'sh510050',daily,m)
        with self.assertRaises(ValueError):b.parse_leg(raw,day,'sh510050',daily,{**meta,'sha256':'0'*64})
        wrong=copy.deepcopy(daily);wrong[day]['总金额']+=1
        with self.assertRaises(ValueError):b.parse_leg(raw,day,'sh510050',wrong,meta)

    def packet(self):
        day,rows,raw,meta,daily=self.sample();legs={}
        for code in b.CODES:
            m={**meta,'code':code,'native_code':('USHJ' if code.startswith('sh') else 'USZJ')+code[2:]}
            legs[code]=b.parse_leg(raw,day,code,daily,m)
        groups={}
        for name,codes in ETF_GROUPS:
            r=aggregate(name,codes,legs);r.update(source=b.SOURCE,session_contract=b.CONTRACT);groups[codes[0]]=r
        return {'date':day,'group_version':'etf-groups-v1','session_contract':b.CONTRACT,'members':legs,'etfs':groups}

    def test_named_contract_strict_and_original_automatic_gate_unchanged(self):
        p=self.packet();day=p['date'];self.assertTrue(b.valid_packet(p,day));self.assertTrue(archive_index.complete(p,day))
        summary={**large_minute_summary(p['etfs']),'上证收盘':3664,'上证涨跌幅':0}
        with self.assertRaises(ValueError):archive.validate_complete(summary,p,day)
        for mutate in (lambda r:r.pop('session_contract'),lambda r:r['members'].pop('sh510310'),lambda r:r['members']['sh510050']['a'].__setitem__(1,-1),lambda r:r['etfs']['sh510300']['a'].__setitem__(1,1),lambda r:r['members']['sh510050'].__setitem__('raw_sha256','z'*64)):
            bad=copy.deepcopy(p);mutate(bad);self.assertFalse(archive_index.complete(bad,day))
        # Unmarked 241 points cannot masquerade as a complete native 242 path.
        unmarked=copy.deepcopy(p);unmarked.pop('session_contract');self.assertFalse(archive_index.complete(unmarked,day))

    def test_historical_basis_uses_only_prior_twenty_dates(self):
        daily={c:{} for c in ['a','b']}
        for i in range(1,32):
            date=f'2026-10-{i:02d}'
            for c in daily:daily[c][date]={'总金额':1e8}
        basis=b.same_time_history('2026-11-01',['a','b'],daily,4)
        self.assertEqual(len(basis['dates']),20);self.assertEqual(basis['dates'][0],'2026-10-12');self.assertEqual(basis['ratio'],2)
        daily['a']['2026-11-02']={'总金额':999999999999}
        self.assertEqual(b.same_time_history('2026-11-01',['a','b'],daily,4),basis)

    def test_all_published_dates_same_real_renderer_and_native_preserved(self):
        source=(ROOT/'index.html').read_text();groups=source.split('const E=',1)[1].split(';',1)[0]
        functions=source[source.index('function coverageRatio('):source.index('async function sseRows(')]
        validator=source[source.index('function completeMinuteArchive('):source.index('let historyInFlight=')]
        script=r'''
const fs=require('fs'),assert=require('assert'),uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;
const elements={},document={getElementById:id=>elements[id]||(elements[id]={innerHTML:'',style:{}})},E=GROUPS;
const V={barHi:'#3d6a9e',barLo:'#e3e6eb'},compactHover=(_,times,fields)=>({times,fields}),indexPointField=()=>({}),pointNumber=String;
let option,view='history',HIST_TURNOVER=JSON.parse(fs.readFileSync('preview-data/turnover-history.json'));
const charts=Array.from({length:7},()=>({setOption:o=>option=o,clear:()=>{}}));
const ema=(a,n)=>{const k=2/(n+1),o=[];a.forEach((v,i)=>o.push(i?v*k+o[i-1]*(1-k):v));return o};
FUNCTIONS
VALIDATOR
const index=JSON.parse(fs.readFileSync('data/archive-index.json')),h=JSON.parse(fs.readFileSync('data/history.json'));
let restored=0,native=0,draws=0,blue=0;
for(const date of index.dates){
 const p=JSON.parse(fs.readFileSync('data/minutes/'+date+'.json'));assert(completeMinuteArchive(p,date));view=date;
 const recovering=p.session_contract==='ths-etf-minute-241-v1';if(recovering)restored++;else native++;
 for(let i=0;i<7;i++){
  const [name,code]=E[i],m={...p.etfs[code],date};const before=JSON.stringify(m);drawEtf(i,m,h[date][name]);
  assert.equal(m.t.length,recovering?241:242);assert(!recovering||!m.t.includes('1300'));
  assert.deepEqual(option.series[1].data.map(x=>x.value),m.a);
  for(let k=0;k<m.a.length;k++){assert.equal(option.series[1].data[k].itemStyle.color,m.a[k]>1?V.barHi:V.barLo);if(m.a[k]>1)blue++}
  assert(elements['t'+i].innerHTML.includes('大额分钟占比'));assert(!elements['t'+i].innerHTML.includes('5分钟存档'));
  assert.deepEqual(option.series[0].data,etfPercentSeries(m));assert.equal(JSON.stringify(m),before);draws++;
 }
 const without=JSON.parse(JSON.stringify(p));if(recovering){delete without.session_contract;assert(!completeMinuteArchive(without,date))}
}
assert.equal(restored,254);assert.equal(native,2);assert.equal(draws,256*7);assert(blue>0);
console.log(JSON.stringify({restored,native,draws,blue}));
'''.replace('GROUPS',groups).replace('FUNCTIONS',functions).replace('VALIDATOR',validator)
        result=subprocess.run(['node','-'],input=script,text=True,cwd=ROOT,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout);self.assertEqual(report['restored'],254)
        # Exact pre-recovery bytes: source has preserved recent dates, not recomputed them.
        old=json.loads((ROOT/'data/archive/etf-before-native-1m/history.json').read_bytes())
        now=json.loads((ROOT/'data/history.json').read_bytes())
        for date in ('2026-12-02','2026-12-03'):self.assertEqual(now[date],old[date])
        self.assertIn("'index.html':'history-native-1m-20261203'",(ROOT/'dashboard.html').read_text())

if __name__=='__main__':unittest.main()
