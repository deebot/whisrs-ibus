#!/usr/bin/env python3
"""Stdlib-only entry point before the application environment exists."""
import argparse
from pathlib import Path
import sys

if sys.version_info < (3,11):
    raise SystemExit('Python 3.11+ is required. Use the supported Ubuntu desktop Python.')
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'src'))
from whisrs_ibus.wizard import bootstrap

parser=argparse.ArgumentParser(description='Guided Ubuntu GNOME Wayland installation of whisrs-ibus')
parser.add_argument('--check',action='store_true',help='Read-only prerequisites/conflict report; no downloads or changes')
parser.add_argument('--advanced',action='store_true',help='Show all connection and recorder settings')
args=parser.parse_args()
raise SystemExit(bootstrap(root,check_only=args.check,advanced=args.advanced))
