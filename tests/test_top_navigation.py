"""Offline contract for the user-authorized Logo -> Tabs -> actions header."""
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ('index.html', 'futures-preview.html', 'margin.html', 'risk-preview.html', 'market-cycle.html')


class TopNavigationTests(unittest.TestCase):
    def test_all_views_load_shared_revision(self):
        entry = (ROOT / 'dashboard.html').read_text()
        versions=set()
        for page in PAGES:
            text = (ROOT / page).read_text()
            self.assertIn('dashboard-shell.css?v=tonal-actions-20261203', text)
            versions.add(re.search(r'dashboard-tabs\.js\?v=([A-Za-z0-9_-]+)',text).group(1))
            self.assertRegex(entry, re.escape("'" + page + "':") + r"'[A-Za-z0-9_-]+'")
            self.assertIn('logo-mark.png?v=lk-1', text)
            self.assertIn('<h1>', text)
        self.assertEqual(len(versions),1)

    def test_single_shared_node_move_preserves_actions(self):
        script = (ROOT / 'dashboard-tabs.js').read_text()
        self.assertIn('head.insertBefore(nav,controls)', script)
        self.assertIn("document.querySelector('header.top .nav-row')?.remove()", script)
        self.assertIn("post({kind:'navigate',page:name,sentAt:Date.now()})", script)
        self.assertIn('nav.scrollLeft+=', script)
        self.assertNotIn('head.innerHTML=', script)

    def test_compact_geometry_and_scroll(self):
        css = (ROOT / 'dashboard-shell.css').read_text()
        self.assertIn('grid-template-columns:max-content minmax(0,1fr) auto', css)
        self.assertIn('--shell-head-h:68px', css)
        self.assertNotIn('--shell-head-h:120px', css)
        self.assertNotIn('height:54px', css)
        self.assertNotIn('flex:0 0 25%', css)
        self.assertIn('width:max-content;max-width:100%;height:auto;min-height:44px', css)
        self.assertIn('overflow-x:auto;scrollbar-width:none', css)
        self.assertIn('min-width:84px;height:auto;min-height:44px', css)
        self.assertIn('clip-path:inset(50%)', css)

    def test_brand_and_unified_tab_feedback(self):
        css = (ROOT / 'dashboard-shell.css').read_text()
        script = (ROOT / 'dashboard-tabs.js').read_text()
        self.assertIn("name.textContent='捞金自由看板'", script)
        self.assertIn("!brand.querySelector('.brand-name')", script)
        self.assertIn("brand.querySelector('.mark').after(name)", script)
        self.assertIn('.brand-name{font-size:14px;line-height:20px;font-weight:600', css)
        self.assertIn('.brand-name{font-size:12px;line-height:16px}', css)
        self.assertIn('.ui-page .top .view-tab{background:transparent;border-radius:0;box-shadow:none;text-decoration:none}', css)
        self.assertIn('border-bottom:3px solid transparent;border-radius:0', css)
        self.assertIn('.view-tab:hover{background:transparent;color:var(--brand-emphasis);border-bottom-color:#ccd5df}', css)
        self.assertIn('.view-tab[aria-current="page"]{background:transparent;color:var(--brand-emphasis);border-bottom-color:var(--brand-emphasis)', css)
        self.assertIn('margin-bottom:-12px', css)
        self.assertIn('.view-tabs{margin-bottom:-8px}', css)
        self.assertIn('底部 3px 蓝线', (ROOT / 'docs/DESIGN.md').read_text())
        self.assertIn('outline-offset:-3px', css)
        self.assertIn("const label=i?'刷新':'口径说明'", script)
        self.assertIn('.shell-guide,#rb){width:44px;min-width:44px', css)

    def test_header_actions_have_equal_stable_size(self):
        css = (ROOT / 'dashboard-shell.css').read_text()
        self.assertIn('.ui-page .top .ctl :is(.shell-guide,#rb){width:82px;min-width:82px;box-sizing:border-box;flex-shrink:0}', css)
        self.assertIn('.shell-guide,#rb){width:44px;min-width:44px', css)
        self.assertNotIn('width:98px', css)
        doc = (ROOT / 'docs/DESIGN.md').read_text()
        self.assertIn('桌面82×44px、窄屏44×44px', doc)
        self.assertNotIn('仍82/98px固定宽', doc)

    def test_futures_second_preserves_existing_links_and_selection(self):
        script = (ROOT / 'dashboard-tabs.js').read_text()
        code = script[script.index('const names ='):script.index('const page =')]
        checks = """
const assert=require('assert'),location={href:'https://example.test/dashboard.html'};
const links=['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html'].map(name=>({href:name+'?v=release',selected:name==='margin.html'}));
const original=[...links],nav={querySelectorAll(){return links},append(a){links.splice(links.indexOf(a),1);links.push(a)}};
""" + code + """
orderTabs(nav);orderTabs(nav);
assert.deepEqual(links.map(a=>a.href.split('?')[0]),names);
assert.equal(links[2],original[1]);assert(links[2].selected);assert.equal(links.length,5);
"""
        result = subprocess.run(['node','-'], input=checks, text=True, capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        entry = (ROOT/'dashboard.html').read_text()
        self.assertIn("const names=['index.html','futures-preview.html','margin.html','risk-preview.html','market-cycle.html']",entry)
        self.assertIn('盘面观察 → 期指持仓 → 盘后速览 → 全球风险 → 市场顶底',(ROOT/'docs/DESIGN.md').read_text())

    def test_single_row_navigation_documented(self):
        doc = (ROOT / 'docs/DESIGN.md').read_text()
        self.assertIn('单行页眉与主导航', doc)
        self.assertIn('不另设重复标题或第二行导航', doc)
        self.assertIn('Logo → 五Tab → 口径说明/刷新', doc)
        self.assertIn('tests/test_top_navigation.py', doc)


if __name__ == '__main__':
    unittest.main()
