"""Validated user configuration; no infrastructure inventory or credentials."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit, parse_qs, urlencode


def config_path():
    if os.environ.get('WHISRS_IBUS_CONFIG'):
        return Path(os.environ['WHISRS_IBUS_CONFIG']).expanduser()
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'whisrs-ibus/config.toml'


def private_state_directory():
    return Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'whisrs-ibus'


def loopback_url(value, scheme):
    try:
        url = urlsplit(value)
        port = url.port
    except (ValueError, TypeError):
        raise ValueError('Invalid local API URL') from None
    if (url.scheme != scheme or url.hostname != '127.0.0.1' or url.username
            or url.password or url.fragment or not port or not 1024 < port < 65536):
        raise ValueError('API URLs must use '+scheme+' on 127.0.0.1, an unprivileged port and no credentials')
    return value.rstrip('/')


@dataclass(frozen=True)
class Settings:
    port: int
    base: str
    upstream: str
    model: str
    binary: str
    engine_name: str = 'whisrs-ibus-speech'
    manage_model_load: bool = False

    @classmethod
    def load(cls, path=None):
        with Path(path or config_path()).expanduser().open('rb') as stream:
            document = tomllib.load(stream)
        if set(document) != {'adapter'}:
            raise ValueError('Configuration must contain only an [adapter] table')
        values = document['adapter']
        allowed = {'listen_port','lemonade_url','upstream_url','model','whisrs_binary','engine_name','manage_model_load'}
        if not isinstance(values, dict) or set(values)-allowed:
            raise ValueError('Unknown adapter configuration key')
        port = values.get('listen_port', 13308)
        if type(port) is not int or not 1024 < port < 65536:
            raise ValueError('listen_port must be an unprivileged TCP port')
        base = loopback_url(values.get('lemonade_url'), 'http')
        upstream = loopback_url(values.get('upstream_url'), 'ws')
        if urlsplit(base).query or urlsplit(base).path:
            raise ValueError('lemonade_url must be the API origin, without a path or query')
        if urlsplit(upstream).path != '/v1/realtime':
            raise ValueError('upstream_url must use /v1/realtime')
        if port in {urlsplit(base).port, urlsplit(upstream).port}:
            raise ValueError('The adapter must listen on a separate port from the speech server')
        model = values.get('model')
        if not isinstance(model, str) or not model.strip() or any(ord(c)<32 for c in model):
            raise ValueError('model must name an already-downloaded transcription model')
        query=parse_qs(urlsplit(upstream).query,keep_blank_values=True)
        if set(query)-{'model'} or ('model' in query and query['model'] != [model.strip()]):
            raise ValueError('upstream_url may contain only the matching model query parameter')
        upstream=urlsplit(upstream)._replace(query=urlencode({'model':model.strip()})).geturl()
        binary = values.get('whisrs_binary')
        if not isinstance(binary, str):
            raise ValueError('whisrs_binary must be an absolute executable path')
        binary = str(Path(binary).expanduser())
        if not Path(binary).is_absolute() or any(c in binary for c in '\n\r\x00'):
            raise ValueError('whisrs_binary must be an absolute executable path')
        engine = values.get('engine_name', 'whisrs-ibus-speech')
        if not isinstance(engine, str) or not re.fullmatch(r'whisrs-ibus-[a-z0-9-]{1,60}', engine):
            raise ValueError('engine_name must start with whisrs-ibus- and contain lowercase letters, digits or hyphens')
        manage = values.get('manage_model_load', False)
        if type(manage) is not bool:
            raise ValueError('manage_model_load must be true or false')
        return cls(port, base, upstream, model.strip(), binary, engine, manage)
