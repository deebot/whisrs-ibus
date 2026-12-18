"""Opt-in removal of fixed installer-owned software directories from source only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from . import setup_support as support
from .config import Settings,private_state_directory

ENVIRONMENT_MARKER='whisrs-ibus guided setup v1\n'


def targets():
    return {'environment':support.data_home()/'venv',
            'recorder':support.data_home()/'upstream'/support.VERSION}


def contains(directory,path):
    path=Path(path).expanduser().absolute()
    return path.is_relative_to(directory.absolute()) or path.resolve().is_relative_to(directory.resolve())


def owned_tree(target):
    if any(part.is_symlink() for part in [target,*target.parents]):
        raise RuntimeError('directory or an ancestor is a symlink')
    if not target.is_dir() or target.stat().st_uid!=os.getuid():
        raise RuntimeError('directory is not owned by the current user')
    for root,dirs,_ in os.walk(target,followlinks=False):
        if os.path.ismount(root):raise RuntimeError('directory contains a mounted filesystem')
        for name in dirs:
            entry=Path(root)/name
            if not entry.is_symlink() and (entry.stat().st_uid!=os.getuid() or os.path.ismount(entry)):
                raise RuntimeError('directory contains a mount or a directory owned by another user')


def verify(kind,target):
    owned_tree(target)
    if kind=='environment':
        marker=target/'.whisrs-ibus-bootstrap';config=target/'pyvenv.cfg'
        if marker.is_symlink() or not marker.is_file() or marker.stat().st_size>128 or marker.read_text()!=ENVIRONMENT_MARKER:
            raise RuntimeError('dedicated environment has no valid installer ownership marker')
        if config.is_symlink() or not config.is_file() or config.stat().st_size>65536 or 'home = ' not in config.read_text():
            raise RuntimeError('directory is not a recognizable Python virtual environment')
        return
    expected={'whisrs','whisrsd','LICENSE','README.md'}
    if {entry.name for entry in target.iterdir()}!=expected|{'verified.json'}:
        raise RuntimeError('recorder folder contains missing or additional files; custom contents are preserved')
    record_path=target/'verified.json'
    if record_path.is_symlink() or not record_path.is_file() or record_path.stat().st_size>65536:
        raise RuntimeError('recorder verification record is missing or unsafe')
    record=json.loads(record_path.read_text())
    if not isinstance(record,dict) or record.get('archive_sha256')!=support.ARCHIVE_SHA256 or not isinstance(record.get('files'),dict) or set(record['files'])!=expected:
        raise RuntimeError('recorder verification record does not match the pinned installer download')
    for name in expected:
        path=target/name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid!=os.getuid():
            raise RuntimeError('recorder files are not regular user-owned installer files')
        with path.open('rb') as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
        if actual!=record['files'][name]:raise RuntimeError('downloaded recorder files were modified')


def process_references(target,proc=Path('/proc')):
    """Return PIDs only; never expose or store process arguments."""
    found=[]
    for entry in proc.iterdir():
        if not entry.name.isdigit():continue
        try:
            if entry.stat().st_uid!=os.getuid():continue
            with (entry/'cmdline').open('rb') as stream:raw=stream.read(131073)
            if len(raw)>131072:raise RuntimeError('cannot safely inspect an oversized process command line')
            args=[os.fsdecode(value) for value in raw.split(b'\0') if value]
            candidates=[]
            for value in args:
                if value.startswith('--') and '=' in value:value=value.split('=',1)[1]
                if value.startswith('/'):candidates.append(Path(value))
            for name in ('exe','cwd'):
                try:candidates.append((entry/name).readlink())
                except (PermissionError,FileNotFoundError,ProcessLookupError):pass
            try:referenced=any(contains(target,path) for path in candidates)
            except (OSError,ValueError,RuntimeError):
                raise RuntimeError('cannot safely resolve a user process reference; software is preserved') from None
            if referenced:found.append(entry.name)
        except (FileNotFoundError,ProcessLookupError):continue
        except PermissionError:raise RuntimeError('cannot inspect a user process; software is preserved') from None
    return found


def unused(target):
    for name in ('whisrs-ibus','whisrs','whisrsd'):
        launcher=Path.home()/'.local/bin'/name
        if launcher.is_symlink() and contains(target,launcher.resolve()):
            raise RuntimeError('existing launcher '+str(launcher)+' still references this directory')
    for name in ('whisrs-ibus.service','whisrs.service'):
        info=support.unit_info(name)
        if info.get('ActiveState') in {'active','activating','deactivating','reloading'} and name=='whisrs-ibus.service':
            raise RuntimeError('companion service is still active; finish integration cleanup first')
        if info.get('LoadState')=='loaded' and str(target) in info.get('ExecStart',''):
            raise RuntimeError(name+' still references this directory; its existing service is preserved')
    pids=process_references(target)
    if pids:raise RuntimeError('directory is still used by process(es) '+', '.join(pids))


def protected_paths(config):
    protected=[Path(config),support.config_home()/'whisrs',private_state_directory()]
    if Path(config).exists():
        try:settings=Settings.load(config)
        except (OSError,ValueError):raise RuntimeError('saved configuration is invalid; credential locations cannot be verified') from None
        protected.extend(Path(value) for value in (settings.api_key_file,settings.ca_file) if value)
    return protected


def remove_optional(ui,config,source,state):
    """Caller holds setup/management locks and has completed integration cleanup."""
    result={}
    for kind,target in targets().items():
        if not target.exists() and not target.is_symlink():
            ui.say('Already absent: '+str(target));result[kind]='absent';continue
        try:
            if source is None or not Path(__file__).resolve().is_relative_to(Path(source).resolve()/'src/whisrs_ibus'):
                raise RuntimeError('optional software removal requires ./setup.sh from an external source checkout')
            if any(contains(target,value) for value in (source,sys.prefix,sys.executable,__file__,Path.cwd())):
                raise RuntimeError('setup or its interpreter is inside this directory; run ./setup.sh from outside it')
            if state['shortcuts'] or state['launcher'] or state['recorder_unit']:
                raise RuntimeError('retained customized integration resources may still depend on this software')
            if any(contains(target,value) for value in protected_paths(config)):
                raise RuntimeError('directory contains protected configuration, credentials or backups')
            if not getattr(shutil.rmtree,'avoids_symlink_attacks',False):
                raise RuntimeError('this platform lacks the required guarded directory-removal implementation')
            verify(kind,target)
            identity=(target.stat().st_dev,target.stat().st_ino)
        except (OSError,ValueError,RuntimeError) as error:
            ui.say('Keeping '+str(target)+': '+str(error));result[kind]='refused';continue
        label='dedicated Python environment (application and dependencies)' if kind=='environment' else 'installer-downloaded whisrs '+support.VERSION+' files (not model weights)'
        ui.say('Optional software directory: '+str(target))
        if not ui.yes('Remove the '+label,False):
            ui.say('Keeping software directory (removal declined): '+str(target));result[kind]='kept';continue
        try:
            unused(target)
            verify(kind,target)
            if (target.stat().st_dev,target.stat().st_ino)!=identity:
                raise RuntimeError('directory was replaced after review; rerun cleanup to review the new directory')
        except (OSError,ValueError,RuntimeError) as error:
            ui.say('Keeping '+str(target)+': '+str(error));result[kind]='refused';continue
        ui.say('Removing installer-owned directory and its contents: '+str(target))
        try:shutil.rmtree(target)
        except OSError:
            ui.say('Directory removal did not finish and may be partial: '+str(target))
            result[kind]='failed';continue
        ui.say('Removed software directory: '+str(target));result[kind]='removed'
    return result
