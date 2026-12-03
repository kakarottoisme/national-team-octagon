"""Scoped compact KPI layout; no data or shared-theme changes."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class TestKpiDensity(unittest.TestCase):
    def test_funds_overview_is_content_height(self):
        text = (ROOT / 'index.html').read_text()
        self.assertIn('class="kpis"', text)
        self.assertIn('#dashboard>.kpis>.kpi{min-height:0}', text)
        self.assertIn('#dashboard>.kpis .ft{min-height:20px}', text)
        self.assertIn('#dashboard>.kpis .vl{height:auto;min-height:32px}', text)
        self.assertNotRegex(text, r'\.kpi \.ft\{min-height:(40|60)px\}')
        self.assertIn('height:220px', text)
        self.assertIn('height:360px', text)

    def test_flow_only_no_two_margin_kpi_change(self):
        text = (ROOT / 'margin.html').read_text()
        self.assertIn('#flowKpis>.kpi{min-height:0}', text)
        self.assertNotIn('#marginKpis>.kpi{min-height:0}', text)
        self.assertIn('.ui-page .kpi{min-height:100px;padding:12px 16px}', text)

    def test_both_actual_entries_are_versioned(self):
        text = (ROOT / 'dashboard.html').read_text()
        for page in ('index.html', 'margin.html'):
            self.assertIn("'" + page + "':'compact-kpi-20261203'", text)
        self.assertIn('只预留一行20px', (ROOT / 'docs/DESIGN.md').read_text())


if __name__ == '__main__':
    unittest.main()
