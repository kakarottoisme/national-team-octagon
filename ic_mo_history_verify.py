#!/usr/bin/env python3
"""Independent original-CSV trade/cash/FIFO check for both versioned histories."""
import argparse,csv,datetime as dt,hashlib,io,json,math,re,sqlite3,zipfile,zlib
from pathlib import Path

def raw_days(cache,db):
 for file in sorted(Path(cache).glob('*.zip')):
  with zipfile.ZipFile(file) as z:
   for name in z.namelist():
    m=re.search(r'(\d{8})_1\.csv$',name)
    if m:
     s=m[1];d=f'{s[:4]}-{s[4:6]}-{s[6:]}'
     if d>='2022-07-22':yield d,z.read(name)
 for file in sorted(Path(cache).glob('*.csv')):
  s=file.stem
  if re.fullmatch(r'\d{8}',s):yield f'{s[:4]}-{s[4:6]}-{s[6:]}',file.read_bytes()
 for d,body in db.execute("SELECT key,body FROM snapshots WHERE kind='official_csv'"):yield d,zlib.decompress(body)

def main():
 p=argparse.ArgumentParser();p.add_argument('--repo',required=True);p.add_argument('--cache',required=True);a=p.parse_args();root=Path(a.repo);db=sqlite3.connect(root/'data/ic_mo_archive/history-verified.sqlite3');data={}
 for date,raw in raw_days(a.cache,db):
  try:txt=raw.decode('utf-8-sig')
  except UnicodeDecodeError:txt=raw.decode('gb18030')
  data[date]={r['合约代码'].strip():r for r in csv.DictReader(io.StringIO(txt))}
 findings={}
 for file in ['iv30-close-history-verified.json','ungated-close-history-verified.json']:
  pack=json.loads((root/'data/ic_mo_archive'/file).read_bytes());rows=pack['rows'];cash=4e6;fut={};opts={};prev={};batches={};trades=0;peak=4e6;curve=[4e6];fee_sum=0
  for row in rows:
   date=row['date'];prices=data[date]
   price=lambda k,key:float(prices[k][key])
   cash+=sum(n*(price(k,'今收盘')-prev[k])*200 for k,n in fut.items())
   for t in row['trades']:
    k=t['code'];n=t['quantity'];asset=t['asset'];settled=t['tag']=='expiry_cash';official=price(k,'今结算' if settled else '今收盘');assert abs(official-t['price'])<1e-8,(date,k,official,t['price']);fee=abs(n)*(2 if settled else 120 if asset=='option' else 20 if n>0 else 50);assert fee==t['fee'];fee_sum+=fee;cash-=fee
    ps=fut if asset=='future' else opts
    if asset=='option':cash-=n*t['price']*100
    ps[k]=ps.get(k,0)+n;assert ps[k]>=0
    if not ps[k]:del ps[k]
    bs=batches.setdefault(k,[])
    if n>0:bs.append([n,t['price']])
    else:
     left=-n
     while left:
      z=min(bs[0][0],left);bs[0][0]-=z;left-=z
      if not bs[0][0]:bs.pop(0)
    if not bs:batches.pop(k,None)
    if asset=='option' and n>0 and 'IV30' in pack['rule_version']:assert row['atm_iv']['value']<.30
    trades+=1
   assert fut==row['futures'] and opts==row['options'],date
   assert abs(cash-row['cash'])<1e-5,(date,cash,row['cash'])
   ov=sum(n*price(k,'今收盘' if price(k,'成交量') and price(k,'今收盘') else '今结算')*100 for k,n in opts.items());eq=cash+ov;assert abs(eq-row['equity'])<1e-5;assert abs(ov-row['option_value'])<1e-5
   for k,bs in batches.items():assert bs==[[z['qty'],z['price']] for z in row['batches'][k]],(date,k)
   prev={k:price(k,'今收盘') for k in fut};curve.append(eq);peak=max(peak,eq)
  returns=[b/a-1 for a,b in zip(curve,curve[1:])];mean=sum(returns)/len(returns);sd=math.sqrt(sum((x-mean)**2 for x in returns)/(len(returns)-1));high=4e6;mdd=0
  for x in curve:high=max(high,x);mdd=max(mdd,(high-x)/high)
  assert abs(mean/sd*math.sqrt(252)-pack['metrics']['sharpe'])<1e-10;assert abs(mdd-pack['metrics']['mdd'])<1e-10;assert fee_sum==pack['metrics']['fees'];findings[pack['rule_version']]={'days':len(rows),'trades_checked':trades,'cash_fifo_original_csv':'passed','metrics':'passed','sha256':hashlib.sha256((root/'data/ic_mo_archive'/file).read_bytes()).hexdigest()}
 assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';print(json.dumps(findings,ensure_ascii=False));(root/'data/ic_mo_archive/verification.json').write_text(json.dumps(findings,ensure_ascii=False,separators=(',',':')))
if __name__=='__main__':main()
