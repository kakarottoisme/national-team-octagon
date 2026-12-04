import unittest
from market_phase import state,verdict,path_event,replay,stats
from datetime import date,timedelta

class PhaseTests(unittest.TestCase):
    def test_signature_is_not_count(self):
        self.assertNotEqual(state((-6,2,-1)),state((-6,-2,1)))
        self.assertIsNone(state((-5,2,None)))
        self.assertEqual(state((-5,0,0)),(-1,0,0))
        self.assertEqual(verdict((5,-1,1)),'偏顶')
        self.assertEqual(verdict((-5,1,0)),'偏底')
        self.assertEqual(verdict((-4,1,1)),'无明确顶底倾向')
    def test_forward_up_is_not_bottom(self):
        dates=[str(i) for i in range(100)];p=[100.]*100;i=20;p[35]=103;p[41]=106;p[25]=88
        self.assertFalse(path_event(dates,p,i,21)['bottom']);p[25]=99
        self.assertTrue(path_event(dates,p,i,21)['bottom']);p[41]=94;p[25]=105
        self.assertFalse(path_event(dates,p,i,21)['top']);p[25]=102
        self.assertTrue(path_event(dates,p,i,21)['top'])
        p[i+20]=None;self.assertIsNone(path_event(dates,p,i,21))
    def test_no_overlap_no_cross_split_no_missing_state(self):
        ds=[str(date(2023,9,1)+timedelta(days=i)) for i in range(225)];px=[100.]*225;xs=[(-6,2,1)]*225
        xs[50]=(-6,-2,1);xs[100]=(-6,2,None)
        for h in (21,63):
            ev=replay(ds,px,xs,h); pts=[ds.index(e['day']) for e in ev]
            self.assertTrue(all(b-a>h+10 for a,b in zip(pts,pts[1:])))
            self.assertTrue(all(e['end']<=ds[-1] and not(e['day']<'2024-01-01'<=e['end']) for e in ev));self.assertNotIn(50,pts);self.assertNotIn(100,pts);self.assertEqual(stats(ev)['avg'],0)
        xs[-1]=(-6,None,1);self.assertEqual(replay(ds,px,xs,21),[])
