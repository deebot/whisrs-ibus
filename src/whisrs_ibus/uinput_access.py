"""Narrow optional root helper: only our two fixed uinput prerequisite files.

No group membership changes, keyboard-event access, chmod 666, or module unload.
Invoked separately with sudo from the guided setup after an explicit choice.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess

FILES={
    'module':(Path('/etc/modules-load.d/whisrs-ibus.conf'),'uinput\n'),
    'rule':(Path('/etc/udev/rules.d/70-whisrs-ibus-uinput.rules'),
        '# Managed by whisrs-ibus guided setup. Active local desktop session only.\n'
        'KERNEL=="uinput", SUBSYSTEM=="misc", MODE="0660", GROUP="input", TAG+="uaccess", OPTIONS+="static_node=uinput"\n'),
}


def reconcile(action, names):
    if os.geteuid()!=0:raise RuntimeError('This narrowly scoped helper requires sudo.')
    if not set(names)<=set(FILES):raise RuntimeError('Unknown system prerequisite.')
    for name in names:
        path,content=FILES[name]
        if path.is_symlink() or (path.exists() and path.read_text()!=content):
            raise RuntimeError('System prerequisite was modified; it was preserved: '+str(path))
    changed=[]
    try:
        for name in names:
            path,content=FILES[name]
            if action=='install' and not path.exists():
                # O_EXCL refuses a concurrent file or symlink replacement.
                with path.open('x') as out:out.write(content)
                path.chmod(0o644);changed.append(name)
            elif action=='remove' and path.exists():
                path.unlink();changed.append(name)
        if action=='install':subprocess.run(['modprobe','uinput'],check=True)
        subprocess.run(['udevadm','control','--reload-rules'],check=True)
        subprocess.run(['udevadm','trigger','--action=add','--subsystem-match=misc','--sysname-match=uinput'],check=True)
        subprocess.run(['udevadm','settle','--timeout=10'],check=True)
    except Exception:
        if action=='install':
            for name in changed:
                path,content=FILES[name]
                if not path.is_symlink() and path.read_text()==content:path.unlink()
            for command in (['udevadm','control','--reload-rules'],
                ['udevadm','trigger','--action=add','--subsystem-match=misc','--sysname-match=uinput']):
                subprocess.run(command,check=False)
        raise
    return changed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','remove'])
    parser.add_argument('names',nargs='+',choices=sorted(FILES))
    args=parser.parse_args()
    print(json.dumps({'changed':reconcile(args.action,args.names)}))


if __name__=='__main__':main()
