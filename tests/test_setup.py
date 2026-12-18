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
    def ask(self,label,default=''):return str(self.answers.get(label,default))
    def yes(self,label,default=False):return bool(self.answers.get(label,default))
    def secret(self):return 'sk-fixture-hidden-key'


class Desktop:
    def __init__(self,home):
        self.home=home;self.calls=[];self.active=set();self.enabled=set();self.profile='base'
        self.values={(shortcuts.SCHEMA,'custom-keybindings'):[]}
        self.packages_missing=False;self.audit='';self.fail_reload=False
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

    def test_existing_plain_recorder_unit_and_base_config_are_preserved(self):
        unit=self.home/'.config/systemd/user/whisrs.service';unit.parent.mkdir(parents=True)
        unit.write_text('ExecStart='+str(self.binary.with_name('whisrsd'))+'\n')
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True);base.write_text('user config\n')
        wizard.apply(self.plan(),self.yes())
        self.assertIsNone(wizard.read_state()['recorder_unit'])
        wizard.uninstall_setup(self.config,UI({'Proceed with setup cleanup':True}))
        self.assertTrue(unit.exists());self.assertEqual(base.read_text(),'user config\n')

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

    def test_interrupted_ubuntu_packages_block_apt_changes(self):
        self.desktop.audit='incomplete kernel package'
        with self.assertRaisesRegex(RuntimeError,'incomplete'):support.install_packages(['python3-venv'])
        self.assertFalse(any('apt-get' in c for c in self.desktop.calls))

    def test_config_symlink_and_tampered_ownership_record_are_refused(self):
        self.config.parent.mkdir(parents=True);target=self.home/'elsewhere';target.write_text('preserve')
        self.config.symlink_to(target)
        with self.assertRaisesRegex(RuntimeError,'symlink'):wizard.collect(UI(),self.config)
        wizard.state_path().parent.mkdir(parents=True)
        wizard.state_path().write_text(json.dumps({'schema':1,'recorder_unit':'/etc/passwd'}))
        with self.assertRaisesRegex(RuntimeError,'Invalid'):wizard.read_state()

    def test_gateway_prompt_uses_hidden_key_and_does_not_write_before_confirmation(self):
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
            'Speech route: direct or gateway':'gateway',
            'LiteLLM WSS URL, ending /v1/realtime':'wss://gateway.example/v1/realtime',
            'Protected speech key file path, or paste for hidden input':'paste'})
        plan=wizard.collect(ui,self.config)
        self.assertEqual(plan.key,'sk-fixture-hidden-key')
        self.assertNotIn(plan.key,repr(plan));self.assertFalse(self.config.exists())
        self.assertEqual(plan.values['gateway_model'],'local/whisper-live')

    def test_existing_config_can_be_reused_without_reformatting_or_losing_comments(self):
        self.config.parent.mkdir(parents=True)
        original='# Existing user comment\n'+wizard.config_text(self.plan().values)
        self.config.write_text(original)
        ui=UI({'Reuse the existing standalone configuration':True,'Register or reuse the standard GNOME shortcuts':False,
               'Apply this workstation setup':True})
        plan=wizard.collect(ui,self.config)
        self.assertTrue(plan.reuse_config)
        self.assertTrue(wizard.apply(plan,ui)['installed'])
        self.assertEqual(self.config.read_text(),original)

    def test_existing_recorder_hotkeys_do_not_get_duplicate_gnome_bindings(self):
        base=self.home/'.config/whisrs/config.toml';base.parent.mkdir(parents=True)
        base.write_text('[hotkeys]\ntoggle = "Super+Shift+W"\n')
        plan=self.plan();plan.bindings=True
        with self.assertRaisesRegex(RuntimeError,'recorder hotkeys'):wizard.apply(plan,self.yes())
        self.assertFalse(self.config.exists())
        self.assertEqual(shortcuts.paths(),[])

    def test_invalid_key_or_insecure_gateway_is_refused_without_writes(self):
        for key in ['not-a-key','sk-secret\nHeader: injected']:
            with self.subTest(key_length=len(key)),self.assertRaises(ValueError):wizard.key_value(key)
        ui=UI({'Existing whisrs 0.2.4 controller path, or download':str(self.binary),
            'Speech route: direct or gateway':'gateway',
            'LiteLLM WSS URL, ending /v1/realtime':'ws://remote.invalid/v1/realtime',
            'Protected speech key file path, or paste for hidden input':'paste'})
        with self.assertRaises(ValueError):wizard.collect(ui,self.config)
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
