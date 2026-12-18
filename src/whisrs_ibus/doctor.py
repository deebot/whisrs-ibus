"""Read-only prerequisites; no websocket to the IME, model loading or recording."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import urllib.request
from .engine import native_environment


def inspect(settings, upstream=False):
    result = {
        'connection': settings.connection,
        'protocol': settings.protocol,
        'wayland_session': os.environ.get('XDG_SESSION_TYPE') == 'wayland',
        'gnome_session': 'gnome' in os.environ.get('XDG_CURRENT_DESKTOP', '').lower(),
        'whisrs_executable': Path(settings.binary).is_file() and os.access(settings.binary, os.X_OK),
        'virtual_keyboard_access': os.access('/dev/uinput',os.W_OK),
        'microphone_recorded': False,
        'text_inserted': False,
    }
    if result['whisrs_executable']:
        try:
            version = subprocess.run([settings.binary,'--version'],text=True,capture_output=True,timeout=6)
            result['tested_whisrs_version'] = version.returncode == 0 and bool(re.search(r'(?m)^0\.2\.4\s*$',version.stdout))
        except (OSError,subprocess.TimeoutExpired):result['tested_whisrs_version'] = False
    else:result['tested_whisrs_version'] = False
    code = "import gi; gi.require_version('IBus','1.0'); from gi.repository import IBus; IBus.init(); assert IBus.Bus().is_connected()"
    try:
        probe = subprocess.run([sys.executable,'-c',code], env=native_environment(), capture_output=True, timeout=6)
        result['native_ibus_ready'] = probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        result['native_ibus_ready'] = False
    gateway = settings.connection == 'gateway'
    if gateway:
        connection=settings.speech_connection()
        try:
            connection.headers()
            result['gateway_credential_ready']=True
        except (OSError,ValueError,RuntimeError):
            result['gateway_credential_ready']=False
        try:
            connection.ssl_context()
            result['gateway_trust_configured']=True
        except (OSError,ValueError):
            result['gateway_trust_configured']=False
        if upstream:
            try:
                connection.check_gateway()
                result['gateway_catalog_authorized']=True
            except (OSError,ValueError,RuntimeError):
                result['gateway_catalog_authorized']=False
            # A catalog response cannot prove the backend model is loaded or
            # that the operator installed any needed session-model policy.
            result['backend_readiness_verified']=False
    elif upstream:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(settings.base+'/v1/models', timeout=6) as response:
                rows = json.load(response).get('data', [])
            model=next((row for row in rows if row.get('id') == settings.model),None)
            result['model_in_catalog'] = model is not None
            with opener.open(settings.base+'/v1/health',timeout=6) as response:
                health=json.load(response)
            result['model_loaded']=any(row.get('model_name') == settings.model and row.get('loaded') for row in health.get('all_models_loaded',[]))
            result['model_ready_for_session']=bool(result['model_loaded'] or (settings.manage_model_load and model and model.get('downloaded') is True))
        except (OSError, ValueError):
            result['model_in_catalog'] = False
            result['model_ready_for_session'] = False
    checks = ['wayland_session','gnome_session','whisrs_executable','native_ibus_ready','tested_whisrs_version','virtual_keyboard_access']
    if gateway:
        checks.extend(['gateway_credential_ready','gateway_trust_configured'])
        if upstream:checks.append('gateway_catalog_authorized')
    elif upstream:checks.extend(['model_in_catalog','model_ready_for_session'])
    result['ready'] = all(result[key] for key in checks)
    return result
