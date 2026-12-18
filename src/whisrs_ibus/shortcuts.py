"""Own only two namespaced GNOME custom bindings; preserve all other entries."""
import ast
import json
import re
import shlex
from .setup_support import run

SCHEMA='org.gnome.settings-daemon.plugins.media-keys'
PREFIX='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/whisrs-ibus-'
ACTIONS={'toggle':'<Super><Shift>w','cancel':'<Super><Shift>Escape'}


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


def wanted(binary):
    return {PREFIX+action+'/':{'name':'whisrs-ibus '+action,'command':shlex.join([str(binary),action]),'binding':binding}
            for action,binding in ACTIONS.items()}


def validate_owned(record):
    if not isinstance(record,dict) or not set(record)<=set(wanted('/unused')):
        raise RuntimeError('Invalid guided-setup shortcut ownership record.')
    for values in record.values():
        if not isinstance(values,dict) or set(values)!={'name','command','binding'} or not all(isinstance(v,str) for v in values.values()):
            raise RuntimeError('Invalid guided-setup shortcut values.')


def inspect(binary,owned):
    validate_owned(owned)
    current=paths();desired=wanted(binary);issues=[];reused=[]
    for path,values in desired.items():
        existing={key:get(slot(path),key) for key in values}
        if any(existing.values()) and (path not in owned or existing!=owned[path]):
            issues.append('The whisrs-ibus shortcut slot already has unmanaged/modified settings.')
        for other in current:
            if other==path:continue
            binding=get(slot(other),'binding')
            if accelerator(binding)==accelerator(values['binding']):
                command=get(slot(other),'command')
                if command==values['command'] and path not in owned:reused.append(path)
                else:issues.append('Another GNOME custom shortcut uses '+values['binding']+'. Preserve it or free that binding manually.')
    return desired,set(reused),issues


def install(binary,owned):
    desired,reused,issues=inspect(binary,owned)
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


def remove(owned):
    validate_owned(owned);retained={}
    for path,values in owned.items():
        if any(get(slot(path),key)!=value for key,value in values.items()):
            retained[path]=values;continue
        put(SCHEMA,'custom-keybindings',[p for p in paths() if p!=path])
        for key in values:run(['gsettings','reset',slot(path),key])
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
