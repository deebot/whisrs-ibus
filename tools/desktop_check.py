#!/usr/bin/env python3
"""Synthetic Wayland composition checks in a bounded transient user service.

No microphone or existing document is used. The native environment excludes
Snap GTK/schema overrides. Run via Make so memory/time limits and restoration
apply to the whole test. The temporary editor must receive focus before a
client starts; this test deliberately refuses to inject into another window.
--daemon uses a silent virtual source and the actual released whisrs recorder.
--real sends synthesized speech to the already-downloaded local FLM model.
--stop-reset exercises a reset while waiting for a delayed final transcript.
--reset-before-stop exercises a reset before the Stop shortcut is dispatched.
"""
import sys, os, asyncio, json, threading, subprocess, time, socket, urllib.request, importlib.util, base64, signal
from pathlib import Path
if not os.environ.get('INVOCATION_ID') or 'whisrs-ibus-desktop-check' not in Path('/proc/self/cgroup').read_text():
    raise SystemExit('Run make desktop-check (a separate memory-limited service).')
root = Path(__file__).resolve().parents[1]
from whisrs_ibus import engine as module
from whisrs_ibus.config import Settings, config_path
if not os.environ.get('WHISRS_IBUS_NATIVE'):
    env = module.native_environment()
    env.update(INVOCATION_ID=os.environ['INVOCATION_ID'], GDK_BACKEND='wayland', GSK_RENDERER='cairo')
    os.execve(sys.executable, [sys.executable, '-u', __file__, *sys.argv[1:]], env)
if os.environ.get('XDG_SESSION_TYPE') != 'wayland':
    raise SystemExit('This test requires a Wayland session.')
real = '--real' in sys.argv
daemon_check = '--daemon' in sys.argv
reset_before_stop = '--reset-before-stop' in sys.argv
stop_reset_check = '--stop-reset' in sys.argv or reset_before_stop
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gtk, GLib
ready = threading.Event()
ports = []
results = {'microphone_recorded': False, 'synthetic_only': True}
previews = []

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]
native_port = free_port()
child = None

async def backend():
    from websockets.asyncio.server import serve
    from websockets.http11 import Response
    from websockets.datastructures import Headers

    async def request(connection, request):
        if request.path == '/v1/health':
            data = json.dumps({'all_models_loaded': [{'model_name': 'fixture', 'loaded': True}]}).encode()
            return Response(200, 'OK', Headers([('Content-Type', 'application/json'), ('Content-Length', str(len(data)))]), data)

    async def handle(ws):
        await ws.send(json.dumps({'type': 'session.created'}))
        sent = False
        async for raw in ws:
            event = json.loads(raw)
            if event['type'] == 'session.update':
                await ws.send(json.dumps({'type': 'session.updated'}))
            if event['type'] == 'input_audio_buffer.append' and (not sent):
                sent = True

                async def emit():
                    phrases = [(False, 'This model runs on the CPU'), (False, 'This model runs on the NPU'), (True, 'This model runs on the NPU.'), (False, 'You can keep speaking'), (True, 'You can keep speaking.')]
                    if stop_reset_check:
                        phrases = phrases[:2]
                    for final, text in phrases:
                        await asyncio.sleep(0.8)
                        await ws.send(json.dumps({'type': 'conversation.item.input_audio_transcription.' + ('completed' if final else 'delta'), 'transcript' if final else 'delta': text}))
                asyncio.create_task(emit())
            if event['type'] == 'input_audio_buffer.commit':
                if stop_reset_check:
                    await asyncio.sleep(1.5)
                    await ws.send(json.dumps({'type': 'conversation.item.input_audio_transcription.completed', 'transcript': 'This model runs on the NPU.'}))
                else:
                    await ws.send(json.dumps({'type': 'input_audio_buffer.cleared'}))
    async with serve(handle, '127.0.0.1', 0, process_request=request) as server:
        ports.append(server.sockets[0].getsockname()[1])
        ready.set()
        await asyncio.Future()
