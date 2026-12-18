"""Generate synthetic English speech in memory; no microphone or speaker use."""
from array import array
import ctypes

def speech(text=None):
    # espeak's synchronous retrieval mode delivers PCM to this callback only;
    # nothing is played through the speakers or captured from a microphone.
    lib = ctypes.CDLL('libespeak-ng.so.1')
    rate = lib.espeak_Initialize(2, 0, None, 0)
    if rate != 22050:
        raise RuntimeError('This synthetic fixture requires espeak at 22050 Hz.')
    pieces = []

    @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)
    def callback(samples, count, events):
        if count:
            pieces.append(ctypes.string_at(samples, count*2))
        return 0

    lib.espeak_SetSynthCallback(callback)
    lib.espeak_SetVoiceByName(b'en')
    text = text or (b'This is a local dictation test. Please open the engineering project and review the documentation. '
            b'The microphone is not being recorded. We are testing progressive text from the local server.')
    lib.espeak_Synth(text, len(text)+1, 0, 1, 0, 1, None, None)
    lib.espeak_Synchronize()
    # Linear interpolation is sufficient for this synthetic speech fixture;
    # no extra model, ffmpeg package, or deprecated audioop module is needed.
    samples = array('h', b''.join(pieces))
    output = array('h')
    for index in range(int(len(samples)*16000/rate)):
        position = index*rate/16000
        left = int(position)
        right = min(left+1, len(samples)-1)
        value = samples[left]+(samples[right]-samples[left])*(position-left)
        output.append(round(value))
    return output.tobytes()
