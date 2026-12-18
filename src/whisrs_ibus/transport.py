"""Optional authenticated transport for the Lemonade snapshot ASR dialect.

Connection choice is separate from recognition semantics. Only the tested
Lemonade snapshot dialect is enabled; generic append-only/batch providers are
not inferred from OpenAI-like event names. No network or desktop work on import.
"""
import json
from array import array
import base64
import math
import os
from pathlib import Path
import ssl
import stat
import urllib.request
from urllib.parse import parse_qs, urlencode, urlsplit


class AudioLevels:
    """Aggregate levels only; never retain samples, base64 audio or transcripts."""
    def __init__(self, threshold=0.01):
        self.threshold = threshold
        self.samples = 0
        self.minimum = 1.0
        self.maximum = 0.0
        self.quiet_samples = 0
        self.longest_quiet = 0

    def observe(self, encoded):
        raw = base64.b64decode(encoded,validate=True)
        if len(raw) % 2:
            raise RuntimeError('invalid_pcm_audio')
        values = array('h',raw)
        if not values:
            return
        rms = math.sqrt(sum(x*x for x in values)/len(values))/32768
        self.samples += len(values)
        self.minimum = min(self.minimum,rms)
        self.maximum = max(self.maximum,rms)
        self.quiet_samples = self.quiet_samples+len(values) if rms < self.threshold else 0
        self.longest_quiet = max(self.longest_quiet,self.quiet_samples)

    def summary(self):
        return {'seconds':round(self.samples/16000,1),'rms_min':round(self.minimum if self.samples else 0,5),
                'rms_max':round(self.maximum,5),'longest_quiet_ms':round(self.longest_quiet/16),
                'quiet_threshold':self.threshold}


