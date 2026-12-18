"""Inspect recorder audio settings and safely edit only the chosen microphone."""
import copy
import json
import re
import tomllib
from . import setup_support as support


def path():return support.config_home()/'whisrs/config.toml'


def read():
    target=path()
    if target.is_symlink():raise ValueError('Recorder configuration is a symlink; preserve it and configure audio manually.')
    if not target.exists():return None,'default'
    text=target.read_text();document=tomllib.loads(text)
    device=document.get('audio',{}).get('device','default')
    if not isinstance(device,str):raise ValueError('Recorder microphone setting is invalid; preserved.')
    return text,device


def devices():
    try:
        rows=support.run(['pactl','list','short','sources'],check=False).stdout.splitlines()
        default=support.run(['pactl','get-default-source'],check=False).stdout.strip()
    except RuntimeError:return [],None
    found=[]
    for row in rows:
        parts=row.split()
        if len(parts)>1 and not parts[1].endswith('.monitor'):found.append(parts[1])
    return found,default or None


def update_device(text,device):
    if not device or any(ord(c)<32 for c in device):raise ValueError('Choose a microphone name or default.')
    before=tomllib.loads(text);expected=copy.deepcopy(before)
    expected.setdefault('audio',{})['device']=device
    lines=text.splitlines(keepends=True)
    start=next((i for i,line in enumerate(lines) if re.fullmatch(r'\s*\[audio\]\s*(?:#.*)?\n?',line)),None)
    if start is None:
        updated=text.rstrip()+'\n\n[audio]\ndevice = '+json.dumps(device)+'\n'
    else:
        end=next((i for i in range(start+1,len(lines)) if re.match(r'\s*\[',lines[i])),len(lines))
        index=next((i for i in range(start+1,end) if re.match(r'\s*device\s*=',lines[i])),None)
        entry='device = '+json.dumps(device)+'\n'
        if index is None:lines.insert(start+1,entry)
        else:lines[index]=entry
        updated=''.join(lines)
    try:matches=tomllib.loads(updated)==expected
    except ValueError:matches=False
    if not matches:raise ValueError('Cannot safely edit this recorder TOML layout. Preserve it and change the microphone manually.')
    return updated
