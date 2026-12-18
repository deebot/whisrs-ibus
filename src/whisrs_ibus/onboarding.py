"""Task-oriented guided setup; technical fields remain in --advanced mode."""
from dataclasses import replace
from pathlib import Path
import os
import shutil
from urllib.parse import urlsplit
from .config import Settings,private_state_directory
from . import setup_support as support,recorder_settings,setup_validation as validation


class Back(Exception):
    pass


def choice(ui,label,options,default):
    for key,text in options.items():ui.say('  '+key+'. '+text)
    while True:
        value=ui.ask(label,default)
        if value in options:return value
        ui.say('Choose one of: '+', '.join(options))


class SectionUI:
    """Keep valid answers in memory on a section retry; never cache secrets."""
    def __init__(self,ui):self.ui=ui;self.answers={}
    def say(self,value):self.ui.say(value)
    def yes(self,label,default=False):return self.ui.yes(label,default)
    def secret(self):return self.ui.secret()
    def ask(self,label,default=''):
        value=self.ui.ask(label,self.answers.get(label,default))
        if value.lower()=='back':raise Back()
        self.answers[label]=value
        return value


class ConnectionUI(SectionUI):
    def __init__(self,ui,location,old=None):
        super().__init__(ui);self.location=location;self.origin=None;self.old=old
    def ask(self,label,default=''):
        from .wizard import checked_input
        base_label=label.split(' [example:',1)[0]
        if base_label=='Lemonade HTTP loopback origin (local server or existing tunnel)':
            default=self.old.base if self.old and self.old.connection=='direct' else (
                'http://127.0.0.1:13305' if self.location=='1' else 'http://127.0.0.1:13306')
            self.origin=super().ask('Lemonade address',default).rstrip('/')
            return self.origin
        if base_label=='Lemonade realtime loopback URL':
            # Derived from the validated origin; advanced setup permits overrides.
            return self.origin.replace('http:','ws:',1)+'/v1/realtime'
        if base_label=='LiteLLM WSS URL, ending /v1/realtime':
            def parse(value):
                url=urlsplit(value)
                if url.scheme not in {'http','https'} or not url.hostname or url.username or url.password or url.path.rstrip('/') or url.query or url.fragment:
                    raise ValueError('Enter an HTTP(S) server origin without credentials or an API path.')
                if url.scheme=='http' and url.hostname!='127.0.0.1':raise ValueError('Use HTTPS for a gateway outside workstation loopback.')
                return value.rstrip('/')
            old_origin=self.old.speech_connection().origin if self.old and self.old.connection=='gateway' else ''
            origin=checked_input(self,'Gateway address',old_origin,parse,example='https://gateway.example:13443')
            return origin.replace('https:','wss:',1).replace('http:','ws:',1)+'/v1/realtime'
        if base_label=='Actual Lemonade speech model ID':
            if self.old:default=self.old.model
            label='Speech model (listed number or exact ID)' if self.location!='3' else 'Backend speech model ID (provided by gateway operator)'
        elif base_label=='Authorized LiteLLM speech alias':
            label='Gateway speech alias (provided by gateway operator)'
            if self.old and self.old.gateway_model:default=self.old.gateway_model
        elif base_label=='Trusted CA certificate path, blank for system trust' and self.old and self.old.ca_file:
            default=self.old.ca_file
        return super().ask(label,default)


def select_recorder(ui,old=None):
    from .wizard import private_file
    candidates=[old.binary if old else None,shutil.which('whisrs'),str(Path.home()/'.local/bin/whisrs'),
                str(support.data_home()/'upstream'/support.VERSION/'whisrs')]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and support.version_ok(candidate) and Path(candidate).with_name('whisrsd').is_file() and os.access(Path(candidate).with_name('whisrsd'),os.X_OK):
            ui.say('Recorder: reuse detected whisrs 0.2.4 at '+candidate)
            return str(private_file(candidate)),False
    binary=str(support.data_home()/'upstream'/support.VERSION/'whisrs')
    ui.say('Recorder: download and verify whisrs 0.2.4 after Apply (about 19 MB; no model weights).')
    return binary,True


def connection_section(ui,path,binary,port,old=None):
    from .wizard import connection_inputs
    ui.say('Connection: a running Lemonade speech server/model is required. Type back inside a section to return without saving it.')
    location=choice(ui,'Where does the speech connection run?',{
        '1':'Lemonade on this computer',
        '2':'Lemonade on another computer through an existing SSH tunnel',
        '3':'LiteLLM gateway connected to Lemonade'},
        '3' if old and old.connection=='gateway' else '2' if old and old.base and ':13306' in old.base else '1')
    if location=='2':
        ui.say('Start the SSH tunnel in another terminal first. Setup checks it but does not create SSH accounts or tunnels.')
        ui.say('Example command structure: ssh -N -L LOCAL_PORT:127.0.0.1:LEMONADE_PORT USER@SERVER')
    if location=='3':ui.say('Have the gateway speech alias, dedicated key file and trusted CA file ready. The gateway must already route to Lemonade speech.')
    result=connection_inputs(ConnectionUI(ui,location,old),path,binary,'gateway' if location=='3' else 'direct',port)
    ui.say('Realtime URL was derived automatically. Use ./setup.sh --advanced for a different realtime path or adapter port.')
    return result


