"""Drafts may revise freely; committed phrases must be exact and safe."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import io
import json

from whisrs_ibus import engine as ime


class CompositionTests(unittest.TestCase):
    def test_stop_releases_a_reset_deferred_for_shortcut_dispatch(self):
        state=ime.Composition()
        state.preview('provisional')
        state.reset_pending=True
        state.request_stop()
        self.assertFalse(state.reset_pending)
        self.assertFalse(state.reset_cancels())
        self.assertEqual(state.final('Corrected.'),'Corrected.')

    def test_stop_reset_preserves_draft_until_actual_final_arrives(self):
        state = ime.Composition()
        state.preview('This is a provisional phrase')
        self.assertTrue(state.reset_cancels())
        state.request_stop()
        self.assertFalse(state.reset_cancels())
        self.assertEqual(state.characters, 0)
        self.assertEqual(state.draft, 'This is a provisional phrase')
        self.assertEqual(state.final('This is the corrected final phrase.'), 'This is the corrected final phrase.')
        self.assertEqual(state.draft, '')
        self.assertEqual(state.phrases, 1)

    def test_stop_does_not_prevent_late_draft_correction_or_duplicate_guard(self):
        state = ime.Composition()
        state.preview('Use CPU')
        state.request_stop()
        self.assertEqual(state.preview('Use NPU'), 'Use NPU')
        self.assertFalse(state.reset_cancels())
        self.assertEqual(state.final('Use NPU.', 'one'), 'Use NPU.')
        self.assertEqual(state.final('Use NPU.', 'one'), '')

    def test_revision_before_commit_and_continued_recording(self):
        state = ime.Composition()
        self.assertEqual(state.preview('Use CPU'), 'Use CPU')
        self.assertEqual(state.preview('Use NPU'), 'Use NPU')
        self.assertEqual(state.characters, 0)
        self.assertEqual(state.final('Use the NPU.', 'one'), 'Use the NPU.')
        self.assertEqual(state.preview('Keep talking'), ' Keep talking')
        self.assertEqual(state.final('Keep talking.', 'two'), ' Keep talking.')
        self.assertEqual(state.phrases, 2)

    def test_repeated_delivery_is_not_duplicate_typing(self):
        state = ime.Composition()
        self.assertEqual(state.final('Hello.', 'one'), 'Hello.')
        self.assertEqual(state.final('Hello.', 'one'), '')
        self.assertEqual(state.final('Hello.', 'two'), ' Hello.')

    def test_no_ids_does_not_drop_deliberately_repeated_phrases(self):
        state = ime.Composition()
        self.assertEqual(state.final('Yes.'), 'Yes.')
        self.assertEqual(state.final('Yes.'), ' Yes.')

    def test_controls_cannot_submit_chat_or_terminal(self):
        state = ime.Composition()
        self.assertEqual(state.final('\n  example\r\n text\t\x00\x1b '), 'example text')
        self.assertEqual(state.final(' \n '), '')
        self.assertEqual(state.phrases, 1)


class ModelReadinessTests(unittest.TestCase):
    def request_fixture(self, loaded, downloaded):
        calls = []
        class Opener:
            def open(self, request, timeout):
                calls.append((request.full_url, request.data))
                if request.full_url.endswith('/health'):
                    result = {'all_models_loaded': [{'model_name': 'speech', 'loaded': loaded}]}
                elif request.full_url.endswith('/models'):
                    result = {'data': [{'id': 'speech', 'downloaded': downloaded}]}
                else:
                    result = {}
                return io.BytesIO(json.dumps(result).encode())
        return calls, Opener()

    def test_loads_only_an_existing_downloaded_model(self):
        calls, opener = self.request_fixture(False, True)
        with patch.object(ime.urllib.request, 'build_opener', return_value=opener):
            ime.ensure_loaded('http://127.0.0.1:1', 'speech')
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads(calls[-1][1]), {'model_name': 'speech'})

    def test_refuses_to_trigger_model_download(self):
        calls, opener = self.request_fixture(False, False)
        with patch.object(ime.urllib.request, 'build_opener', return_value=opener):
            with self.assertRaisesRegex(RuntimeError, 'not_downloaded'):
                ime.ensure_loaded('http://127.0.0.1:1', 'speech')
        self.assertEqual(len(calls), 2)

    def test_already_loaded_does_not_reload(self):
        calls, opener = self.request_fixture(True, True)
        with patch.object(ime.urllib.request, 'build_opener', return_value=opener):
            ime.ensure_loaded('http://127.0.0.1:1', 'speech')
        self.assertEqual(len(calls), 1)


class KeyboardRecoveryTests(unittest.TestCase):
    def test_shortcut_modifiers_and_releases_do_not_cancel_a_draft(self):
        for key in (0xffe1,0xffe2,0xffe7,0xffe8,0xffe9,0xffea,0xffeb,0xffec,0xffed,0xffee,0xfe03):
            self.assertEqual(ime.key_action(key,0),'modifier')
        self.assertEqual(ime.key_action(ord('w'),1 << 30),'release')
        self.assertEqual(ime.key_action(ord('W'),64|1),'stop')
        self.assertEqual(ime.key_action(ord('w'),(1 << 26)|1),'stop')
        self.assertEqual(ime.key_action(ord('w'),64|1|4),'typing')
        self.assertEqual(ime.key_action(ord('a'),0),'typing')

    def test_keep_the_real_active_keyboard(self):
        self.assertEqual(ime.previous_engine('xkb:de::ger', 'xkb:us::eng'), 'xkb:de::ger')

    def test_selected_speech_engine_uses_saved_keyboard(self):
        self.assertEqual(ime.previous_engine('whisrs-ibus-speech', 'xkb:us::eng'), 'xkb:us::eng')

    def test_missing_engine_and_contaminated_snapshot_use_configured_keyboard(self):
        self.assertEqual(ime.previous_engine(None, 'whisrs-ibus-speech', 'xkb:de::ger'), 'xkb:de::ger')

    def test_probe_engine_is_never_saved_as_previous(self):
        self.assertIsNone(ime.previous_engine('whisrs-ibus-speech-probe', 'whisrs-ibus-speech'))

    def test_legacy_speech_engine_is_not_mistaken_for_a_normal_keyboard(self):
        self.assertEqual(ime.previous_engine('engineering-speech','xkb:de::ger'),'xkb:de::ger')
        self.assertEqual(ime.previous_engine('engineering-speech-probe',None,'xkb:us::eng'),'xkb:us::eng')
        self.assertTrue(ime.normal_engine('mozc-jp'))

    def test_probe_cleanup_restores_keyboard_after_legacy_speech_fallback(self):
        path=unittest.mock.Mock()
        path.read_text.return_value=json.dumps({'engine':'xkb:us::eng','active_engine':'whisrs-ibus-speech-probe'})
        with patch.object(ime,'runtime_file',return_value=path),patch.object(ime.subprocess,'run') as run:
            run.return_value=SimpleNamespace(returncode=0,stdout='engineering-speech\n')
            ime.restore_previous('whisrs-ibus-speech-probe')
            self.assertEqual(run.call_args.args[0],['ibus','engine','xkb:us::eng'])

    def test_probe_and_production_do_not_share_recovery_files(self):
        with patch.dict(ime.os.environ, {'XDG_RUNTIME_DIR':'/tmp/example'}):
            self.assertNotEqual(ime.runtime_file(), ime.runtime_file('whisrs-ibus-speech-probe'))

    def test_restore_when_ibus_falls_back_to_another_temporary_engine(self):
        path = unittest.mock.Mock()
        path.read_text.return_value = json.dumps({'engine':'xkb:de::deu', 'active_engine':'whisrs-ibus-speech-probe'})
        with patch.object(ime, 'runtime_file', return_value=path), patch.object(ime.subprocess, 'run') as run:
            run.return_value = SimpleNamespace(returncode=0, stdout='whisrs-ibus-speech\n')
            ime.restore_previous('whisrs-ibus-speech-probe')
            self.assertEqual(run.call_args.args[0], ['ibus', 'engine', 'xkb:de::deu'])

    def test_restore_leaves_a_different_real_keyboard_alone(self):
        path = unittest.mock.Mock()
        path.read_text.return_value = json.dumps({'engine':'xkb:de::deu', 'active_engine':'whisrs-ibus-speech-probe'})
        with patch.object(ime, 'runtime_file', return_value=path), patch.object(ime.subprocess, 'run') as run:
            run.return_value = SimpleNamespace(returncode=0, stdout='xkb:us::eng\n')
            ime.restore_previous('whisrs-ibus-speech-probe')
            self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
