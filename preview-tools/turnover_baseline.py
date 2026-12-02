#!/usr/bin/env python3
"""Compatibility CLI; the scheduled batch uses turnover_update.py once."""
from turnover_update import update

def main():
    print(update(mode='baseline'))

if __name__ == '__main__':
    main()