class SpeechConnection:
    def __init__(self, *, connection='direct', protocol='lemonade', upstream,
                 model, base=None, gateway_model=None, api_key_file=None, ca_file=None,
                 vad_threshold=None):
        if connection not in {'direct', 'gateway'} or protocol != 'lemonade':
            raise ValueError('Only direct/gateway connections with the Lemonade snapshot protocol are supported.')
        self.connection, self.protocol, self.model, self.base = connection, protocol, model, base
        if vad_threshold is not None and (type(vad_threshold) not in {int,float}
                or not math.isfinite(vad_threshold) or not 0 < vad_threshold < 1):
            raise ValueError('Lemonade VAD threshold must be a finite energy level between 0 and 1.')
        self.vad_threshold = vad_threshold
        self.alias = gateway_model if connection == 'gateway' else model
        if not isinstance(self.alias, str) or not self.alias.strip() or any(ord(c)<32 for c in self.alias):
            raise ValueError('An explicit model or gateway alias is required.')
        self.api_key_file = Path(api_key_file).expanduser() if api_key_file else None
        self.ca_file = str(Path(ca_file).expanduser()) if ca_file else None
        p = urlsplit(upstream)
        try:
            port = p.port
        except ValueError:
            raise ValueError('Invalid speech upstream port.') from None
        if p.username or p.password or p.fragment or p.path != '/v1/realtime' or not p.hostname:
            raise ValueError('Speech upstream must be a credential-free /v1/realtime URL.')
        query = parse_qs(p.query, keep_blank_values=True)
        allowed = {'model'} if connection == 'direct' else {'model', 'intent'}
        if set(query)-allowed or ('model' in query and query['model'] != [self.alias]):
            raise ValueError('Unexpected query or conflicting speech model.')
        if connection == 'direct':
            b = urlsplit(base or '')
            if (p.scheme != 'ws' or p.hostname != '127.0.0.1' or not port or port <= 1024
                    or b.scheme != 'http' or b.hostname != '127.0.0.1' or not b.port
                    or b.path or b.query or b.username or b.password or b.fragment
                    or self.api_key_file or self.ca_file or gateway_model):
                raise ValueError('Direct mode uses the existing unauthenticated loopback Lemonade tunnel.')
        else:
            if (p.scheme not in {'ws','wss'} or (p.scheme == 'ws' and p.hostname != '127.0.0.1')
                    or not self.api_key_file or (query.get('intent', ['transcription']) != ['transcription'])):
                raise ValueError('Gateway mode requires WSS (or loopback WS), a private key file and transcription intent.')
            query['intent'] = ['transcription']
        query['model'] = [self.alias]
        self.upstream = p._replace(query=urlencode({k:v[0] for k,v in query.items()})).geturl()
        self.origin = p._replace(path='',query='').geturl().replace('wss://','https://',1).replace('ws://','http://',1)

    @classmethod
    def from_options(cls, options):
        return cls(**{k:getattr(options,k,None) for k in ('connection','protocol','upstream','model','base',
                                                         'gateway_model','api_key_file','ca_file','vad_threshold')})

    def headers(self):
        if self.connection == 'direct':
            return {}
        try:
            fd = os.open(self.api_key_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd) as stream:
                s = os.fstat(stream.fileno())
                if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077 or s.st_size > 512:
                    raise ValueError('private_file_required')
                key = stream.read().strip()
            if not key.startswith('sk-') or any(c.isspace() or ord(c)<33 or ord(c)>126 for c in key):
                raise ValueError('invalid_key')
        except (OSError,ValueError):
            raise RuntimeError('gateway_credential_unavailable') from None
        return {'Authorization':'Bearer '+key}

    def ssl_context(self):
        return ssl.create_default_context(cafile=self.ca_file) if self.upstream.startswith('wss://') else None

    def connect_options(self):
        headers = self.headers()
        if self.connection == 'gateway' and self.protocol == 'lemonade':
            # LiteLLM otherwise translates flat session.turn_detection into GA
            # audio.input.turn_detection, which Lemonade does not consume.
            # This selects a wire dialect, not a provider or inference model.
            headers['OpenAI-Beta'] = 'realtime=v1'
        result = {'additional_headers':headers, 'proxy':None, 'compression':None,
                  'max_size':2**20, 'max_queue':16, 'open_timeout':10, 'close_timeout':1}
        if self.upstream.startswith('wss://'):
            result['ssl'] = self.ssl_context()
        return result

    def open(self):
        from websockets.asyncio.client import connect
        class NoRedirectConnect(connect):
            def process_redirect(self, exc):
                return RuntimeError('gateway_redirect_refused')
        return NoRedirectConnect(self.upstream, **self.connect_options())

    def check_gateway(self):
        """Catalog authorization only; it is not proof the backend model is loaded."""
        handlers = [urllib.request.ProxyHandler({}), urllib.request.HTTPRedirectHandler()]
        # A redirect must never forward an API credential to another destination.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                raise RuntimeError('gateway_redirect_refused')
        handlers[1] = NoRedirect()
        if self.origin.startswith('https://'):
            handlers.append(urllib.request.HTTPSHandler(context=self.ssl_context()))
        request = urllib.request.Request(self.origin+'/v1/models', headers=self.headers())
        try:
            with urllib.request.build_opener(*handlers).open(request,timeout=10) as response:
                rows = json.load(response).get('data',[])
        except Exception:
            raise RuntimeError('gateway_authorization_or_catalog_failed') from None
        if self.alias not in {row.get('id') for row in rows}:
            raise RuntimeError('gateway_model_not_authorized')

    def prepare(self, ensure_loaded):
        if self.connection == 'direct':
            ensure_loaded(self.base, self.model)
        else:
            self.check_gateway()

    def session_update(self):
        # Keep the tested 16 kHz PCM16 Lemonade dialect through either transport.
        # The gateway pins this top-level model to the authorized deployment.
        vad = {'type':'server_vad'}
        if self.vad_threshold is not None:
            vad.update(threshold=self.vad_threshold,silence_duration_ms=800)
        return {'type':'session.update','session':{'model':self.model,'turn_detection':vad}}


def recognition_event(event):
    """Normalize snapshot/final events without committing uncertain deltas."""
    kind = event.get('type')
    prefix = 'conversation.item.input_audio_transcription.'
    if kind == prefix+'delta':
        return 'draft', event.get('delta',''), event.get('item_id')
    if kind == prefix+'completed':
        return 'final', event.get('transcript',''), event.get('item_id')
    if kind == 'error':
        raise RuntimeError('recognition_failed')
    return 'control', None, None
