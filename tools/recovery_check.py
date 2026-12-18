#!/usr/bin/env python3
"""Bounded real IBus crash recovery; no microphone, editor or text insertion."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
from whisrs_ibus.config import Settings
from whisrs_ibus import engine
from whisrs_ibus.installation import systemd_quote

root=Path(__file__).resolve().parents[1]
settings=Settings.load()
env=engine.native_environment()
probe='whisrs-ibus-speech-recovery-probe'
unit='whisrs-ibus-recovery-check.service'

def command(args,check=True):
    return subprocess.run(args,env=env,check=check,capture_output=True,text=True,timeout=10).stdout.strip()

if command([settings.binary,'status'])!='idle':raise SystemExit('Stop dictation before checking recovery')
before=command(['ibus','engine'])
if not engine.normal_engine(before):raise SystemExit('A normal keyboard must be selected')
production=engine.runtime_file(settings.engine_name)
snapshot=production.read_bytes() if production.exists() else None
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
config=root/'.local/check/recovery.toml'
config.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
values=dict(listen_port=port,connection=settings.connection,protocol=settings.protocol,
            upstream_url=settings.upstream,model=settings.model,
            whisrs_binary='/usr/bin/true',engine_name=probe,manage_model_load=False)
if settings.base is not None:values['lemonade_url']=settings.base
for key in ('gateway_model','api_key_file','ca_file','vad_threshold'):
    value=getattr(settings,key)
    if value is not None:values[key]=value
config.write_text('[adapter]\n'+''.join(key+' = '+json.dumps(value)+'\n' for key,value in values.items()))
config.chmod(0o600)
Settings.load(config)
restore=' '.join(systemd_quote(part) for part in [sys.executable,'-m','whisrs_ibus','--config',str(config),'restore'])
command(['systemd-run','--user','--unit='+unit,'--collect','--property=MemoryMax=128M','--property=MemorySwapMax=0','--property=RuntimeMaxSec=15s','--property=TimeoutStopSec=3s','--property=ExecStopPost='+restore,sys.executable,'-m','whisrs_ibus','--config',str(config),'serve'])
try:
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(50):
        try:
            with opener.open(f'http://127.0.0.1:{port}/health',timeout=.5) as response:health=json.load(response)
            if health['ready']:break
        except OSError:pass
        time.sleep(.1)
    else:raise RuntimeError('Probe not ready')
    assert command(['ibus','engine'])==before
    command(['ibus','engine',probe])
    command(['systemctl','--user','kill','--kill-whom=main','--signal=KILL',unit])
    for _ in range(50):
        if command(['ibus','engine'],check=False)==before:break
        time.sleep(.1)
    else:raise RuntimeError('Keyboard not restored')
    assert (production.read_bytes() if production.exists() else None)==snapshot
    print(json.dumps({'keyboard_restored':True,'production_snapshot_unchanged':True,'microphone_recorded':False,'text_inserted':False}))
finally:
    command(['systemctl','--user','stop',unit],check=False)
    engine.restore_previous(probe)
