import os
from pathlib import Path
import tempfile
import unittest
from whisrs_ibus.config import Settings

EXAMPLE = Path(__file__).resolve().parents[1]/'examples/config.toml'


class ConfigTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'config.toml'
            path.write_text(text)
            return Settings.load(path)

    def test_example_does_not_depend_on_infrastructure(self):
        settings=Settings.load(EXAMPLE)
        self.assertTrue(Path(settings.binary).is_absolute())
        self.assertFalse(settings.manage_model_load)
        self.assertEqual(settings.port,13308)

    def test_rejects_remote_or_credentialed_routes(self):
        original=EXAMPLE.read_text()
        for url in ['ws://remote.invalid:13306/v1/realtime','wss://127.0.0.1:13306/v1/realtime','ws://secret@127.0.0.1:13306/v1/realtime']:
            with self.subTest(url=url),self.assertRaises(ValueError):
                self.load(original.replace('ws://127.0.0.1:13306/v1/realtime',url))

    def test_rejects_port_collision_and_invalid_types(self):
        original=EXAMPLE.read_text()
        for before,after in [('listen_port = 13308','listen_port = 13306'),('listen_port = 13308','listen_port = true'),('manage_model_load = false','manage_model_load = "false"'),('engine_name = "whisrs-ibus-speech"','engine_name = "../../unsafe"')]:
            with self.subTest(after=after),self.assertRaises(ValueError):self.load(original.replace(before,after))

    def test_rejects_unknown_settings_instead_of_ignoring_typo(self):
        with self.assertRaises(ValueError):self.load(EXAMPLE.read_text()+'enable_cloud = true\n')

    def test_model_and_executable_can_be_configured(self):
        settings=self.load(EXAMPLE.read_text().replace('whisper-v3-turbo-FLM','another-speech-model').replace('~/.local/bin/whisrs','/opt/voice tools/whisrs'))
        self.assertEqual(settings.model,'another-speech-model')
        self.assertEqual(settings.binary,'/opt/voice tools/whisrs')

    def test_matching_model_is_added_to_initial_websocket_handshake(self):
        settings=Settings.load(EXAMPLE)
        self.assertIn('model=whisper-v3-turbo-FLM',settings.upstream)

    def test_url_credentials_or_mismatched_model_cannot_hide_in_query(self):
        for query in ['?token=secret','?model=different']:
            with self.subTest(query=query),self.assertRaises(ValueError):
                self.load(EXAMPLE.read_text().replace('/v1/realtime"','/v1/realtime'+query+'"'))