if real:
    settings = Settings.load()
    base, upstream = settings.base, settings.upstream
    spec = importlib.util.spec_from_file_location('speech_fixture', root / 'tools/speech_fixture.py')
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    audio = fixture.speech(b'This is a local dictation test. Please review the documentation.')
else:
    threading.Thread(target=lambda: asyncio.run(backend()), daemon=True).start()
    assert ready.wait(5)
    base = 'http://127.0.0.1:' + str(ports[0])
    upstream = 'ws://127.0.0.1:' + str(ports[0]) + '/v1/realtime'
check_directory = root/'.local/check'
check_directory.mkdir(parents=True,exist_ok=True,mode=0o700)
probe_config = check_directory/'probe.toml'
probe_model = settings.model if real else 'fixture'
probe_values = dict(listen_port=native_port,upstream_url=upstream,model=probe_model,
                    whisrs_binary='/usr/bin/true',engine_name='whisrs-ibus-speech-probe',
                    manage_model_load=False)
if real:
    probe_values.update(connection=settings.connection,protocol=settings.protocol)
    for key in ('gateway_model','api_key_file','ca_file','vad_threshold'):
        value=getattr(settings,key)
        if value is not None:probe_values[key]=value
if base is not None:probe_values['lemonade_url']=base
probe_config.write_text('[adapter]\n'+''.join(key+' = '+json.dumps(value)+'\n' for key,value in probe_values.items()))
probe_config.chmod(0o600)
Settings.load(probe_config)
log = open(check_directory/'service.log','w')
arguments = ['--config',str(probe_config),'serve']
if stop_reset_check:
    wrapper = """import signal
from gi.repository import GLib
from whisrs_ibus.cli import main
def install(callback):
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, lambda: callback() or False)
main(reset_probe=install)
"""
    command=[sys.executable,'-u','-c',wrapper,*arguments]
else:
    command=[sys.executable,'-u','-m','whisrs_ibus',*arguments]
child=subprocess.Popen(command,stdout=log,stderr=log)

window = Gtk.Window(title='whisrs-ibus — synthetic speech test')
window.set_default_size(700, 150)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
box.set_margin_top(18)
box.set_margin_start(18)
box.set_margin_end(18)
label = Gtk.Label(label='Synthetic speech only. Please leave this temporary test field focused.')
entry = Gtk.Entry()
box.append(label)
box.append(entry)
window.set_child(box)
activated = []
entry.connect('activate', lambda *args: activated.append(True))

def changed(*args):
    if entry.get_text() == 'This model runs on the NPU. You can keep speaking.':
        results['committed_two_phrases'] = True
entry.connect('changed', changed)
delegate = entry.get_delegate()

def preview(widget, text):
    previews.append(text)
    if text and (not results.get('first_preview_seen')):
        results['first_preview_seen'] = True
        results['preview_not_committed'] = entry.get_text() == ''
try:
    delegate.connect('preedit-changed', preview)
except TypeError:
    results['preedit_signal_unavailable'] = True

