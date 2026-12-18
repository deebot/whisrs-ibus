"""Own only two namespaced GNOME custom bindings; preserve all other entries."""
import ast
import json
import re
import shlex
from .setup_support import run

SCHEMA='org.gnome.settings-daemon.plugins.media-keys'
PREFIX='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/whisrs-ibus-'
ACTIONS={'toggle':'<Super><Shift>w','cancel':'<Super><Shift>d'}
MODIFIERS={'super':'Super','win':'Super','windows':'Super','mod4':'Super',
           'ctrl':'Control','control':'Control','primary':'Control',
           'alt':'Alt','mod1':'Alt','shift':'Shift'}
KEYS={name.lower():name for name in ('Escape','Return','Tab','BackSpace','Delete','Insert',
      'Home','End','Page_Up','Page_Down','Up','Down','Left','Right','space','Pause','Print','Menu')}
KEYS.update(esc='Escape',enter='Return',pageup='Page_Up',pagedown='Page_Down')


def parse_binding(value):
    """Accept a small explicit set of modified GNOME accelerator keys."""
    if not isinstance(value,str):raise ValueError('Shortcut must be a key combination.')
    value=value.strip()
    if value.startswith('<'):
        match=re.fullmatch(r'((?:<[A-Za-z0-9]+>)+)([A-Za-z0-9_]+)',value)
        if not match:raise ValueError('Use keys such as Super+Shift+W or <Super><Shift>w.')
        modifiers=re.findall(r'<([^>]+)>',match[1]);key=match[2]
    else:
        *modifiers,key=value.split('+')
    try:mods={MODIFIERS[m.strip().lower()] for m in modifiers}
    except KeyError:raise ValueError('Supported modifiers: Super, Ctrl, Alt and Shift.') from None
    key=key.strip()
    if not mods.intersection({'Super','Control','Alt'}):
        raise ValueError('Include Super, Ctrl or Alt so ordinary typing is not captured.')
    if re.fullmatch('[A-Za-z0-9]',key):key=key.lower()
    elif re.fullmatch(r'(?i)F(?:[1-9]|1[0-9]|2[0-4])',key):key=key.upper()
    elif key.lower() in KEYS:key=KEYS[key.lower()]
    else:raise ValueError('Use a letter, digit, F1-F24 or a named key such as Escape, Return or space.')
    return ''.join('<'+m+'>' for m in ('Control','Alt','Super','Shift') if m in mods)+key


def bindings(selected=None):
    selected=ACTIONS if selected is None else selected
    if not isinstance(selected,dict) or set(selected)!=set(ACTIONS):
        raise ValueError('Provide both start/stop and cancel shortcuts.')
    normalized={action:parse_binding(value) for action,value in selected.items()}
    if accelerator(normalized['toggle'])==accelerator(normalized['cancel']):
        raise ValueError('Start/stop and cancel must use different keys.')
    return normalized


def display(value):
    normalized=parse_binding(value)
    key=re.sub(r'<[^>]+>','',normalized)
    return '+'.join(re.findall(r'<([^>]+)>',normalized)+[key.upper() if len(key)==1 else key])


def variant(text):
    if text.startswith('@as '):text=text[4:]
    return ast.literal_eval(text.strip())


def get(schema,key):return variant(run(['gsettings','get',schema,key]).stdout)
def put(schema,key,value):run(['gsettings','set',schema,key,json.dumps(value,ensure_ascii=False) if isinstance(value,str) else repr(value)])
def slot(path):return SCHEMA+'.custom-keybinding:'+path
def paths():return get(SCHEMA,'custom-keybindings')


def accelerator(value):
    aliases={'primary':'control','ctrl':'control','mod1':'alt','mod4':'super'}
    modifiers={aliases.get(x.lower(),x.lower()) for x in re.findall(r'<([^>]+)>',value)}
    key=re.sub(r'<[^>]+>','',value)
    if len(key)==1 and key.isupper():modifiers.add('shift')
    return frozenset(modifiers),key.lower()


def command_matches(command,binary,action):
    try:return shlex.split(command)==[str(binary),action]
    except ValueError:return False


def existing(binary):
    """List registered GNOME bindings for this controller, without adopting them."""
    found={action:[] for action in ACTIONS}
    for path in paths():
        command=get(slot(path),'command')
        for action in ACTIONS:
            if command_matches(command,binary,action):
                binding=get(slot(path),'binding')
                if binding:found[action].append({'path':path,'binding':binding})
    return found


def existing_label(binding):
    try:return display(binding)
    except ValueError:return json.dumps(binding,ensure_ascii=False)


def existing_conflicts(found):
    issues=[]
    reserved=list(builtin_bindings())
    for rows in found.values():
        for row in rows:
            for name,binding in reserved:
                if accelerator(row['binding'])==accelerator(binding):
                    issues.append(existing_label(row['binding'])+' is also reserved by '+name)
    if any(accelerator(a['binding'])==accelerator(b['binding'])
           for a in found['toggle'] for b in found['cancel']):
        issues.append('The same combination is registered for both start/stop and cancel.')
    return issues


