"""Interactive workstation onboarding. Model/server provisioning stays external."""
from dataclasses import dataclass,field
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import ssl
import sys
import time
import tomllib
from .config import Settings,config_path,private_state_directory
from .installation import Installation,atomic_write,digest,systemd_quote
from . import setup_support as support
from . import shortcuts
from . import setup_validation as validation
from . import recorder_settings


class Terminal:
    def say(self,text):print(text,flush=True)
    def ask(self,label,default=''):
        value=input(label+(' ['+str(default)+']' if default!='' else '')+': ').strip()
        return value or str(default)
    def yes(self,label,default=False):
        while True:
            value=input(label+(' [Y/n]: ' if default else ' [y/N]: ')).strip().lower()
            if not value:return default
            if value in {'y','yes'}:return True
            if value in {'n','no'}:return False
            self.say('Please enter yes or no.')
    def secret(self):return getpass.getpass('Dedicated LiteLLM speech key (hidden): ').strip()


def interactive():
    if not sys.stdin.isatty():raise RuntimeError('Run guided setup interactively in your desktop terminal; secrets are never accepted as command-line arguments.')


def state_path():return private_state_directory()/'setup.json'


def read_state():
    path=state_path()
    if not path.exists():return {'schema':1,'recorder_unit':None,'shortcuts':{},'uinput':[],'launcher':None}
    if path.is_symlink():raise RuntimeError('Setup ownership record must not be a symlink.')
    state=json.loads(path.read_text())
    if not isinstance(state,dict) or state.get('schema')!=1 or set(state)!={'schema','recorder_unit','shortcuts','uinput','launcher'}:
        raise RuntimeError('Invalid setup ownership record; no assets were changed.')
    shortcuts.validate_owned(state['shortcuts'])
    unit=state['recorder_unit']
    if unit is not None and (not isinstance(unit,str) or not re.fullmatch('[a-f0-9]{64}',unit)):
        raise RuntimeError('Invalid recorder ownership record.')
    if not isinstance(state['uinput'],list) or not set(state['uinput'])<={'module','rule'}:
        raise RuntimeError('Invalid system prerequisite ownership record.')
    if state['launcher'] is not None and state['launcher']!=str(support.data_home()/'venv/bin/whisrs-ibus'):
        raise RuntimeError('Invalid bootstrap launcher ownership record.')
    return state


def save_state(state):atomic_write(state_path(),json.dumps(state,sort_keys=True)+'\n')


def root_access(action,names):
    # Password is read by sudo in the user's own terminal. No sudo credential
    # is collected, stored, or sent through this application.
    helper=Path(__file__).with_name('uinput_access.py')
    support.run(['sudo','-v'],capture=False,timeout=120)
    result=support.run(['sudo','-n','/usr/bin/python3',helper,action,*names],timeout=120)
    return json.loads(result.stdout)['changed']


@dataclass
class Plan:
    config:Path
    values:dict
    download_recorder:bool=False
    key:str|None=field(default=None,repr=False)
    ca:str|None=field(default=None,repr=False)
    replace_config:bool=False
    bindings:bool=False
    microphone:str='default'
    language:str='en'
    reuse_config:bool=False
    shortcut_keys:dict|None=None
    recorder_before:str|None=field(default=None,repr=False)
    recorder_edit:str|None=field(default=None,repr=False)
    config_before:str|None=field(default=None,repr=False)
    pause_owned:bool=False


def private_file(path):
    p=Path(path).expanduser()
    if not p.is_absolute() or any(c in str(p) for c in '\n\r\x00'):
        raise ValueError('Enter an absolute file path or ~/path.')
    return p


def key_value(value):
    if not value.startswith('sk-') or len(value)>512 or any(c.isspace() or not 33<=ord(c)<=126 for c in value):
        raise ValueError('The speech key is invalid; its value was not displayed.')
    return value


def speech_route(connection):
    return 'gateway (LiteLLM -> Lemonade)' if connection=='gateway' else 'direct (Lemonade without LiteLLM)'


def show_existing_config(ui,settings):
    ui.say('Referenced file paths (contents are not displayed):')
    ui.say('  Recorder executable: '+settings.binary)
    if settings.api_key_file:ui.say('  Gateway key file: '+settings.api_key_file)
    if settings.ca_file:ui.say('  CA certificate file: '+settings.ca_file)


def failure_choice(ui,error):
    ui.say('Check failed: '+str(error))
    while True:
        value=ui.ask('1 = retry check, 2 = change input, 3 = cancel setup',3)
        if value in {'1','2'}:return value
        if value=='3':raise ValueError('Setup cancelled; existing configuration was preserved.')
        ui.say('Please enter 1, 2 or 3.')


def checked_input(ui,label,default='',parse=str,example=None,blank=None):
    hint=[]
    if default=='':
        if example:hint.append('example: '+example)
        if blank is not None:hint.append('blank = '+blank)
        elif example:hint.append('required')
    prompt=label+(' ['+'; '.join(hint)+']' if hint else '')
    while True:
        value=ui.ask(prompt,default)
        while True:
            try:return parse(value)
            except (OSError,ValueError,RuntimeError) as error:
                if failure_choice(ui,error)=='2':break


def checked_server(ui,check):
    while True:
        try:return True,check()
        except (OSError,ValueError,RuntimeError) as error:
            if failure_choice(ui,error)=='2':return False,None


def model_id(value):
    if not value.strip() or any(ord(c)<32 for c in value):raise ValueError('Enter an exact speech model ID.')
    return value.strip()


