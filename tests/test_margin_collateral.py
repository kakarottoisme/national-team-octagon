import datetime as dt
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ashare_tasks as tasks
import margin_collateral as source
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
DAY = '2026-12-10'
REPORT = 'https://www.csdata.cn/cmsmc/articleFileDir/report.xlsx'


def workbook(day=DAY, value=2.551025, fmt='0.00%'):
    book = Workbook()
    page = book.active
    page.append(['统计指标', None, dt.date.fromisoformat(day)])
    page.append(['担保品情况', '担保物总价值（亿元）', 67293.64])
    page.append([None, '平均维持担保比例', value])
    page['C3'].number_format = fmt
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


class CollateralTests(unittest.TestCase):
    def test_report_is_not_division_of_aggregated_totals(self):
        self.assertEqual(source.parse_report(workbook(), DAY), 255.1025)
        for raw in (workbook(day='2026-12-09'), workbook(value=255.1, fmt='General'), workbook(value=0)):
            with self.assertRaises(ValueError):
                source.parse_report(raw, DAY)

    def test_excel_serial_date_must_match_the_report_day(self):
        from openpyxl.utils.datetime import to_excel
        raw = workbook()
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(raw)); cell = book.active['C1']
        cell.value = to_excel(dt.date.fromisoformat(DAY), book.epoch)
        cell.number_format = 'General'
        buf = io.BytesIO(); book.save(buf)
        self.assertEqual(source.parse_report(buf.getvalue(), DAY), 255.1025)
        with self.assertRaises(ValueError):
            source.parse_report(buf.getvalue(), '2026-12-09')

    def test_listing_and_append_only(self):
        listing = f'<a href="{REPORT}">融资融券市场每日数据统计20261210</a><a href="https://other.example/report.xlsx">融资融券市场每日数据统计20261211</a>'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            def fetch(url):
                return listing.encode() if url == source.BASE else workbook()
            self.assertEqual(source.update(root, DAY, read=fetch), (True, True, []))
            self.assertEqual(json.loads((root/source.PATH).read_bytes())['days'][DAY], {'pct':255.1025, 'source':REPORT})
            self.assertEqual(source.update(root, DAY, read=lambda _: self.fail('unexpected refresh')), (False, True, []))

    def test_old_balances_do_not_wait_for_ratio_to_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            (root/'data/margin_balance.json').write_text('{}')
            now = dt.datetime(2026,12,11,9,5,tzinfo=tasks.TZ)
            state = {'margin_success_data_date': DAY}
            with patch.object(tasks,'ROOT',root), patch.object(tasks,'margin_missing',return_value=[]), patch.object(tasks,'collect_margin_collateral',return_value=([],False,{'missing':[DAY]})), patch.object(tasks,'verify_archive_pages') as verify:
                self.assertEqual(tasks.margin(now,state)['status'],'pending')
                self.assertEqual(tasks.margin(now,state,final=True)['status'],'partial')
                self.assertNotIn('margin_success_data_date',state)
                verify.assert_called_with(['data/margin_balance.json'])

    def test_late_report_can_publish_without_rewriting_balance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            balance=root/'data/margin_balance.json'
            balance.write_text('{}')
            state = {}
            with patch.object(tasks,'ROOT',root), patch.object(tasks,'margin_missing',return_value=[]), patch.object(tasks,'collect_margin_collateral',return_value=([source.PATH],True,{'missing':[]})), patch.object(tasks,'commit_files') as commit,patch.object(tasks,'verify_archive_pages') as verify:
                result=tasks.margin(dt.datetime(2026,12,11,9,5,tzinfo=tasks.TZ),state)
                self.assertEqual(result['status'],'success')
                self.assertEqual(state['margin_success_data_date'], DAY)
                commit.assert_called_once_with([source.PATH],f'margin {DAY}')
                verify.assert_called_once_with(['data/margin_balance.json', source.PATH])
                self.assertEqual(balance.read_text(),'{}')

    def test_recent_gap_is_backfilled_even_when_latest_is_already_saved(self):
        older = '2026-12-09'
        page2 = source.BASE.replace('index.html','index_1.html')
        latest = {'pct':255.1025, 'source':REPORT}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/source.PATH
            path.parent.mkdir()
            path.write_text(json.dumps({'schema':source.SCHEMA,'days':{DAY:latest}}))
            def read(url):
                if url == source.BASE:
                    return f'<a href="{REPORT}">融资融券市场每日数据统计20261210</a><a tagname="{page2}">下页</a>'.encode()
                if url == page2:
                    return f'<a href="{REPORT}">融资融券市场每日数据统计20261209</a>'.encode()
                return workbook(day=older, value=2.527603)
            self.assertEqual(source.update(root, DAY, pages=3, read=read, required_days=[older, DAY]), (True, True, []))
            records = source.load_records(path)
            self.assertEqual(records[DAY], latest)
            self.assertEqual(records[older]['pct'], 252.7603)

    def test_no_ratio_file_or_missing_date_cannot_be_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(tasks,'ROOT',root), patch.object(source,'update',return_value=(False,True,[])):
                changed, ready, detail = tasks.collect_margin_collateral(DAY)
            self.assertEqual(changed, [])
            self.assertFalse(ready)
            self.assertIn(DAY, detail['missing'])

    def test_existing_files_still_require_pages_verification_before_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            (root/'data/margin_balance.json').write_text('{}')
            state = {'margin_success_data_date': DAY}
            with patch.object(tasks,'ROOT',root), patch.object(tasks,'margin_missing',return_value=[]), patch.object(tasks,'collect_margin_collateral',return_value=([],True,{'missing':[]})), patch.object(tasks,'verify_archive_pages',side_effect=ValueError('Pages stale')) as verify:
                with self.assertRaisesRegex(ValueError,'Pages stale'):
                    tasks.margin(dt.datetime(2026,12,11,9,5,tzinfo=tasks.TZ),state)
            verify.assert_called_once_with(['data/margin_balance.json', source.PATH])
            self.assertNotIn('margin_success_data_date', state)
