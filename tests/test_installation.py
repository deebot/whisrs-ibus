import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from whisrs_ibus.config import Settings
from whisrs_ibus.installation import Installation, PROFILE, UNIT, current_profile, render_service, render_profile


class FakeCommands:
    def __init__(self):
        self.profile='original'
        self.active=False
        self.busy=False
        self.fail_profile=False
        self.calls=[]

    def __call__(self,args,**kwargs):
        self.calls.append(args)
        rc=0;out=''
        if args[0]=='/fake/whisrs':
            if args[1]=='status':out='recording' if self.busy else 'idle'
            elif len(args)==2:out='* '+self.profile+'\n'
            elif self.fail_profile and args[2]==PROFILE:rc=1
            else:self.profile=args[2]
        else:
            operation=args[2]
            if operation=='is-active':rc=0 if self.active else 3
            elif operation=='enable':self.active=True
            elif operation=='disable':self.active=False
        return SimpleNamespace(returncode=rc,stdout=out,stderr='')


class RestartingCommands(FakeCommands):
    """Model whisrs's async ack, stale profile and unavailable control socket."""
    def __init__(self):
        super().__init__()
        self.pending=None
        self.selected='original'
        self.polls=0
        self.override=False
        self.refuse_restore=False
        self.stopped_on=None

    def __call__(self,args,**kwargs):
        if args[0]!='/fake/whisrs':
            if args[2]=='disable':self.stopped_on=self.profile
            return super().__call__(args,**kwargs)
        self.calls.append(args)
        out='';rc=0
        if args[1]=='status':
            if self.pending:
                self.polls+=1
                if self.polls==2:
                    out='whisrsd is not running. Start it with whisrsd'
                else:
                    if self.polls>=4:
                        self.profile='forced' if self.override and self.pending==PROFILE else self.pending
                        self.pending=None
                    out='idle'
            else:out='idle'
        elif len(args)==2:
            out=f'whisrsd runs on {self.profile}; {self.selected} applies when it restarts\n* {self.selected}\n'
        elif self.pending:
            # A refusal can arrive even though the previous command succeeded.
            rc=1
        elif self.refuse_restore and args[2]=='original':
            # Regression: a zero exit status is not proof of restoration.
            pass
        else:
            self.pending=args[2];self.selected=args[2];self.polls=0
        return SimpleNamespace(returncode=rc,stdout=out,stderr='')