def microphone_choice(ui,pending=None):
    before,current=recorder_settings.read()
    shown=pending if pending is not None else current
    ui.say('Microphone currently selected: '+shown+(' (existing recorder settings)' if before else ' (system default)'))
    sources,system_default=recorder_settings.devices()
    if system_default:ui.say('System default input currently resolves to: '+system_default)
    if sources:
        ui.say('Available microphone sources (enter a number or exact name; default uses the system input):')
        for number,source in enumerate(sources,1):ui.say('  '+str(number)+'. '+source)
    else:ui.say('Device listing is unavailable; default uses the sound system input. An exact source name can be entered manually.')
    def select(value):
        if value.isdigit() and 1<=int(value)<=len(sources):value=sources[int(value)-1]
        if not value or any(ord(c)<32 for c in value):raise ValueError('Enter default or a microphone source name.')
        if sources and value not in {'default',current,shown} and value not in sources:raise ValueError('Choose a detected source, keep the current input, or choose default.')
        return value
    device=checked_input(ui,'Microphone device',shown,select)
    edit=recorder_settings.update_device(before,device) if before is not None and device!=current else None
    return before,device,edit,device!=current


def calibration_choice(ui,previous=None,microphone_changed=False):
    old=previous.vad_threshold if previous and not microphone_changed else None
    if old is not None:
        ui.say('Keep existing microphone VAD calibration by pressing Enter. Enter server to reset explicitly; a numeric value changes it.')
        default=str(old)
    else:
        default=''
        ui.say('Pause detection depends on microphone noise. Server defaults are untested for this microphone; an optional live test is offered after activation.')
    def parse(value):
        if value in {'','server'}:return None
        number=float(value)
        if not 0<number<1:raise ValueError('Enter a number between 0 and 1, or server for server defaults.')
        return number
    return checked_input(ui,'VAD calibration',default,parse,example='0.03',blank='Lemonade server default')


def connection_inputs(ui,path,binary,connection,port):
    from .config import loopback_url
    from .transport import SpeechConnection
    from urllib.parse import urlsplit
    def endpoint(value,**options):
        probe=SpeechConnection(connection=connection,upstream=value,**options)
        address=urlsplit(probe.upstream)
        if address.hostname=='127.0.0.1' and address.port==port:
            raise ValueError('Server and adapter must use different ports.')
        return probe.upstream.split('?')[0]
    while True:
        values=dict(connection=connection,protocol='lemonade',listen_port=port,
                    model='whisper-v3-turbo-FLM',whisrs_binary=binary,
                    engine_name='whisrs-ibus-speech',manage_model_load=False)
        key=None;ca=None;context=None
        if connection=='direct':
            def origin(value):
                value=loopback_url(value,'http')
                parsed=urlsplit(value)
                if parsed.path or parsed.query:raise ValueError('Enter the HTTP origin without a path or query.')
                if parsed.port==port:raise ValueError('Server and adapter must use different ports.')
                return value
            values['lemonade_url']=checked_input(ui,'Lemonade HTTP loopback origin (local server or existing tunnel)',
                'http://127.0.0.1:13306',origin)
            values['upstream_url']=checked_input(ui,'Lemonade realtime loopback URL',
                values['lemonade_url'].replace('http:','ws:',1)+'/v1/realtime',
                lambda value:endpoint(value,base=values['lemonade_url'],model=values['model']))
        else:
            # Validate the URL without reading credentials or contacting a server.
            values['upstream_url']=checked_input(ui,'LiteLLM WSS URL, ending /v1/realtime',
                parse=lambda value:endpoint(value,model=values['model'],gateway_model='local/whisper-live',api_key_file=path.parent/'gateway.key'),
                example='wss://gateway.example:13443/v1/realtime')
            values['gateway_model']=checked_input(ui,'Authorized LiteLLM speech alias','local/whisper-live',model_id)
            def read_key(source):
                if source=='paste':return key_value(ui.secret())
                probe=SpeechConnection(connection='gateway',upstream=values['upstream_url'].split('?')[0],
                    model=values['model'],gateway_model=values['gateway_model'],api_key_file=private_file(source))
                return probe.headers()['Authorization'].removeprefix('Bearer ')
            key=checked_input(ui,'Protected speech key file path, or paste for hidden input',
                str(path.parent/'gateway.key') if (path.parent/'gateway.key').is_file() else '',read_key,
                example='~/.config/whisrs-ibus/gateway.key or paste')
            values['api_key_file']=str(path.parent/'gateway.key')
            def read_ca(value):
                if not value:return None,None
                source=private_file(value)
                return ssl.create_default_context(cafile=str(source)),source.read_text()
            context,ca=checked_input(ui,'Trusted CA certificate path, blank for system trust','',read_ca,
                example='~/.config/whisrs-ibus/gateway-ca.crt',blank='system certificate trust')
            if ca is not None:values['ca_file']=str(path.parent/'gateway-ca.crt')
            # The URL was syntax-checked before alias entry; bind the chosen alias.
            values['upstream_url']=values['upstream_url'].split('?')[0]
        probe=settings_from(values).speech_connection()
        ok,rows=checked_server(ui,lambda:validation.catalog(probe,key=key,context=context))
        if not ok:continue
        ui.say('Server catalog reachable'+('; selected LiteLLM alias authorized.' if connection=='gateway' else '.'))
        if connection=='direct':
            candidates=sorted(rows,key=lambda row:(row['id']!='whisper-v3-turbo-FLM',row.get('downloaded') is not True,row['id']))
            listed=candidates[:30]
            ui.say('Catalog IDs (choose a speech-to-text model; catalog membership alone does not prove speech compatibility):')
            for number,row in enumerate(listed,1):
                state='downloaded' if row.get('downloaded') is True else 'not downloaded' if row.get('downloaded') is False else 'download status not reported'
                ui.say('  '+str(number)+'. '+row['id']+' — '+state)
            if len(rows)>len(listed):ui.say('Showing 30 IDs; an exact ID from the full server catalog is also accepted.')
            def select(value):
                if value not in {row['id'] for row in rows} and value.isdigit() and 1<=int(value)<=len(listed):value=listed[int(value)-1]['id']
                return validation.choose_model(value,rows)
            default='whisper-v3-turbo-FLM' if any(r['id']=='whisper-v3-turbo-FLM' for r in rows) else ''
            values['model']=checked_input(ui,'Actual Lemonade speech model ID',default,select,example='whisper-v3-turbo-FLM or a listed number')
            values['manage_model_load']=ui.yes('Load an already-downloaded model at recording start (never download)')
            ok,_=checked_server(ui,lambda:validation.direct_ready(settings_from(values).speech_connection(),rows,values['manage_model_load']))
            if not ok:continue
        else:
            ui.say('LiteLLM exposes the alias, not a verified backend model catalog. Backend model existence/loading cannot be verified through this API.')
            values['model']=checked_input(ui,'Actual Lemonade speech model ID','whisper-v3-turbo-FLM',model_id)
        probe=settings_from(values).speech_connection()
        ok,_=checked_server(ui,lambda:validation.realtime(probe,key=key,context=context))
        if not ok:continue
        ui.say('Realtime endpoint accepted a WebSocket connection. No audio was sent; recognition/model readiness is not proven by this check.')
        return values,key,ca


