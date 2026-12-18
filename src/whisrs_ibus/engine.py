#!/usr/bin/env python3
"""Wayland dictation through native IBus composition; whisrs supplies audio.

No GTK import: the input method and client application have separate lifetimes.
Only final ASR phrases are committed. Interim corrections replace pre-edit text.
"""
import asyncio
import concurrent.futures
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urlsplit

NAME = 'whisrs-ibus-speech'
# Also recognize the initial enhancement's legacy engine during migration.
# IBus can select another registered dynamic speech engine when a probe exits.
SPEECH_PREFIXES = {'whisrs-ibus-', 'engineering-speech'}
PREFIX = 'conversation.item.input_audio_transcription.'
LOG = logging.getLogger('whisrs_ibus.engine')


def native_environment():
    keys = ['HOME','USER','LOGNAME','LANG','LC_ALL','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS',
            'WAYLAND_DISPLAY','DISPLAY','XAUTHORITY','XDG_SESSION_TYPE','XDG_CURRENT_DESKTOP',
            'XDG_CONFIG_HOME','XDG_STATE_HOME','XDG_DATA_HOME','WHISRS_IBUS_CONFIG']
    env = {key:os.environ[key] for key in keys if key in os.environ}
    env.update(PATH='/usr/local/bin:/usr/bin:/bin', XDG_DATA_DIRS='/usr/local/share:/usr/share:/var/lib/snapd/desktop',
               WHISRS_IBUS_NATIVE='1')
    return env


from .composition import Composition
from .transport import AudioLevels, recognition_event
from . import controls


def key_action(keyval, state, actions=None):
    """Classify input without retaining or logging typed characters."""
    if state & (1 << 30):
        return 'release'
    # XKB includes Meta/Hyper and ISO level/group modifiers as well as Super.
    modifiers = set(range(0xffe1,0xffef)) | {0xfe03,0xfe06,0xfe07,0xfe08,0xfe09,0xfe0a,0xfe0b,0xfe0c,0xfe0d,0xfe0e,0xfe0f,0xfe11}
    if keyval in modifiers:
        return 'modifier'
    if actions is not None:return controls.match(actions,keyval,state)
    shortcut = state & (64 | (1 << 26)) and state & 1 and not state & (4 | 8)
    if shortcut and keyval in (ord('w'),ord('W')):
        return 'stop'
    if shortcut and keyval in (0xff1b,ord('d'),ord('D')):
        return 'cancel'
    return 'typing'


def runtime_file(engine_name=NAME):
    suffix = '' if engine_name == NAME else '-'+engine_name
    return Path(os.environ['XDG_RUNTIME_DIR'])/('whisrs-ibus'+suffix+'-previous.json')


def normal_engine(name):
    return bool(name and not any(name.startswith(prefix) for prefix in SPEECH_PREFIXES))


def previous_engine(current, saved=None, configured=None):
    """Never save our own temporary engine as the keyboard to restore."""
    return next((name for name in (current, saved, configured) if normal_engine(name)), None)


def save_previous(name, active_engine):
    if not normal_engine(name):
        raise RuntimeError('previous_input_method_unknown')
    path = runtime_file(active_engine)
    path.write_text(json.dumps({'engine':name, 'active_engine':active_engine}))
    path.chmod(0o600)


def restore_previous(engine_name=NAME):
    """Also usable from systemd ExecStopPost after an OOM, timeout or crash."""
    path = runtime_file(engine_name)
    if not path.exists():
        return
    state = json.loads(path.read_text())
    previous = previous_engine(state.get('engine'))
    active = state.get('active_engine', NAME)
    result = subprocess.run(['ibus', 'engine'], text=True, timeout=5, env=native_environment(), capture_output=True)
    current = result.stdout.strip() if result.returncode == 0 else None
    # A terminated dynamic engine can leave IBus without a global engine.
    # IBus may fall back to another registered speech engine as a component
    # disappears. It is still a temporary engine, not the user's keyboard.
    if not normal_engine(current) and previous:
        subprocess.run(['ibus', 'engine', previous], timeout=5, check=True, capture_output=True, env=native_environment())


