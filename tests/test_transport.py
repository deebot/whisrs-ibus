import os
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch
from whisrs_ibus.transport import AudioLevels, SpeechConnection, recognition_event


class SpeechTransportTests(unittest.TestCase):
    def test_audio_metadata_retains_no_samples_and_tracks_quiet_intervals(self):
        import base64
        from array import array
        levels=AudioLevels()
        levels.observe(base64.b64encode(b'\0'*32000).decode())
        levels.observe(base64.b64encode(array('h',[1000]*16000).tobytes()).decode())
        self.assertEqual(levels.summary()['seconds'],2)
        self.assertEqual(levels.summary()['longest_quiet_ms'],1000)
        self.assertEqual(set(vars(levels)),{'samples','minimum','maximum','quiet_samples','longest_quiet','threshold'})

    def test_explicit_vad_threshold_preserves_pause_detection_without_changing_model(self):
        c=self.gateway(vad_threshold=0.03)
        self.assertEqual(c.session_update()['session']['turn_detection'],
                         {'type':'server_vad','threshold':0.03,'silence_duration_ms':800})
        self.assertEqual(c.session_update()['session']['model'],'actual-speech-model')
        for value in [True,0,-0.1,1,float('nan'),float('inf'),'0.03']:
            with self.subTest(value=value),self.assertRaises(ValueError):self.gateway(vad_threshold=value)
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = Path(self.temp.name)/'key'
        self.key.write_text('sk-synthetic-test-key\n')
        self.key.chmod(0o600)

    def gateway(self, **kw):
        values = dict(connection='gateway', protocol='lemonade',
            upstream='wss://gateway.example:13443/v1/realtime',model='actual-speech-model',
            gateway_model='local/whisper-live',api_key_file=self.key)
        return SpeechConnection(**dict(values, **kw))

    def test_gateway_alias_auth_and_backend_model_are_distinct(self):
        c = self.gateway()
        self.assertIn('model=local%2Fwhisper-live',c.upstream)
        self.assertIn('intent=transcription',c.upstream)
        self.assertEqual(c.headers(),{'Authorization':'Bearer sk-synthetic-test-key'})
        self.assertEqual(c.session_update()['session']['model'],'actual-speech-model')
        self.assertEqual(c.session_update()['session']['turn_detection'],{'type':'server_vad'})
        self.assertEqual(c.ssl_context().verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(c.ssl_context().check_hostname)

    def test_direct_mode_still_loads_only_the_existing_model_and_has_no_key(self):
        c = SpeechConnection(upstream='ws://127.0.0.1:13306/v1/realtime?model=speech',
                             model='speech',base='http://127.0.0.1:13306')
        calls=[]
        c.prepare(lambda base,model:calls.append((base,model)))
        self.assertEqual(calls,[('http://127.0.0.1:13306','speech')])
        self.assertEqual(c.headers(),{})

    def test_gateway_never_calls_lemonade_model_management(self):
        c=self.gateway()
        with patch.object(c,'check_gateway') as check:
            c.prepare(lambda *args:self.fail('Model load attempted through gateway'))
        check.assert_called_once()

    def test_gateway_preserves_flat_lemonade_vad_dialect(self):
        c=self.gateway()
        self.assertEqual(c.connect_options()['additional_headers']['OpenAI-Beta'],'realtime=v1')
        self.assertEqual(c.session_update()['session']['turn_detection'],{'type':'server_vad'})
        direct=SpeechConnection(upstream='ws://127.0.0.1:13306/v1/realtime',model='speech',
                                base='http://127.0.0.1:13306')
        self.assertNotIn('OpenAI-Beta',direct.connect_options()['additional_headers'])

    def test_secret_permissions_content_and_symlinks_are_refused(self):
        c=self.gateway()
        for content in ['sk-test\nInjected: header','not-an-api-key']:
            self.key.write_text(content)
            with self.assertRaisesRegex(RuntimeError,'gateway_credential_unavailable'):c.headers()
        self.key.write_text('sk-test');self.key.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError,'gateway_credential_unavailable'):c.headers()
        self.key.chmod(0o600)
        alias=self.key.with_name('symlink');alias.symlink_to(self.key)
        with self.assertRaisesRegex(RuntimeError,'gateway_credential_unavailable'):self.gateway(api_key_file=alias).headers()

    def test_arbitrary_routes_credentials_queries_and_protocols_are_refused(self):
        for url in ['ws://remote.example/v1/realtime','wss://user:password@gateway.example/v1/realtime',
                    'wss://gateway.example/v1/realtime?api_key=secret',
                    'wss://gateway.example/v1/realtime?model=cloud',
                    'wss://gateway.example/v1/realtime?intent=conversation',
                    'wss://gateway.example/v1/chat/completions']:
            with self.subTest(url=url),self.assertRaises(ValueError):self.gateway(upstream=url)
        with self.assertRaises(ValueError):self.gateway(protocol='openai-realtime')
        with self.assertRaises(ValueError):self.gateway(gateway_model=None)

    def test_snapshot_revisions_are_not_mistaken_for_append_fragments(self):
        prefix='conversation.item.input_audio_transcription.'
        self.assertEqual(recognition_event({'type':prefix+'delta','delta':'Open the file','item_id':'a'}),
                         ('draft','Open the file','a'))
        self.assertEqual(recognition_event({'type':prefix+'delta','delta':'Open the folder','item_id':'a'}),
                         ('draft','Open the folder','a'))
        self.assertEqual(recognition_event({'type':prefix+'completed','transcript':'Open the folder.','item_id':'a'}),
                         ('final','Open the folder.','a'))
        with self.assertRaisesRegex(RuntimeError,'recognition_failed'):
            recognition_event({'type':'error','error':{'message':'untrusted transcript or secret'}})