def shortcut_issues(binary,owned,selected):
    base=support.config_home()/'whisrs/config.toml'
    if base.exists() and any(tomllib.loads(base.read_text()).get('hotkeys',{}).values()):
        return ['Existing recorder hotkeys are configured. Select option 4 to leave controls unchanged, or resolve those upstream hotkeys before registering GNOME shortcuts.']
    return shortcuts.inspect(binary,owned,selected)[2]


def shortcut_choice(ui,binary=None,owned=None):
    while True:
        found=shortcuts.existing(binary) if binary is not None else {action:[] for action in shortcuts.ACTIONS}
        usable=shortcuts.usable_existing(found) if any(found.values()) else found
        complete=all(usable.values())
        issues=shortcuts.existing_conflicts(found) if any(found.values()) else []
        keep_available=complete
        ui.say('GNOME manages dictation shortcuts; whisrs config.toml [hotkeys] is not changed. Super is the Windows-logo key.')
        ui.say('Existing GNOME shortcuts for the selected recorder:')
        for action,label in [('toggle','Start/stop'),('cancel','Cancel')]:
            values=', '.join(shortcuts.existing_label(row['binding']) for row in found[action])
            ui.say('  '+label+': '+(values or 'none configured'))
        for issue in issues:ui.say('  Existing shortcut conflict: '+issue)
        if issues and complete:ui.say('A usable start/stop and cancel pair also exists. Keep preserves that pair and leaves unrelated/conflicting extra entries untouched.')
        ui.say('  1. Keep existing GNOME shortcuts'+('' if keep_available else ' (unavailable: a complete pair without known conflicts is required)'))
        ui.say('  2. Use suggested shortcuts: Super+Shift+W = start/stop; Super+Shift+D = cancel')
        ui.say('  3. Choose custom GNOME shortcuts')
        ui.say('  4. Skip shortcut changes / use terminal commands')
        choice=ui.ask('Shortcut choice',1 if keep_available else 2)
        if choice=='1':
            if keep_available:return None
            ui.say('A complete existing GNOME shortcut pair without known conflicts was not found. Choose 2 or 3 to configure keys, or 4 for terminal controls.')
            continue
        if choice=='4':return None
        if choice=='2':selected=dict(shortcuts.ACTIONS)
        elif choice=='3':
            ui.say('Enter combinations such as Ctrl+Alt+W or Super+Shift+W; named keys such as Escape are supported.')
            while True:
                selected={'toggle':ui.ask('Start/stop transcription shortcut','Super+Shift+W'),
                          'cancel':ui.ask('Cancel transcription shortcut','Super+Shift+D')}
                try:selected=shortcuts.bindings(selected);break
                except ValueError as error:ui.say(str(error)+' Please enter both shortcuts again.')
        else:
            ui.say('Please enter 1, 2, 3 or 4.');continue
        if binary is None:return selected
        previous=read_state()['shortcuts'] if owned is None else owned
        while True:
            issues=shortcut_issues(binary,previous,selected)
            if not issues:return selected
            if failure_choice(ui,ValueError('; '.join(issues)))=='2':break


def show_controls(ui,plan):
    if plan.bindings:
        selected=shortcuts.bindings(plan.shortcut_keys)
        ui.say('Shortcuts: '+shortcuts.display(selected['toggle'])+' = start/stop; '+shortcuts.display(selected['cancel'])+' = cancel.')
    else:
        ui.say('Shortcut configuration skipped; existing GNOME shortcuts remain unchanged.')
        found=shortcuts.existing(plan.values['whisrs_binary'])
        for action,label in [('toggle','Start/stop'),('cancel','Cancel')]:
            values=', '.join(shortcuts.existing_label(row['binding']) for row in found[action])
            ui.say('  '+label+': '+(values or 'no GNOME shortcut configured; use the terminal command below'))
    ui.say('Terminal start/stop (run again to stop): '+shlex.join([plan.values['whisrs_binary'],'toggle']))
    ui.say('Terminal cancel: '+shlex.join([plan.values['whisrs_binary'],'cancel']))


