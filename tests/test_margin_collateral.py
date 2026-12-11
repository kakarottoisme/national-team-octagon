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
            with patch.object(tasks,'ROOT',root), patch.object(tasks,'margin_missing',return_value=[]), patch.object(tasks,'collect_margin_collateral',return_value=([],False)), patch.object(tasks,'verify_archive_pages'):
                self.assertEqual(tasks.margin(now,{})['status'],'pending')
                self.assertEqual(tasks.margin(now,{},final=True)['status'],'partial')

    def test_late_report_can_publish_without_rewriting_balance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data').mkdir()
            balance=root/'data/margin_balance.json'
            balance.write_text('{}')
            with patch.object(tasks,'ROOT',root), patch.object(tasks,'margin_missing',return_value=[]), patch.object(tasks,'collect_margin_collateral',return_value=([source.PATH],True)), patch.object(tasks,'commit_files') as commit,patch.object(tasks,'verify_archive_pages'):
                result=tasks.margin(dt.datetime(2026,12,11,9,5,tzinfo=tasks.TZ),{})
                self.assertEqual(result['status'],'success')
                commit.assert_called_once_with([source.PATH],f'margin {DAY}')
                self.assertEqual(balance.read_text(),'{}')