def collect(ui,path):
    from . import wizard
    path=Path(path).expanduser().absolute()
    if path.is_symlink():raise ValueError('Configuration is a symlink; preserved. Use its owner-managed procedure.')
    previous=None;original=None
    if path.exists():
        original=path.read_text()
        ui.say('Stage 2/5: existing installation detected. Configuration file: '+str(path))
        try:previous=Settings.load(path)
        except ValueError:ui.say('Saved adapter settings are invalid. Reconfiguration will back up the original file.')
        if previous:wizard.show_existing_config(ui,previous)
        mode=choice(ui,'What would you like to do?',{
            '1':'Keep saved settings and update the integration',
            '2':'Change selected settings',
            '3':'Check the current setup without changing it',
            '4':'Cancel without changing dictation settings'},'1' if previous else '2')
        if mode=='4':
            ui.say('Setup cancelled; dictation settings are unchanged. Previously approved tools/environment remain installed.')
            return {'cancelled':True,'installed':False}
        if mode=='3':
            if not previous:raise ValueError('No valid settings to check. Choose Change selected settings to repair them.')
            from .doctor import inspect
            result=inspect(previous,upstream=True)
            ui.say('Installed: '+str((private_state_directory()/'installation.json').exists()))
            ui.say('Server/desktop checks: '+('passed' if result['ready'] else 'need attention'))
            ui.say('Live dictation: not tested by this check.')
            return {'action':'checked','ready':result['ready']}
    else:
        ui.say('Stage 2/5: first installation. We will guide connection, microphone and GNOME controls.')
        mode='new'
    binary,download=select_recorder(ui,previous)
    values=wizard.to_values(previous) if previous else {}
    if values:values['whisrs_binary']=binary
    key=None;ca=None;before=None;microphone='default';edit=None;selected=None;microphone_selected=False
    if previous and mode=='1':
        ok,_=wizard.checked_server(ui,lambda:validation.check_existing(previous))
        if ok:
            ui.say('Saved settings kept. Calibration and existing GNOME shortcuts are unchanged. Language remains server-controlled.')
            unchanged=values==wizard.to_values(previous)
            return wizard.Plan(path,values,download_recorder=download,replace_config=not unchanged,
                               reuse_config=unchanged,config_before=original)
        mode='2'
    if not previous:
        # A first-time connection can be restarted without discarding the
        # already prepared environment or touching any integration files.
        step=0
        while step<4:
            try:
                if step==0:
                    port=next((p for p in range(13308,13319) if _available(p)),None)
                    if port is None:raise ValueError('No default adapter port is available. Use --advanced to select another port.')
                    values,key,ca=connection_section(ui,path,binary,port)
                elif step==1:
                    before,microphone,edit,changed=wizard.microphone_choice(SectionUI(ui),microphone if microphone_selected else None)
                    microphone_selected=True
                elif step==2:
                    threshold=wizard.calibration_choice(SectionUI(ui),wizard.settings_from(values))
                    values.pop('vad_threshold',None)
                    if threshold is not None:values['vad_threshold']=threshold
                elif step==3:selected=wizard.shortcut_choice(SectionUI(ui),binary)
                step+=1
            except Back:
                step=max(0,step-1)
                ui.say('Back to the previous section. No settings have been applied.')
    else:
        while True:
            section=choice(ui,'Edit settings',{
                '1':'Connection and speech model','2':'Microphone','3':'Pause/VAD calibration',
                '4':'GNOME shortcuts','5':'Review and apply','6':'Cancel without changing settings'},'5')
            if section=='6':
                ui.say('Setup cancelled; dictation settings are unchanged. Previously approved tools/environment remain installed.')
                return {'cancelled':True,'installed':False}
            if section=='5':break
            try:
                if section=='1':
                    changed_values,new_key,new_ca=connection_section(ui,path,binary,values['listen_port'],wizard.settings_from(values))
                    if 'vad_threshold' in values:changed_values['vad_threshold']=values['vad_threshold']
                    values,key,ca=changed_values,new_key,new_ca
                elif section=='2':
                    before,microphone,edit,changed=wizard.microphone_choice(SectionUI(ui),microphone if before is not None else None)
                    if changed:
                        values.pop('vad_threshold',None)
                        ui.say('Microphone changed: previous VAD calibration is not reused. You can set calibration in section 3 or test it after activation.')
                elif section=='3':
                    threshold=wizard.calibration_choice(SectionUI(ui),wizard.settings_from(values))
                    values.pop('vad_threshold',None)
                    if threshold is not None:values['vad_threshold']=threshold
                elif section=='4':selected=wizard.shortcut_choice(ui,binary)
            except Back:ui.say('Returned to settings menu; this section was not saved.')
    unchanged=previous is not None and values==wizard.to_values(previous)
    return wizard.Plan(path,values,download,key,ca,original is not None and not unchanged,
        selected is not None,microphone,reuse_config=unchanged,shortcut_keys=selected,
        recorder_before=before,recorder_edit=edit,config_before=original)


def _available(port):
    try:validation.available_port(str(port));return True
    except ValueError:return False