def ensure_loaded(base, model):
    def request(path, data=None, timeout=10):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(base+path, data=payload, headers={'Content-Type':'application/json'})
        # Never route a local tunnel through ambient proxy configuration.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as response:
            return json.load(response)
    health = request('/v1/health')
    if any(m.get('model_name') == model and m.get('loaded') for m in health.get('all_models_loaded', [])):
        return
    registry = request('/v1/models')
    found = next((m for m in registry.get('data', []) if m.get('id') == model), None)
    if not found or found.get('downloaded') is not True:
        raise RuntimeError('speech_model_not_downloaded')
    request('/api/v1/load', {'model_name':model}, timeout=90)


def run(options, reset_probe=None):
    # System bindings are provided by the native Python environment. No GTK
    # widgets are created here, avoiding cross-library initialization problems.
    import gi
    gi.require_version('IBus', '1.0')
    from gi.repository import IBus, GLib, Gio
    from websockets.asyncio.server import serve
    from websockets.exceptions import ConnectionClosed

    connection = options.speech_connection()
    SPEECH_PREFIXES.add(options.engine_name)

    IBus.init()
    bus = IBus.Bus()
    if not bus.is_connected():
        raise RuntimeError('ibus_not_connected')
    main_loop = GLib.MainLoop()
    holder = {'session':None, 'engine':None, 'previous':None, 'restoring':False,'control_keys':{}}

    def configured_keyboard():
        # GNOME may have no global IBus engine until an input method is used.
        # Resolve the user's MRU/configured source against installed engines.
        settings = Gio.Settings.new('org.gnome.desktop.input-sources')
        sources = settings.get_value('mru-sources').unpack() + settings.get_value('sources').unpack()
        engines = bus.list_engines()
        for kind, identifier in sources:
            if kind == 'ibus' and normal_engine(identifier):
                if any(e.get_name() == identifier for e in engines):return identifier
            if kind == 'xkb':
                layout, _, variant = identifier.partition('+')
                for engine in engines:
                    if (engine.get_name().startswith('xkb:') and engine.get_layout() == layout
                            and (engine.get_layout_variant() or '') == variant):
                        return engine.get_name()
        return None

    current = bus.get_global_engine()
    saved = None
    try:saved = json.loads(runtime_file(options.engine_name).read_text()).get('engine')
    except (FileNotFoundError, ValueError):pass
    holder['previous'] = previous_engine(current.get_name() if current else None, saved, configured_keyboard())
    if not holder['previous']:
        raise RuntimeError('previous_input_method_unknown')
    save_previous(holder['previous'], options.engine_name)

    def notify(message):
        subprocess.Popen(['notify-send', 'Local dictation', message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_main(function, *args):
        future = concurrent.futures.Future()
        def call():
            if not future.set_running_or_notify_cancel():return False
            try:future.set_result(function(*args))
            except Exception as exc:future.set_exception(exc)
            return False
        GLib.idle_add(call)
        return asyncio.wrap_future(future)

    def restore():
        holder['restoring'] = True
        engine = holder['engine']
        if engine is not None:
            engine.update_preedit_text_with_mode(IBus.Text.new_from_string(''), 0, False, IBus.PreeditFocusMode.CLEAR)
        holder['engine'] = None
        old = holder['previous']
        if old:
            current = bus.get_global_engine()
            if current and current.get_name() == old:
                holder['restoring'] = False
                return
            def restored(source, result, *args):
                try:bus.set_global_engine_async_finish(result)
                except Exception:LOG.warning('Could not restore previous input method')
                holder['restoring'] = False
            bus.set_global_engine_async(old, 5000, None, restored, None)

    def stop_recorder():
        process = subprocess.Popen([options.binary, 'cancel'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        GLib.timeout_add(2000, lambda: process.poll() is None and process.terminate() or False)

    def interrupt(reason):
        session = holder['session']
        if session is not None:
            session['interrupted'] = reason
            stop_recorder()
        return False

    def request_stop():
        session = holder['session']
        if session and not session['composition'].stop_requested:
            session['composition'].request_stop()
            LOG.info('Stop requested; waiting for the final recognition result')

    class Engine(IBus.Engine):
        __gtype_name__ = 'WhisrsIbusSpeech'
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.context = None
            self.focused = False
            self.purpose = 0
            holder['engine'] = self

        def do_focus_in_id(self, object_path, client):
            holder['engine'] = self
            self.focused = True
            self.context = object_path
            session = holder['session']
            if session and session['context'] is None:
                session['context'] = object_path

        def do_focus_in(self):
            holder['engine'] = self
            self.focused = True
            # Some GNOME input contexts use the legacy focus signal even when
            # focus-in-id exists in the installed IBus library.
            def resolved(source, result, *args):
                try:
                    current = bus.current_input_context_async_finish(result)
                    if self.focused:
                        self.context = current
                except Exception:
                    interrupt('input_context_query_failed')
            bus.current_input_context_async(3000, None, resolved, None)

        def do_focus_out_id(self, object_path):
            self.do_focus_out()

        def do_focus_out(self):
            self.focused = False
            session = holder['session']
            if session and not holder['restoring'] and session['context'] is not None:
                interrupt('input_focus_changed')

        def do_set_content_type(self, purpose, hints):
            self.purpose = int(purpose)

        def do_reset(self):
            session = holder['session']
            if session and session['composition'].draft and not holder['restoring']:
                if session['composition'].reset_cancels():
                    # A toolkit can reset before GNOME dispatches the Stop
                    # shortcut. Hold delivery briefly; physical typing/focus
                    # changes still cancel immediately and Stop must be real.
                    session['composition'].reset_pending = True
                    LOG.info('Input reset deferred briefly for shortcut dispatch')
                    def settle():
                        if holder['session'] is session and session['composition'].reset_pending:
                            session['composition'].reset_pending = False
                            if session['composition'].reset_cancels():
                                interrupt('input_composition_reset')
                        return False
                    GLib.timeout_add(180,settle)
                else:
                    LOG.info('Input reset during Stop; retaining pending recognition')

        def do_process_key_event(self, keyval, keycode, state):
            session = holder['session']
            action = key_action(keyval,state,holder['control_keys'])
            if not session or action in {'release','modifier'}:
                return False
            if action == 'stop':
                # Mark intent before a toolkit reset when IBus receives the
                # shortcut. GNOME can consume it; the wire commit also marks it.
                request_stop()
            if action == 'typing':
                LOG.info('Typing guard: super=%s shift=%s ctrl=%s alt=%s',
                         bool(state & (64 | (1 << 26))),bool(state & 1),bool(state & 4),bool(state & 8))
                self.update_preedit_text_with_mode(IBus.Text.new_from_string(''), 0, False, IBus.PreeditFocusMode.CLEAR)
                interrupt('manual_keyboard_input')
            return False

    # The isolated desktop fixture can exercise a toolkit reset without
    # acquiring/destroying a foreign input context or changing D-Bus ownership.
    # The production entry point never supplies this hook.
    if reset_probe is not None:
        reset_probe(lambda: holder['engine'].do_reset() if holder['engine'] else None)

    factory = IBus.Factory.new(bus.get_connection())
    factory.add_engine(options.engine_name, Engine)
    component = IBus.Component.new('org.freedesktop.IBus.WhisrsIbus.'+options.engine_name.replace('-','_'), 'Local native speech composition',
                                   '0.1', 'MIT', 'whisrs-ibus contributors', '', '', '')
    component.add_engine(IBus.EngineDesc.new(options.engine_name, 'whisrs speech', 'Lemonade live dictation',
                                            'en', 'MIT', 'whisrs-ibus contributors', '', 'us'))
    if not bus.register_component(component):
        raise RuntimeError('ibus_registration_failed')
    # Registering/removing a dynamic component can select its first engine when
    # IBus has no usable global engine. Keep a real keyboard selected while idle.
    after_registration = bus.get_global_engine()
    if after_registration is None or not normal_engine(after_registration.get_name()):
        restore()

    def begin(expected_context):
        if holder['session'] is not None or holder['restoring']:
            raise RuntimeError('dictation_already_active')
        # Refresh at each recording, so preserved/user-edited GNOME controls
        # are recognized without adding a separate raw keyboard listener.
        holder['control_keys']=controls.load_actions(options.binary,IBus.keyval_from_name)
        current = bus.get_global_engine()
        previous = previous_engine(current.get_name() if current else None, holder['previous'])
        save_previous(previous, options.engine_name)
        holder['previous'] = previous
        context = bus.current_input_context()
        if not context or context != expected_context:
            raise RuntimeError('focused_input_context_unavailable')
        holder['session'] = {'context':context, 'interrupted':None, 'composition':Composition(), 'selected':False}
        LOG.info('Speech input session started')
        def selected(source, result, *args):
            try:
                if holder['session']:
                    holder['session']['selected'] = bus.set_global_engine_async_finish(result)
            except Exception:
                if holder['session']:holder['session']['interrupted'] = 'input_method_selection_failed'
        bus.set_global_engine_async(options.engine_name, 5000, None, selected, None)

    def ready():
        session = holder['session']
        engine = holder['engine']
        if not session or session['interrupted']:
            raise RuntimeError(session['interrupted'] if session else 'session_ended')
        return bool(session['selected'] and session['context'] and engine and engine.focused
                    and engine.context == session['context'])

    def deliver(text, final, item_id=None):
        session = holder['session']
        engine = holder['engine']
        if not session or session['interrupted']:
            raise RuntimeError('session_interrupted')
        if not engine or not engine.focused or engine.context != session['context']:
            raise RuntimeError('input_focus_changed')
        if engine.purpose in (int(IBus.InputPurpose.PASSWORD), int(IBus.InputPurpose.PIN)):
            raise RuntimeError('protected_input_field')
        composition = session['composition']
        if final:
            value = composition.final(text, item_id)
            engine.update_preedit_text_with_mode(IBus.Text.new_from_string(''), 0, False, IBus.PreeditFocusMode.CLEAR)
            if value:engine.commit_text(IBus.Text.new_from_string(value))
            LOG.info('Final phrase delivered; characters=%d', len(value))
        else:
            value = composition.preview(text)
            engine.update_preedit_text_with_mode(IBus.Text.new_from_string(value), len(value), bool(value), IBus.PreeditFocusMode.CLEAR)

    def end(reason):
        session = holder['session']
        holder['session'] = None
        if session:
            comp = session['composition']
            LOG.info('Session ended: %s; final_phrases=%d, committed_characters=%d', reason, comp.phrases, comp.characters)
        restore()

    async def cancel(reason, opened):
        await on_main(interrupt, reason)
        if not opened:await on_main(stop_recorder)
        await on_main(notify, 'Dictation stopped: '+reason.replace('_', ' ')+'. Previously committed text remains.')

    clients = set()

    async def handle(client):
        if clients:
            await client.close(1013, 'Dictation already active')
            return
        clients.add(client)
        tasks = []
        reason = 'finished'
        opened = False
        pending = False
        stopping = False
        counts = {'draft':0,'final':0,'speech_started':0,'speech_stopped':0}
        levels = AudioLevels(connection.vad_threshold or 0.01)
        try:
            if urlsplit(client.request.path).path != '/v1/realtime':
                await client.close(1008, 'Unsupported route')
                return
            # Load only the already-downloaded transcription model, never a new model.
            context = await on_main(bus.current_input_context)
            if connection.connection == 'gateway' or options.manage_model_load:
                await asyncio.to_thread(connection.prepare, ensure_loaded)
            from websockets.protocol import State
            if client.state != State.OPEN:
                return
            await on_main(begin, context)
            opened = True
            for _ in range(60):
                if await on_main(ready):break
                await asyncio.sleep(.1)
            else:raise RuntimeError('focused_input_context_unavailable')
            await on_main(notify, 'Listening. Live draft corrections appear in the focused field.')
            async with connection.open() as source:
                async def deliver_recognition(text, final, item_id=None):
                    def reset_pending():
                        ready()
                        return holder['session']['composition'].reset_pending
                    while await on_main(reset_pending):
                        await asyncio.sleep(.01)
                    await on_main(deliver,text,final,item_id)
                async def receive():
                    nonlocal pending
                    async for raw in source:
                        event = json.loads(raw)
                        kind = event.get('type')
                        normalized, text, item_id = recognition_event(event)
                        if normalized == 'draft':
                            counts['draft'] += 1
                            pending = True
                            await deliver_recognition(text,False)
                        elif normalized == 'final':
                            counts['final'] += 1
                            await deliver_recognition(text,True,item_id)
                            pending = False
                            # Audio-only whisrs path: native IBus already owns output.
                            await client.send(json.dumps({'type':PREFIX+'completed','transcript':''}))
                            if stopping:return
                        elif kind == 'input_audio_buffer.speech_started':
                            counts['speech_started'] += 1
                            pending = True
                        elif kind == 'input_audio_buffer.speech_stopped':
                            counts['speech_stopped'] += 1
                            await client.send(raw)
                        elif kind == 'input_audio_buffer.cleared' and stopping and not pending:
                            await client.send(json.dumps({'type':PREFIX+'completed','transcript':''}))
                            return
                        else:
                            await client.send(raw)
                    # A clean upstream close is still a failure if it arrives
                    # before our final flush. Never leave the recorder running.
                    raise RuntimeError('recognition_connection_closed')

                async def send():
                    nonlocal stopping
                    async for raw in client:
                        event = json.loads(raw)
                        if event.get('type') == 'session.update':
                            event = connection.session_update()
                        elif event.get('type') == 'input_audio_buffer.commit':
                            stopping = True
                            await on_main(request_stop)
                        elif event.get('type') != 'input_audio_buffer.append':
                            raise RuntimeError('unsupported_client_event')
                        else:
                            levels.observe(event.get('audio',''))
                        await source.send(json.dumps(event))

                async def watch():
                    stopped_at = None
                    while True:
                        await on_main(ready)
                        if stopping:
                            stopped_at = stopped_at or time.monotonic()
                            if time.monotonic()-stopped_at > 30:raise RuntimeError('final_result_timeout')
                        await asyncio.sleep(.05)
                tasks = [asyncio.create_task(receive()),asyncio.create_task(send()),asyncio.create_task(watch())]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:task.result()
        except ConnectionClosed:
            reason = 'connection_closed'
            if opened:
                await cancel(reason, opened)
        except Exception as exc:
            # Exception messages are internal constant reasons; never log wire payloads.
            reason = str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
            LOG.warning('Native dictation ended: %s', reason)
            await cancel(reason, opened)
        finally:
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if opened:await on_main(end, reason)
            LOG.info('Recognition metadata: events=%s levels=%s',counts,levels.summary())
            clients.discard(client)

    async def server():
        from websockets.http11 import Response
        from websockets.datastructures import Headers
        async def health(_client, request):
            if request.path == '/health':
                def status():
                    active = holder['session'] is not None
                    engine = bus.get_global_engine()
                    keyboard_ready = bool(engine and normal_engine(engine.get_name()))
                    return {'ready':bus.is_connected() and not holder['restoring'] and (active or keyboard_ready),
                            'active':active, 'keyboard_ready':keyboard_ready,
                            'connection':connection.connection, 'protocol':connection.protocol,
                            'vad_threshold':connection.vad_threshold}
                state = await on_main(status)
                data = json.dumps(state).encode()
                return Response(200, 'OK', Headers([('Content-Type','application/json'),('Content-Length',str(len(data)))]), data)
        async with serve(handle, '127.0.0.1', options.port, origins=[None], compression=None, process_request=health,
                         max_size=2**20, max_queue=16, close_timeout=1):
            LOG.info('Native IBus dictation ready on loopback port %d; speech logging disabled', options.port)
            await asyncio.Future()

    thread = threading.Thread(target=lambda:asyncio.run(server()), daemon=True)
    thread.start()
    def shutdown():
        if holder['session']:interrupt('service_stopped')
        restore()
        GLib.timeout_add(700, lambda: main_loop.quit() or False)
        return False
    for sig in (signal.SIGTERM,signal.SIGINT):GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,sig,shutdown)
    main_loop.run()
