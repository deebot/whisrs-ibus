"""Per-user service/profile installation with ownership and rollback checks."""
import hashlib
import fcntl
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from . import __version__
from .config import private_state_directory

UNIT = 'whisrs-ibus.service'
PROFILE = 'whisrs-ibus'


def digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


def atomic_write(path, content, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def systemd_quote(value):
    if any(c in value for c in '\n\r\x00'):
        raise ValueError('Service paths cannot contain control characters')
    return '"'+value.replace('\\','\\\\').replace('"','\\"').replace('%','%%').replace('$','$$')+'"'


def render_service(config, python=None):
    prefix = [python or sys.executable, '-m', 'whisrs_ibus', '--config', str(config)]
    command = lambda action:' '.join(systemd_quote(part) for part in [*prefix, action])
    return f'''# Managed by whisrs-ibus. Do not edit; configure then rerun install.
[Unit]
Description=Revisable local speech composition through IBus
After=graphical-session.target
PartOf=graphical-session.target
StartLimitIntervalSec=0

[Service]
Type=simple
ExecStart={command('serve')}
ExecStopPost={command('restore')}
Restart=on-failure
RestartSec=5
MemoryHigh=128M
MemoryMax=256M
MemorySwapMax=0
OOMPolicy=stop
TasksMax=48
TimeoutStopSec=5
PassEnvironment=WAYLAND_DISPLAY DISPLAY XAUTHORITY XDG_SESSION_TYPE XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=graphical-session.target
'''


def render_profile(settings):
    return f'''# Managed by whisrs-ibus. Original base settings are preserved.
[general]
notify = false
history = false
silence_timeout_ms = 0
llm_post_process = false
backend = "openai-compatible-realtime"

[input]
backend = "uinput"
clipboard_only = true
clipboard_fallback = false
paste = false

[openai-compatible-realtime]
url = "ws://127.0.0.1:{settings.port}/v1/realtime"
model = {json.dumps(settings.model, ensure_ascii=False)}
profile = "lemonade"
turn_detection = "server-vad"
'''


def current_profile(output):
    # The daemon can use a different XDG_STATE_HOME than the CLI. Prefer its
    # actual running profile over the profile selected for its next restart.
    running = re.search(r'^whisrsd runs on ([a-zA-Z0-9_-]{1,32});', output, re.M)
    selected = re.search(r'^\* ([a-zA-Z0-9_-]{1,32})\s*$', output, re.M)
    if not (running or selected):
        raise RuntimeError('Cannot determine the current whisrs profile; no profile was changed')
    return (running or selected).group(1)


class Installation:
    def __init__(self, config, settings, *, home=None, runner=None):
        self.config = Path(config)
        self.settings = settings
        self.home = Path(home or os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))
        self.state = private_state_directory()
        self.unit = self.home/'systemd/user'/UNIT
        self.profile = self.home/'whisrs/profiles'/ (PROFILE+'.toml')
        self.manifest = self.state/'installation.json'
        self.activation = self.state/'activation.json'
        self.runner = runner or subprocess.run

    @contextmanager
    def lock(self):
        self.state.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (self.state/'management.lock').open('a') as stream:
            os.fchmod(stream.fileno(),0o600)
            try:fcntl.flock(stream,fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('Another companion management command is running') from None
            try:yield
            finally:fcntl.flock(stream,fcntl.LOCK_UN)

    def command(self, argv, *, check=True):
        result = self.runner(argv, text=True, capture_output=True, timeout=12)
        if check and result.returncode:
            raise RuntimeError('Command failed: '+Path(argv[0]).name+' '+argv[1]+'; inspect its status in your terminal')
        return result

    def systemctl(self, *args, check=True):
        return self.command(['systemctl','--user',*args], check=check)

    def idle(self,allow_stopped=False):
        value=self.command([self.settings.binary,'status'],check=False).stdout.strip()
        if allow_stopped and value.startswith('whisrsd is not running'):return
        if value != 'idle':
            raise RuntimeError('Finish or cancel dictation before changing the companion')

    def selected(self):
        return current_profile(self.command([self.settings.binary,'profile']).stdout)

    def switch_profile(self, expected, timeout=10):
        """Wait for the running recorder, not just an accepted restart request.

        whisrs 0.2.4 acknowledges a profile switch before its service restarts.
        During that interval the CLI can report the old running profile, a new
        selected profile, or no socket. An exit code alone proves none of them.
        Retry a request only while idle, at most once per second; this also
        handles a rollback request refused while an earlier switch is pending.
        """
        deadline = time.monotonic()+timeout
        next_request = 0
        while time.monotonic() < deadline:
            state = self.command([self.settings.binary,'status'],check=False)
            if state.stdout.strip().startswith(('recording','transcribing')):
                raise RuntimeError('The recorder became busy during profile selection; no recording was cancelled')
            if state.returncode == 0 and state.stdout.strip() == 'idle':
                profile = self.command([self.settings.binary,'profile'],check=False)
                observed = None
                if profile.returncode == 0:
                    try:observed=current_profile(profile.stdout)
                    except RuntimeError:pass
                selected = re.search(r'^\* ([a-zA-Z0-9_-]{1,32})\s*$', profile.stdout, re.M)
                # The old daemon can still be idle on the desired rollback
                # profile while a *different* selected profile awaits restart.
                if observed == expected and selected and selected.group(1) == expected:return
                if observed is not None and time.monotonic() >= next_request:
                    # The old daemon can refuse while its previous restart is
                    # still pending. Recheck actual state before retrying.
                    self.command([self.settings.binary,'profile',expected],check=False)
                    next_request = time.monotonic()+1
            time.sleep(.1)
        raise RuntimeError('Timed out waiting for the recorder to run the requested profile; inspect its launcher and journal')

    def files(self):
        return {self.unit:render_service(self.config), self.profile:render_profile(self.settings)}

    def ownership(self, *, require=False):
        if not self.manifest.exists():
            if require:raise RuntimeError('Run whisrs-ibus install first')
            return {}
        manifest = json.loads(self.manifest.read_text())
        expected = {str(self.unit),str(self.profile)}
        if manifest.get('schema') != 1 or set(manifest.get('files',{})) != expected:
            raise RuntimeError('Installation manifest is invalid; refusing to alter files')
        return manifest['files']

    def verified_owned_files(self):
        owned = self.ownership(require=True)
        for path in self.files():
            if path.is_symlink() or (path.exists() and digest(path.read_text()) != owned[str(path)]):
                raise RuntimeError('A managed file was edited; back it up and resolve it before continuing: '+str(path))
        return owned

    def install(self,changes=None):
        if os.geteuid() == 0:raise RuntimeError('Install as your normal desktop user, without sudo')
        if changes is None:
            from .setup_support import FileChanges
            changes=FileChanges()
            try:return self.install(changes=changes)
            except BaseException:
                if changes.changes:
                    changes.rollback()
                    self.systemctl('daemon-reload',check=False)
                raise
        if self.systemctl('is-active','--quiet',UNIT,check=False).returncode == 0:
            raise RuntimeError('Disable the companion before updating its installation')
        owned = self.ownership()
        files = self.files()
        # Validate all destinations before any writes. Never adopt an existing
        # user's file just because it happens to contain the same text.
        for path in files:
            if path.is_symlink() or (path.exists() and (str(path) not in owned or digest(path.read_text()) != owned[str(path)])):
                raise RuntimeError('Refusing to overwrite an unmanaged or modified file: '+str(path))
        for path, content in files.items():
            changes.write(path, content, 0o644 if path == self.unit else 0o600,replace=True)
        changes.write(self.manifest, json.dumps({'schema':1,'version':__version__,'files':{str(p):digest(c) for p,c in files.items()}},sort_keys=True)+'\n',replace=True)
        self.systemctl('daemon-reload')
        return {'installed':True,'enabled':False,'profile_changed':False,'config_preserved':True}

    def ready(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(50):
            try:
                with opener.open(f'http://127.0.0.1:{self.settings.port}/health',timeout=.5) as response:
                    state=json.load(response)
                if state.get('ready') and not state.get('active'):return
            except (OSError,ValueError):pass
            time.sleep(.1)
        raise RuntimeError('The adapter did not become ready; the original profile will be restored')

    def previous_profile(self):
        saved=json.loads(self.activation.read_text())
        previous=saved.get('previous_profile')
        if saved.get('schema') != 1 or not isinstance(previous,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,32}',previous) or previous == PROFILE:
            raise RuntimeError('Previous profile state is invalid')
        return previous

    def enable(self):
        self.verified_owned_files()
        for path, content in self.files().items():
            if path.read_text() != content:raise RuntimeError('Configuration changed; rerun install before enabling')
        self.idle()
        active = self.systemctl('is-active','--quiet',UNIT,check=False).returncode == 0
        previous = self.selected()
        if previous == PROFILE and not self.activation.exists():
            raise RuntimeError('The companion profile is selected but its previous profile is unknown')
        if self.activation.exists():
            saved = self.previous_profile()
            if previous == PROFILE:previous = saved
        if not active:
            with socket.socket() as sock:
                sock.settimeout(.3)
                if sock.connect_ex(('127.0.0.1',self.settings.port)) == 0:
                    raise RuntimeError('The adapter port is already in use; disable the other adapter or choose a free port')
        from .doctor import inspect
        if not inspect(self.settings,upstream=True)['ready']:
            raise RuntimeError('Prerequisites are not ready; run whisrs-ibus doctor --upstream')
        self.state.mkdir(parents=True,exist_ok=True,mode=0o700)
        atomic_write(self.activation,json.dumps({'schema':1,'previous_profile':previous})+'\n')
        try:
            self.systemctl('enable','--now',UNIT)
            self.ready()
            self.switch_profile(PROFILE)
        except (OSError,RuntimeError,subprocess.TimeoutExpired) as failure:
            restored = False
            try:
                self.switch_profile(previous)
                restored = True
            except (OSError,RuntimeError,subprocess.TimeoutExpired):pass
            stopped = False
            try:stopped = self.systemctl('disable','--now',UNIT,check=False).returncode == 0
            except (OSError,subprocess.TimeoutExpired):pass
            if restored and stopped:self.activation.unlink(missing_ok=True)
            recovery = ('rollback verified: previous profile restored and adapter disabled'
                        if restored and stopped else 'rollback incomplete: recovery state retained; inspect recorder profile and user-service journal')
            raise RuntimeError('Enabling failed: '+str(failure)+'; '+recovery) from None
        return {'enabled':True,'profile':PROFILE,'microphone_started':False}

    def disable(self,progress=None):
        progress=progress or (lambda message:None)
        self.ownership(require=True)
        selected = self.selected()
        active=self.systemctl('is-active','--quiet',UNIT,check=False).returncode==0
        # A fresh guided install may deliberately never start the recorder.
        # No profile restoration is required when the companion was not used.
        progress('Checking recorder is idle before companion cleanup.')
        self.idle(allow_stopped=not active and not self.activation.exists() and selected!=PROFILE)
        if selected == PROFILE:
            if not self.activation.exists():raise RuntimeError('Previous profile is unknown; select your original profile manually first')
            previous=self.previous_profile()
            progress('Restoring previous recorder profile: '+previous)
            self.switch_profile(previous)
            progress('Restored recorder profile: '+previous)
        progress('Stopping and disabling user service: '+UNIT)
        self.systemctl('disable','--now',UNIT)
        progress('Stopped/disabled user service: '+UNIT)
        if self.activation.exists():
            self.activation.unlink()
            progress('Removed activation record: '+str(self.activation))
        return {'enabled':False,'profile':self.selected(),'keyboard_restore_requested':True}

    def uninstall(self,progress=None):
        progress=progress or (lambda message:None)
        progress('Checking ownership of companion service and profile files.')
        self.verified_owned_files()
        self.disable(progress=progress)
        for path in [*self.files(),self.manifest]:
            if path.exists():
                path.unlink()
                progress('Removed file: '+str(path))
            else:progress('Already absent: '+str(path))
        progress('Reloading user services.')
        self.systemctl('daemon-reload')
        return {'installed':False,'user_config_preserved':True,'python_package_preserved':True}

    def status(self):
        return {'installed':self.manifest.exists(),
                'service_active':self.systemctl('is-active','--quiet',UNIT,check=False).returncode == 0,
                'profile':self.selected(),
                'recorder_state':self.command([self.settings.binary,'status']).stdout.strip(),
                'microphone_started':False}
