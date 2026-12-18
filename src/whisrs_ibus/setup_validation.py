"""Read-only setup probes for the supported Lemonade snapshot dialect.

No model loading, downloads, microphone capture or desktop changes. Keep
server-specific catalog semantics here rather than in the prompt machinery.
"""
import asyncio
import json
import socket
import ssl
import urllib.error
import urllib.request


class ValidationError(ValueError):
    pass


def available_port(value):
    try:port=int(value)
    except ValueError:raise ValidationError('Enter a port number.') from None
    if not 1024<port<65536:raise ValidationError('Choose a port between 1025 and 65535.')
    with socket.socket() as sock:
        try:sock.bind(('127.0.0.1',port))
        except OSError:raise ValidationError('That local port is already in use. Choose another port or stop its current listener.') from None
    return port


def read_json(url,headers=None,context=None):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            raise ValidationError('The endpoint redirected the request. Enter the final trusted server URL.')
    handlers=[urllib.request.ProxyHandler({}),NoRedirect()]
    if context is not None:handlers.append(urllib.request.HTTPSHandler(context=context))
    try:
        request=urllib.request.Request(url,headers=headers or {})
        with urllib.request.build_opener(*handlers).open(request,timeout=8) as response:
            body=response.read(2*1024*1024+1)
        if len(body)>2*1024*1024:raise ValidationError('Server response exceeds the setup catalog size limit.')
        document=json.loads(body)
        if not isinstance(document,dict):raise ValidationError('Server returned an unexpected catalog response.')
        return document
    except urllib.error.HTTPError as error:
        if error.code in {401,403}:raise ValidationError('Server rejected access. Check the dedicated key and its permissions.') from None
        if error.code==404:raise ValidationError('API endpoint was not found. Check the server address and API path.') from None
        raise ValidationError('Server returned HTTP '+str(error.code)+'. Check the server and try again.') from None
    except urllib.error.URLError as error:
        if isinstance(error.reason,ssl.SSLError):
            raise ValidationError('TLS certificate verification failed. Check the hostname and trusted CA file.') from None
        raise ValidationError('Cannot reach the server. Check its address, network and any required SSH tunnel.') from None
    except (TimeoutError,OSError,json.JSONDecodeError,UnicodeError):
        raise ValidationError('Server request failed or returned invalid JSON. Check the selected server and try again.') from None


def catalog(connection,*,key=None,context=None):
    if connection.connection=='gateway':
        headers={'Authorization':'Bearer '+key} if key else connection.headers()
        context=context or connection.ssl_context()
        document=read_json(connection.origin+'/v1/models',headers,context)
    else:document=read_json(connection.base+'/v1/models')
    rows=document.get('data')
    if not isinstance(rows,list) or not all(isinstance(row,dict) and isinstance(row.get('id'),str) and row['id'].strip()
            and not any(ord(c)<32 for c in row['id']) for row in rows):
        raise ValidationError('Server catalog does not contain a valid model list.')
    if not rows:raise ValidationError('The server returned no accessible models. Configure a speech model/alias on the server, then retry.')
    if connection.connection=='gateway' and connection.alias not in {row['id'] for row in rows}:
        raise ValidationError('The chosen LiteLLM alias is not authorized by this key. Check the alias and gateway configuration.')
    return rows


def choose_model(value,rows):
    model=next((row for row in rows if row['id']==value),None)
    if model is None:raise ValidationError('That model ID is absent from the Lemonade catalog. Choose an exact ID from the list.')
    if model.get('downloaded') is False:
        raise ValidationError('That model is listed but not downloaded. Download it in Lemonade first, or select a downloaded model.')
    return value


def direct_ready(connection,rows,manage_model_load):
    health=read_json(connection.base+'/v1/health')
    loaded=health.get('all_models_loaded',[])
    if not isinstance(loaded,list):raise ValidationError('Lemonade health response has an unexpected model list.')
    if any(isinstance(row,dict) and row.get('model_name')==connection.model and row.get('loaded') is True for row in loaded):return
    model=next((row for row in rows if row['id']==connection.model),None)
    if manage_model_load and model and model.get('downloaded') is True:return
    raise ValidationError('The selected model is not loaded. Load it in Lemonade and retry, or change inputs to allow loading an already-downloaded model.')


def realtime(connection,*,key=None,context=None):
    """Verify the WS endpoint accepts an upgrade, then close without audio."""
    from websockets.asyncio.client import connect
    class NoRedirect(connect):
        def process_redirect(self,exc):return ValidationError('Realtime endpoint redirected. Enter its final trusted URL.')
    headers={}
    if connection.connection=='gateway':
        headers={'Authorization':'Bearer '+key} if key else connection.headers()
        headers['OpenAI-Beta']='realtime=v1'
    options=dict(additional_headers=headers,proxy=None,compression=None,max_size=1024*1024,
                 max_queue=1,open_timeout=8,close_timeout=1)
    if connection.upstream.startswith('wss://'):options['ssl']=context or connection.ssl_context()
    async def probe():
        async with NoRedirect(connection.upstream,**options):pass
    try:asyncio.run(probe())
    except Exception:
        # Never echo server bodies, URLs or headers from third-party exceptions.
        raise ValidationError('Realtime WebSocket check failed. Check the realtime URL, authorization and server availability.') from None


def check_existing(settings):
    connection=settings.speech_connection()
    rows=catalog(connection)
    if settings.connection=='direct':
        choose_model(settings.model,rows)
        direct_ready(connection,rows,settings.manage_model_load)
    realtime(connection)
