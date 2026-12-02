"""Authoritative summary and safe same-day revisions. All source inputs synthetic."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import archive as a
import restore_archive_snapshot as r
from backend_common import large_minute_summary
from tests.test_archive_snapshot import RestoreSnapshot

class ArchiveRevisions(unittest.TestCase):
 def pair(self,stamp='2026-11-20 15:01:29'):
  source=RestoreSnapshot.sample();source['updated']=stamp
  return r.build(source,'2026-11-20',{'source_url':'https://example.com/source','snapshot_updated':stamp})
 def test_rounding_is_same_for_summary_not_frontend_three_digit(self):
  source=RestoreSnapshot.sample()['etfs'];amounts=[0,32.7199,6.499,1.1966,55.1828,89.7263,59.7353]
  for row,value in zip(source.values(),amounts):row['a']=[value]
  summary=large_minute_summary(source)
  self.assertEqual(summary['合计'],245.07)
  self.assertEqual(large_minute_summary(source),summary)
 def test_newer_complete_updates_both_keeps_old_and_other_days(self):
  old,packet=self.pair();new,latest=self.pair('2026-11-20 15:04:00')
  latest['etfs']['sh510050']['a'][1]=2.0
  new.update(large_minute_summary(latest['etfs']))
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'history.json').write_text(json.dumps({'2026-11-19':{'合计':42}}))
   a.apply_complete(root,'2026-11-20',old,packet)
   paths=a.apply_complete(root,'2026-11-20',new,latest)
   self.assertEqual(len(paths),4)
   saved=json.loads((root/'history.json').read_text())
   self.assertEqual(saved['2026-11-20'],new);self.assertEqual(saved['2026-11-19'],{'合计':42})
   self.assertEqual(json.loads((root/'minutes/2026-11-20.json').read_text()),latest)
   backups=list((root/'archive_revisions/2026-11-20').glob('*.json'))
   self.assertEqual(len(backups),1)
   backup=json.loads(backups[0].read_text());self.assertEqual(backup['summary'],old);self.assertEqual(backup['minutes'],packet)
   self.assertEqual(a.apply_complete(root,'2026-11-20',new,latest),[])
 def test_stale_same_time_missing_or_partial_cannot_replace_complete(self):
  old,packet=self.pair()
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'history.json').write_text('{}');a.apply_complete(root,'2026-11-20',old,packet)
   before={str(p):p.read_bytes() for p in root.rglob('*.json')}
   new=copy.deepcopy(old);latest=copy.deepcopy(packet);latest['etfs']['sh510050']['a'][1]=2;new.update(large_minute_summary(latest['etfs']))
   self.assertEqual(a.apply_complete(root,'2026-11-20',new,latest),[])
   latest['archive_observed_at']='2026-11-20 15:00:00';self.assertEqual(a.apply_complete(root,'2026-11-20',new,latest),[])
   latest['archive_observed_at']='2026-11-20 15:05:00';latest['etfs']['sh510050']['p'].pop()
   with self.assertRaises(ValueError):a.apply_complete(root,'2026-11-20',new,latest)
   self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*.json')},before)
 def test_only_metadata_time_or_source_changes_do_not_create_revision(self):
  old,packet=self.pair();latest=copy.deepcopy(packet);latest['archive_observed_at']='2026-11-20 15:09:00';latest['etfs']['sh510050']['source_url']='https://example.com/mirror';latest['index_minutes']['sh000905']['source']='new-metadata'
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'history.json').write_text('{}');a.apply_complete(root,'2026-11-20',old,packet)
   self.assertEqual(a.apply_complete(root,'2026-11-20',old,latest),[])
   self.assertFalse((root/'archive_revisions').exists())
 def test_rollback_on_second_write_failure_retains_pair(self):
  old,packet=self.pair();new,latest=self.pair('2026-11-20 15:05:00');latest['etfs']['sh510050']['a'][1]=2;new.update(large_minute_summary(latest['etfs']))
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'history.json').write_text('{}');a.apply_complete(root,'2026-11-20',old,packet)
   before_h=(root/'history.json').read_bytes();before_m=(root/'minutes/2026-11-20.json').read_bytes();write=a.write_json_atomic
   def fail(path,*args,**kw):
    if path==root/'history.json':raise OSError('synthetic write failure')
    return write(path,*args,**kw)
   with patch.object(a,'write_json_atomic',side_effect=fail):
    with self.assertRaises(OSError):a.apply_complete(root,'2026-11-20',new,latest)
   self.assertEqual((root/'history.json').read_bytes(),before_h);self.assertEqual((root/'minutes/2026-11-20.json').read_bytes(),before_m)

if __name__=='__main__':unittest.main()
