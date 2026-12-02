#!/usr/bin/env python3
"""Build turnover outputs from one verified source batch; never write archives."""
import argparse
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from etf_group_backfill import generate
from backend_io import write_json_atomic
ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = {'baseline': 'turnover-baseline.json', 'history': 'turnover-history.json'}

def update(root=ROOT, mode='both', builder=generate):
    if mode not in ('both', *OUTPUTS):
        raise ValueError('Unknown turnover output')
    with tempfile.TemporaryDirectory() as cache:
        _, _, history, baseline, _, _ = builder(Path(cache))
    outputs = {'baseline': baseline, 'history': history}
    chosen = OUTPUTS if mode == 'both' else {mode: OUTPUTS[mode]}
    # The generator validates the complete batch before any output is written.
    for key, name in chosen.items():
        write_json_atomic(Path(root) / 'preview-data' / name, outputs[key],
                          ensure_ascii=False, separators=(',', ':'))
    return {'outputs': list(chosen.values()), 'data_date': history['window'][-1]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('both', 'baseline', 'history'), default='both')
    args = parser.parse_args()
    print(update(mode=args.mode))

if __name__ == '__main__':
    main()