def collect_advanced(ui,path):
    path=Path(path).expanduser().absolute()
    existing=None
    if path.is_symlink():raise RuntimeError('Configuration is a symlink; preserve it and configure manually.')
    if path.exists():
        ui.say('Existing configuration file: '+str(path))
        try:existing=Settings.load(path)
        except ValueError:
            existing=None
            ui.say('Existing configuration is invalid. Choose No to configure a replacement with a private backup.')
        else:show_existing_config(ui,existing)
        ui.say('Reuse Yes keeps the saved route, endpoints and model. Choose No to select direct Lemonade or LiteLLM gateway and configure a replacement with a private backup.')
        if ui.yes('Reuse the existing standalone configuration',True):
            if existing is None:raise ValueError('Existing configuration is invalid; preserved. Rerun and decline reuse to configure a replacement.')
            if not support.version_ok(existing.binary) or not Path(existing.binary).with_name('whisrsd').is_file() or not os.access(Path(existing.binary).with_name('whisrsd'),os.X_OK):
                raise RuntimeError('Existing config needs a supported controller and sibling daemon; preserved.')
            ok,_=checked_server(ui,lambda:validation.check_existing(existing))
            if ok:
                if existing.connection=='gateway':ui.say('Gateway alias and realtime endpoint checked; backend model existence/loading remain unverified.')
                values=to_values(existing)
                selected=shortcut_choice(ui,existing.binary)
                return Plan(path,values,bindings=selected is not None,reuse_config=True,shortcut_keys=selected)
    replace=path.exists()
    if replace and not ui.yes('Replace configuration after saving an owner-only backup'):
        raise RuntimeError('Configuration preserved; setup cancelled.')
    found=shutil.which('whisrs')
    if not found and (Path.home()/'.local/bin/whisrs').is_file():found=str(Path.home()/'.local/bin/whisrs')
    def recorder(value):
        if value=='download':return value
        value=str(private_file(value))
        if not support.version_ok(value) or not Path(value).with_name('whisrsd').is_file() or not os.access(Path(value).with_name('whisrsd'),os.X_OK):
            raise ValueError('Choose a supported whisrs 0.2.4 executable with its sibling whisrsd, or enter download.')
        return value
    binary=checked_input(ui,'Existing whisrs 0.2.4 controller path, or download',found or 'download',recorder)
    download=binary=='download'
    if download:binary=str(support.data_home()/'upstream'/support.VERSION/'whisrs')
    ui.say('Choose speech route: direct = connect to Lemonade locally or through an existing SSH tunnel; gateway = connect through LiteLLM to Lemonade.')
    ui.say('Supported speech protocol: Lemonade replacement snapshots. A different chat/transcription server is not automatically compatible.')
    def route(value):
        if value.lower() not in {'direct','gateway'}:raise ValueError('Choose direct or gateway.')
        return value.lower()
    connection=checked_input(ui,'Speech route: direct or gateway','direct',route)
    port=checked_input(ui,'Adapter loopback port',13308,validation.available_port)
    values,key,ca=connection_inputs(ui,path,binary,connection,port)
    recorder_before,microphone,recorder_edit,mic_changed=microphone_choice(ui)
    threshold=calibration_choice(ui,existing,mic_changed)
    if threshold is not None:values['vad_threshold']=threshold
    # The full on-disk validator runs before any service is installed.
    settings_from(values).speech_connection()
    if connection=='direct':
        from .config import loopback_url
        loopback_url(values['lemonade_url'],'http')
    selected=shortcut_choice(ui,binary)
    ui.say('Speech language is controlled by the server; this adapter does not currently forward a language override.')
    return Plan(path,values,download,key,ca,replace,selected is not None,microphone,
                shortcut_keys=selected,recorder_before=recorder_before,recorder_edit=recorder_edit)


def to_values(s):
    result=dict(connection=s.connection,protocol=s.protocol,listen_port=s.port,upstream_url=s.upstream,
                model=s.model,whisrs_binary=s.binary,engine_name=s.engine_name,manage_model_load=s.manage_model_load)
    if s.base is not None:result['lemonade_url']=s.base
    for key in ('gateway_model','api_key_file','ca_file','vad_threshold'):
        value=getattr(s,key)
        if value is not None:result[key]=value
    return result


def settings_from(v):
    return Settings(v['listen_port'],v.get('lemonade_url'),v['upstream_url'],v['model'],v['whisrs_binary'],
        v.get('engine_name','whisrs-ibus-speech'),v.get('manage_model_load',False),v['connection'],'lemonade',
        v.get('gateway_model'),v.get('api_key_file'),v.get('ca_file'),v.get('vad_threshold'))


def config_text(values):return '[adapter]\n'+''.join(key+' = '+json.dumps(value,ensure_ascii=False)+'\n' for key,value in values.items())


def recorder_service(binary):
    return '''# Managed by whisrs-ibus guided setup. Existing units are never replaced.
[Unit]
Description=whisrs recorder for desktop dictation
After=graphical-session.target
PartOf=graphical-session.target
[Service]
Type=simple
ExecStart='''+systemd_quote(str(Path(binary).with_name('whisrsd')))+'''
Restart=on-failure
RestartSec=5
PassEnvironment=WAYLAND_DISPLAY DISPLAY XAUTHORITY XDG_SESSION_TYPE XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR
UnsetEnvironment=LD_LIBRARY_PATH GTK_PATH GTK_EXE_PREFIX GTK_DATA_PREFIX GIO_MODULE_DIR GDK_PIXBUF_MODULE_FILE
[Install]
WantedBy=graphical-session.target
'''


