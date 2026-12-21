import copy
import datetime as dt
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import market_turnover as m
from tests.test_market_turnover import quote, daily, NOW


def history(date='20261202', amount='100000000', times=None):
    return 'quotebridge_v6_line_bk_883957_61_2026('+json.dumps({'data':';'.join(date+t+',1,1,1,1,1,'+amount for t in (times or m.TIMES))})+')'


class Integrity(unittest.TestCase):
    def old(self):
        d=m.empty();d['daily']=m.parse_daily(daily(),NOW)
        d['minutes']['2026-12-02']=m.series('2026-12-02',{t:m.YI for t in m.TIMES[:-7]},m.TIME_URL)
        d['latest']='2026-12-02'
        return d

    def test_partial_recovery_preserves_prefix_and_gets_real_close(self):
        old=self.old();original=copy.deepcopy(old)
        fetch=lambda u:daily() if u==m.DAILY_URL else history() if '/61/' in u else quote()
        with redirect_stdout(io.StringIO()) as log:out,errors=m.collect(old,NOW,fetch=fetch)
        self.assertTrue(out['minutes']['2026-12-02']['complete'])
        self.assertEqual(out['minutes']['2026-12-02']['amount_yi'],241)
        self.assertEqual(out['minutes']['2026-12-02']['a'][:234],old['minutes']['2026-12-02']['a'])
        self.assertEqual(old,original);self.assertFalse(m.recent_gaps(out,NOW))
        self.assertIn('market_turnover_audit',log.getvalue());self.assertIn('sha256',log.getvalue())
        records=[json.loads(line) for line in log.getvalue().splitlines()]
        self.assertTrue(all('event' in record for record in records))
        self.assertEqual(records[-1]['state'],'ok')

    def test_recovery_never_revises_existing_prefix(self):
        old=self.old();row=m.series('2026-12-02',{t:m.YI for t in m.TIMES},'history',old['daily']['2026-12-02'])
        row['a'][0]=2
        with self.assertRaisesRegex(ValueError,'prefix differs'):m.accept_recovery(old,'2026-12-02',row)
        self.assertFalse(old['minutes']['2026-12-02']['complete'])

    def test_missing_day_can_recover_but_complete_day_is_immutable(self):
        d=m.empty();row=m.series('2026-12-02',{t:m.YI for t in m.TIMES},'history',{'amount_yi':241})
        self.assertTrue(m.accept_recovery(d,'2026-12-02',row))
        before=copy.deepcopy(d);self.assertFalse(m.accept_recovery(d,'2026-12-02',{**row,'source_url':'changed'}));self.assertEqual(d,before)

    def test_complete_daily_mismatch_is_rejected(self):
        d=self.old();d['minutes']['2026-12-02']=m.series('2026-12-02',{t:m.YI for t in m.TIMES},'history',{'amount_yi':241})
        d['daily']['2026-12-02']['amount_yi']=240
        with self.assertRaisesRegex(ValueError,'differs from daily'):m.validate(d,strict_dates=['2026-12-02'])
        m.validate(d)
        self.assertEqual(m.recent_gaps(d,NOW)[0]['reason'],'daily_mismatch')

    def test_closed_partial_and_source_failure_remain_visible_without_fake_update(self):
        old=self.old();calls=[]
        def fail(u):calls.append(u);raise OSError('fail')
        with redirect_stdout(io.StringIO()) as log:out,errors=m.collect(old,NOW,fetch=fail)
        self.assertEqual(out,old);self.assertTrue(any('closed minute gaps' in e for e in errors))
        self.assertIn('1453',log.getvalue());self.assertIn('failed',log.getvalue())
        self.assertEqual(calls.count(m.MINUTE_URL.format(year=2026)),2)

    def test_intraday_partial_is_not_closed_failure_and_no_history_request(self):
        old=m.empty();old['daily']=m.parse_daily(daily(),NOW);old['minutes']['2026-12-02']=m.series('2026-12-02',{t:m.YI for t in m.TIMES},'history',{'amount_yi':241})
        calls=[];now=NOW.replace(hour=14,minute=55)
        def fetch(u):calls.append(u);return daily() if u==m.DAILY_URL else quote(times=m.TIMES[:-7])
        with redirect_stdout(io.StringIO()):out,errors=m.collect(old,now,fetch=fetch)
        self.assertFalse(out['minutes']['2026-12-03']['complete']);self.assertFalse(errors)
        self.assertEqual(set(calls),{m.DAILY_URL,m.TIME_URL});self.assertFalse(m.recent_gaps(out,now))

    def test_rejected_history_reports_date_and_reason(self):
        diagnostics=[];rows=m.parse_minute_history(history(times=m.TIMES[:-7]),NOW,m.parse_daily(daily(),NOW),'source',diagnostics)
        self.assertFalse(rows);self.assertIn('2026-12-02',diagnostics[0]);self.assertIn('234/241',diagnostics[0])

    def test_closed_failure_logs_last_minute_and_point_count(self):
        with self.assertRaisesRegex(ValueError,'last=1453 points=234/241'):
            m.parse_time(quote(times=m.TIMES[:-7]),NOW,{})

    def test_transient_request_retry_is_bounded(self):
        calls={}
        def fetch(u):
            calls[u]=calls.get(u,0)+1
            if calls[u]==1:raise TimeoutError()
            return daily() if u==m.DAILY_URL else quote()
        old=m.empty();old['daily']=m.parse_daily(daily(),NOW);old['minutes']['2026-12-02']=m.series('2026-12-02',{t:m.YI for t in m.TIMES},'history',{'amount_yi':241})
        with redirect_stdout(io.StringIO()):out,errors=m.collect(old,NOW,fetch=fetch)
        self.assertTrue(out['minutes']['2026-12-03']['complete']);self.assertFalse(errors)
        self.assertEqual(calls,{m.DAILY_URL:2,m.TIME_URL:2})

if __name__=='__main__':unittest.main()
