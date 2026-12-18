import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('model_binding',Path(__file__).resolve().parents[1]/'contrib/litellm/model_binding.py')
policy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class ModelBindingTests(unittest.TestCase):
    # Reduced executable upstream method: the patch must change its behaviour,
    # while the original nested-model enforcement remains in effect.
    SOURCE = '''class Stream:
    def __init__(self, model, force_transcription_model):
        self._force_transcription_model = force_transcription_model
    def _enforce_transcription_session_model(self, message):
        if self._force_transcription_model is None:
            return message
        message_obj = self._session_update_message_obj(message)
        session = message_obj.get("session") if message_obj else None
        if session is not None and session.get("type") == "transcription":
            self._is_transcription_session = True
        return self._rewrite_session_update_transcription_model(message, self._force_transcription_model)
'''

    def stream(self, force='authorized-speech', model='conversation'):
        source=self.SOURCE.encode()
        with patch.object(policy,'SOURCE_SHA256',hashlib.sha256(source).hexdigest()):
            patched=policy.patched_source(source,model='authorized-speech')
        namespace={'json':json}
        exec(compile(ast.parse(patched),'<policy-test>','exec'),namespace)
        obj=namespace['Stream'](model,force)
        obj._session_update_message_obj=lambda raw:json.loads(raw)
        obj._rewrite_session_update_transcription_model=lambda raw,model:raw
        return obj

    def test_top_level_model_switch_is_bound_to_the_authorized_backend(self):
        obj=self.stream()
        for requested in ['some-other-model','authorized-speech']:
            raw=json.dumps({'type':'session.update','session':{'model':requested,'turn_detection':{'type':'server_vad'}}})
            result=json.loads(obj._enforce_transcription_session_model(raw))
            self.assertEqual(result['session']['model'],'authorized-speech')
            self.assertEqual(result['session']['turn_detection'],{'type':'server_vad'})

    def test_conversation_sessions_remain_unchanged(self):
        raw=json.dumps({'type':'session.update','session':{'model':'conversation'}})
        self.assertEqual(self.stream(force=None)._enforce_transcription_session_model(raw),raw)

    def test_omitting_transcription_intent_does_not_remove_asr_model_binding(self):
        raw=json.dumps({'type':'session.update','session':{'model':'some-other-model'}})
        obj=self.stream(force=None,model='authorized-speech')
        self.assertEqual(json.loads(obj._enforce_transcription_session_model(raw))['session']['model'],'authorized-speech')

    def test_missing_top_level_model_is_not_invented_and_nested_policy_runs(self):
        obj=self.stream()
        raw=json.dumps({'type':'session.update','session':{'type':'transcription'}})
        calls=[]
        obj._rewrite_session_update_transcription_model=lambda message,model:calls.append(model) or message
        self.assertEqual(obj._enforce_transcription_session_model(raw),raw)
        self.assertEqual(calls,['authorized-speech'])

    def test_new_upstream_source_and_double_application_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError,'Unreviewed'):policy.patched_source(b'unknown source','speech')
        source=self.SOURCE.encode()
        with patch.object(policy,'SOURCE_SHA256',hashlib.sha256(source).hexdigest()):
            with self.assertRaisesRegex(RuntimeError,'Unreviewed'):
                policy.patched_source(policy.patched_source(source,'speech'),'speech')

    def test_build_is_separate_idempotent_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as name:
            source=Path(name)/'source.py'
            output=Path(name)/'overlay.py'
            source.write_text(self.SOURCE)
            with patch.object(policy,'SOURCE_SHA256',hashlib.sha256(source.read_bytes()).hexdigest()):
                with self.assertRaises(ValueError):policy.build(source,source,'speech')
                self.assertTrue(policy.build(source,output,'speech'))
                self.assertFalse(policy.build(source,output,'speech'))
                self.assertEqual(source.read_text(),self.SOURCE)
                self.assertEqual(output.stat().st_mode & 0o777,0o600)
                output.write_text('existing operator configuration')
                with self.assertRaises(ValueError):policy.build(source,output,'speech')
                output.unlink()
                output.symlink_to(source)
                with self.assertRaises(ValueError):policy.build(source,output,'speech')


if __name__ == '__main__':
    unittest.main()
