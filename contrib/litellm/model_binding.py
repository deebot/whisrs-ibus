#!/usr/bin/env python3
"""Build an optional reviewed LiteLLM 1.113.4 overlay for Lemonade ASR.

Offline operator tool: reads a supplied source file and writes a separate patch.
It does not connect to, install, restart or authenticate to a gateway. Re-review
the policy when LiteLLM changes; do not bypass the source checksum guard.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

SOURCE_SHA256 = '878502ae95c7874178dc88935b03f6bea9e20a09c25e78733742bd74c61870df'
ANCHOR = '        return self._rewrite_session_update_transcription_model(message, self._force_transcription_model)'
MODEL_ANCHOR = '        self._force_transcription_model = force_transcription_model'
INSERT = '''        # whisrs-ibus operator overlay: bind Lemonade's top-level model too.
        if session is not None and "model" in session:
            message = json.dumps({**message_obj, "session": {**session, "model": self._force_transcription_model}})
'''


def patched_source(source, model):
    if not isinstance(model,str) or not model.strip() or any(ord(c)<32 for c in model):
        raise ValueError('An explicit authorized backend speech model is required.')
    text = source.decode()
    if (hashlib.sha256(source).hexdigest() != SOURCE_SHA256 or text.count(ANCHOR) != 1
            or text.count(MODEL_ANCHOR) != 1):
        raise RuntimeError('Unreviewed LiteLLM realtime source; review before applying the overlay.')
    bind = '        force_transcription_model = force_transcription_model or (model if model == '+repr(model)+' else None)\n'
    return text.replace(ANCHOR, INSERT+ANCHOR).replace(MODEL_ANCHOR, bind+MODEL_ANCHOR).encode()


def build(source, output, model):
    source, output = Path(source), Path(output)
    if output.is_symlink() or source.resolve() == output.resolve():
        raise ValueError('Output must be a separate regular file, not the source or a symlink.')
    content = patched_source(source.read_bytes(), model)
    if output.exists():
        if not output.is_file() or output.read_bytes() != content:
            raise ValueError('Refusing to overwrite an existing different output.')
        return False
    fd, name = tempfile.mkstemp(dir=output.parent, prefix='.realtime-policy-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
        # Hard-link publication refuses an output created concurrently.
        os.link(name, output)
    finally:
        Path(name).unlink(missing_ok=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', required=True)
    args = parser.parse_args()
    changed = build(args.source,args.output,args.model)
    print(json.dumps({'changed':changed,'policy':'authorized-lemonade-transcription-model',
                      'upstream_sha256':SOURCE_SHA256}))


if __name__ == '__main__':
    main()
