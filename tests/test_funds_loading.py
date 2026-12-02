"""Funds first-load placeholders and refresh continuity; no source requests."""
from pathlib import Path
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]
class FundsLoading(unittest.TestCase):
 def test_skeleton_uses_current_month_geometry_without_market_values(self):
  source=(ROOT/'index.html').read_text()
  code=source[source.index('function seedFundsSkeleton('):source.index('seedFundsSkeleton();')]
  setup="const assert=require('assert'),els={},document={getElementById:id=>els[id]||(els[id]={})},bj=()=>new Date(2026,11,2);"
  checks="""
seedFundsSkeleton(new Date(2026,11,2));assert.equal((els.calendarDays.innerHTML.match(/loading-day/g)||[]).length,35);
assert(els.calendarMonth.innerHTML.includes('2026年12月'));assert(els.calendarPrev.disabled);assert(els.calendarNext.disabled);
assert(els.calendarSummary.innerHTML.includes('上证收盘'));assert(!els.calendarSummary.innerHTML.includes('亿'));assert(!els.calendarSummary.innerHTML.includes(' 点'));
seedFundsSkeleton(new Date(2026,2,2));assert.equal((els.calendarDays.innerHTML.match(/loading-day/g)||[]).length,42);
seedFundsSkeleton(new Date(2027,1,2));assert.equal((els.calendarDays.innerHTML.match(/loading-day/g)||[]).length,28);
"""
  result=subprocess.run(['node','-'],input=setup+code+checks,text=True,capture_output=True)
  self.assertEqual(result.returncode,0,result.stderr)
 def test_initial_and_completed_headers_share_markup_and_keep_loaded_data(self):
  s=(ROOT/'index.html').read_text()
  initial=s[s.index('E.concat('):s.index('addEventListener("resize"')]
  self.assertIn('head(e[0]',initial);self.assertIn('主ETF涨跌幅',initial)
  self.assertIn('class="wrap funds-loading"',s)
  self.assertIn('grid-template-rows:22px 22px 26px 22px',s)
  refresh=s[s.index('async function refresh()'):s.index('/* Loading placeholders')]
  self.assertNotIn('seedFundsSkeleton(',refresh);self.assertNotIn("classList.add('funds-loading')",refresh)
  self.assertNotIn('charts[i].clear()',refresh)
  self.assertIn("classList.remove('funds-loading')",refresh)
  self.assertIn("'index.html':'funds-skeleton-20261202'",(ROOT/'dashboard.html').read_text())
if __name__=='__main__':unittest.main()