class Clock:
    def __init__(self):self.now=0
    def monotonic(self):return self.now
    def sleep(self,delay):self.now+=delay


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,{'XDG_CONFIG_HOME':str(self.root/'config'),'XDG_STATE_HOME':str(self.root/'state')})
        self.env.start()
        self.uid=patch("whisrs_ibus.installation.os.geteuid",return_value=1000)
        self.uid.start()
        self.sockets=patch("whisrs_ibus.installation.socket.socket")
        self.socket_mock=self.sockets.start()
        self.socket_mock.return_value.__enter__.return_value.connect_ex.return_value=111
        self.commands=FakeCommands()
        self.clock=Clock()
        for attribute in ('sleep','monotonic'):
            patcher=patch('whisrs_ibus.installation.time.'+attribute,getattr(self.clock,attribute))
            patcher.start();self.addCleanup(patcher.stop)
        settings=Settings(49153,'http://127.0.0.1:49154','ws://127.0.0.1:49154/v1/realtime','example-model','/fake/whisrs')
        self.install=Installation(self.root/'config/whisrs-ibus/config.toml',settings,runner=self.commands)
        self.config=self.install.config
        self.config.parent.mkdir(parents=True)
        self.config.write_text('my original config')
        self.original=self.root/'config/whisrs/config.toml'
        self.original.parent.mkdir(parents=True)
        self.original.write_text('existing upstream user settings')

    def tearDown(self):
        self.uid.stop();self.sockets.stop();self.env.stop();self.temp.cleanup()

    def test_install_preserves_original_configuration_and_does_not_enable(self):
        self.install.install()
        self.assertFalse(self.commands.active)
        self.assertEqual(self.commands.profile,'original')
        self.assertEqual(self.original.read_text(),'existing upstream user settings')
        self.assertEqual(self.config.read_text(),'my original config')
        self.assertIn('MemoryMax=256M',self.install.unit.read_text())
        self.assertEqual(self.install.profile.stat().st_mode & 0o777,0o600)
        self.assertFalse(any(c[:2]==['/fake/whisrs','toggle'] for c in self.commands.calls))

    def test_install_refuses_to_overwrite_an_unmanaged_profile(self):
        self.install.profile.parent.mkdir(parents=True)
        self.install.profile.write_text('my own profile')
        with self.assertRaisesRegex(RuntimeError,'overwrite'):self.install.install()
        self.assertFalse(self.install.unit.exists())
        self.assertEqual(self.install.profile.read_text(),'my own profile')

    def test_failed_install_reload_restores_the_previous_owned_unit_and_manifest(self):
        self.install.install()
        before_unit=self.install.unit.read_text();before_manifest=self.install.manifest.read_text()
        self.install.config=self.root/'new-location/config.toml'
        def fail_reload(args,**kw):
            value=self.commands(args,**kw)
            if args[:3]==['systemctl','--user','daemon-reload']:value.returncode=1
            return value
        self.install.runner=fail_reload
        with self.assertRaises(RuntimeError):self.install.install()
        self.assertEqual(self.install.unit.read_text(),before_unit)
        self.assertEqual(self.install.manifest.read_text(),before_manifest)

    def test_modified_managed_file_is_preserved(self):
        self.install.install()
        self.install.unit.write_text('user customization')
        with self.assertRaisesRegex(RuntimeError,'edited'):self.install.uninstall()
        self.assertEqual(self.install.unit.read_text(),'user customization')

    def test_enable_then_disable_restores_actual_previous_profile(self):
        self.install.install()
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'):
            self.install.enable()
        self.assertEqual(self.commands.profile,PROFILE)
        self.assertTrue(self.commands.active)
        self.assertEqual(json.loads(self.install.activation.read_text())['previous_profile'],'original')
        self.install.disable()
        self.assertEqual(self.commands.profile,'original')
        self.assertFalse(self.commands.active)
        self.assertFalse(self.install.activation.exists())

    def test_existing_listener_prevents_enabling_without_profile_changes(self):
        self.install.install()
        self.socket_mock.return_value.__enter__.return_value.connect_ex.return_value=0
        with self.assertRaisesRegex(RuntimeError,'already in use'):self.install.enable()
        self.assertEqual(self.commands.profile,'original')
        self.assertFalse(self.install.activation.exists())

    def test_failed_profile_activation_rolls_back(self):
        self.install.install()
        self.commands.fail_profile=True
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'),self.assertRaisesRegex(RuntimeError,'rollback'):
            self.install.enable()
        self.assertEqual(self.commands.profile,'original')
        self.assertFalse(self.commands.active)
        self.assertFalse(self.install.activation.exists())

    def asynchronous_recorder(self):
        self.install.install()
        self.commands=RestartingCommands()
        self.install.runner=self.commands

    def test_enable_waits_for_async_restart_before_deciding_it_failed(self):
        self.asynchronous_recorder()
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'):
            result=self.install.enable()
        self.assertTrue(result['enabled'])
        self.assertEqual(self.commands.profile,PROFILE)
        self.assertIsNone(self.commands.pending)
        self.assertTrue(self.commands.active)
        self.assertEqual(self.install.previous_profile(),'original')
        switches=[c for c in self.commands.calls if c[:2]==['/fake/whisrs','profile'] and len(c)==3]
        self.assertEqual(switches,[['/fake/whisrs','profile',PROFILE]])

    def test_disable_waits_for_actual_original_profile_before_stopping_adapter(self):
        self.asynchronous_recorder()
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'):
            self.install.enable()
        self.install.disable()
        self.assertEqual(self.commands.profile,'original')
        self.assertEqual(self.commands.stopped_on,'original')
        self.assertFalse(self.commands.active)
        self.assertFalse(self.install.activation.exists())

    def test_rollback_waits_for_async_restoration(self):
        self.asynchronous_recorder();self.commands.override=True
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'),self.assertRaisesRegex(RuntimeError,'rollback verified'):
            self.install.enable()
        self.assertEqual(self.commands.profile,'original')
        self.assertIsNone(self.commands.pending)
        self.assertFalse(self.commands.active)
        self.assertFalse(self.install.activation.exists())

    def test_failed_rollback_keeps_recovery_record_despite_zero_exit_code(self):
        self.asynchronous_recorder();self.commands.override=True;self.commands.refuse_restore=True
        with patch('whisrs_ibus.doctor.inspect',return_value={'ready':True}),patch.object(self.install,'ready'),self.assertRaisesRegex(RuntimeError,'rollback incomplete'):
            self.install.enable()
        self.assertEqual(self.commands.profile,'forced')
        self.assertEqual(self.install.previous_profile(),'original')
        self.assertFalse(self.commands.active)

    def test_refused_request_is_retried_after_the_in_flight_restart_settles(self):
        self.asynchronous_recorder()
        self.commands.pending=PROFILE;self.commands.selected=PROFILE
        self.install.switch_profile('original')
        self.assertEqual(self.commands.profile,'original')
        self.assertIsNone(self.commands.pending)

    def test_new_selected_profile_with_no_running_recorder_is_not_success(self):
        self.install.install()
        original=self.commands.__call__
        def absent(args,**kw):
            if args==['/fake/whisrs','status']:
                return SimpleNamespace(returncode=0,stdout='whisrsd is not running',stderr='')
            if args==['/fake/whisrs','profile']:
                return SimpleNamespace(returncode=0,stdout='* '+PROFILE+'\n',stderr='')
            return original(args,**kw)
        self.install.runner=absent
        with self.assertRaisesRegex(RuntimeError,'Timed out'):self.install.switch_profile(PROFILE,timeout=.4)
        self.assertFalse(any(c[:2]==['/fake/whisrs','toggle'] for c in self.commands.calls))

    def test_busy_recorder_is_never_cancelled_by_management(self):
        self.install.install();self.commands.busy=True
        with self.assertRaisesRegex(RuntimeError,'dictation'):self.install.enable()
        self.assertFalse(self.commands.active)
        self.assertFalse(self.install.activation.exists())

    def test_disable_preserves_a_manual_profile_change(self):
        self.install.install()
        self.install.activation.parent.mkdir(parents=True,exist_ok=True)
        self.install.activation.write_text(json.dumps({'schema':1,'previous_profile':'original'}))
        self.commands.profile='another-profile'
        self.install.disable()
        self.assertEqual(self.commands.profile,'another-profile')

    def test_uninstall_keeps_user_configuration_and_upstream_files(self):
        self.install.install();self.install.uninstall()
        self.assertFalse(self.install.unit.exists())
        self.assertFalse(self.install.profile.exists())
        self.assertTrue(self.config.exists())
        self.assertTrue(self.original.exists())

    def test_uninstall_progress_reports_removals_only_after_success(self):
        self.install.install();messages=[]
        def progress(message):
            messages.append(message)
            if message.startswith('Removed file: '):
                self.assertFalse(Path(message.removeprefix('Removed file: ')).exists())
        self.install.uninstall(progress=progress)
        self.assertIn('Stopped/disabled user service: whisrs-ibus.service',messages)
        for path in [self.install.unit,self.install.profile,self.install.manifest]:
            self.assertIn('Removed file: '+str(path),messages)
        self.assertTrue(self.config.exists());self.assertTrue(self.original.exists())

    def test_modified_files_are_never_reported_as_removed(self):
        self.install.install();self.install.unit.write_text('custom service');messages=[]
        with self.assertRaisesRegex(RuntimeError,'edited'):self.install.uninstall(progress=messages.append)
        self.assertFalse(any(message.startswith('Removed') for message in messages))
        self.assertEqual(self.install.unit.read_text(),'custom service')

    def test_missing_owned_file_is_reported_as_already_absent(self):
        self.install.install();self.install.profile.unlink();messages=[]
        self.install.uninstall(progress=messages.append)
        self.assertIn('Already absent: '+str(self.install.profile),messages)
        self.assertNotIn('Removed file: '+str(self.install.profile),messages)

    def test_tampered_manifest_cannot_delete_other_files(self):
        self.install.install()
        self.install.manifest.write_text(json.dumps({'schema':1,'files':{str(self.original):'whatever'}}))
        with self.assertRaisesRegex(RuntimeError,'manifest'):self.install.uninstall()
        self.assertTrue(self.original.exists())

    def test_actual_daemon_profile_takes_precedence_over_cli_state(self):
        self.assertEqual(current_profile('whisrsd runs on work; base applies when it restarts\n* base\n  work\n'),'work')

    def test_ambiguous_profile_output_is_not_guessed(self):
        with self.assertRaises(RuntimeError):current_profile('Something changed in the upstream CLI')

    def test_service_quotes_paths_without_shell_execution(self):
        text=render_service(Path('/tmp/a space/100%/$HOME/config.toml'),'/tmp/a space/python')
        self.assertIn('"/tmp/a space/python"',text)
        self.assertIn('100%%/$$HOME',text)
        self.assertNotIn('sh -c',text)

    def test_profile_suppresses_duplicate_output_and_keeps_model_configurable(self):
        text=render_profile(self.install.settings)
        self.assertIn('clipboard_only = true',text)
        self.assertIn('example-model',text)
        self.assertIn('49153',text)

    def test_gateway_credentials_and_route_do_not_reach_the_recorder_profile(self):
        settings=Settings(49153,None,'wss://gateway.example/v1/realtime','speech','/fake/whisrs',
                          connection='gateway',gateway_model='local/whisper-live',
                          api_key_file='/private/gateway.key',ca_file='/private/gateway-ca.crt')
        text=render_profile(settings)
        self.assertIn('ws://127.0.0.1:49153/v1/realtime',text)
        self.assertIn('model = "speech"',text)
        for value in ('gateway.example','gateway.key','gateway-ca.crt','local/whisper-live','Authorization'):
            self.assertNotIn(value,text)

    def test_invalid_activation_state_is_not_used_as_a_command(self):
        self.install.install()
        self.commands.profile=PROFILE
        self.install.activation.write_text(json.dumps({'schema':1,'previous_profile':'../../invalid'}))
        with self.assertRaisesRegex(RuntimeError,'invalid'):self.install.disable()
        self.assertEqual(self.commands.profile,PROFILE)

    def test_overlapping_management_operations_are_rejected(self):
        with self.install.lock():
            with self.assertRaisesRegex(RuntimeError,'Another'):
                with self.install.lock():pass

    def test_root_install_is_refused_before_any_file_writes(self):
        with patch('whisrs_ibus.installation.os.geteuid',return_value=0),self.assertRaisesRegex(RuntimeError,'normal desktop user'):
            self.install.install()
        self.assertFalse(self.install.unit.exists())
        self.assertFalse(self.install.profile.exists())
