"""Logo-derived visual contract; offline, no data writes or market requests."""
from pathlib import Path
import re, subprocess, unittest
ROOT=Path(__file__).resolve().parents[1]
PAGES=('index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html')
class BrandTheme(unittest.TestCase):
 def test_shared_palette_and_title_only_weights(self):
  css=(ROOT/'dashboard-shell.css').read_text();theme=css.split('/* Brand typography v3:',1)[1]
  for token in ('--brand-ink:#1f2733','--brand-blue:#446b99','--brand-yellow:#ecc472','--brand-emphasis:#3f6baf','--brand-highlight:transparent','font-weight:400','font-weight:600','color:var(--brand-emphasis);background:transparent','background:var(--brand-blue)'):
   self.assertIn(token,theme)
  self.assertIn('.ui-page .icmo-legs .blk .v:has(table){background:transparent}',theme)
  self.assertIn('.ui-page .lv tr.on td{font-weight:400',theme)
  self.assertIn('.ui-page header.top h1',theme)
  self.assertIn('ECharts tooltip injects inline 900',theme)
  self.assertNotIn('background:var(--brand-highlight)',theme)
  self.assertNotIn('inset 0 -2px var(--brand-emphasis)',theme)
  self.assertIn('重点统一恢复之前蓝#3f6baf',(ROOT/'docs/DESIGN.md').read_text())
 def test_all_pages_versioned_and_local_body_bold_removed(self):
  for page in PAGES:
   src=(ROOT/page).read_text()
   self.assertIn('dashboard-shell.css?v=brand-blue-text-20261202',src,page)
   self.assertIn('dashboard-tabs.js?v=brand-blue-text-20261202',src,page)
   for style in re.findall(r'<style>(.*?)</style>',src,re.S):
    self.assertNotRegex(style,r'font-weight\s*:\s*(?:500|600|700|900|bold)\b',page)
   for code in re.findall(r'<script>(.*?)</script>',src,re.S):
    r=subprocess.run(['node','--check','-'],input=code,text=True,capture_output=True)
    self.assertEqual(r.returncode,0,page+r.stderr)
  src=(ROOT/'dashboard.html').read_text()
  for page in PAGES:self.assertIn("'"+page+"':'brand-blue-text-20261202'",src)
 def test_active_spec_does_not_restore_blue_bold(self):
  doc=(ROOT/'docs/DESIGN.md').read_text();entry=(ROOT/'AGENTS.md').read_text()
  self.assertIn('design-system-v3',doc);self.assertIn('design-system-v3',entry)
  for phrase in ('只有真正标题600','正文/表头/控件/目标数字/规则参数/建议/估值/tooltip统一400','旧第9/11节蓝粗记录仅为历史证据','Logo外黑区域实际透明'):
   self.assertIn(phrase,doc)
  self.assertNotIn('有效命中与判定蓝粗',doc)
if __name__=='__main__':unittest.main()
