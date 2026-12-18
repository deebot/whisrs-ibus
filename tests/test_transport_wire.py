"""Exercise actual loopback handshakes; no external server or credential needed."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response
from whisrs_ibus.transport import SpeechConnection
from whisrs_ibus import setup_validation


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key=Path(self.temp.name)/'key'
        self.key.write_text('sk-fixture-only');self.key.chmod(0o600)

    def connection(self,port):
        return SpeechConnection(connection='gateway',upstream=f'ws://127.0.0.1:{port}/v1/realtime',
                                model='speech',gateway_model='local/whisper-live',
                                api_key_file=self.key,vad_threshold=.03)

    async def test_authenticated_catalog_and_websocket_preserve_the_lemonade_dialect(self):
        observed={}
        async def request(ws,request):
            if request.path=='/v1/models':
                observed['catalog_auth']=request.headers.get('Authorization')
                observed['catalog_beta']=request.headers.get('OpenAI-Beta')
                body=json.dumps({'data':[{'id':'local/whisper-live'}]}).encode()
                return Response(200,'OK',Headers([('Content-Length',str(len(body)))]),body)
        async def handler(ws):
            observed['path']=ws.request.path
            observed['headers']=ws.request.headers
            observed['session']=json.loads(await ws.recv())
            await ws.send(json.dumps({'type':'session.updated'}))
        async with serve(handler,'127.0.0.1',0,process_request=request) as server:
            c=self.connection(server.sockets[0].getsockname()[1])
            await asyncio.to_thread(c.check_gateway)
            async with c.open() as ws:
                await ws.send(json.dumps(c.session_update()))
                await ws.recv()
        self.assertEqual(observed['catalog_auth'],'Bearer sk-fixture-only')
        self.assertIsNone(observed['catalog_beta'])
        self.assertIn('model=local%2Fwhisper-live',observed['path'])
        self.assertIn('intent=transcription',observed['path'])
        self.assertEqual(observed['headers']['Authorization'],'Bearer sk-fixture-only')
        self.assertEqual(observed['headers']['OpenAI-Beta'],'realtime=v1')
        self.assertEqual(observed['session']['session'],{'model':'speech','turn_detection':
                         {'type':'server_vad','threshold':.03,'silence_duration_ms':800}})

    async def test_redirect_never_forwards_a_gateway_key_to_another_server(self):
        destination_requests=[]
        async def destination(ws,request):
            destination_requests.append(request.path)
            return Response(403,'Forbidden',Headers(),b'')
        async def unused(ws):
            self.fail('Redirect endpoint must not upgrade to WebSocket')
        async with serve(unused,'127.0.0.1',0,process_request=destination) as target:
            port=target.sockets[0].getsockname()[1]
            async def redirect(ws,request):
                path='/v1/models' if request.path=='/v1/models' else '/v1/realtime'
                return Response(302,'Found',Headers([('Location',f'http://127.0.0.1:{port}'+path)]),b'')
            async with serve(unused,'127.0.0.1',0,process_request=redirect) as server:
                c=self.connection(server.sockets[0].getsockname()[1])
                with self.assertRaisesRegex(RuntimeError,'gateway_authorization_or_catalog_failed'):
                    await asyncio.to_thread(c.check_gateway)
                with self.assertRaisesRegex(RuntimeError,'gateway_redirect_refused'):
                    async with c.open():pass
        self.assertEqual(destination_requests,[])

    async def test_invalid_key_fails_before_network_connection(self):
        calls=[]
        async def request(ws,request):
            calls.append(request.path)
        async def handler(ws):
            pass
        async with serve(handler,'127.0.0.1',0,process_request=request) as server:
            c=self.connection(server.sockets[0].getsockname()[1])
            self.key.chmod(0o644)
            with self.assertRaisesRegex(RuntimeError,'gateway_credential_unavailable'):
                async with c.open():pass
        self.assertEqual(calls,[])

    async def test_setup_checks_catalog_and_websocket_without_audio_or_session_updates(self):
        requests=[];messages=[]
        async def request(ws,request):
            requests.append(request.path)
            if request.path=='/v1/models':
                self.assertEqual(request.headers.get('Authorization'),'Bearer sk-fixture-only')
                body=json.dumps({'data':[{'id':'local/whisper-live'}]}).encode()
                return Response(200,'OK',Headers([('Content-Length',str(len(body)))]),body)
        async def handler(ws):
            async for message in ws:messages.append(message)
        async with serve(handler,'127.0.0.1',0,process_request=request) as server:
            c=self.connection(server.sockets[0].getsockname()[1])
            rows=await asyncio.to_thread(setup_validation.catalog,c)
            self.assertEqual(rows,[{'id':'local/whisper-live'}])
            await asyncio.to_thread(setup_validation.realtime,c)
        self.assertEqual(len(requests),2)
        self.assertIn('/v1/realtime?',requests[1]);self.assertEqual(messages,[])

    async def test_setup_catalog_refuses_redirect_without_forwarding_key(self):
        destination=[]
        async def target_request(ws,request):
            destination.append(request.path)
        async def unused(ws):pass
        async with serve(unused,'127.0.0.1',0,process_request=target_request) as target:
            port=target.sockets[0].getsockname()[1]
            async def redirect(ws,request):
                return Response(302,'Found',Headers([('Location',f'http://127.0.0.1:{port}/v1/models')]),b'')
            async with serve(unused,'127.0.0.1',0,process_request=redirect) as server:
                c=self.connection(server.sockets[0].getsockname()[1])
                with self.assertRaises(setup_validation.ValidationError):await asyncio.to_thread(setup_validation.catalog,c)
                with self.assertRaises(setup_validation.ValidationError):await asyncio.to_thread(setup_validation.realtime,c)
        self.assertEqual(destination,[])
