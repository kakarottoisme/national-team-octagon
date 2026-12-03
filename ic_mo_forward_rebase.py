#!/usr/bin/env python3
"""Explicitly authorized rebase of forward simulation onto IV30 historical terminal."""
import copy,datetime as dt,hashlib,json
from pathlib import Path
import ic_mo_history as history
import ic_mo_simulation as simulation
from ic_mo_update import holdings
from ic_mo_iv import RULE_VERSION
from market_calendar import TZ
ROOT=Path(__file__).resolve().parent

def rebase(packet,at):
 if packet.get('simulation',{}).get('rule_version')==RULE_VERSION or packet.get('simulation',{}).get('origin')=='iv30_history_terminal':return False
 if RULE_VERSION!='45d-otm5-delta75-Atail2-IV30':raise ValueError('旧衔接入口已冻结；使用ic_mo_capacity_upgrade.py')
 meta=packet['history_refresh'];terminal=copy.deepcopy(meta['terminal_state']);snap=copy.deepcopy(packet['previous_signal'])
 if terminal['date']!=snap['date'] or meta['end']!=snap['date']:raise ValueError('history terminal must match latest official snapshot')
 if snap['delta_kind']!='official' or snap.get('atm_iv',{}).get('value') is None:raise ValueError('official same-day IV missing')
 snap['mo_iv_gate_enabled']=True
 if any(k not in snap['futures'] for k in terminal['futures']) or any(k not in snap['options'] for k in terminal['options']):raise ValueError('rebased held quotes missing')
 marked,_=simulation.mark(terminal,snap)
 if abs(marked['equity']-terminal['equity'])>1e-5:raise ValueError('terminal equity/official mark mismatch')
 new={'version':simulation.VERSION,'origin':'iv30_history_terminal','origin_asof':snap['asof'],'rebased_at':at,'rule_version':RULE_VERSION,'state':terminal,'events':[{'date':snap['date'],'asof':snap['asof'],'phase':'history_rebase','trades':[],'equity':terminal['equity'],'note':'继承新版历史末态，非当天交易'}],'before_day':{'date':snap['date'],'state':copy.deepcopy(terminal)},'preview_executed':None,'reviewed_date':snap['date'],'pending':None,'asof':snap['asof'],'snapshot':snap,'holdings':holdings(terminal,snap)}
 after,rec=simulation.record(terminal,snap,'close');rec['expected']=holdings(terminal,snap);rec['published_at']=at;rec['rule_version']=RULE_VERSION;rec['review']={'execution':'rebase_close_reference_only','preview_available':False,'correction_next_open':after['futures']!=terminal['futures'] or after['options']!=terminal['options']};rec['order_note']='按新版模拟仓位复核，继承历史末态不是本次买卖'
 simulation.preserve_signal_time(rec,packet.get('close'),at)
 if rec['review']['correction_next_open']:new['pending']={'signal_date':snap['date'],'ic_target':copy.deepcopy(rec['ic_target']),'mo_target':copy.deepcopy(rec['mo_target']),'record':{k:rec[k] for k in ('a','b','c','d','cinfo','cool','d_pnl')}}
 packet['simulation']=new;packet['close']=rec;packet['preview']=None
 packet['signal_history']=[];simulation.archive(packet,rec,'close')
 packet['forward_rebase']={'date':snap['date'],'at':at,'rule_version':RULE_VERSION,'basis':'historical_close_proxy_to_forward','old_packet':'data/ic_mo_archive/before-forward-rebase-20261201.json','note':'旧模拟仓位及旧信号完整归档；无真实账户连接。新预判从下一有效盘中快照开始，不生成历史14:45报价'}
 packet['history_refresh']['note']='新版历史末态已作为前向模拟起点；历史收盘代理与以后保存的尾盘模拟分阶段标记'
 packet['updated']=at;packet['generation']+=1
 return True

def main():
 target=ROOT/'data/ic_mo_strategy.json';old=target.read_bytes();packet=json.loads(old)
 if packet.get('simulation',{}).get('origin')=='iv30_history_terminal':print('{"state":"already_rebased"}');return
 archive=ROOT/'data/ic_mo_archive';history.save_immutable(archive/'before-forward-rebase-20261201.json',old)
 db=history.open_db(ROOT/packet['history_refresh']['database']);history.snapshot(db,'published_packet','before-forward-rebase-20261201',old);db.commit();assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close()
 rebase(packet,dt.datetime.now(TZ).isoformat(timespec='seconds'))
 if target.read_bytes()!=old:raise ValueError('concurrent write')
 target.write_bytes(history.canonical(packet));print(json.dumps({'state':'rebased','holdings':packet['simulation']['holdings'],'equity':packet['simulation']['state']['equity'],'pending':packet['simulation']['pending']},ensure_ascii=False))
if __name__=='__main__':main()