async def client():
    from websockets.asyncio.client import connect
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen('http://127.0.0.1:' + str(native_port) + '/health', timeout=0.2) as response:
                    assert json.load(response)['ready']
                    break
            except OSError:
                await asyncio.sleep(0.1)
        else:
            raise RuntimeError('probe_not_ready')
        async with connect('ws://127.0.0.1:' + str(native_port) + '/v1/realtime', proxy=None) as ws:
            await ws.recv()
            await ws.send(json.dumps({'type': 'session.update', 'session': {'model': 'fixture'}}))

            async def record_events():
                async for raw in ws:
                    event = json.loads(raw)
                    if event.get('type', '').endswith('.completed'):
                        results['final_acknowledgements'] = results.get('final_acknowledgements', 0) + 1
                        if not stopping:
                            results['phrase_before_stop'] = True
                            results['phrases_before_stop'] = results.get('phrases_before_stop',0)+1
                        else:
                            return
                    if real and event.get('type')=='session.updated' and settings.vad_threshold is not None:
                        vad=event.get('session',{}).get('turn_detection',{})
                        results['configured_vad_acknowledged']=abs(vad.get('threshold',-1)-settings.vad_threshold)<1e-6 and vad.get('silence_duration_ms')==800
            stopping = False
            receiver = asyncio.create_task(record_events())
            if real:
                for block in (audio, b'\x00' * 128000, audio, b'\x00' * 128000):
                    for index in range(0, len(block), 3200):
                        await ws.send(json.dumps({'type': 'input_audio_buffer.append', 'audio': base64.b64encode(block[index:index + 3200]).decode()}))
                        await asyncio.sleep(0.1)
            else:
                await ws.send(json.dumps({'type': 'input_audio_buffer.append', 'audio': ''}))
                for _ in range(120):
                    if stop_reset_check and any('NPU' in p for p in previews):
                        break
                    if results.get('final_acknowledgements', 0) >= 2:
                        break
                    if receiver.done():
                        receiver.result()
                        break
                    await asyncio.sleep(0.05)
            stopping = True
            if reset_before_stop:
                child.send_signal(signal.SIGUSR1)
                results['input_context_reset_sent'] = True
                await asyncio.sleep(.06)
            await ws.send(json.dumps({'type': 'input_audio_buffer.commit'}))
            if stop_reset_check and not reset_before_stop:
                await asyncio.sleep(.2)
                # This signal is registered only by the bounded fixture's
                # injected reset hook. It cannot reset a production session.
                child.send_signal(signal.SIGUSR1)
                results['input_context_reset_sent'] = True
            await asyncio.wait_for(receiver, 8)
        results['client_finished'] = True
    except Exception as exc:
        results['client_error'] = type(exc).__name__
    GLib.idle_add(finish)

async def daemon_client():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='whisrs-ibus-recorder-') as name:
        temp = Path(name)
        (temp / 'config/whisrs').mkdir(parents=True)
        (temp / 'runtime').mkdir(mode=448)
        config = """[general]
backend = "openai-compatible-realtime"
language = "en"
silence_timeout_ms = 0
notify = false
history = false
tray = false
overlay = false
[openai-compatible-realtime]
url = "ws://127.0.0.1:13306/v1/realtime"
model = "fixture"
profile = "lemonade"
turn_detection = "server-vad"
[audio]
device = "default"
[input]
backend = "uinput"
clipboard_only = true
paste = false
"""
        config = config.replace('13306', str(native_port)).replace('notify = true', 'notify = false').replace('history = true', 'history = false').replace('clipboard_only = false', 'clipboard_only = true')
        (temp / 'config/whisrs/config.toml').write_text(config)
        module_id = subprocess.check_output(['pactl', 'load-module', 'module-null-sink', 'sink_name=whisrs_ibus_silent_test'], text=True, timeout=4).strip()
        runtime = os.environ['XDG_RUNTIME_DIR']
        (temp / 'alsa.conf').write_text('</usr/share/alsa/alsa.conf>\npcm.!default { type pulse server "unix:' + runtime + '/pulse/native" device "whisrs_ibus_silent_test.monitor" }\n')
        env = dict(os.environ, XDG_CONFIG_HOME=str(temp / 'config'), XDG_RUNTIME_DIR=str(temp / 'runtime'), XDG_STATE_HOME=str(temp / 'state'), XDG_DATA_HOME=str(temp / 'data'), ALSA_CONFIG_PATH=str(temp / 'alsa.conf'), PIPEWIRE_RUNTIME_DIR=runtime, PULSE_RUNTIME_PATH=runtime + '/pulse', PULSE_SERVER='unix:' + runtime + '/pulse/native')
        binary = Settings.load().binary
        recorder = None
        try:
            with open(temp / 'daemon.log', 'w') as stream:
                recorder = subprocess.Popen([str(Path(binary).with_name('whisrsd'))], env=env, stdout=stream, stderr=stream)
                for _ in range(50):
                    if (temp / 'runtime/whisrs.sock').exists():
                        break
                    await asyncio.sleep(0.1)
                subprocess.run([binary, 'toggle'], env=env, check=True, capture_output=True, timeout=4)
                for _ in range(90):
                    if results.get('committed_two_phrases'):
                        break
                    await asyncio.sleep(0.1)
                results['phrase_before_stop'] = results.get('committed_two_phrases', False)
                results['daemon_still_recording'] = subprocess.check_output([binary, 'status'], env=env, text=True, timeout=4).startswith('recording')
                subprocess.run([binary, 'toggle'], env=env, check=True, capture_output=True, timeout=4)
                for _ in range(40):
                    state = subprocess.check_output([binary, 'status'], env=env, text=True, timeout=4).strip()
                    if state == 'idle':
                        results['client_finished'] = True
                        break
                    await asyncio.sleep(0.1)
        except Exception as exc:
            results['recorder_error'] = type(exc).__name__
        finally:
            if recorder and recorder.poll() is None:
                subprocess.run([binary, 'cancel'], env=env, capture_output=True, timeout=4)
                recorder.terminate()
                try:
                    recorder.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    recorder.kill()
                    recorder.wait()
            subprocess.run(['pactl', 'unload-module', module_id], capture_output=True, timeout=4)
    GLib.idle_add(finish)