def usable_existing(found):
    reserved={accelerator(value) for _,value in builtin_bindings()}
    overlap={accelerator(a['binding']) for a in found['toggle'] for b in found['cancel']
             if accelerator(a['binding'])==accelerator(b['binding'])}
    return {action:[row for row in rows if accelerator(row['binding']) not in reserved|overlap]
            for action,rows in found.items()}


def wanted(binary,selected=None):
    return {PREFIX+action+'/':{'name':'whisrs-ibus '+action,'command':shlex.join([str(binary),action]),'binding':binding}
            for action,binding in bindings(selected).items()}


def validate_owned(record):
    if not isinstance(record,dict) or not set(record)<=set(wanted('/unused')):
        raise RuntimeError('Invalid guided-setup shortcut ownership record.')
    for values in record.values():
        if not isinstance(values,dict) or set(values)!={'name','command','binding'} or not all(isinstance(v,str) for v in values.values()):
            raise RuntimeError('Invalid guided-setup shortcut values.')


def builtin_bindings():
    # Desktop-owned shortcuts are read only. Missing optional schemas are fine.
    for schema in ('org.gnome.desktop.wm.keybindings','org.gnome.mutter.keybindings',
                   'org.gnome.mutter.wayland.keybindings',SCHEMA):
        output=run(['gsettings','list-recursively',schema],check=False)
        if output.returncode:continue
        for line in output.stdout.splitlines():
            columns=line.split(None,2)
            if len(columns)!=3:continue
            try:values=variant(columns[2])
            except (ValueError,SyntaxError):continue
            if isinstance(values,str):values=[values]
            if isinstance(values,list):
                for value in values:
                    if isinstance(value,str) and value.startswith('<'):
                        yield columns[0]+'.'+columns[1],value


def inspect(binary,owned,selected=None):
    validate_owned(owned)
    current=paths();desired=wanted(binary,selected);issues=[];reused=[]
    reserved=list(builtin_bindings())
    for path,values in desired.items():
        for name,binding in reserved:
            if accelerator(binding)==accelerator(values['binding']):
                issues.append('GNOME shortcut '+name+' already uses '+display(values['binding'])+'. Choose different keys; existing settings were preserved.')
        existing={key:get(slot(path),key) for key in values}
        if any(existing.values()) and (path not in owned or existing!=owned[path]):
            issues.append('The whisrs-ibus shortcut slot already has unmanaged/modified settings.')
        for other in current:
            if other==path:continue
            binding=get(slot(other),'binding')
            if accelerator(binding)==accelerator(values['binding']):
                command=get(slot(other),'command')
                action=path.removeprefix(PREFIX).rstrip('/')
                if command_matches(command,binary,action) and path not in owned:reused.append(path)
                else:issues.append('Another GNOME custom shortcut uses '+values['binding']+'. Preserve it or free that binding manually.')
    return desired,set(reused),issues


def install(binary,owned,selected=None):
    desired,reused,issues=inspect(binary,owned,selected)
    if issues:raise RuntimeError('; '.join(issues))
    current=paths();registered=set(current);created={};before={}
    try:
        for path,values in desired.items():
            if path in reused:continue
            before[path]={key:get(slot(path),key) for key in values}
            created[path]=values
            for key,value in values.items():put(slot(path),key,value)
            if path not in current:current.append(path)
        put(SCHEMA,'custom-keybindings',current)
    except BaseException:
        # A partial write is rolled back only when every currently populated
        # value is one we were in the process of installing.
        for path,values in created.items():
            if all(get(slot(path),key) in (before[path][key],value) for key,value in values.items()):
                for key,value in before[path].items():put(slot(path),key,value)
        put(SCHEMA,'custom-keybindings',[p for p in paths() if p not in created or p in registered])
        raise
    return {**owned,**created}


def remove(owned,progress=None):
    progress=progress or (lambda message:None)
    validate_owned(owned);retained={}
    if not owned:progress('GNOME shortcuts: none owned by this installer; existing bindings are kept.')
    for path,values in owned.items():
        if any(get(slot(path),key)!=value for key,value in values.items()):
            progress('Keeping GNOME shortcut (modified): '+path)
            retained[path]=values;continue
        label=existing_label(values['binding'])+' ('+path.removeprefix(PREFIX).rstrip('/')+')'
        progress('Removing GNOME shortcut: '+label)
        put(SCHEMA,'custom-keybindings',[p for p in paths() if p!=path])
        for key in values:run(['gsettings','reset',slot(path),key])
        progress('Removed GNOME shortcut: '+label+'; settings path: '+path)
    return retained


def rollback(after,before):
    validate_owned(after);validate_owned(before)
    retained=remove({p:v for p,v in after.items() if p not in before})
    for path,old in before.items():
        if path not in after or old==after[path]:continue
        if any(get(slot(path),key)!=value for key,value in after[path].items()):
            retained[path]=after[path];continue
        for key,value in old.items():put(slot(path),key,value)
    return retained