def recorder_config(plan):
    # English/default device are editable defaults, not hardware assumptions.
    # No transcript history, cloud cleanup or autonomous microphone capture.
    return '''# Created by whisrs-ibus guided setup. User configuration is preserved on uninstall.
[general]
backend = "openai-compatible-realtime"
language = '''+json.dumps(plan.language)+'''
silence_timeout_ms = 0
notify = false
history = false
tray = false
overlay = false
audio_feedback = false
llm_post_process = false
[openai-compatible-realtime]
url = "ws://127.0.0.1:'''+str(plan.values['listen_port'])+'''/v1/realtime"
model = '''+json.dumps(plan.values['model'])+'''
profile = "lemonade"
turn_detection = "server-vad"
[audio]
device = '''+json.dumps(plan.microphone)+'''
[input]
backend = "uinput"
clipboard_only = true
clipboard_fallback = false
paste = false
[hotkeys]
[tts]
enabled = false
'''


def recorder_target(binary,state):
    target=support.config_home()/'systemd/user/whisrs.service'
    info=support.unit_info('whisrs.service')
    if state['recorder_unit']:
        if info.get('DropInPaths'):raise RuntimeError('Setup-owned recorder has custom drop-ins; preserve and resolve them before reconfiguring.')
        if target.is_symlink() or (target.exists() and digest(target.read_text())!=state['recorder_unit']):
            raise RuntimeError('Setup-owned recorder service was modified; it was preserved.')
        if not target.exists() and info.get('LoadState')!='not-found':
            raise RuntimeError('A different recorder service replaced the removed setup unit; preserved.')
        return target
    if info.get('LoadState')=='not-found' and not target.exists():return target
    match=re.search(r'(?:^|\s)path=(.*?)\s*;',info.get('ExecStart',''))
    daemon=Path(binary).with_name('whisrsd')
    if not match or Path(match[1]).resolve()!=daemon.resolve():
        raise RuntimeError('Existing recorder service uses another command or launcher. Preserve it and follow its migration procedure before setup.')
    return None


def apply(plan,ui):
    installation=Installation(plan.config,settings_from(plan.values))
    with installation.lock():return _apply(plan,ui)