started = False
finishing = False

def owns_focus():
    current = window.get_focus()
    while current:
        if current == entry:
            return window.is_active()
        current = current.get_parent()
    return False

def begin():
    global started
    if started:
        return False
    entry.grab_focus()
    if not owns_focus():
        return True
    started = True
    threading.Thread(target=lambda: asyncio.run(daemon_client() if daemon_check else client()), daemon=True).start()
    return False

def finish():
    global finishing
    if finishing:
        return False
    finishing = True
    results['committed_text_present'] = bool(entry.get_text().strip())
    if real:results['two_phrases_before_stop']=results.get('phrases_before_stop',0)>=2
    if not real:
        expected = 'This model runs on the NPU.' if stop_reset_check else 'This model runs on the NPU. You can keep speaking.'
        results['final_text_exact'] = entry.get_text() == expected
    if not real:
        results['draft_correction_seen'] = any(('CPU' in p for p in previews)) and any(('NPU' in p for p in previews))
    results['no_submit'] = not activated
    results['test_editor_received_focus'] = started
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    subprocess.run([sys.executable,'-m','whisrs_ibus','--config',str(probe_config),'restore'], capture_output=True, timeout=8)
    if stop_reset_check:
        marker = 'Input reset deferred briefly for shortcut dispatch' if reset_before_stop else 'Input reset during Stop; retaining pending recognition'
        results['stop_reset_retained_pending_final'] = marker in (root / '.local/check/service.log').read_text()
    print(json.dumps(results), flush=True)
    window.destroy()
    loop.quit()
    return False
window.connect('close-request', lambda *args: finish() or True)
loop = GLib.MainLoop()
window.present()
entry.grab_focus()
GLib.timeout_add(500, begin)
GLib.timeout_add_seconds(38 if real else 18, finish)
try:
    loop.run()
finally:
    if child.poll() is None:
        child.kill()
        child.wait()
required = ['first_preview_seen', 'preview_not_committed', 'client_finished', 'committed_text_present', 'no_submit']
if not real:
    required += ['final_text_exact', 'draft_correction_seen']
    if not stop_reset_check:
        required += ['phrase_before_stop']
if stop_reset_check:
    required += ['input_context_reset_sent', 'stop_reset_retained_pending_final']
if real:
    required += ['phrase_before_stop','two_phrases_before_stop']
    if settings.vad_threshold is not None:required += ['configured_vad_acknowledged']
if daemon_check:
    required += ['daemon_still_recording']
if not all((results.get(key) is True for key in required)):
    raise SystemExit(1)
