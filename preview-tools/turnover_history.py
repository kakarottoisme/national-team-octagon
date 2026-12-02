#!/usr/bin/env python3
"""Daily fixed-group turnover history; does not rewrite minute archives."""
import sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from etf_group_backfill import generate
from backend_io import write_json_atomic
ROOT=Path(__file__).resolve().parents[1]
def main():
    with tempfile.TemporaryDirectory() as d:
        _,_,turnover,_,_,_=generate(Path(d))
    write_json_atomic(ROOT/'preview-data/turnover-history.json',turnover,ensure_ascii=False,separators=(',',':'))
    print('group turnover',turnover['window'],turnover['n_days'])
if __name__=='__main__':main()
