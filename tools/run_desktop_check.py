#!/usr/bin/env python3
"""Run only the synthetic desktop fixture, outside the editor's process group."""
from pathlib import Path
import os
import subprocess
import sys
from whisrs_ibus.config import Settings, config_path
from whisrs_ibus.installation import systemd_quote

root=Path(__file__).resolve().parents[1]
allowed={'--real','--daemon','--stop-reset','--reset-before-stop'}
if set(sys.argv[1:])-allowed or len(sys.argv)>2:
    raise SystemExit('Choose at most one of --real, --daemon, --stop-reset, --reset-before-stop')
settings=Settings.load()
if subprocess.check_output([settings.binary,'status'],text=True,timeout=5).strip()!='idle':
    raise SystemExit('Stop dictation before opening the synthetic test editor')
restore=' '.join(systemd_quote(part) for part in [sys.executable,'-m','whisrs_ibus','--config',str(root/'.local/check/probe.toml'),'restore'])
command=['systemd-run','--user','--unit=whisrs-ibus-desktop-check','--wait','--pipe','--collect',
         '--property=MemoryMax=256M','--property=MemoryHigh=192M','--property=MemorySwapMax=0',
         '--property=RuntimeMaxSec=45s','--property=TimeoutStopSec=3s','--property=OOMPolicy=stop',
         '--property=ExecStopPost='+restore,'--setenv=WHISRS_IBUS_CONFIG='+str(config_path().resolve()),sys.executable,str(root/'tools/desktop_check.py'),*sys.argv[1:]]
raise SystemExit(subprocess.run(command).returncode)