def _apply(plan,ui):
    support.require_context(allow_owned_adapter=plan.pause_owned)
    if plan.config_before is not None and plan.config.read_text()!=plan.config_before:
        raise RuntimeError('Adapter configuration changed during setup; preserved. Review the plan again.')
    if plan.reuse_config and to_values(Settings.load(plan.config))!=plan.values:
        raise RuntimeError('The configuration changed while setup was being planned; preserved. Rerun setup.')
    state=read_state();before=json.loads(json.dumps(state))
    if plan.recorder_edit is not None and recorder_settings.path().read_text()!=plan.recorder_before:
        raise RuntimeError('Recorder configuration changed during setup; preserved. Review audio settings again.')
    target=recorder_target(plan.values['whisrs_binary'],state)
    if not plan.download_recorder and support.unit_info('whisrs.service').get('ActiveState')=='active':
        if support.run([plan.values['whisrs_binary'],'status'],check=False).stdout.strip()!='idle':
            raise RuntimeError('Finish dictation and wait for an idle recorder before setup.')
    while plan.bindings:
        issues=shortcut_issues(plan.values['whisrs_binary'],state['shortcuts'],plan.shortcut_keys)
        if not issues:break
        ui.say('Shortcut settings changed or conflict with this plan: '+'; '.join(issues))
        plan.shortcut_keys=shortcut_choice(ui,plan.values['whisrs_binary'],state['shortcuts'])
        plan.bindings=plan.shortcut_keys is not None
    was_owned_active=plan.pause_owned and support.owned_adapter_active(plan.config)
    if not was_owned_active:validation.available_port(str(plan.values['listen_port']))
    needs_access=not os.access('/dev/uinput',os.W_OK)
    ui.say('Stage 3/5: review. No dictation configuration has changed yet. Backups are automatic after Apply.')
    ui.say('Plan: '+speech_route(plan.values['connection'])+' / Lemonade snapshots, adapter port '+str(plan.values['listen_port']))
    ui.say('Speech model: '+plan.values['model'])
    ui.say('Server: '+plan.values.get('lemonade_url',plan.values['upstream_url'].split('?')[0]))
    if plan.values.get('gateway_model'):ui.say('Gateway speech alias: '+plan.values['gateway_model']+' (backend model readiness remains unverified)')
    ui.say('Pause calibration: '+str(plan.values.get('vad_threshold','server default; microphone not calibrated by setup')))
    _,current_microphone=recorder_settings.read()
    ui.say('Microphone: '+(plan.microphone if plan.recorder_edit is not None or not recorder_settings.path().exists() else current_microphone))
    ui.say('Config: '+str(plan.config)+'; credential values are never displayed.')
    ui.say('Recorder: '+('download verified minimal 0.2.4 (~19 MB), no weights' if plan.download_recorder else 'reuse supported existing controller'))
    ui.say('Recorder unit: '+('create/update setup-owned unit' if target else 'reuse existing plain upstream unit'))
    show_controls(ui,plan)
    ui.say('Backups of replaced files: '+str(private_state_directory()/'setup-backups')+' (private to your user).')
    if plan.recorder_edit is not None:ui.say('Recorder microphone will change to '+plan.microphone+'; only that field is edited, with a private backup.')
    else:ui.say('Existing recorder settings are preserved.')
    if was_owned_active:ui.say('Your idle, verified owned adapter will be paused only after Apply; failures restore its previous configuration and activation where possible.')
    if needs_access:ui.say('Also install two fixed uinput prerequisite files with sudo, granting the active local desktop virtual-keyboard access. No input-group membership changes.')
    if not ui.yes('Apply this workstation setup'):return {'installed':False,'cancelled':True}
    ui.say('Stage 4/5: apply reviewed integration files and run readiness checks. No microphone is started.')
    changes=support.FileChanges();new_root=[];installed=None;old_installation=None
    def rollback():
        if state['shortcuts']!=before['shortcuts']:
            try:shortcuts.rollback(state['shortcuts'],before['shortcuts'])
            except BaseException:ui.say('Shortcut rollback could not finish; inspect the setup-owned bindings before retrying.')
        retained=changes.rollback()
        restored_state=before.copy()
        if new_root:
            try:root_access('remove',new_root)
            except BaseException:restored_state['uinput']=state['uinput']
        save_state(restored_state)
        support.run(['systemctl','--user','daemon-reload'],check=False)
        if retained:ui.say('Rollback preserved files modified during setup: '+', '.join(retained))
        if old_installation is not None:
            try:old_installation.enable();return True
            except Exception:ui.say('Previous activation could not be restored; inspect service state before retrying.')
        return False
    try:
        if was_owned_active:
            old_installation=Installation(plan.config,Settings.load(plan.config))
            old_installation.disable()
        validation.available_port(str(plan.values['listen_port']))
        if plan.download_recorder:
            plan.values['whisrs_binary']=str(support.install_recorder())
        if needs_access:
            new_root=root_access('install',['module','rule'])
            state['uinput']=sorted(set(state['uinput']+new_root))
            # Persist ownership even if logind requires a new desktop login.
            save_state(state)
            if not os.access('/dev/uinput',os.W_OK):
                ui.say('Virtual-keyboard prerequisites installed. Log out/in, then rerun setup; no recorder or adapter has been activated.')
                if old_installation is not None:rollback()
                return {'installed':False,'login_required':True}
        if plan.key is not None:changes.write(Path(plan.values['api_key_file']),plan.key+'\n',replace=plan.replace_config)
        if plan.ca is not None:changes.write(Path(plan.values['ca_file']),plan.ca,replace=plan.replace_config)
        if not plan.reuse_config:changes.write(plan.config,config_text(plan.values),replace=plan.replace_config)
        settings=Settings.load(plan.config)
        base=support.config_home()/'whisrs/config.toml'
        if not base.exists():changes.write(base,recorder_config(plan))
        elif plan.recorder_edit is not None:
            if base.read_text()!=plan.recorder_before:raise RuntimeError('Recorder settings changed while applying; preserved.')
            changes.write(base,plan.recorder_edit,replace=True)
        if target:
            content=recorder_service(settings.binary)
            changes.write(target,content,0o644,replace=bool(state['recorder_unit']))
            state['recorder_unit']=digest(content)
        if plan.bindings:state['shortcuts']=shortcuts.install(settings.binary,state['shortcuts'],plan.shortcut_keys)
        installed=Installation(plan.config,settings)
        installed.install(changes=changes)
        save_state(state)
    except BaseException:
        rollback()
        raise
    ui.say('Workstation files installed. No microphone was recorded or model downloaded.')
    from .doctor import inspect
    result=inspect(settings,upstream=True)
    if result['ready']:ui.say('Desktop and server-access checks passed.')
    else:
        informational={'ready','microphone_recorded','text_inserted','backend_readiness_verified','model_loaded'}
        ui.say('Checks need attention: '+', '.join(k.replace('_',' ') for k,v in result.items() if v is False and k not in informational))
    if settings.connection=='gateway':
        ui.say('IMPORTANT: authorized catalog access does not prove Whisper is loaded. Load the selected model in Lemonade before dictating; this setup cannot load through LiteLLM.')
    if not result['ready']:
        if old_installation is not None:
            restored=rollback()
            ui.say('Updated settings were not activated. Previous settings '+('and activation restored.' if restored else 'restored; activation needs attention.'))
            return {'installed':True,'enabled':restored,'ready':False,'restored_previous':True}
        ui.say('Resolve the failed checks, then rerun doctor --upstream and enable. The installed files are retained.')
        return {'installed':True,'enabled':False,'ready':False}
    enabled=False
    if ui.yes('Start the idle recorder and enable the companion now (does not record)',was_owned_active):
        own_recorder=state['recorder_unit'] is not None
        was_active=support.unit_info('whisrs.service').get('ActiveState')=='active'
        try:
            if own_recorder:support.run(['systemctl','--user','enable','--now','whisrs.service'])
            elif not was_active:support.run(['systemctl','--user','start','whisrs.service'])
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                p=support.run([settings.binary,'status'],check=False)
                if p.returncode==0 and p.stdout.strip()=='idle':break
                time.sleep(.1)
            else:raise RuntimeError('Recorder startup did not reach idle; inspect its journal.')
            installed.enable()
            enabled=True
        except Exception:
            if own_recorder and not was_active:support.run(['systemctl','--user','disable','--now','whisrs.service'],check=False)
            ui.say('Files remain installed. Activation failed; inspect recorder/adapter state before retrying.')
            if old_installation is not None:rollback()
            raise
    entry=shlex.quote(str(Path(sys.executable).parent/'whisrs-ibus'))
    if not enabled:ui.say('Enable the companion before dictating: '+entry+' enable')
    ui.say('Once enabled, click a blank field, start transcription using your shortcut or terminal command, speak, pause, then stop. Cancel discards the pending draft.')
    show_controls(ui,plan)
    ui.say('Disable: '+entry+' disable')
    ui.say('Remove setup-owned services/shortcuts: '+entry+' uninstall --setup. Shared packages and user configuration are retained.')
    return {'installed':True,'enabled':enabled,'microphone_recorded':False}


def collect(ui,path):
    from .onboarding import collect as guided_collect
    return guided_collect(ui,path)


