"""Stdlib-only setup helpers; no desktop or package-manager work on import."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from urllib.parse import urlsplit
from .config import private_state_directory,config_path,Settings
from .installation import atomic_write, digest

VERSION='0.2.4'
ARCHIVE_URL='https://github.com/y0sif/whisrs/releases/download/v0.2.4/whisrs-linux-x86_64-minimal.tar.gz'
ARCHIVE_SHA256='94db2256cd1815be0e7d6624d7208466fd4e8836a408665c32fe825cacb222bb'
PACKAGES=('python3-venv','python3-gi','gir1.2-ibus-1.0','ibus','libasound2t64','pulseaudio-utils',
          'libasound2-plugins','libxkbcommon0','libglib2.0-bin','libnotify-bin','ca-certificates')


def data_home():
    return Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'whisrs-ibus'


def config_home():
    return Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))


def run(argv, *, check=True, capture=True, timeout=15):
    try:result=subprocess.run([str(x) for x in argv],text=True,capture_output=capture,timeout=timeout)
    except (OSError,subprocess.TimeoutExpired):
        raise RuntimeError('Setup could not run '+Path(str(argv[0])).name+'; inspect the command in your terminal.') from None
    if check and result.returncode:
        raise RuntimeError('Setup command failed: '+Path(str(argv[0])).name+'; no sensitive output included.')
    return result


def unit_info(name):
    result=run(['systemctl','--user','show',name,'-p','LoadState','-p','ActiveState','-p','ExecStart','-p','DropInPaths'],check=False)
    return dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)


def owned_adapter_active(configuration=None):
    if unit_info('whisrs-ibus.service').get('ActiveState')!='active':return False
    try:
        from .installation import Installation
        target=Path(configuration or config_path()).expanduser().absolute()
        settings=Settings.load(target)
        installation=Installation(target,settings)
        installation.verified_owned_files()
        if not all(p.is_file() for p in installation.files()):return False
        from .installation import systemd_quote
        if systemd_quote('--config')+' '+systemd_quote(str(target))+' '+systemd_quote('serve') not in installation.unit.read_text():return False
        return run([settings.binary,'status'],check=False).stdout.strip()=='idle'
    except (OSError,ValueError,RuntimeError):return False


def report(allow_owned_adapter=False):
    """No mkdir, network, audio, input-source change or privileged operation."""
    os_info=platform.freedesktop_os_release()
    recorder=unit_info('whisrs.service')
    adapter=unit_info('whisrs-ibus.service')
    environment=run(['systemctl','--user','show-environment'],check=False)
    manager=dict(line.split('=',1) for line in environment.stdout.splitlines() if '=' in line)
    # A shell-only XDG override can write units/configs the desktop manager
    # will never load. Require consistent paths instead of changing its global
    # environment or silently putting user files into the wrong location.
    consistent=True
    for key,default in [('XDG_CONFIG_HOME',Path.home()/'.config'),('XDG_DATA_HOME',Path.home()/'.local/share'),('XDG_STATE_HOME',Path.home()/'.local/state')]:
        shell=Path(os.environ.get(key) or default).expanduser()
        service=Path(manager.get(key) or default).expanduser()
        if not shell.is_absolute() or shell!=service:consistent=False
    conflicts=[]
    # This recognizes the original enhancement launcher without guessing how to
    # disable an arbitrary administrator's unit or overriding it automatically.
    if 'engineering-whisrs-daemon' in recorder.get('ExecStart',''):
        conflicts.append('Recorder uses a profile-forcing managed launcher. Use its migration/rollback procedure first.')
    for name in ('engineering-whisrs-ime.service','engineering-whisrs-stream.service'):
        if unit_info(name).get('ActiveState')=='active':conflicts.append('Another dictation adapter is active: '+name)
    if adapter.get('ActiveState')=='active' and not (allow_owned_adapter and owned_adapter_active()):
        conflicts.append('Standalone adapter is active. Finish dictation and run its existing disable command before setup.')
    match=re.search(r'(?:^|\s)path=(.*?)\s*;',recorder.get('ExecStart',''))
    if recorder.get('ActiveState')=='active' and match and Path(match[1]).name=='whisrsd':
        controller=Path(match[1]).with_name('whisrs')
        if controller.is_file() and run([controller,'status'],check=False).stdout.strip().startswith(('recording','transcribing')):
            conflicts.append('Recorder is busy. Finish dictation before setup.')
    checks={'normal_user':os.geteuid()!=0,'ubuntu':os_info.get('ID')=='ubuntu',
        'supported_ubuntu':os_info.get('VERSION_ID') in {'24.04','26.04'},
        'x86_64':platform.machine()=='x86_64','python':sys.version_info>=(3,11),
        'wayland':os.environ.get('XDG_SESSION_TYPE')=='wayland',
        'gnome':'gnome' in os.environ.get('XDG_CURRENT_DESKTOP','').lower(),
        'user_bus':bool(os.environ.get('DBUS_SESSION_BUS_ADDRESS') and os.environ.get('XDG_RUNTIME_DIR')),
        'user_systemd':environment.returncode==0,'xdg_paths_match_desktop_manager':consistent}
    return {'checks':checks,'conflicts':conflicts,'ready':all(checks.values()) and not conflicts,
            'uinput_writable':os.access('/dev/uinput',os.W_OK),
            'microphone_recorded':False,'text_inserted':False}


def require_context(allow_owned_adapter=False):
    result=report(allow_owned_adapter=allow_owned_adapter)
    if not result['ready']:
        reasons=[key for key,ok in result['checks'].items() if not ok]+result['conflicts']
        raise RuntimeError('Setup is blocked: '+'; '.join(reasons))


def missing_packages():
    missing=[]
    for package in PACKAGES:
        p=run(['dpkg-query','-W','-f=${db:Status-Status}',package],check=False)
        if p.returncode or p.stdout.strip()!='installed':missing.append(package)
    return missing


def install_packages(packages):
    if not packages:return
    if run(['dpkg','--audit']).stdout.strip():
        raise RuntimeError('Ubuntu has incomplete packages. Resolve sudo dpkg --configure -a in your terminal first; setup does not repair drivers or kernels.')
    run(['sudo','apt-get','update'],capture=False,timeout=600)
    run(['sudo','apt-get','install','--no-install-recommends',*packages],capture=False,timeout=600)


def version_ok(binary):
    binary=Path(binary).expanduser()
    if not binary.is_file() or not os.access(binary,os.X_OK):return False
    p=run([binary,'--version'],check=False)
    return p.returncode==0 and bool(re.search(r'(?m)^0\.2\.4\s*$',p.stdout))


def fetch_archive(destination):
    class HTTPSOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,request,fp,code,msg,headers,newurl):
            if urlsplit(newurl).scheme!='https':raise RuntimeError('Recorder download refused a non-HTTPS redirect.')
            return super().redirect_request(request,fp,code,msg,headers,newurl)
    total=0;sha=hashlib.sha256()
    with urllib.request.build_opener(HTTPSOnly()).open(ARCHIVE_URL,timeout=45) as response,destination.open('wb') as out:
        while chunk:=response.read(1024*1024):
            total+=len(chunk)
            if total>128*1024**2:raise RuntimeError('Recorder archive exceeds the download size limit.')
            sha.update(chunk);out.write(chunk)
    if sha.hexdigest()!=ARCHIVE_SHA256:raise RuntimeError('Recorder archive checksum mismatch; nothing will be executed.')


def extract_recorder(archive, target):
    """Extract only four reviewed regular members; never run upstream scripts."""
    if hashlib.sha256(Path(archive).read_bytes()).hexdigest()!=ARCHIVE_SHA256:
        raise RuntimeError('Recorder archive checksum mismatch.')
    allowed={'whisrs','whisrsd','LICENSE','README.md'}
    with tarfile.open(archive,'r:gz') as source:
        members={}
        for member in source.getmembers():
            if member.name not in allowed:continue
            if member.name in members or not member.isfile() or not 0<member.size<64*1024**2:
                raise RuntimeError('Unexpected recorder archive member.')
            members[member.name]=member
        if set(members)!=allowed:raise RuntimeError('Recorder archive is missing required files.')
        for name,member in members.items():
            with source.extractfile(member) as stream:(target/name).write_bytes(stream.read())
            (target/name).chmod(0o700 if name in {'whisrs','whisrsd'} else 0o600)
    hashes={name:hashlib.sha256((target/name).read_bytes()).hexdigest() for name in sorted(allowed)}
    atomic_write(target/'verified.json',json.dumps({'archive_sha256':ARCHIVE_SHA256,'files':hashes})+'\n')


def install_recorder():
    parent=data_home()/'upstream'
    target=parent/VERSION
    if target.exists() or target.is_symlink():
        if target.is_symlink():raise RuntimeError('Recorder directory must not be a symlink.')
        try:
            record=json.loads((target/'verified.json').read_text())
            if record['archive_sha256']!=ARCHIVE_SHA256 or set(record['files'])!={'whisrs','whisrsd','LICENSE','README.md'}:raise ValueError()
            for name,sha in record['files'].items():
                path=target/name
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise ValueError()
        except (OSError,ValueError,KeyError):
            raise RuntimeError('Existing private recorder files are unverified or modified; they were preserved.') from None
        return target/'whisrs'
    parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(dir=parent,prefix='.download-') as name:
        temporary=Path(name);archive=temporary/'release.tar.gz';files=temporary/'files';files.mkdir(mode=0o700)
        fetch_archive(archive);extract_recorder(archive,files)
        if not version_ok(files/'whisrs'):raise RuntimeError('Verified recorder did not report the expected version.')
        # mkdir publication refuses to replace a concurrent existing directory.
        target.mkdir(mode=0o700)
        for path in files.iterdir():os.replace(path,target/path.name)
    return target/'whisrs'


class FileChanges:
    """Rollback only our own unchanged writes, keeping private backups on disk."""
    def __init__(self):self.changes=[]

    def write(self,path,content,mode=0o600,*,replace=False):
        path=Path(path)
        if path.is_symlink():raise RuntimeError('Refusing to replace a symlink: '+str(path))
        before=path.read_text() if path.exists() else None
        old_mode=path.stat().st_mode & 0o777 if before is not None else mode
        if before==content:return
        if before is not None and not replace:raise RuntimeError('Existing file preserved: '+str(path))
        if before is not None:
            backups=private_state_directory()/'setup-backups';backups.mkdir(parents=True,exist_ok=True,mode=0o700)
            fd,name=tempfile.mkstemp(dir=backups,prefix=path.name+'-')
            with os.fdopen(fd,'w') as stream:stream.write(before)
            os.chmod(name,0o600)
        atomic_write(path,content,mode)
        self.changes.append((path,before,old_mode,digest(content)))

    def rollback(self):
        retained=[]
        for path,before,mode,sha in reversed(self.changes):
            try:
                if not path.exists() and not path.is_symlink() and before is None:continue
                if path.is_symlink() or not path.is_file() or digest(path.read_text())!=sha:
                    retained.append(str(path));continue
                if before is None:path.unlink()
                else:atomic_write(path,before,mode)
            except OSError:retained.append(str(path))
        return retained


@contextmanager
def file_lock(name):
    import fcntl
    if name not in {'setup.lock','management.lock'}:raise ValueError('Unknown setup lock.')
    root=private_state_directory();root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (root/name).open('a') as stream:
        os.fchmod(stream.fileno(),0o600)
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another guided setup is running.') from None
        try:yield
        finally:fcntl.flock(stream,fcntl.LOCK_UN)


def setup_lock():return file_lock('setup.lock')
