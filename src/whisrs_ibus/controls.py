"""Translate the selected recorder's GNOME bindings into input-guard actions."""
import re
from . import shortcuts


def compile_actions(found, resolve_key):
    masks={'shift':1,'control':4,'alt':8,'super':64}
    actions={};ambiguous=set()
    for action,rows in found.items():
        for row in rows:
            modifiers,key=shortcuts.accelerator(row['binding'])
            if not modifiers <= masks.keys():continue
            name=shortcuts.KEYS.get(key,key.upper() if re.fullmatch(r'f\d+',key) else key)
            code=resolve_key(name)
            if not code:continue
            index=(lower_key(code),sum(masks[m] for m in modifiers))
            value='stop' if action=='toggle' else 'cancel'
            if index in actions and actions[index]!=value:ambiguous.add(index)
            else:actions[index]=value
    return {key:value for key,value in actions.items() if key not in ambiguous}


def lower_key(code):
    return code+32 if ord('A')<=code<=ord('Z') else code


def load_actions(binary, resolve_key):
    return compile_actions(shortcuts.existing(binary),resolve_key)


def match(actions,keyval,state):
    # Ignore Lock/NumLock; normalize Super's XKB and IBus representations.
    modifiers=state & (1|4|8|64|(1<<26))
    if modifiers & (64|(1<<26)):modifiers=(modifiers & ~(64|(1<<26)))|64
    return actions.get((lower_key(keyval),modifiers),'typing')