def guided(path, *, check_only=False,ui=None,advanced=False):
    ui=ui or Terminal()
    if check_only:
        result=support.report(allow_owned_adapter=True);ui.say(json.dumps(result,sort_keys=True));return result
    interactive();support.require_context(allow_owned_adapter=True)
    ui.say('Yes/No prompts: [Y/n] means Enter chooses Yes; [y/N] means Enter chooses No. Type y or n to override.')
    missing=support.missing_packages()
    if missing:
        ui.say('Ubuntu prerequisites needed: '+', '.join(missing))
        if not ui.yes('Install these packages using sudo in this terminal'):return {'installed':False,'cancelled':True}
        support.install_packages(missing)
    with support.setup_lock():
        plan=(collect_advanced if advanced else collect)(ui,path)
        if isinstance(plan,Plan):
            plan.pause_owned=support.owned_adapter_active(path)
            result=apply(plan,ui)
        else:result=plan
    if result.get('enabled') and not result.get('restored_previous'):
        from .acceptance import offer
        result['acceptance']=offer(ui,path)
    return result


def bootstrap(source, *, check_only=False,ui=None,advanced=False):
    ui=ui or Terminal()
    try:
        if check_only:return 0 if guided(config_path(),check_only=True,ui=ui)['ready'] else 1
        interactive()
        if os.geteuid()==0:raise RuntimeError('Run setup as your normal desktop user, without sudo.')
        ui.say('whisrs-ibus setup — source: '+str(source))
        revision=support.run(['git','-C',str(source),'rev-parse','--short','HEAD'],check=False).stdout.strip() if shutil.which('git') else ''
        ui.say('Revision: '+(revision or 'source archive')+'; mode: '+('advanced' if advanced else 'guided'))
        from .onboarding import choice
        ui.say('Choose an action before any package installation or environment update:')
        action=choice(ui,'Setup action',{
            '1':'Install/update the workstation integration',
            '2':'Uninstall installer-owned integration (keep user data)',
            '3':'Check the current setup without changing it',
            '4':'Exit without changes'},'1')
        if action=='4':
            ui.say('Setup exited. No packages, environment or dictation settings were changed.')
            return 0
        if action=='2':
            ui.say('Uninstall uses this checkout directly; no package installation or environment update is required.')
            from .software_cleanup import targets
            if not state_path().exists() and not (private_state_directory()/'installation.json').exists() and not any(p.exists() or p.is_symlink() for p in targets().values()):
                ui.say('No installer-owned integration was found. Existing configurations and unmanaged files were preserved.')
                return 0
            result=uninstall_setup(config_path(),ui,source=source)
            ui.say(json.dumps(result,sort_keys=True))
            return 1 if any(value in {'refused','failed'} for value in result.get('software_cleanup',{}).values()) else 0
        if action=='3':
            report=support.report(allow_owned_adapter=True)
            ui.say('Desktop prerequisite/conflict checks: '+json.dumps(report,sort_keys=True))
            ready=report['ready']
            path=config_path()
            if path.exists():
                from .doctor import inspect
                result=inspect(Settings.load(path),upstream=True)
                ui.say('Saved configuration/server checks: '+json.dumps(result,sort_keys=True))
                ready=ready and result['ready']
            else:ui.say('No saved adapter configuration was found; only desktop prerequisites were checked.')
            ui.say('Live dictation: not tested. No packages, environment or settings were changed; no microphone was started.')
            return 0 if ready else 1
        support.require_context(allow_owned_adapter=True)
        ui.say('Stage 1/5: prepare installer tools. Package/Python changes happen here; dictation settings are reviewed later.')
        ui.say('Yes/No prompts: [Y/n] means Enter chooses Yes; [y/N] means Enter chooses No. Type y or n to override.')
        missing=support.missing_packages()
        if missing:
            ui.say('Ubuntu prerequisites needed: '+', '.join(missing))
            if not ui.yes('Install these packages using sudo in this terminal'):return 1
            support.install_packages(missing)
        with support.setup_lock(),support.file_lock('management.lock'):
            support.require_context(allow_owned_adapter=True)
            environment=support.data_home()/'venv'
            marker=environment/'.whisrs-ibus-bootstrap'
            if environment.is_symlink() or (environment.exists() and (marker.is_symlink() or not marker.is_file() or marker.read_text()!='whisrs-ibus guided setup v1\n')):
                raise RuntimeError('Existing environment is unmanaged; preserved: '+str(environment))
            ui.say('Application environment: '+str(environment)+' (system IBus bindings remain visible).')
            if not ui.yes('Create/update this dedicated environment and install this source checkout'):return 1
            if not environment.exists():
                support.run(['/usr/bin/python3','-m','venv','--system-site-packages',environment],capture=False,timeout=90)
                atomic_write(marker,'whisrs-ibus guided setup v1\n')
            support.run([environment/'bin/python','-m','pip','install',str(source)],capture=False,timeout=600)
            atomic_write(environment/'setup-source.json',json.dumps({'source':str(source),'revision':revision or 'source archive'})+'\n')
            state=read_state();launcher=Path.home()/'.local/bin/whisrs-ibus'
            destination=str(environment/'bin/whisrs-ibus')
            if not launcher.exists() and not launcher.is_symlink():
                launcher.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                launcher.symlink_to(destination);state['launcher']=destination;save_state(state)
                ui.say('Created command launcher: '+str(launcher))
            elif state['launcher'] and (not launcher.is_symlink() or os.readlink(launcher)!=destination):
                raise RuntimeError('Setup-owned command launcher was modified; preserved.')
            elif not state['launcher']:
                ui.say('Existing command launcher preserved. Use '+str(environment/'bin/whisrs-ibus')+' for this installation.')
        # No shell interpolation and no secret in argv. CLI setup works before
        # config exists; it runs from the installed package, not the source tree.
        ui.say('Starting '+('advanced' if advanced else 'guided')+' setup from '+str(source)+' (revision '+(revision or 'source archive')+').')
        return support.run([environment/'bin/python','-I','-m','whisrs_ibus','setup',*(['--advanced'] if advanced else [])],check=False,capture=False,timeout=None).returncode
    except (OSError,ValueError,RuntimeError) as error:
        ui.say('Setup: '+str(error));return 1
    except (EOFError,KeyboardInterrupt):ui.say('Setup cancelled.');return 1


