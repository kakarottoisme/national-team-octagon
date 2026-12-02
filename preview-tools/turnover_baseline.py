#!/usr/bin/env python3
"""Refresh fixed-group baseline; no single-ETF denominator may replace it."""
import sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from etf_group_backfill import generate
from backend_io import write_json_atomic
ROOT=Path(__file__).resolve().parents[1]
def main():
    with tempfile.TemporaryDirectory() as d:
        _,_,_,baseline,_,_=generate(Path(d))
    write_json_atomic(ROOT/'preview-data/turnover-baseline.json',baseline,ensure_ascii=False,separators=(',',':'))
    print('group baseline',baseline['generated_at'])
if __name__=='__main__':main()
