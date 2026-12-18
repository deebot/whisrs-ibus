"""Isolated onboarding: fake desktop/systemd/APT, real config/ownership files."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from contextlib import ExitStack
from whisrs_ibus import wizard,shortcuts,setup_support as support,uinput_access
from whisrs_ibus.config import Settings
from whisrs_ibus.installation import Installation,digest


def result(out='',rc=0):return SimpleNamespace(stdout=out,stderr='',returncode=rc)


class UI:
    def __init__(self,answers=None):self.answers=answers or {};self.messages=[]
    def say(self,value):self.messages.append(value)
    def ask(self,label,default=''):return str(self.answers.get(label.split(' [example:',1)[0],default))
    def yes(self,label,default=False):return bool(self.answers.get(label,default))
    def secret(self):return 'sk-fixture-hidden-key'


class ScriptedUI(UI):
    def ask(self,label,default=''):
        value=self.answers.get(label.split(' [example:',1)[0],default)
        if isinstance(value,list):
            if not value:raise AssertionError('Unexpected repeated prompt: '+label)
            value=value.pop(0)
        return str(value)


class Desktop:
    def __init__(self,home):
        self.home=home;self.calls=[];self.active=set();self.enabled=set();self.profile='base'
        self.values={(shortcuts.SCHEMA,'custom-keybindings'):[]}
        self.packages_missing=False;self.audit='';self.fail_reload=False;self.builtins={}
    def __call__(self,args,**kwargs):
        args=[str(x) for x in args];self.calls.append(args)
        if args[0]=='systemctl':
            action=args[2]
            if action=='show-environment':return result('DISPLAY=:1\n'+''.join(k+'='+os.environ[k]+'\n' for k in ['XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_STATE_HOME'] if k in os.environ))
            if action=='show':
                name=args[3]
                path=self.home/'.config/systemd/user'/name
                loaded=path.exists()
                command=next((x.removeprefix('ExecStart=') for x in path.read_text().splitlines() if x.startswith('ExecStart=')),'') if loaded else ''
                try:command=ast.literal_eval(command)
                except (ValueError,SyntaxError):pass
                return result(f'LoadState={"loaded" if loaded else "not-found"}\nActiveState={"active" if name in self.active else "inactive"}\nExecStart={{ path={command} ; argv[]={command} ; }}\nDropInPaths=\n')
            if action=='is-active':return result(rc=0 if args[-1] in self.active else 3)
            if action=='enable':self.enabled.add(args[-1]);self.active.add(args[-1])
            if action=='disable':self.enabled.discard(args[-1]);self.active.discard(args[-1])
            if action=='start':self.active.add(args[-1])
            if action=='stop':self.active.discard(args[-1])
            if action=='daemon-reload' and self.fail_reload:return result(rc=1)
            return result()
        if args[0].endswith('/whisrs'):
            if args[1]=='--version':return result('whisrs\n0.2.4\n')
            if args[1]=='status':return result('idle' if 'whisrs.service' in self.active else 'whisrsd is not running')
            if len(args)==3:self.profile=args[2]
            return result('* '+self.profile+'\n')
        if args[0]=='gsettings':
            if args[1]=='list-recursively':return result(self.builtins.get(args[2],''))
            action,schema,key=args[1:4];index=(schema,key)
            if action=='get':return result(repr(self.values.get(index,[] if key=='custom-keybindings' else '')))
            if action=='set':self.values[index]=ast.literal_eval(args[4])
            if action=='reset':self.values.pop(index,None)
            return result()
        if args[0]=='dpkg-query':return result('unpacked' if self.packages_missing else 'installed')
        if args[0]=='dpkg':return result(self.audit)
        if args[:4]==['/usr/bin/python3','-m','venv','--system-site-packages']:
            (Path(args[-1])/'bin').mkdir(parents=True)
        return result()


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name);self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(os.environ,{'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'.config'),
            'XDG_DATA_HOME':str(self.home/'.local/share'),'XDG_STATE_HOME':str(self.home/'.local/state'),
            'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'ubuntu:GNOME','DBUS_SESSION_BUS_ADDRESS':'unix:path=/fake',
            'XDG_RUNTIME_DIR':str(self.home/'runtime')}))
        self.stack.enter_context(patch('os.geteuid',return_value=1000))
        self.stack.enter_context(patch('whisrs_ibus.setup_support.platform.freedesktop_os_release',return_value={'ID':'ubuntu','VERSION_ID':'24.04'}))
        self.stack.enter_context(patch('whisrs_ibus.setup_support.platform.machine',return_value='x86_64'))
        access=os.access
        self.stack.enter_context(patch('os.access',side_effect=lambda p,m:True if str(p)=='/dev/uinput' else access(p,m)))
        self.desktop=Desktop(self.home)
        self.stack.enter_context(patch('subprocess.run',side_effect=self.desktop))
        self.stack.enter_context(patch('whisrs_ibus.wizard.interactive'))
        self.stack.enter_context(patch('whisrs_ibus.doctor.inspect',return_value={'ready':True,'backend_readiness_verified':False}))
        self.stack.enter_context(patch.object(Installation,'ready'))
        self.stack.enter_context(patch.object(wizard.validation,'catalog',return_value=[
            {'id':'whisper-v3-turbo-FLM','downloaded':True},{'id':'speech','downloaded':True}]))
        self.stack.enter_context(patch.object(wizard.validation,'realtime'))
        self.stack.enter_context(patch.object(wizard.validation,'direct_ready'))
        self.stack.enter_context(patch.object(wizard.validation,'check_existing'))
        self.stack.enter_context(patch.object(wizard.validation,'available_port',side_effect=int))
        self.binary=self.home/'recorder/whisrs';self.binary.parent.mkdir()
        for name in ['whisrs','whisrsd']:
            p=self.binary.with_name(name);p.write_text('fixture');p.chmod(0o700)
        self.config=self.home/'.config/whisrs-ibus/config.toml'
    def plan(self,**changes):
        values=dict(connection='direct',protocol='lemonade',listen_port=49179,
            lemonade_url='http://127.0.0.1:49180',upstream_url='ws://127.0.0.1:49180/v1/realtime',
            model='speech',whisrs_binary=str(self.binary),engine_name='whisrs-ibus-speech',manage_model_load=False)
        values.update(changes)
        return wizard.Plan(self.config,values)
    def yes(self,activate=False):
        return UI({'Apply this workstation setup':True,
                   'Start the idle recorder and enable the companion now (does not record)':activate})

    def existing_gnome_pair(self,toggle='<Control><Alt>w',cancel='<Control><Alt>Escape'):
        import shlex
        for action,binding in [('toggle',toggle),('cancel',cancel)]:
            path='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/existing-'+action+'/'
            self.desktop.values.setdefault((shortcuts.SCHEMA,'custom-keybindings'),[]).append(path)
            self.desktop.values[(shortcuts.slot(path),'binding')]=binding
            self.desktop.values[(shortcuts.slot(path),'command')]=shlex.join([str(self.binary),action])

    def test_check_is_read_only_without_config_or_download(self):
        before=set(self.home.rglob('*'))
        out=wizard.guided(self.config,check_only=True,ui=UI())
        self.assertTrue(out['ready']);self.assertFalse(out['microphone_recorded'])
        self.assertEqual(set(self.home.rglob('*')),before)
        self.assertFalse(any(c[0] in {'sudo','gsettings'} or 'enable' in c for c in self.desktop.calls))

    def test_active_adapter_and_managed_launcher_are_reported_without_changes(self):
        unit=self.home/'.config/systemd/user/whisrs.service';unit.parent.mkdir(parents=True)
        unit.write_text('ExecStart=/some/engineering-whisrs-daemon\n')
        self.desktop.active.update({'engineering-whisrs-ime.service','whisrs-ibus.service'})
        out=wizard.guided(self.config,check_only=True,ui=UI())
        self.assertFalse(out['ready']);self.assertEqual(len(out['conflicts']),3)

    def test_fresh_setup_creates_config_profiles_and_owned_unit_without_activation(self):
        out=wizard.apply(self.plan(),self.yes())
        self.assertTrue(out['installed']);self.assertFalse(out['enabled'])
        self.assertEqual(Settings.load(self.config).model,'speech')
        self.assertTrue((self.home/'.config/whisrs/profiles/whisrs-ibus.toml').exists())
        state=wizard.read_state();self.assertIsNotNone(state['recorder_unit'])
        self.assertEqual(self.config.stat().st_mode & 0o777,0o600)
        self.assertFalse(self.desktop.active)
        self.assertFalse(any(c[0].endswith('/whisrs') and 'toggle' in c for c in self.desktop.calls))

    def test_fresh_setup_can_enable_idle_recorder_and_companion_then_uninstall(self):
        out=wizard.apply(self.plan(),self.yes(activate=True))
        self.assertTrue(out['enabled']);self.assertEqual(self.desktop.profile,'whisrs-ibus')
        out=wizard.uninstall_setup(self.config,UI({'Proceed with setup cleanup':True}))
        self.assertTrue(out['setup_removed']);self.assertFalse(self.desktop.active)
        self.assertFalse((self.home/'.config/systemd/user/whisrs.service').exists())
        self.assertTrue(self.config.exists())
        self.assertTrue((self.home/'.config/whisrs/config.toml').exists())
        self.assertTrue(self.binary.exists())

    def test_cleanup_progress_lists_removed_files_shortcuts_launcher_and_kept_data(self):
        plan=self.plan();plan.bindings=True
        wizard.apply(plan,self.yes(activate=True))
        environment=support.data_home()/'venv';environment.mkdir(parents=True)
        launcher=self.home/'.local/bin/whisrs-ibus';launcher.parent.mkdir(parents=True,exist_ok=True)
        launcher.symlink_to(str(environment/'bin/whisrs-ibus'))
        state=wizard.read_state();state['launcher']=str(environment/'bin/whisrs-ibus');wizard.save_state(state)
        ui=UI({'Proceed with setup cleanup':True})
        wizard.uninstall_setup(self.config,ui)
        for message in ui.messages:
            if message.startswith('Removed file: '):self.assertFalse(Path(message.removeprefix('Removed file: ')).exists())
        text='\n'.join(ui.messages)
        for value in ['Restored recorder profile: base','Stopped/disabled user service: whisrs-ibus.service',
                      'Stopped/disabled recorder service: whisrs.service','Removed GNOME shortcut: Super+Shift+W',
                      'Removed GNOME shortcut: Super+Shift+D','Removed launcher: '+str(launcher),
                      'Kept user data/software: '+str(self.config),'Kept user data/software: '+str(environment)]:
            self.assertIn(value,text)
        self.assertFalse(launcher.is_symlink());self.assertTrue(environment.exists())
        self.assertNotIn(self.config.read_text(),text)

    def test_cleanup_reports_modified_shortcut_and_keeps_external_recorder_service(self):
        unit=self.home/'.config/systemd/user/whisrs.service';unit.parent.mkdir(parents=True)
        unit.write_text('ExecStart='+str(self.binary.with_name('whisrsd'))+'\n')
        plan=self.plan();plan.bindings=True;wizard.apply(plan,self.yes())
        state=wizard.read_state();slot=next(iter(state['shortcuts']))
        self.desktop.values[(shortcuts.slot(slot),'command')]='custom-command-with-private-value'
        ui=UI({'Proceed with setup cleanup':True})
        result=wizard.uninstall_setup(self.config,ui);text='\n'.join(ui.messages)
        self.assertIn('Keeping GNOME shortcut (modified): '+slot,text)
        self.assertIn('Recorder service is not installer-owned; left unchanged: '+str(unit),text)
        self.assertNotIn('Removed file: '+str(unit),text);self.assertTrue(unit.exists())
        self.assertTrue(result['retained_modified_shortcuts'])
        self.assertNotIn('custom-command-with-private-value',text)

    def test_declined_optional_prerequisite_cleanup_names_preserved_files(self):
        wizard.apply(self.plan(),self.yes())
        state=wizard.read_state();state['uinput']=['module','rule'];wizard.save_state(state)
        ui=UI({'Proceed with setup cleanup':True})
        with patch.object(wizard,'root_access') as root:
            result=wizard.uninstall_setup(self.config,ui)
        root.assert_not_called();self.assertTrue(result['retained_uinput_files'])
        for target,_ in uinput_access.FILES.values():
            self.assertIn('Keeping optional prerequisite (removal declined): '+str(target),ui.messages)

    def test_optional_cleanup_distinguishes_removed_and_already_absent_files(self):
        wizard.apply(self.plan(),self.yes())
        state=wizard.read_state();state['uinput']=['module','rule'];wizard.save_state(state)
        files={'module':(self.home/'module.conf','uinput\n'),'rule':(self.home/'rule.rules','fixture')}
        files['rule'][0].write_text('fixture')
        def root(action,names):
            self.assertEqual(action,'remove');files['rule'][0].unlink();return ['rule']
        ui=UI({'Proceed with setup cleanup':True,
            'Also remove unchanged setup-owned uinput rules/module-load files using sudo (do not unload the module)':True})
        with patch.object(uinput_access,'FILES',files),patch.object(wizard,'root_access',side_effect=root):
            result=wizard.uninstall_setup(self.config,ui)
        self.assertFalse(result['retained_uinput_files'])
        self.assertIn('Removed file: '+str(files['rule'][0]),ui.messages)
        self.assertIn('Already absent: '+str(files['module'][0]),ui.messages)
        self.assertNotIn('Removed file: '+str(files['module'][0]),ui.messages)

    def test_failed_optional_cleanup_keeps_ownership_and_reports_incomplete_operation(self):
        wizard.apply(self.plan(),self.yes())
        state=wizard.read_state();state['uinput']=['module','rule'];wizard.save_state(state)
        ui=UI({'Proceed with setup cleanup':True,
            'Also remove unchanged setup-owned uinput rules/module-load files using sudo (do not unload the module)':True})
        with patch.object(wizard,'root_access',side_effect=RuntimeError('fixture failure')):
            with self.assertRaisesRegex(RuntimeError,'fixture failure'):wizard.uninstall_setup(self.config,ui)
        self.assertEqual(wizard.read_state()['uinput'],['module','rule'])
        self.assertIn('Optional prerequisite cleanup did not finish. Ownership is retained for retry; inspect the paths listed above.',ui.messages)
        for target,_ in uinput_access.FILES.values():self.assertNotIn('Removed file: '+str(target),ui.messages)

    def test_plain_cli_uninstall_keeps_json_stdout_and_puts_progress_on_stderr(self):
        from whisrs_ibus import cli
        wizard.apply(self.plan(),self.yes())
        output=io.StringIO();progress=io.StringIO()
        with patch('sys.argv',['whisrs-ibus','--config',str(self.config),'uninstall']),patch('sys.stdout',output),patch('sys.stderr',progress):
            cli.main()
        self.assertFalse(json.loads(output.getvalue())['installed'])
        self.assertIn('Removed file: ',progress.getvalue())

    def test_existing_plain_recorder_unit_and_base_config_are_preserved(self):
        unit=self.home/'.config/systemd/user/whisrs.service';unit.parent.mkdir(parents=True)
        unit.write_text('ExecStart='+str(self.binary.with_name('whisrsd'))+'\n')
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True);base.write_text('[general]\nlanguage = "de"\n')
        wizard.apply(self.plan(),self.yes())
        self.assertIsNone(wizard.read_state()['recorder_unit'])
        wizard.uninstall_setup(self.config,UI({'Proceed with setup cleanup':True}))
        self.assertTrue(unit.exists());self.assertEqual(base.read_text(),'[general]\nlanguage = "de"\n')

    def test_declined_plan_creates_no_config_and_does_not_download(self):
        with patch.object(support,'install_recorder') as download:
            out=wizard.apply(self.plan(),UI())
        download.assert_not_called();self.assertTrue(out['cancelled'])
        self.assertFalse(self.config.exists())

    def test_gateway_key_is_copied_privately_and_never_appears_in_summary_or_state(self):
        plan=self.plan(connection='gateway',upstream_url='wss://gateway.example/v1/realtime',gateway_model='local/whisper-live',
            api_key_file=str(self.config.parent/'gateway.key'))
        plan.values.pop('lemonade_url');plan.key='sk-fixture-only'
        ui=self.yes();wizard.apply(plan,ui)
        path=self.config.parent/'gateway.key'
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        for text in ['\n'.join(ui.messages),repr(plan),wizard.state_path().read_text(),self.config.read_text()]:
            self.assertNotIn(plan.key,text)
        self.assertTrue(any('does not prove Whisper is loaded' in s for s in ui.messages))

    def test_failure_after_writes_restores_files_and_preserves_existing_config(self):
        self.config.parent.mkdir(parents=True)
        original='[adapter]\n# old user settings\n';self.config.write_text(original)
        plan=self.plan();plan.replace_config=True
        self.desktop.fail_reload=True
        with self.assertRaises(RuntimeError):wizard.apply(plan,self.yes())
        self.assertEqual(self.config.read_text(),original)
        self.assertFalse((self.home/'.config/systemd/user/whisrs-ibus.service').exists())
        self.assertFalse((self.home/'.config/systemd/user/whisrs.service').exists())
        self.assertFalse((self.home/'.config/whisrs/profiles/whisrs-ibus.toml').exists())
        self.assertFalse((self.home/'.local/state/whisrs-ibus/installation.json').exists())

    def test_edited_recorder_service_is_not_removed(self):
        wizard.apply(self.plan(),self.yes())
        unit=self.home/'.config/systemd/user/whisrs.service';unit.write_text('user edited service\n')
        with self.assertRaisesRegex(RuntimeError,'modified'):wizard.uninstall_setup(self.config,self.yes())
        self.assertTrue(unit.exists())

    def test_bootstrap_refuses_unmanaged_environment_without_pip(self):
        env=support.data_home()/'venv';env.mkdir(parents=True);(env/'keep').write_text('user')
        ui=UI({'Create/update this dedicated environment and install this source checkout':True})
        self.assertEqual(wizard.bootstrap(self.home,ui=ui),1)
        self.assertFalse(any('pip' in c for c in self.desktop.calls))
        self.assertEqual((env/'keep').read_text(),'user')

    def test_bootstrap_creates_owned_environment_launcher_and_executes_installed_wizard(self):
        ui=UI({'Create/update this dedicated environment and install this source checkout':True})
        self.assertEqual(wizard.bootstrap(self.home,ui=ui),0)
        env=support.data_home()/'venv'
        self.assertTrue((env/'.whisrs-ibus-bootstrap').is_file())
        self.assertEqual(os.readlink(self.home/'.local/bin/whisrs-ibus'),str(env/'bin/whisrs-ibus'))
        self.assertIn([str(env/'bin/python'),'-I','-m','whisrs_ibus','setup'],self.desktop.calls)

    def test_bootstrap_uninstall_runs_before_prerequisites_or_environment_changes(self):
        wizard.apply(self.plan(),self.yes())
        self.desktop.packages_missing=True
        self.desktop.calls.clear()
        ui=UI({'Setup action':'2','Proceed with setup cleanup':True})
        with patch.object(support,'missing_packages') as packages:
            self.assertEqual(wizard.bootstrap(self.home,ui=ui),0)
        packages.assert_not_called()
        self.assertFalse(any('pip' in call or 'apt-get' in call for call in self.desktop.calls))
        self.assertFalse((self.home/'.config/systemd/user/whisrs-ibus.service').exists())
        self.assertTrue(self.config.exists())
        self.assertFalse((support.data_home()/'venv').exists())

    def test_bootstrap_cleanup_cancel_preserves_files_without_installer_updates(self):
        wizard.apply(self.plan(),self.yes())
        snapshot=lambda:{p:p.read_bytes() for p in self.home.rglob('*') if p.is_file() and p.suffix!='.lock'}
        before=snapshot()
        self.desktop.calls.clear()
        self.assertEqual(wizard.bootstrap(self.home,ui=UI({'Setup action':'2'})),0)
        self.assertEqual(snapshot(),before)
        self.assertFalse(any('pip' in call or 'apt-get' in call for call in self.desktop.calls))

    def test_bootstrap_uninstall_without_owned_installation_is_read_only(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text(wizard.config_text(self.plan().values))
        before=set(self.home.rglob('*'))
        with patch.object(support,'missing_packages') as packages:
            self.assertEqual(wizard.bootstrap(self.home,ui=UI({'Setup action':'2'})),0)
        packages.assert_not_called()
        self.assertEqual(set(self.home.rglob('*')),before)

    def test_bootstrap_check_does_not_prepare_tools_or_update_environment(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text(wizard.config_text(self.plan().values))
        before=set(self.home.rglob('*'))
        with patch.object(support,'missing_packages') as packages:
            self.assertEqual(wizard.bootstrap(self.home,ui=UI({'Setup action':'3'})),0)
        packages.assert_not_called()
        self.assertEqual(set(self.home.rglob('*')),before)
        self.assertFalse(any('pip' in call or 'apt-get' in call for call in self.desktop.calls))

    def test_bootstrap_explicit_exit_and_declining_install_do_not_uninstall(self):
        for answers in [{'Setup action':'4'},{'Setup action':'1'}]:
            with self.subTest(answers=answers),patch.object(wizard,'uninstall_setup') as cleanup:
                snapshot=lambda:{p:p.read_bytes() for p in self.home.rglob('*') if p.is_file() and p.suffix!='.lock'}
                before=snapshot()
                wizard.bootstrap(self.home,ui=UI(answers))
                cleanup.assert_not_called()
                self.assertEqual(snapshot(),before)

    def test_bootstrap_uninstall_busy_recorder_preserves_integration_without_pip(self):
        wizard.apply(self.plan(),self.yes())
        unit=self.home/'.config/systemd/user/whisrs-ibus.service'
        original=unit.read_text()
        self.desktop.calls.clear()
        with patch.object(Installation,'idle',side_effect=RuntimeError('recorder busy')):
            self.assertEqual(wizard.bootstrap(self.home,ui=UI({'Setup action':'2','Proceed with setup cleanup':True})),1)
        self.assertEqual(unit.read_text(),original)
        self.assertFalse(any('pip' in call or 'apt-get' in call for call in self.desktop.calls))

    def test_interrupted_ubuntu_packages_block_apt_changes(self):
        self.desktop.audit='incomplete kernel package'
        with self.assertRaisesRegex(RuntimeError,'incomplete'):support.install_packages(['python3-venv'])
        self.assertFalse(any('apt-get' in c for c in self.desktop.calls))

    def test_config_symlink_and_tampered_ownership_record_are_refused(self):
        self.config.parent.mkdir(parents=True);target=self.home/'elsewhere';target.write_text('preserve')
        self.config.symlink_to(target)
        with self.assertRaisesRegex(RuntimeError,'symlink'):wizard.collect_advanced(UI(),self.config)
        wizard.state_path().parent.mkdir(parents=True)
        wizard.state_path().write_text(json.dumps({'schema':1,'recorder_unit':'/etc/passwd'}))
        with self.assertRaisesRegex(RuntimeError,'Invalid'):wizard.read_state()

    def test_gateway_prompt_uses_hidden_key_and_does_not_write_before_confirmation(self):
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
            'Speech route: direct or gateway':'gateway',
            'LiteLLM WSS URL, ending /v1/realtime':'wss://gateway.example/v1/realtime',
            'Protected speech key file path, or paste for hidden input':'paste'})
        plan=wizard.collect_advanced(ui,self.config)
        self.assertEqual(plan.key,'sk-fixture-hidden-key')
        self.assertNotIn(plan.key,repr(plan));self.assertFalse(self.config.exists())
        self.assertEqual(plan.values['gateway_model'],'local/whisper-live')

    def test_direct_catalog_number_selects_actual_model_before_installation(self):
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
               'Actual Lemonade speech model ID':'2','Shortcut choice':'4'})
        plan=wizard.collect_advanced(ui,self.config)
        self.assertEqual(plan.values['model'],'speech')
        self.assertEqual(wizard.settings_from(plan.values).speech_connection().model,'speech')
        self.assertFalse(self.config.exists())
        self.assertTrue(any('2. speech' in line for line in ui.messages))

    def test_server_failure_can_cancel_before_config_or_service_writes(self):
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
            'Speech route: direct or gateway':'gateway',
            'LiteLLM WSS URL, ending /v1/realtime':'wss://gateway.example/v1/realtime',
            'Protected speech key file path, or paste for hidden input':'paste'})
        with patch.object(wizard.validation,'catalog',side_effect=wizard.validation.ValidationError('Server unavailable')):
            with self.assertRaisesRegex(ValueError,'cancelled'):wizard.collect_advanced(ui,self.config)
        self.assertFalse(self.config.exists())
        self.assertFalse((self.home/'.config/systemd/user/whisrs-ibus.service').exists())
        self.assertNotIn('sk-fixture-hidden-key','\n'.join(ui.messages))

    def test_existing_config_can_be_reused_without_reformatting_or_losing_comments(self):
        self.config.parent.mkdir(parents=True)
        original='# Existing user comment\n'+wizard.config_text(self.plan().values)
        self.config.write_text(original)
        ui=UI({'Reuse the existing standalone configuration':True,'Shortcut choice':'4',
               'Apply this workstation setup':True})
        plan=wizard.collect_advanced(ui,self.config)
        self.assertTrue(plan.reuse_config)
        self.assertTrue(wizard.apply(plan,ui)['installed'])
        self.assertEqual(self.config.read_text(),original)

    def test_existing_paths_precede_reuse_without_printing_values_or_secrets(self):
        self.config.parent.mkdir(parents=True)
        key=self.config.parent/'gateway.key';key.write_text('sk-fixture-must-never-be-printed')
        ca=self.config.parent/'gateway-ca.crt';ca.write_text('certificate-content-must-not-be-printed')
        values=self.plan(connection='gateway',upstream_url='wss://gateway.example/v1/realtime',
                         gateway_model='local/whisper-live',api_key_file=str(key),ca_file=str(ca)).values
        values.pop('lemonade_url')
        self.config.write_text(wizard.config_text(values)+'# private-comment-must-not-be-printed\n')
        checked=[]
        class SummaryUI(UI):
            def yes(inner,label,default=False):
                if label=='Reuse the existing standalone configuration':
                    checked.append('\n'.join(inner.messages))
                return super().yes(label,default)
        plan=wizard.collect_advanced(SummaryUI({'Shortcut choice':'4'}),self.config)
        self.assertTrue(plan.reuse_config);self.assertEqual(len(checked),1)
        text=checked[0]
        for value in [str(self.config),str(key),str(ca),str(self.binary)]:
            self.assertIn(value,text)
        for value in [key.read_text(),ca.read_text(),'private-comment-must-not-be-printed',
                      'wss://gateway.example','local/whisper-live','listen_port = 49179']:
            self.assertNotIn(value,text)

    def test_existing_recorder_hotkeys_do_not_get_duplicate_gnome_bindings(self):
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True)
        base.write_text('[hotkeys]\ntoggle = "Super+Shift+W"\n')
        plan=self.plan();plan.bindings=True
        with self.assertRaisesRegex(ValueError,'cancelled'):wizard.apply(plan,self.yes())
        self.assertFalse(self.config.exists())
        self.assertEqual(shortcuts.paths(),[])

    def test_invalid_key_or_insecure_gateway_is_refused_without_writes(self):
        for key in ['not-a-key','sk-secret\nHeader: injected']:
            with self.subTest(key_length=len(key)),self.assertRaises(ValueError):wizard.key_value(key)
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
            'Speech route: direct or gateway':'gateway',
            'LiteLLM WSS URL, ending /v1/realtime':'ws://remote.invalid/v1/realtime',
            'Protected speech key file path, or paste for hidden input':'paste'})
        with self.assertRaises(ValueError):wizard.collect_advanced(ui,self.config)
        self.assertFalse(self.config.exists())

    def test_cleanup_refuses_custom_dropins_on_an_owned_recorder(self):
        wizard.apply(self.plan(),self.yes())
        original=support.unit_info
        def dropins(name):
            value=original(name)
            if name=='whisrs.service':value['DropInPaths']='/custom/user.conf'
            return value
        with patch.object(support,'unit_info',side_effect=dropins),self.assertRaisesRegex(RuntimeError,'drop-ins'):
            wizard.uninstall_setup(self.config,self.yes())
        self.assertTrue((self.home/'.config/systemd/user/whisrs.service').exists())

    def test_packages_and_recorder_download_are_not_run_from_check_mode(self):
        with patch.object(support,'install_packages') as apt,patch.object(support,'fetch_archive') as download:
            self.assertEqual(wizard.bootstrap(self.home,check_only=True,ui=UI()),0)
        apt.assert_not_called();download.assert_not_called()

    def test_shell_only_xdg_override_is_a_read_only_conflict(self):
        original=self.desktop.__call__
        def manager_without_override(args,**kwargs):
            if list(args)==['systemctl','--user','show-environment']:return result('DISPLAY=:1\n')
            return original(args,**kwargs)
        with patch.dict(os.environ,{'XDG_CONFIG_HOME':str(self.home/'shell-only-config')}),patch('subprocess.run',side_effect=manager_without_override):
            out=wizard.guided(self.config,check_only=True,ui=UI())
        self.assertFalse(out['ready']);self.assertFalse(out['checks']['xdg_paths_match_desktop_manager'])
        self.assertFalse(self.config.exists())

    def test_created_root_prerequisites_are_undone_and_journal_updated_on_failure(self):
        access=os.access;grant=[False];calls=[]
        def root(action,names):
            calls.append((action,names));grant[0]=action=='install'
            return list(names)
        self.desktop.fail_reload=True
        with patch('os.access',side_effect=lambda p,m:grant[0] if str(p)=='/dev/uinput' else access(p,m)),patch.object(wizard,'root_access',side_effect=root):
            with self.assertRaises(RuntimeError):wizard.apply(self.plan(),self.yes())
        self.assertEqual([x[0] for x in calls],['install','remove'])
        self.assertEqual(wizard.read_state()['uinput'],[])
        self.assertFalse(self.config.exists())

    def test_existing_identical_shortcut_is_reused_and_never_owned(self):
        existing='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/existing/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[existing]
        self.desktop.values[(shortcuts.slot(existing),'binding')]='<Super><Shift>w'
        import shlex
        self.desktop.values[(shortcuts.slot(existing),'command')]=shlex.join([str(self.binary),'toggle'])
        owned=shortcuts.install(self.binary,{})
        self.assertEqual(len(owned),1)
        self.assertNotIn(shortcuts.PREFIX+'toggle/',owned)
        shortcuts.remove(owned)
        self.assertEqual(shortcuts.paths(),[existing])

    def test_shortcut_menu_defaults_to_standard_and_accepts_custom_or_skip(self):
        self.assertEqual(wizard.shortcut_choice(UI()),shortcuts.ACTIONS)
        self.assertIsNone(wizard.shortcut_choice(UI({'Shortcut choice':'4'})))
        ui=UI({'Shortcut choice':'3','Start/stop transcription shortcut':'Ctrl+Alt+W',
               'Cancel transcription shortcut':'Ctrl+Alt+Escape'})
        self.assertEqual(wizard.shortcut_choice(ui),
                         {'toggle':'<Control><Alt>w','cancel':'<Control><Alt>Escape'})
        self.assertFalse(any(c[0]=='gsettings' for c in self.desktop.calls))

    def test_keep_existing_gnome_menu_shows_actual_keys_without_adopting_or_changing_them(self):
        self.existing_gnome_pair()
        before=dict(self.desktop.values)
        class CaptureDefault(UI):
            def ask(inner,label,default=''):
                if label=='Shortcut choice':self.assertEqual(default,1)
                return super().ask(label,default)
        ui=CaptureDefault()
        self.assertIsNone(wizard.shortcut_choice(ui,self.binary))
        self.assertEqual(self.desktop.values,before)
        self.assertEqual(wizard.read_state()['shortcuts'],{})
        text='\n'.join(ui.messages)
        self.assertIn('Start/stop: Control+Alt+W',text)
        self.assertIn('Cancel: Control+Alt+Escape',text)
        self.assertFalse(any(c[:2]==['gsettings','set'] for c in self.desktop.calls))

    def test_missing_existing_pair_disables_keep_and_defaults_to_suggested(self):
        class CaptureDefault(UI):
            def ask(inner,label,default=''):
                if label=='Shortcut choice':self.assertEqual(default,2)
                return super().ask(label,default)
        ui=CaptureDefault()
        self.assertEqual(wizard.shortcut_choice(ui,self.binary),shortcuts.ACTIONS)
        self.assertIn('none configured','\n'.join(ui.messages))
        self.assertIsNone(wizard.shortcut_choice(ScriptedUI({'Shortcut choice':['1','4']}),self.binary))
        self.assertEqual(shortcuts.paths(),[])

    def test_reserved_existing_pair_is_shown_without_being_recommended_or_changed(self):
        self.existing_gnome_pair(toggle='<Super><Shift>w',cancel='<Super><Shift>Escape')
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        before=dict(self.desktop.values)
        ui=ScriptedUI({'Shortcut choice':['1','4']})
        self.assertIsNone(wizard.shortcut_choice(ui,self.binary))
        self.assertIn('cancel-input-capture','\n'.join(ui.messages))
        self.assertEqual(self.desktop.values,before)

    def test_conflicting_extra_does_not_hide_a_separate_usable_pair(self):
        self.existing_gnome_pair(toggle='<Super><Shift>w',cancel='<Super><Shift>d')
        path='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/legacy-cancel/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')].append(path)
        self.desktop.values[(shortcuts.slot(path),'binding')]='<Super><Shift>Escape'
        self.desktop.values[(shortcuts.slot(path),'command')]=str(self.binary)+' cancel'
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        ui=UI()
        self.assertIsNone(wizard.shortcut_choice(ui,self.binary))
        self.assertIn('A usable start/stop and cancel pair also exists','\n'.join(ui.messages))
        self.assertIn(path,shortcuts.paths())

    def test_existing_shortcut_discovery_matches_only_controller_and_action_without_execution(self):
        self.existing_gnome_pair()
        path=shortcuts.paths()[0]
        self.desktop.values[(shortcuts.slot(path),'command')]='echo other-app; '+str(self.binary)+' toggle'
        found=shortcuts.existing(self.binary)
        self.assertEqual(found['toggle'],[]);self.assertEqual(len(found['cancel']),1)
        self.assertTrue(shortcuts.command_matches("'/path with spaces/whisrs' toggle",'/path with spaces/whisrs','toggle'))
        self.assertFalse(shortcuts.command_matches('unterminated "','/unused','toggle'))
        self.assertFalse(any(c[0].endswith('/whisrs') for c in self.desktop.calls))

    def test_custom_gnome_menu_preserves_recorder_toml_hotkeys(self):
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True)
        original='[hotkeys]\n# GNOME manages the keys; preserve this file.\n'
        base.write_text(original)
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
               'Adapter loopback port':'49179',
               'Shortcut choice':'3','Start/stop transcription shortcut':'Ctrl+Alt+w',
               'Cancel transcription shortcut':'Ctrl+Alt+Escape','Apply this workstation setup':True})
        plan=wizard.collect_advanced(ui,self.config);wizard.apply(plan,ui)
        self.assertEqual(base.read_text(),original)
        owned=wizard.read_state()['shortcuts']
        self.assertEqual(owned[shortcuts.PREFIX+'toggle/']['binding'],'<Control><Alt>w')
        self.assertEqual(owned[shortcuts.PREFIX+'cancel/']['binding'],'<Control><Alt>Escape')

    def test_reconfiguration_preserves_calibration_until_explicit_reset(self):
        previous=wizard.settings_from(self.plan(vad_threshold=.03).values)
        self.assertEqual(wizard.calibration_choice(UI(),previous),.03)
        self.assertIsNone(wizard.calibration_choice(UI({'VAD calibration':'server'}),previous))
        self.assertIsNone(wizard.calibration_choice(UI(),previous,microphone_changed=True))

    def test_changed_microphone_is_applied_with_other_recorder_values_preserved(self):
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True)
        original='[audio]\ndevice="old"\n[general]\nlanguage="de"\n[hotkeys]\n'
        base.write_text(original)
        before,mic,edit,changed=wizard.microphone_choice(UI({'Microphone device':'new'}))
        self.assertTrue(changed)
        plan=self.plan();plan.microphone=mic;plan.recorder_before=before;plan.recorder_edit=edit
        wizard.apply(plan,self.yes())
        document=tomllib.loads(base.read_text())
        self.assertEqual(document['audio']['device'],'new')
        self.assertEqual(document['general']['language'],'de')
        self.assertTrue(list((self.home/'.local/state/whisrs-ibus/setup-backups').glob('config.toml-*')))

    def test_standard_cancel_avoids_gnome_input_capture_escape_without_overwriting_it(self):
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        selected=wizard.shortcut_choice(UI(),self.binary)
        self.assertEqual(selected['cancel'],'<Super><Shift>d')
        self.assertEqual(shortcuts.paths(),[])
        self.assertIn('Escape',self.desktop.builtins['org.gnome.mutter.keybindings'])

    def test_conflicting_custom_shortcut_returns_to_menu_without_reasking_connection(self):
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        ui=ScriptedUI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
                       'Shortcut choice':['3','4'],'Cancel transcription shortcut':'Super+Shift+Escape',
                       '1 = retry check, 2 = change input, 3 = cancel setup':'2'})
        plan=wizard.collect_advanced(ui,self.config)
        self.assertFalse(plan.bindings)
        self.assertEqual(plan.values['model'],'whisper-v3-turbo-FLM')
        self.assertEqual(wizard.validation.catalog.call_count,1)
        self.assertTrue(any('cancel-input-capture' in line for line in ui.messages))
        self.assertFalse(self.config.exists());self.assertEqual(shortcuts.paths(),[])

    def test_conflicting_custom_shortcut_can_be_corrected_in_same_session(self):
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        ui=ScriptedUI({'Shortcut choice':['3','3'],
                       'Cancel transcription shortcut':['Super+Shift+Escape','Super+Shift+D'],
                       '1 = retry check, 2 = change input, 3 = cancel setup':'2'})
        selected=wizard.shortcut_choice(ui,self.binary)
        self.assertEqual(selected['cancel'],'<Super><Shift>d')
        self.assertEqual(shortcuts.paths(),[])

    def test_late_shortcut_conflict_can_skip_registration_without_losing_plan(self):
        self.desktop.builtins['org.gnome.mutter.keybindings']="org.gnome.mutter.keybindings cancel-input-capture ['<Super><Shift>Escape']\n"
        plan=self.plan();plan.bindings=True
        plan.shortcut_keys={'toggle':'<Super><Shift>w','cancel':'<Super><Shift>Escape'}
        ui=UI({'Shortcut choice':'4','Apply this workstation setup':True})
        result=wizard.apply(plan,ui)
        self.assertTrue(result['installed']);self.assertFalse(plan.bindings)
        self.assertEqual(Settings.load(self.config).model,'speech')
        self.assertEqual(shortcuts.paths(),[])

    def test_custom_keys_reject_plain_typing_unknown_keys_and_duplicate_actions(self):
        for value in ['w','Shift+w','Super+','Super+NoSuchKey','Super+Shift+w;echo bad',None]:
            with self.subTest(value=value),self.assertRaises(ValueError):shortcuts.parse_binding(value)
        with self.assertRaisesRegex(ValueError,'different'):
            shortcuts.bindings({'toggle':'Ctrl+Alt+w','cancel':'<Alt><Control>W'})
        self.assertEqual(shortcuts.parse_binding('<Shift><Super>W'),'<Super><Shift>w')
        self.assertEqual(shortcuts.parse_binding('ctrl + alt + f12'),'<Control><Alt>F12')

    def test_custom_shortcuts_install_update_and_cleanup_preserve_other_bindings(self):
        other='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/personal/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[other]
        self.desktop.values[(shortcuts.slot(other),'binding')]='<Super>p'
        owned=shortcuts.install(self.binary,{})
        custom={'toggle':'Ctrl+Alt+w','cancel':'Ctrl+Alt+Escape'}
        updated=shortcuts.install(self.binary,owned,custom)
        self.assertEqual(updated[shortcuts.PREFIX+'toggle/']['binding'],'<Control><Alt>w')
        self.assertEqual(len(shortcuts.paths()),3)
        self.assertFalse(shortcuts.remove(updated));self.assertEqual(shortcuts.paths(),[other])

    def test_gnome_builtin_and_custom_shortcut_conflicts_are_read_only(self):
        self.desktop.builtins['org.gnome.desktop.wm.keybindings']="org.gnome.desktop.wm.keybindings close ['<Alt>F4']\n"
        with self.assertRaisesRegex(RuntimeError,'GNOME shortcut'):
            shortcuts.install(self.binary,{}, {'toggle':'Alt+F4','cancel':'Ctrl+Alt+Escape'})
        self.assertEqual(shortcuts.paths(),[])
        other='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/personal/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[other]
        self.desktop.values[(shortcuts.slot(other),'binding')]='<Control><Alt>w'
        self.desktop.values[(shortcuts.slot(other),'command')]='other-app'
        before=dict(self.desktop.values)
        with self.assertRaisesRegex(RuntimeError,'Another GNOME custom'):
            shortcuts.install(self.binary,{}, {'toggle':'Ctrl+Alt+w','cancel':'Ctrl+Alt+Escape'})
        self.assertEqual(self.desktop.values,before)

    def test_custom_shortcuts_rollback_and_modified_cleanup_keep_ownership_boundaries(self):
        owned=shortcuts.install(self.binary,{})
        updated=shortcuts.install(self.binary,owned,{'toggle':'Ctrl+Alt+w','cancel':'Ctrl+Alt+Escape'})
        self.assertFalse(shortcuts.rollback(updated,owned))
        for path,values in owned.items():
            self.assertEqual(shortcuts.get(shortcuts.slot(path),'binding'),values['binding'])
        updated=shortcuts.install(self.binary,owned,{'toggle':'Ctrl+Alt+w','cancel':'Ctrl+Alt+Escape'})
        path=shortcuts.PREFIX+'toggle/'
        self.desktop.values[(shortcuts.slot(path),'binding')]='<Control><Alt>x'
        self.assertIn(path,shortcuts.remove(updated))
        self.assertEqual(shortcuts.get(shortcuts.slot(path),'binding'),'<Control><Alt>x')

    def test_skip_preserves_existing_shortcuts_and_prints_exact_terminal_controls(self):
        owned=shortcuts.install(self.binary,{})
        state=wizard.read_state();state['shortcuts']=owned;wizard.save_state(state)
        before=dict(self.desktop.values)
        ui=self.yes();wizard.apply(self.plan(),ui)
        self.assertEqual(self.desktop.values,before)
        self.assertEqual(wizard.read_state()['shortcuts'],owned)
        text='\n'.join(ui.messages)
        self.assertIn('Shortcut configuration skipped',text)
        self.assertIn(str(self.binary)+' toggle',text)
        self.assertIn(str(self.binary)+' cancel',text)
        self.assertNotIn('press/release Super+Shift+W',text)

    def test_custom_choice_flows_from_reused_config_through_apply_and_cleanup(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text(wizard.config_text(self.plan().values))
        ui=UI({'Reuse the existing standalone configuration':True,'Shortcut choice':'3',
               'Start/stop transcription shortcut':'Ctrl+Alt+w','Cancel transcription shortcut':'Ctrl+Alt+Escape',
               'Apply this workstation setup':True})
        plan=wizard.collect_advanced(ui,self.config)
        self.assertTrue(plan.bindings);self.assertEqual(plan.shortcut_keys['toggle'],'<Control><Alt>w')
        wizard.apply(plan,ui)
        self.assertEqual(wizard.read_state()['shortcuts'][shortcuts.PREFIX+'toggle/']['binding'],'<Control><Alt>w')
        self.assertIn('Control+Alt+W = start/stop','\n'.join(ui.messages))
        self.assertTrue(wizard.uninstall_setup(self.config,UI({'Proceed with setup cleanup':True}))['setup_removed'])

    def test_cli_setup_check_does_not_try_to_load_a_missing_config(self):
        from whisrs_ibus.cli import main
        with patch('sys.argv',['whisrs-ibus','--config',str(self.home/'missing'),'setup','--check']),patch('sys.stdout',new_callable=io.StringIO),patch.object(Settings,'load',side_effect=AssertionError('config read')):
            main()

    def test_rollback_leaves_an_intervening_user_edit_untouched(self):
        p=self.home/'config';p.write_text('before')
        change=support.FileChanges();change.write(p,'installed',replace=True)
        p.write_text('edited while setup was running')
        self.assertEqual(change.rollback(),[str(p)])
        self.assertEqual(p.read_text(),'edited while setup was running')

    def test_shortcuts_preserve_others_reuse_matching_bindings_and_clean_up_only_owned(self):
        other='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/personal/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[other]
        self.desktop.values[(shortcuts.slot(other),'binding')]='<Control><Alt>p'
        owned=shortcuts.install(self.binary,{})
        self.assertIn(other,shortcuts.paths());self.assertEqual(len(owned),2)
        self.assertEqual(shortcuts.install(self.binary,owned),owned)
        self.assertFalse(shortcuts.remove(owned));self.assertEqual(shortcuts.paths(),[other])

    def test_conflicting_shortcuts_are_not_overwritten(self):
        other='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/other/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[other]
        self.desktop.values[(shortcuts.slot(other),'binding')]='<Super><Shift>w'
        self.desktop.values[(shortcuts.slot(other),'command')]='other-app'
        with self.assertRaisesRegex(RuntimeError,'Another'):shortcuts.install(self.binary,{})
        self.assertEqual(shortcuts.paths(),[other])

    def test_accelerator_order_and_case_do_not_hide_a_conflict(self):
        self.assertEqual(shortcuts.accelerator('<Super><Shift>w'),shortcuts.accelerator('<Shift><Super>W'))
        other='/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/other/'
        self.desktop.values[(shortcuts.SCHEMA,'custom-keybindings')]=[other]
        self.desktop.values[(shortcuts.slot(other),'binding')]='<Shift><Super>w'
        self.desktop.values[(shortcuts.slot(other),'command')]='other-app'
        with self.assertRaisesRegex(RuntimeError,'Another'):shortcuts.install(self.binary,{})

    def test_modified_owned_shortcut_is_retained_on_cleanup(self):
        owned=shortcuts.install(self.binary,{})
        path=next(iter(owned));self.desktop.values[(shortcuts.slot(path),'command')]='user-edited'
        retained=shortcuts.remove(owned)
        self.assertIn(path,retained);self.assertEqual(self.desktop.values[(shortcuts.slot(path),'command')],'user-edited')


class ArchiveTests(unittest.TestCase):
    def archive(self,root,kind=None):
        p=root/'release.tar.gz'
        with tarfile.open(p,'w:gz') as archive:
            for name in ['whisrs','whisrsd','LICENSE','README.md']:
                data=b'fixture'
                member=tarfile.TarInfo(name);member.size=len(data)
                if kind=='symlink' and name=='whisrs':member.type=tarfile.SYMTYPE;member.linkname='/etc/passwd';member.size=0
                archive.addfile(member,None if member.issym() else io.BytesIO(data))
            member=tarfile.TarInfo('../unwanted');member.size=4;archive.addfile(member,io.BytesIO(b'evil'))
        return p
    def test_only_reviewed_members_are_extracted_and_binaries_are_private(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);archive=self.archive(root);target=root/'target';target.mkdir()
            with patch.object(support,'ARCHIVE_SHA256',hashlib.sha256(archive.read_bytes()).hexdigest()):support.extract_recorder(archive,target)
            self.assertEqual(set(p.name for p in target.iterdir()),{'whisrs','whisrsd','LICENSE','README.md','verified.json'})
            self.assertEqual((target/'whisrs').stat().st_mode & 0o777,0o700)
            self.assertFalse((root/'unwanted').exists())
    def test_checksum_mismatch_or_symlink_is_rejected_before_extraction(self):
        for kind in [None,'symlink']:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as name:
                root=Path(name);archive=self.archive(root,kind);target=root/'target';target.mkdir()
                sha=hashlib.sha256(archive.read_bytes()).hexdigest() if kind else 'not-the-checksum'
                with patch.object(support,'ARCHIVE_SHA256',sha),self.assertRaises(RuntimeError):support.extract_recorder(archive,target)
                self.assertEqual(list(target.iterdir()),[])


class RootPrerequisiteTests(unittest.TestCase):
    def test_narrow_helper_tracks_only_created_files_and_preserves_edits(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);files={'module':(root/'module.conf','uinput\n'),'rule':(root/'rule.rules','fixture\n')}
            with patch.object(uinput_access,'FILES',files),patch('os.geteuid',return_value=0),patch.object(uinput_access.subprocess,'run') as command:
                self.assertEqual(set(uinput_access.reconcile('install',['module','rule'])),{'module','rule'})
                self.assertFalse(uinput_access.reconcile('install',['module','rule']))
                (root/'rule.rules').write_text('user edit')
                with self.assertRaisesRegex(RuntimeError,'modified'):uinput_access.reconcile('remove',['module','rule'])
                self.assertTrue((root/'module.conf').exists())
                self.assertFalse(any(c.args[0][:2]==['modprobe','-r'] for c in command.call_args_list))
    def test_unprivileged_or_arbitrary_paths_are_refused(self):
        with patch('os.geteuid',return_value=1000),self.assertRaises(RuntimeError):uinput_access.reconcile('install',['rule'])
        with patch('os.geteuid',return_value=0),self.assertRaises(RuntimeError):uinput_access.reconcile('remove',['/etc/passwd'])
