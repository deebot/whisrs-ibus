"""Command line for serving, checking and managing the companion."""
import argparse
import json
import logging
import os
from pathlib import Path
import sys
import subprocess
from . import __version__
from .config import Settings, config_path


def main(reset_probe=None):
    parser = argparse.ArgumentParser(description='Revisable IBus dictation companion for whisrs and Lemonade')
    parser.add_argument('--version', action='version', version='whisrs-ibus '+__version__)
    parser.add_argument('--config', type=Path, default=config_path(), help='User TOML configuration')
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ['serve','restore','install','enable','disable','status']:
        sub.add_parser(name)
    remove=sub.add_parser('uninstall')
    remove.add_argument('--setup',action='store_true',help='Guided cleanup of unchanged setup-owned recorder/shortcuts/prerequisites')
    setup=sub.add_parser('setup',help='Guided workstation configuration, before config exists')
    setup.add_argument('--check',action='store_true',help='Read-only desktop/conflict check; no changes or downloads')
    setup.add_argument('--advanced',action='store_true',help='Show individual recorder, port and realtime URL settings')
    sub.add_parser('test',help='Optional guided microphone/pause/dictation acceptance test')
    check = sub.add_parser('doctor')
    check.add_argument('--upstream', action='store_true', help='Read the model catalog; never load a model')
    args = parser.parse_args()
    try:
        if args.command=='setup':
            from .wizard import guided
            result=guided(args.config,check_only=args.check,advanced=args.advanced)
            if args.check and not result['ready']:raise SystemExit(1)
            return
        if args.command=='uninstall' and args.setup:
            from .wizard import uninstall_setup
            print(json.dumps(uninstall_setup(args.config),sort_keys=True))
            return
        settings = Settings.load(args.config)
        if args.command=='test':
            from .acceptance import offer
            offer(None,args.config)
            return
        if args.command in {'serve','restore'}:
            from . import engine
            if not os.environ.get('WHISRS_IBUS_NATIVE'):
                os.execve(sys.executable, [sys.executable,'-u','-m','whisrs_ibus',*sys.argv[1:]], engine.native_environment())
            engine.SPEECH_PREFIXES.add(settings.engine_name)
            if args.command == 'restore':
                engine.restore_previous(settings.engine_name)
                return
            if os.environ.get('XDG_SESSION_TYPE') != 'wayland':
                raise ValueError('This adapter requires a Wayland desktop session')
            logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
            logging.getLogger('websockets').setLevel(logging.CRITICAL)
            engine.run(settings, reset_probe=reset_probe)
        elif args.command == 'doctor':
            from .doctor import inspect
            result = inspect(settings, upstream=args.upstream)
            print(json.dumps(result, sort_keys=True))
            if not result['ready']:raise SystemExit(1)
        else:
            from .installation import Installation
            if args.command != 'status' and os.geteuid() == 0:
                raise ValueError('Manage the companion as your normal desktop user, without sudo')
            installation=Installation(args.config.resolve(),settings)
            if args.command == 'status':
                result=installation.status()
            else:
                with installation.lock():
                    result=installation.uninstall(progress=lambda message:print(message,file=sys.stderr,flush=True)) if args.command=='uninstall' else getattr(installation,args.command)()
            print(json.dumps(result, sort_keys=True))
    except (EOFError,KeyboardInterrupt):
        print('whisrs-ibus: setup cancelled',file=sys.stderr)
        raise SystemExit(1) from None
    except subprocess.TimeoutExpired:
        print('whisrs-ibus: local management command timed out; inspect service status before retrying',file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, ValueError, RuntimeError) as error:
        # Avoid dumping config contents, headers, wire payloads or transcripts.
        print('whisrs-ibus: '+str(error), file=sys.stderr)
        raise SystemExit(1) from None
