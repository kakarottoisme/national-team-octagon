"""Subtitle separators and design-entry contract; entirely offline."""
from pathlib import Path
import re,subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
PAGES=('index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html')
class SubtitleStandard(unittest.TestCase):
 def test_all_static_section_subtitles_use_middle_dot(self):
  for page in PAGES:
   src=(ROOT/page).read_text()
   for attrs,body in re.findall(r'<(?:span|p|div)\b([^>]*class="(?:side|funds-chart-note|crumb)"[^>]*)>(.*?)</(?:span|p|div)>',src,re.S):
    with self.subTest(page=page,body=body):
     self.assertNotRegex(body,r'[；;|｜]')
 def test_market_status_has_visible_dots_not_borders(self):
  src=(ROOT/'index.html').read_text()
  code=src[src.index('const MARKET_HOLIDAYS_2026='):src.index('async function j(u)')]
  setup="const assert=require('assert');let box={innerHTML:''};const document={getElementById:()=>box},uiEsc=String,bj=()=>new Date(2026,11,1,15,5);"
  checks="""chartStatusSnapshot={view:'live',updated:'2026-12-01 15:01:43'};renderMarketStatus();assert.equal(box.innerHTML.replace(/<[^>]*>/g,''),'休市（已收盘） · 图表更新 15:01:43 · 盘中约5分钟更新');chartStatusSnapshot={view:'2026-11-30',failed:true};renderMarketStatus();assert.equal(box.innerHTML.replace(/<[^>]*>/g,''),'休市（已收盘） · 历史图表 2026-11-30 · 不自动更新 · 本次更新失败');"""
  p=subprocess.run(['node','-e',setup+code+checks],capture_output=True,text=True)
  self.assertEqual(p.returncode,0,p.stderr)
  self.assertNotIn('#st>span+span{border-left',src)
 def test_required_design_read_and_tokens(self):
  doc=(ROOT/'docs/DESIGN.md').read_text();entry=(ROOT/'AGENTS.md').read_text()
  self.assertIn('任何看板改动前',entry);self.assertIn('先完整阅读',entry);self.assertIn('docs/DESIGN.md',entry)
  for text in ['统一使用居中圆点“·”','真实数据日期','「规则」与「当前判定」，不单列变化条件','默认最新','施工说明','验收清单','产品与信息架构','内容与数据状态']:
   self.assertIn(text,doc)
  css=(ROOT/'dashboard-shell.css').read_text();self.assertIn('--type-sec-meta:13px',css);self.assertIn('--type-sec-meta-lh:20px',css)
if __name__=='__main__':unittest.main()
