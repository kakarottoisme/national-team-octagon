"""Versioned append-only IC/MO historical store. Main JSON stays lightweight."""
import copy,hashlib,json,sqlite3,zlib
from pathlib import Path

SCHEMA='icmo-history-1'

def canonical(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def save_immutable(path,raw):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists():
  if path.read_bytes()!=raw:raise ValueError('immutable archive collision '+str(path))
 else:path.write_bytes(raw)
 return hashlib.sha256(raw).hexdigest()

def open_db(path):
 db=sqlite3.connect(path)
 db.executescript('''PRAGMA foreign_keys=ON;
 CREATE TABLE IF NOT EXISTS rule_versions (version TEXT PRIMARY KEY, created_at TEXT NOT NULL, config_json TEXT NOT NULL, code_sha256 TEXT NOT NULL, code BLOB NOT NULL);
 CREATE TABLE IF NOT EXISTS snapshots (kind TEXT NOT NULL, key TEXT NOT NULL, sha256 TEXT NOT NULL, body BLOB NOT NULL, PRIMARY KEY(kind,key));
 CREATE TABLE IF NOT EXISTS history (version TEXT NOT NULL REFERENCES rule_versions(version), data_date TEXT NOT NULL, phase TEXT NOT NULL, body_json TEXT NOT NULL, PRIMARY KEY(version,data_date,phase));
 ''')
 for table in ('rule_versions','snapshots','history'):
  for op in ('UPDATE','DELETE'):
   db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'immutable version archive'); END;")
 return db

def register(db,version,created,config,code):
 raw=canonical(config);sha=hashlib.sha256(code).hexdigest();prior=db.execute('SELECT config_json,code_sha256 FROM rule_versions WHERE version=?',(version,)).fetchone()
 if prior and prior!=(raw.decode(),sha):raise ValueError('rule version cannot change '+version)
 db.execute('INSERT OR IGNORE INTO rule_versions VALUES(?,?,?,?,?)',(version,created,raw.decode(),sha,zlib.compress(code)))

def snapshot(db,kind,key,raw):
 sha=hashlib.sha256(raw).hexdigest();old=db.execute('SELECT sha256 FROM snapshots WHERE kind=? AND key=?',(kind,key)).fetchone()
 if old and old[0]!=sha:raise ValueError('archived snapshot cannot change')
 db.execute('INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?)',(kind,key,sha,zlib.compress(raw)))

def put_row(db,version,row):
 raw=canonical(row).decode();key=(version,row['date'],row['phase']);old=db.execute('SELECT body_json FROM history WHERE version=? AND data_date=? AND phase=?',key).fetchone()
 if old and old[0]!=raw:raise ValueError('historical row collision '+str(key))
 db.execute('INSERT OR IGNORE INTO history VALUES(?,?,?,?)',(*key,raw))

def export(db,version,path,meta):
 rows=[json.loads(x[0]) for x in db.execute('SELECT body_json FROM history WHERE version=? ORDER BY data_date,phase',(version,))]
 raw=canonical({'schema':SCHEMA,'rule_version':version,**meta,'rows':rows});save_immutable(path,raw);return rows


def append_live(packet,snap):
 h=packet.get('history_refresh')
 if not h:return
 sim=packet['simulation'];state=sim['state'];fn=sum(n*snap['futures'][k]['close']*200 for k,n in state['futures'].items());ov=sum(n*(snap['options'][k]['close'] if snap['options'][k]['close'] and snap['options'][k]['volume'] else snap['options'][k]['settle'])*100 for k,n in state['options'].items());de=sum(n*abs(snap['options'][k]['delta'])*snap['index1000']*100 for k,n in state['options'].items())
 row={'date':snap['date'],'phase':'forward_close','basis':('official_same_close_model' if packet['close'].get('review',{}).get('execution')=='same_close_model' else 'saved_tail_execution_then_close_mark'),'equity':state['equity'],'cash':state['cash'],'futures':copy.deepcopy(state['futures']),'options':copy.deepcopy(state['options']),'batches':copy.deepcopy(state['batches']),'margin':sum(n*snap['futures'][k]['settle']*200*.15 for k,n in state['futures'].items()),'option_value':ov,'coverage':de/fn if fn else None,'protection_gap':max(0,fn*packet['config']['put_cover']-de),'atm_iv':copy.deepcopy(snap.get('atm_iv')),'a':packet['close']['a'],'b':state['b'],'c':state['c'],'d':packet['close']['d'],'trades':copy.deepcopy([t for x in sim['events'] if x['date']==snap['date'] for t in x['trades']]),'rule_version':packet['rule_version']}
 if fee_policy:=packet['close'].get('trade_fee_policy'):row['trade_fee_policy']=fee_policy
 rows=packet.setdefault('history_live',[])
 if any(x['date']==row['date'] and x['phase']==row['phase'] for x in rows):return
 rows.append(row)
