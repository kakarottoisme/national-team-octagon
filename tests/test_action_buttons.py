"""Scoped action surfaces; do not repaint filters, navigation, pagination or data rows."""
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ('index.html', 'futures-preview.html', 'margin.html', 'risk-preview.html', 'market-cycle.html')
VERSION = 'tonal-actions-20261203'
ACTION = '.top .ctl button,#icDynamic>.sec .section-actions>button,#expectedHistoryBody>button,.spark-head>button,#cycleSummary [data-factor-side],#moreEvents'


class ActionButtonsTests(unittest.TestCase):
    def test_explicit_scope_and_states(self):
        css = (ROOT / 'dashboard-shell.css').read_text()
        self.assertIn('--action-surface:#e9eef5;--action-hover:#dce5f0;--action-pressed:#cbd8e7', css)
        self.assertIn('--action-disabled:#f2f4f7;--action-disabled-ink:#788392', css)
        self.assertIn(':is(' + ACTION + '){height:44px;min-height:44px;padding:0 12px;border:1px solid transparent', css)
        for state, token in [('hover:not(:disabled)', 'hover'), ('active:not(:disabled)', 'pressed'), ('disabled', 'disabled')]:
            self.assertIn(':is(' + ACTION + '):' + state + '{background:var(--action-' + token + ')', css)
        self.assertIn(':focus-visible{outline:3px solid var(--brand-blue);outline-offset:3px}', css)
        self.assertIn('transition:background-color 120ms ease,color 120ms ease', css)
        self.assertIn('@media(prefers-reduced-motion:reduce)', css)
        self.assertIn(':is(' + ACTION + '){transition:none}', css)
        self.assertIn('color:var(--action-disabled-ink);border-color:transparent;opacity:1', css)

    def test_existing_input_navigation_geometry_preserved(self):
        css = (ROOT / 'dashboard-shell.css').read_text()
        block = css.split('/* Approved action surfaces only;', 1)[1].split('/* User correction:', 1)[0]
        for forbidden in ('.chip', '.gchip', '.history-tabs', '.history-pager', '.mrow', '.ui-close', '.close', '[data-index]', 'select{', '.view-tab'):
            self.assertNotIn(forbidden, block)
        self.assertIn('.shell-guide,#rb){width:82px;min-width:82px;box-sizing:border-box;flex-shrink:0}', css)
        self.assertIn('.shell-guide,#rb){width:44px;min-width:44px', css)
        self.assertIn('.view-tab[aria-current="page"]{background:transparent;color:var(--brand-emphasis);border-bottom-color:var(--brand-emphasis)', css)
        self.assertIn('.ui-page .top .ctl button:is(.shell-guide,#rb){padding:0}', block)

    def test_all_views_share_new_css_and_entry_revision(self):
        entry = (ROOT / 'dashboard.html').read_text()
        for page in PAGES:
            source = (ROOT / page).read_text()
            self.assertIn('dashboard-shell.css?v=' + VERSION, source)
            self.assertRegex(entry, re.escape("'" + page + "':") + r"'[A-Za-z0-9_-]+'")
            self.assertIn('logo-mark.png?v=lk-1', source)
            self.assertIn('id="rb"', source)

    def test_dynamic_consumers_and_handlers_preserved(self):
        panel = (ROOT / 'ic_mo_panel.js').read_text()
        self.assertIn('<button onclick="window.icmoOpenHistory()">查看持仓历史</button>', panel)
        self.assertIn('onclick="window.icmoHistory()"', panel)
        risk = (ROOT / 'risk-preview.html').read_text()
        self.assertIn("head.className='spark-head'", risk)
        self.assertIn("help.addEventListener('click',()=>openDetail(m.id))", risk)
        cycle = (ROOT / 'market-cycle.html').read_text()
        self.assertIn('data-factor-side="${s}"', cycle)
        self.assertIn('id="moreEvents"', cycle)

    def test_patch_changes_no_business_script(self):
        # Scope the audit to the button patch; later authorized UI changes are independent.
        for page in PAGES:
            old = subprocess.check_output(['git', 'show', '6316fbed42d6b2bda5c5812b12c072c8211b1b1e:' + page], cwd=ROOT, text=True)
            current = subprocess.check_output(['git', 'show', '2598c0ab64edcb18c149da3d819203302fe142d2:' + page], cwd=ROOT, text=True)
            pattern = r'<script\b[^>]*>(.*?)</script>'
            self.assertEqual(re.findall(pattern, old, re.S), re.findall(pattern, current, re.S), page)
        doc = (ROOT / 'docs/DESIGN.md').read_text()
        self.assertIn('| 普通操作面性按钮 |', doc)
        for color in ('#e9eef5', '#dce5f0', '#cbd8e7', '#f2f4f7', '#788392'):
            self.assertIn(color, doc)
        self.assertIn('日期下拉、chip/分段、历史Tab、分页、关闭按钮', doc)


if __name__ == '__main__':
    unittest.main()
