from pathlib import Path
from types import SimpleNamespace
import unittest
import io
import json
import tempfile
from unittest.mock import patch
from whisrs_ibus.config import Settings
from whisrs_ibus.doctor import inspect


class DoctorTests(unittest.TestCase):
    def gateway(self,key):
        return Settings(13308,None,'wss://gateway.example/v1/realtime','speech','/fake/whisrs',
                        connection='gateway',gateway_model='local/whisper-live',api_key_file=str(key))

    def test_gateway_default_check_reads_key_and_trust_but_does_not_connect(self):
        with tempfile.TemporaryDirectory() as name:
            key=Path(name)/'key';key.write_text('sk-synthetic');key.chmod(0o600)
            with patch('whisrs_ibus.transport.SpeechConnection.check_gateway') as catalog,patch('whisrs_ibus.doctor.subprocess.run',return_value=SimpleNamespace(returncode=0)):
                result=inspect(self.gateway(key))
            catalog.assert_not_called()
            self.assertTrue(result['gateway_credential_ready'])
            self.assertTrue(result['gateway_trust_configured'])
            self.assertNotIn('backend_readiness_verified',result)
            self.assertFalse(result['text_inserted'])

    def test_gateway_catalog_success_does_not_claim_model_is_loaded(self):
        with tempfile.TemporaryDirectory() as name:
            key=Path(name)/'key';key.write_text('sk-synthetic');key.chmod(0o600)
            with patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'GNOME'}),patch('pathlib.Path.is_file',return_value=True),patch('os.access',return_value=True),patch('whisrs_ibus.doctor.subprocess.run',side_effect=[SimpleNamespace(returncode=0,stdout='0.2.4\n'),SimpleNamespace(returncode=0)]),patch('whisrs_ibus.transport.SpeechConnection.check_gateway') as catalog:
                result=inspect(self.gateway(key),upstream=True)
            catalog.assert_called_once()
            self.assertTrue(result['ready'])
            self.assertTrue(result['gateway_catalog_authorized'])
            self.assertFalse(result['backend_readiness_verified'])
            self.assertNotIn('model_loaded',result)

    def test_default_check_never_contacts_model_server(self):
        settings=Settings(13308,'http://127.0.0.1:13306','ws://127.0.0.1:13306/v1/realtime','speech','/fake/whisrs')
        with patch('whisrs_ibus.doctor.subprocess.run',return_value=SimpleNamespace(returncode=0)),patch('whisrs_ibus.doctor.urllib.request.build_opener') as opener:
            result=inspect(settings)
        opener.assert_not_called()
        self.assertFalse(result['microphone_recorded'])
        self.assertFalse(result['text_inserted'])
        self.assertIn('native_ibus_ready',result)
        self.assertIn('tested_whisrs_version',result)

    def test_ready_checks_the_actual_runtime_bindings_and_recorder_version(self):
        settings=Settings(13308,'http://127.0.0.1:13306','ws://127.0.0.1:13306/v1/realtime','speech','/fake/whisrs')
        with patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'ubuntu:GNOME'}),patch('pathlib.Path.is_file',return_value=True),patch('os.access',return_value=True),patch('whisrs_ibus.doctor.subprocess.run',side_effect=[SimpleNamespace(returncode=0,stdout='whisrs 0.2.4\n0.2.4\n'),SimpleNamespace(returncode=0)]):
            result=inspect(settings)
        self.assertTrue(result['ready'])

    def test_upstream_probe_checks_readiness_without_loading_or_downloading(self):
        for manage,downloaded,loaded,expected in [(False,True,False,False),(True,True,False,True),(True,False,False,False),(False,False,True,True)]:
            settings=Settings(13308,'http://127.0.0.1:13306','ws://127.0.0.1:13306/v1/realtime','speech','/fake/whisrs',manage_model_load=manage)
            responses=[io.BytesIO(json.dumps({'data':[{'id':'speech','downloaded':downloaded}]}).encode()),io.BytesIO(json.dumps({'all_models_loaded':[{'model_name':'speech','loaded':loaded}]}).encode())]
            with self.subTest(manage=manage,downloaded=downloaded,loaded=loaded),patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'GNOME'}),patch('pathlib.Path.is_file',return_value=True),patch('os.access',return_value=True),patch('whisrs_ibus.doctor.subprocess.run',side_effect=[SimpleNamespace(returncode=0,stdout='0.2.4\n'),SimpleNamespace(returncode=0)]),patch('whisrs_ibus.doctor.urllib.request.build_opener') as builder:
                builder.return_value.open.side_effect=responses
                result=inspect(settings,upstream=True)
                self.assertEqual(result['ready'],expected)
                self.assertEqual([call.args[0] for call in builder.return_value.open.call_args_list],[settings.base+'/v1/models',settings.base+'/v1/health'])
