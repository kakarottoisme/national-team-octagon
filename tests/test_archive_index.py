"""Published archive index preserves the old frontend's exact eligible set."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import archive_index as index
import archive
ROOT=Path(__file__).resolve().parents[1]
class ArchiveIndex(unittest.TestCase):
 def test_real_files_same_eligible_dates_as_original_frontend(self):
  s=subprocess.check_output(['git','show','f4ae70e:index.html'],cwd=ROOT,text=True)
  fn='function completeMinuteArchive('+s.split('function completeMinuteArchive(',1)[1].split('let historyInFlight=',1)[0]
  import backend_common
  e=[[name,codes[0],list(codes)] for name,codes in backend_common.ETF_GROUPS]
  js="const fs=require('fs'),E="+json.dumps(e)+";const uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;"+fn+"console.log(JSON.stringify(fs.readdirSync('data/minutes').filter(f=>f.endsWith('.json')).filter(f=>completeMinuteArchive(JSON.parse(fs.readFileSync('data/minutes/'+f)),f.slice(0,10))).map(f=>f.slice(0,10)).sort()));"
  eligible=json.loads(subprocess.check_output(['node','-'],input=js,cwd=ROOT,text=True))
  doc=index.build(ROOT/'data');self.assertEqual(doc['dates'],eligible);self.assertEqual(doc['count'],21)
  self.assertEqual(doc['first'],'2026-11-04');self.assertEqual(doc['last'],'2026-12-02')
  history=json.loads((ROOT/'data/history.json').read_bytes())
  for date,row in doc['records'].items():
   raw=(ROOT/'data/minutes'/f'{date}.json').read_bytes()
   self.assertEqual(row['minutes_sha256'],hashlib.sha256(raw).hexdigest());self.assertEqual(row['summary'],history[date])
  self.assertLess(len(json.dumps(doc).encode()),18000)
 def test_bad_or_partial_minute_not_included(self):
  p=json.loads((ROOT/'data/minutes/2026-12-02.json').read_bytes())
  self.assertTrue(index.complete(p,'2026-12-02'))
  for mutate in [lambda x:x['etfs'].pop('sh510050'),lambda x:x['etfs']['sh510050']['p'].pop(),lambda x:x['etfs']['sh510050']['a'].__setitem__(0,-1),lambda x:x['etfs']['sh510050'].__setitem__('pre',0),lambda x:x.__setitem__('date','2026-12-01')]:
   bad=copy.deepcopy(p);mutate(bad);self.assertFalse(index.complete(bad,'2026-12-02'))
 def test_archive_commit_includes_index_with_correct_hash(self):
  date='2026-12-02';h=json.loads((ROOT/'data/history.json').read_bytes())[date];p=json.loads((ROOT/'data/minutes'/f'{date}.json').read_bytes())
  with tempfile.TemporaryDirectory() as t:
   d=Path(t);(d/'history.json').write_text('{}')
   paths=archive.apply_complete(d,date,h,p)
   self.assertIn('data/archive-index.json',paths)
   doc=json.loads((d/'archive-index.json').read_bytes())
   self.assertEqual(doc['dates'],[date]);self.assertEqual(doc['records'][date]['minutes_sha256'],hashlib.sha256((d/'minutes'/f'{date}.json').read_bytes()).hexdigest())
 def test_index_write_failure_rolls_back_original_pair(self):
  date='2026-12-02';h=json.loads((ROOT/'data/history.json').read_bytes())[date];p=json.loads((ROOT/'data/minutes'/f'{date}.json').read_bytes())
  with tempfile.TemporaryDirectory() as t:
   d=Path(t);(d/'history.json').write_text('{}');write=archive.write_json_atomic
   def fail(path,*a,**kw):
    if Path(path).name=='archive-index.json':raise OSError('index write failed')
    return write(path,*a,**kw)
   with patch.object(archive,'write_json_atomic',side_effect=fail),self.assertRaises(OSError):archive.apply_complete(d,date,h,p)
   self.assertEqual((d/'history.json').read_text(),'{}');self.assertFalse((d/'minutes'/f'{date}.json').exists())
if __name__=='__main__':unittest.main()