def uninstall_setup(path,ui=None,*,source=None):
    ui=ui or Terminal();interactive()
    if os.geteuid()==0:raise RuntimeError('Run uninstall as the normal desktop user.')
    with support.setup_lock(),support.file_lock('management.lock'):
        state=read_state()
        unit=support.config_home()/'systemd/user/whisrs.service'
        if state['recorder_unit'] and (unit.is_symlink() or (unit.exists() and digest(unit.read_text())!=state['recorder_unit'])):
            raise RuntimeError('Setup-owned recorder unit was modified; preserved: '+str(unit))
        if state['recorder_unit'] and support.unit_info('whisrs.service').get('DropInPaths'):
            raise RuntimeError('Setup-owned recorder has custom drop-ins; preserved: '+str(unit)+'. Resolve them before cleanup.')
        ui.say('Remove companion files plus unchanged setup-owned recorder service and shortcuts. Preserve configurations, keys, backups and shared packages.')
        ui.say('Software directories are kept by default. The external source setup script offers their removal separately after services stop.')
        if not ui.yes('Proceed with setup cleanup'):
            ui.say('Cleanup cancelled; no integration resources were removed.')
            return {'cancelled':True}
        settings=None
        if (private_state_directory()/'installation.json').exists():
            settings=Settings.load(path);installation=Installation(path,settings)
            installation.uninstall(progress=ui.say)
        elif state['recorder_unit'] and support.unit_info('whisrs.service').get('ActiveState')=='active':
            raise RuntimeError('The recorder is active without a companion manifest. Finish dictation and stop that recorder before setup cleanup.')
        else:ui.say('Skipping companion files: no ownership manifest; unmanaged files are kept.')
        if state['recorder_unit']:
            if unit.exists():
                ui.say('Stopping and disabling setup-owned recorder service: whisrs.service')
                support.run(['systemctl','--user','disable','--now','whisrs.service'])
                ui.say('Stopped/disabled recorder service: whisrs.service')
                unit.unlink()
                ui.say('Removed file: '+str(unit))
            else:ui.say('Already absent: '+str(unit))
            state['recorder_unit']=None;save_state(state)
            support.run(['systemctl','--user','daemon-reload'])
        else:ui.say('Recorder service is not installer-owned; left unchanged: '+str(unit))
        state['shortcuts']=shortcuts.remove(state['shortcuts'],progress=ui.say);save_state(state)
        if state['uinput']:
            from .uinput_access import FILES
            if ui.yes('Also remove unchanged setup-owned uinput rules/module-load files using sudo (do not unload the module)'):
                for name in state['uinput']:ui.say('Requesting removal of optional prerequisite if unchanged: '+str(FILES[name][0]))
                try:removed=root_access('remove',state['uinput'])
                except (OSError,ValueError,RuntimeError):
                    ui.say('Optional prerequisite cleanup did not finish. Ownership is retained for retry; inspect the paths listed above.')
                    raise
                for name in state['uinput']:
                    ui.say(('Removed file: ' if name in removed else 'Already absent: ')+str(FILES[name][0]))
                state['uinput']=[]
            else:
                for name in state['uinput']:ui.say('Keeping optional prerequisite (removal declined): '+str(FILES[name][0]))
        else:ui.say('Optional uinput prerequisites: none owned by this installer; shared system files are kept.')
        if state['launcher']:
            launcher=Path.home()/'.local/bin/whisrs-ibus'
            if launcher.is_symlink() and os.readlink(launcher)==state['launcher']:
                launcher.unlink();state['launcher']=None
                ui.say('Removed launcher: '+str(launcher))
            elif not launcher.exists() and not launcher.is_symlink():
                state['launcher']=None
                ui.say('Already absent: '+str(launcher))
            else:ui.say('Keeping launcher (modified): '+str(launcher))
        else:ui.say('Command launcher: none owned by this installer; external launchers are kept.')
        save_state(state)
        ui.say('Updated cleanup ownership record: '+str(state_path()))
        from .software_cleanup import targets,remove_optional
        if source is not None:
            software=remove_optional(ui,path,source,state)
        else:
            software={kind:'kept' if target.exists() or target.is_symlink() else 'absent' for kind,target in targets().items()}
            if 'kept' in software.values():ui.say('Optional software is kept. To remove it, run ./setup.sh from an external source checkout and choose Uninstall; do not delete the running uninstaller environment.')
        kept=[Path(path),recorder_settings.path(),support.data_home()/'venv',support.data_home()/'upstream'/support.VERSION,private_state_directory()/'setup-backups',private_state_directory()/'live-test.json']
        if settings:kept.extend(Path(value) for value in (settings.binary,settings.api_key_file,settings.ca_file) if value)
        for target in dict.fromkeys(kept):
            if target.exists():ui.say('Kept user data/software: '+str(target))
        ui.say('Configurations, credentials, backups, existing recorders outside the installer download folder and shared Ubuntu packages are preserved; their contents are not displayed.')
        if any(value in {'refused','failed'} for value in software.values()):ui.say('Some optional software removals were refused or incomplete; review the messages above.')
        ui.say('Cleanup finished'+(' with retained owned items; review the Keeping messages above.' if state['shortcuts'] or state['uinput'] or state['launcher'] else '.'))
        return {'setup_removed':not state['shortcuts'] and not state['uinput'] and not state['launcher'],
                'retained_modified_shortcuts':bool(state['shortcuts']),'retained_uinput_files':bool(state['uinput']),
                'configuration_preserved':True,'software_cleanup':software}
