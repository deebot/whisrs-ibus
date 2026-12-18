"""Read-only setup probes, input recovery and safe error reporting."""
import io
import json
import socket
import ssl
import urllib.error
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from whisrs_ibus import setup_validation as validation,wizard
from whisrs_ibus.transport import SpeechConnection


class ValidationTests(unittest.TestCase):
    def direct(self):
        return SpeechConnection(upstream='ws://127.0.0.1:13306/v1/realtime',
                                base='http://127.0.0.1:13306',model='speech')

    def test_port_rejects_bad_values_and_current_listener(self):
        for value in ['abc','0','1024','65536']:
            with self.subTest(value=value),self.assertRaises(validation.ValidationError):validation.available_port(value)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            with self.assertRaisesRegex(validation.ValidationError,'already in use'):validation.available_port(str(port))
        self.assertEqual(validation.available_port(str(port)),port)

    def test_direct_catalog_model_and_readiness_only_use_get(self):
        rows=[{'id':'speech','downloaded':True}]
        responses=[io.BytesIO(json.dumps({'data':rows}).encode()),
                   io.BytesIO(json.dumps({'all_models_loaded':[{'model_name':'speech','loaded':True}]}).encode())]
        with patch.object(validation.urllib.request,'build_opener') as builder:
            builder.return_value.open.side_effect=responses
            c=self.direct()
            self.assertEqual(validation.catalog(c),rows)
            self.assertEqual(validation.choose_model('speech',rows),'speech')
            validation.direct_ready(c,rows,False)
            requests=[call.args[0] for call in builder.return_value.open.call_args_list]
            self.assertEqual([r.full_url for r in requests],[c.base+'/v1/models',c.base+'/v1/health'])
            self.assertTrue(all(r.get_method()=='GET' and r.data is None for r in requests))

    def test_models_cannot_be_invented_or_implicitly_downloaded(self):
        rows=[{'id':'not-downloaded','downloaded':False},{'id':'speech','downloaded':True}]
        for value,message in [('missing','absent'),('not-downloaded','not downloaded')]:
            with self.assertRaisesRegex(validation.ValidationError,message):validation.choose_model(value,rows)
        with patch.object(validation,'read_json',return_value={'all_models_loaded':[]}):
            with self.assertRaisesRegex(validation.ValidationError,'not loaded'):validation.direct_ready(self.direct(),rows,False)
            validation.direct_ready(self.direct(),rows,True)

    def test_gateway_checks_alias_without_claiming_backend_model_exists(self):
        c=SpeechConnection(connection='gateway',upstream='wss://gateway.example/v1/realtime',
                           gateway_model='speech-alias',model='backend-not-visible',api_key_file='/unused')
        rows=[{'id':'speech-alias'}]
        with patch.object(validation,'read_json',return_value={'data':rows}) as read:
            self.assertEqual(validation.catalog(c,key='sk-fixture'),rows)
        self.assertEqual(read.call_args.args[1],{'Authorization':'Bearer sk-fixture'})
        with patch.object(validation,'read_json',return_value={'data':[{'id':'another-alias'}]}):
            with self.assertRaisesRegex(validation.ValidationError,'not authorized'):validation.catalog(c,key='sk-fixture')

    def test_empty_or_malformed_catalogs_are_not_accepted(self):
        for document in [{},{'data':[]},{'data':[{'id':''}]},{'data':[{'id':'bad\nline'}]},{'data':'not-a-list'}]:
            with self.subTest(document=document),patch.object(validation,'read_json',return_value=document):
                with self.assertRaises(validation.ValidationError):validation.catalog(self.direct())

    def test_network_errors_do_not_echo_response_bodies_or_credentials(self):
        secret='sk-fixture-never-display'
        failures=[urllib.error.HTTPError('https://gateway',401,secret,{},None),
                  urllib.error.HTTPError('https://gateway',404,secret,{},None),
                  urllib.error.URLError(ssl.SSLCertVerificationError(secret)),
                  urllib.error.URLError(secret)]
        for error in failures:
            with self.subTest(kind=type(error).__name__),patch.object(validation.urllib.request,'build_opener') as builder:
                builder.return_value.open.side_effect=error
                with self.assertRaises(validation.ValidationError) as caught:validation.read_json('https://gateway/v1/models')
                self.assertNotIn(secret,str(caught.exception))

    def test_input_can_be_corrected_after_error_without_restarting_setup(self):
        # Enter a missing model, choose change, then supply an existing one.
        with patch('builtins.input',side_effect=['missing','2','speech']),redirect_stdout(io.StringIO()) as out:
            result=wizard.checked_input(wizard.Terminal(),'Model ID',parse=lambda value:validation.choose_model(value,[{'id':'speech','downloaded':True}]))
        self.assertEqual(result,'speech');self.assertIn('absent',out.getvalue())

    def test_examples_are_not_accepted_as_required_defaults(self):
        def nonempty(value):
            if not value:raise ValueError('Required')
            return value
        with patch('builtins.input',side_effect=['','2','actual-value']) as prompt,redirect_stdout(io.StringIO()):
            result=wizard.checked_input(wizard.Terminal(),'Required input',parse=nonempty,example='sample-value')
        self.assertEqual(result,'actual-value')
        self.assertIn('[example: sample-value; required]',prompt.call_args_list[0].args[0])

    def test_optional_blank_hint_does_not_become_a_literal_value(self):
        with patch('builtins.input',return_value='') as prompt:
            result=wizard.checked_input(wizard.Terminal(),'VAD',example='0.03',blank='server default')
        self.assertEqual(result,'')
        self.assertIn('blank = server default',prompt.call_args.args[0])
        self.assertNotIn('required',prompt.call_args.args[0])

    def test_server_retry_change_and_cancel_do_not_change_files(self):
        check_values=iter([validation.ValidationError('Server unavailable'),['catalog']])
        def check():
            value=next(check_values)
            if isinstance(value,Exception):raise value
            return value
        with patch('builtins.input',return_value='1'),redirect_stdout(io.StringIO()):
            self.assertEqual(wizard.checked_server(wizard.Terminal(),check),(True,['catalog']))
        for answer in ['2','3']:
            with patch('builtins.input',return_value=answer),redirect_stdout(io.StringIO()):
                def unavailable():raise validation.ValidationError('Server unavailable')
                if answer=='2':self.assertEqual(wizard.checked_server(wizard.Terminal(),unavailable),(False,None))
                else:
                    with self.assertRaisesRegex(ValueError,'cancelled'):wizard.checked_server(wizard.Terminal(),unavailable)
