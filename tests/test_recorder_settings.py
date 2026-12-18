import unittest
import tomllib
from whisrs_ibus.recorder_settings import update_device


class RecorderSettingsTests(unittest.TestCase):
    def test_edit_preserves_other_settings_comments_and_credentials(self):
        original='# Preserve me\n[general]\nlanguage = "de"\n[audio]\ndevice = "default"\nvad = "rms"\n[hotkeys]\n[groq]\napi_key = "fixture-only"\n'
        updated=update_device(original,'usb-microphone')
        expected=tomllib.loads(original);expected['audio']['device']='usb-microphone'
        self.assertEqual(tomllib.loads(updated),expected)
        self.assertTrue(updated.startswith('# Preserve me'))

    def test_missing_audio_table_and_missing_device_are_supported(self):
        for original in ['[general]\nlanguage = "en"\n','[audio]\nvad = "rms"\n']:
            self.assertEqual(tomllib.loads(update_device(original,'default'))['audio']['device'],'default')

    def test_complex_layout_is_preserved_instead_of_partially_rewritten(self):
        with self.assertRaises(ValueError):update_device('["audio"]\ndevice="old"\n','new')
