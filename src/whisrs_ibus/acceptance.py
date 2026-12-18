"""Opt-in human acceptance and bounded microphone calibration; no stored audio."""
from array import array
from datetime import datetime,timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import tomllib
from .config import Settings,private_state_directory
from .installation import atomic_write,Installation
from . import recorder_settings,setup_support as support,shortcuts


def rms_windows(raw):
    values=array('h');values.frombytes(raw[:len(raw)//2*2])
    return [math.sqrt(sum(v*v for v in values[i:i+4000])/len(values[i:i+4000]))/32768
            for i in range(0,len(values),4000) if len(values[i:i+4000])>=2000]


def capture_levels(device,seconds):
    executable=shutil.which('parec')
    if not executable:raise RuntimeError('Microphone measurement requires parec (Ubuntu package pulseaudio-utils). Use manual calibration or install it and rerun test.')
    command=[executable,'--raw','--format=s16le','--rate=16000','--channels=1']
    if device!='default':command+=['--device='+device]
    process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        try:
            raw,_=process.communicate(timeout=seconds)
            if process.returncode:raise RuntimeError('Microphone capture failed. Check the selected input and sound server.')
        except subprocess.TimeoutExpired:
            process.terminate()
            try:raw,_=process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill();raw,_=process.communicate(timeout=2)
        if len(raw)>1024*1024:raise RuntimeError('Microphone measurement exceeded its bounded sample size.')
        levels=rms_windows(raw)
        if len(levels)<4:raise RuntimeError('Too little microphone audio arrived to calibrate. Check the selected input.')
        return levels
    finally:
        if process.poll() is None:
            process.kill();process.communicate(timeout=2)


def suggestion(quiet,speech):
    quiet=sorted(quiet);speech=sorted(speech)
    if not quiet or not speech:return None
    noise=quiet[min(len(quiet)-1,int(.95*len(quiet)))];voice=speech[len(speech)//2]
    candidate=max(.001,noise*1.5)
    if voice<=noise*2 or candidate>=voice*.8 or not 0<candidate<1:return None
    return round(candidate,5)


def calibrate(ui,path):
    if not ui.yes('Measure microphone noise for 3 seconds and speech for 5 seconds (audio stays in memory)',False):return False
    settings=Settings.load(path)
    Installation(path,settings).idle(allow_stopped=True)
    _,device=recorder_settings.read()
    ui.ask('Stay quiet and avoid desk taps. Press Enter to begin the 3-second noise measurement')
    quiet=capture_levels(device,3)
    ui.ask('Press Enter, then speak normally for 5 seconds')
    speech=capture_levels(device,5)
    threshold=suggestion(quiet,speech)
    ui.say('Measurement complete. No audio or transcript was saved.')
    if threshold is None:
        ui.say('Noise and speech were not clearly separated. Check microphone selection/gain or background noise; no calibration was changed.')
        return False
    ui.say('Suggested VAD threshold: '+str(threshold)+'; this is a microphone-noise heuristic and needs a live pause test.')
    if not ui.yes('Save this threshold with a private backup and restart the idle owned adapter',False):return False
    with support.file_lock('management.lock'):
        settings=Settings.load(path);installation=Installation(path,settings)
        installation.idle(allow_stopped=True)
        active=support.unit_info('whisrs-ibus.service').get('ActiveState')=='active'
        if active and not support.owned_adapter_active(path):raise RuntimeError('The active adapter could not be verified as owned and idle; no settings changed.')
        text=Path(path).read_text();before=tomllib.loads(text)
        if re.search(r'(?m)^\s*vad_threshold\s*=',text):
            updated=re.sub(r'(?m)^\s*vad_threshold\s*=.*$','vad_threshold = '+str(threshold),text)
        else:updated=text.rstrip()+'\nvad_threshold = '+str(threshold)+'\n'
        expected={'adapter':{**before['adapter'],'vad_threshold':threshold}}
        if tomllib.loads(updated)!=expected:raise RuntimeError('Could not safely update the VAD setting; original configuration preserved.')
        changes=support.FileChanges()
        changes.write(path,updated,replace=True)
        try:
            if active:
                support.run(['systemctl','--user','restart','whisrs-ibus.service'])
                installation.ready()
        except BaseException:
            changes.rollback()
            if active:support.run(['systemctl','--user','restart','whisrs-ibus.service'],check=False)
            raise
    ui.say('Calibration saved. Test a spoken sentence and a quiet pause; ordinary typing still cancels an uncommitted draft.')
    return True


def metadata(since):
    result={'final_phrases':0,'session_ended':False,'longest_quiet_ms':None}
    try:
        output=support.run(['journalctl','--user','-u','whisrs-ibus.service','--since','@'+str(int(since)),
                            '--no-pager','-o','cat','-n','250'],check=False).stdout
    except RuntimeError:return result
    result['final_phrases']=len(re.findall(r'Final phrase delivered; characters=\d+',output))
    result['session_ended']='Session ended:' in output
    values=re.findall(r"'longest_quiet_ms':\s*(\d+)",output)
    if values:result['longest_quiet_ms']=max(map(int,values))
    return result


def offer(ui,path):
    from .wizard import Terminal,interactive
    from .onboarding import choice
    ui=ui or Terminal();interactive()
    if os.geteuid()==0:raise ValueError('Run the dictation test as your normal desktop user.')
    settings=Settings.load(path)
    ui.say('Stage 5/5: installed/server checks are separate from live dictation acceptance.')
    if not ui.yes('Run an optional guided live dictation test now (you control microphone start/stop)',False):
        ui.say('Live dictation: not tested. Run whisrs-ibus test later; no microphone was started.')
        return {'live_test':'not_run'}
    if not support.owned_adapter_active(path):
        ui.say('The owned adapter is not active and idle. Finish any recording or enable the companion, then run test again. No microphone was started.')
        return {'live_test':'not_run','reason':'adapter_not_idle_and_owned'}
    report={'live_test':'not_run'}
    while True:
        action=choice(ui,'Live test',{'1':'Try dictation with the current settings',
                                      '2':'Measure microphone noise and propose calibration',
                                      '3':'Finish without another test'},'1' if report['live_test']=='not_run' else '3')
        if action=='3':return report
        if action=='2':
            try:calibrate(ui,path)
            except (OSError,ValueError,RuntimeError) as error:ui.say('Calibration needs attention: '+str(error))
            continue
        settings=Settings.load(path)
        found=shortcuts.usable_existing(shortcuts.existing(settings.binary))
        ui.say('Open a new blank Text Editor or native VS Code document. Keep it focused during the test.')
        for action,label in [('toggle','Start/stop'),('cancel','Cancel')]:
            keys=', '.join(shortcuts.existing_label(row['binding']) for row in found[action])
            ui.say(label+': '+(keys or 'no usable GNOME shortcut; configure one before testing in another application'))
        if not found['toggle']:
            ui.say('Configure a GNOME Start/stop shortcut using setup, then rerun test. No microphone was started.')
            return report
        ui.say('Start with your shortcut, speak a sentence, pause quietly for 5 seconds, then Stop with the same shortcut.')
        ui.say('Do not press ordinary keys or tap the desk while waiting. The draft should become ordinary text during the pause.')
        ui.say('After Stop, keep the field focused until finalization finishes (up to 30 seconds if delayed), then return here.')
        since=time.time()
        ui.ask('Press Enter here only after finishing and stopping the test')
        answers={
            'draft':ui.yes('Did a revisable draft appear while speaking',False),
            'pause_final':ui.yes('Did the underline disappear during the quiet pause',False),
            'stop':ui.yes('Did Stop keep the final text and end recording',False)}
        observed=metadata(since)
        report={'live_test':'user_confirmed' if all(answers.values()) else 'needs_attention',
                'checked_at':datetime.now(timezone.utc).isoformat(),'connection':settings.connection,
                'user_checks':answers,'metadata':observed}
        atomic_write(private_state_directory()/'live-test.json',json.dumps(report,sort_keys=True)+'\n')
        ui.say('Live dictation: '+report['live_test'].replace('_',' ')+'. Final events observed: '+str(observed['final_phrases']))
        if not observed['final_phrases']:ui.say('No final event was observed in the available logs; server recognition is not independently verified by this test report.')
        if not answers['draft']:
            ui.say('No draft appeared: check microphone selection and server/model availability before changing VAD. Endpoint access alone does not verify recognition.')
        elif not answers['pause_final']:
            ui.say('If drafts appear but do not finalize during silence, inspect microphone noise/VAD. Option 2 can propose calibration; server defaults are not universally suitable.')
        if report['live_test']=='user_confirmed':return report
