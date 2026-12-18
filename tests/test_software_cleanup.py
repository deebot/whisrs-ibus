"""Destructive cleanup uses temporary HOME only; source/interpreter guards stay explicit."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import test_setup as fixtures
from whisrs_ibus import software_cleanup as cleanup,wizard,setup_support as support,shortcuts

ENV_PROMPT='Remove the dedicated Python environment (application and dependencies)'
REC_PROMPT='Remove the installer-downloaded whisrs '+support.VERSION+' files (not model weights)'


class SoftwareCleanupTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.SetupTests('runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.source=Path(__file__).resolve().parents[1]
        # Model the external source runner even when these tests target a wheel.
        self.module=patch.object(cleanup,'__file__',str(self.source/'src/whisrs_ibus/software_cleanup.py'))
        self.module.start();self.addCleanup(self.module.stop)
        self.processes=patch.object(cleanup,'process_references',return_value=[])
        self.processes.start();self.addCleanup(self.processes.stop)
        self.f.config.parent.mkdir(parents=True)
        self.f.config.write_text(wizard.config_text(self.f.plan().values))

    def environment(self):
        root=cleanup.targets()['environment'];root.mkdir(parents=True)
        (root/'.whisrs-ibus-bootstrap').write_text(cleanup.ENVIRONMENT_MARKER)
        (root/'pyvenv.cfg').write_text('home = /usr/bin\ninclude-system-site-packages = true\n')
        (root/'package.txt').write_text('dedicated application files')
        return root

    def recorder(self):
        root=cleanup.targets()['recorder'];root.mkdir(parents=True)
        hashes={}
        for name in ['whisrs','whisrsd','LICENSE','README.md']:
            data=('fixture '+name).encode();(root/name).write_bytes(data)
            hashes[name]=hashlib.sha256(data).hexdigest()
        (root/'verified.json').write_text(json.dumps({'archive_sha256':support.ARCHIVE_SHA256,'files':hashes}))
        return root

    def remove(self,answers=None,state=None,source=True):
        ui=fixtures.UI(answers)
        result=cleanup.remove_optional(ui,self.f.config,self.source if source else None,state or wizard.read_state())
        return result,'\n'.join(ui.messages)

    def test_both_choices_default_to_keep(self):
        env=self.environment();rec=self.recorder()
        result,text=self.remove()
        self.assertEqual(result,{'environment':'kept','recorder':'kept'})
        self.assertTrue(env.exists());self.assertTrue(rec.exists())
        self.assertIn('removal declined',text)

    def test_each_resource_can_be_removed_independently(self):
        for kind,prompt in [('environment',ENV_PROMPT),('recorder',REC_PROMPT)]:
            with self.subTest(kind=kind):
                for target in cleanup.targets().values():
                    if target.exists():cleanup.shutil.rmtree(target)
                env=self.environment();rec=self.recorder()
                result,_=self.remove({prompt:True})
                self.assertEqual(result[kind],'removed')
                self.assertEqual(env.exists(),kind!='environment')
                self.assertEqual(rec.exists(),kind!='recorder')
                self.assertTrue(self.f.config.exists());self.assertTrue(self.f.binary.exists())

    def test_symlinks_inside_environment_are_unlinked_without_following_them(self):
        env=self.environment();external=self.f.home/'keep-me';external.mkdir();(external/'data').write_text('preserve')
        (env/'shared').symlink_to(external,target_is_directory=True)
        result,_=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'removed');self.assertEqual((external/'data').read_text(),'preserve')

    def test_unmanaged_environment_is_preserved(self):
        env=self.environment();(env/'.whisrs-ibus-bootstrap').unlink()
        result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertTrue(env.exists())
        self.assertIn('ownership marker',text)

    def test_mounted_environment_is_preserved(self):
        env=self.environment()
        with patch.object(cleanup.os.path,'ismount',side_effect=lambda path:Path(path)==env):
            result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertTrue(env.exists())
        self.assertIn('mounted filesystem',text)

    def test_symlinked_directory_and_parent_are_preserved(self):
        target=cleanup.targets()['environment'];external=self.f.home/'external';external.mkdir()
        (external/'keep').write_text('preserve');target.parent.mkdir(parents=True)
        target.symlink_to(external,target_is_directory=True)
        result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertTrue((external/'keep').exists())
        self.assertIn('symlink',text)
        target.unlink();parent=cleanup.targets()['recorder'].parent;parent.symlink_to(external,target_is_directory=True)
        (external/support.VERSION).mkdir()
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertTrue((external/'keep').exists())

    def test_modified_or_additional_recorder_files_are_preserved(self):
        rec=self.recorder();(rec/'whisrs').write_text('custom recorder')
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertIn('modified',text)
        cleanup.shutil.rmtree(rec);rec=self.recorder();(rec/'user-notes').write_text('custom notes')
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertTrue((rec/'user-notes').exists())

    def test_wrong_recorder_verification_record_is_preserved(self):
        rec=self.recorder();record=rec/'verified.json';data=json.loads(record.read_text())
        data['archive_sha256']='0'*64;record.write_text(json.dumps(data))
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertIn('pinned installer download',text)

    def test_removal_requires_an_external_source_runner(self):
        env=self.environment()
        result,text=self.remove({ENV_PROMPT:True},source=False)
        self.assertEqual(result['environment'],'refused');self.assertIn('external source checkout',text)
        with patch.object(cleanup.sys,'prefix',str(env)):
            result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertIn('interpreter is inside',text)
        self.assertTrue(env.exists())

    def test_active_process_keeps_software_without_logging_process_arguments(self):
        env=self.environment()
        with patch.object(cleanup,'process_references',return_value=['1234']):
            result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertIn('1234',text);self.assertTrue(env.exists())

    def test_existing_service_or_launcher_reference_preserves_downloaded_recorder(self):
        rec=self.recorder();unit=self.f.home/'.config/systemd/user/whisrs.service';unit.parent.mkdir(parents=True)
        unit.write_text('ExecStart='+str(rec/'whisrsd')+'\n')
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertIn('whisrs.service still references',text)
        unit.unlink();launcher=self.f.home/'.local/bin/whisrs';launcher.parent.mkdir(parents=True)
        launcher.symlink_to(rec/'whisrs')
        result,text=self.remove({REC_PROMPT:True})
        self.assertEqual(result['recorder'],'refused');self.assertTrue(launcher.is_symlink());self.assertTrue(rec.exists())

    def test_protected_credentials_inside_environment_prevent_removal(self):
        env=self.environment();key=env/'gateway.key';key.write_text('sk-fixture-private')
        values=self.f.plan(connection='gateway',upstream_url='wss://gateway.example/v1/realtime',gateway_model='local/whisper-live',api_key_file=str(key)).values
        values.pop('lemonade_url');self.f.config.write_text(wizard.config_text(values))
        result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'refused');self.assertTrue(key.exists())
        self.assertIn('protected configuration',text);self.assertNotIn('sk-fixture-private',text)

    def test_retained_customized_integration_blocks_software_removal(self):
        env=self.environment();state=wizard.read_state();state['shortcuts']=shortcuts.install(self.f.binary,{})
        result,text=self.remove({ENV_PROMPT:True},state=state)
        self.assertEqual(result['environment'],'refused');self.assertTrue(env.exists());self.assertIn('retained customized',text)

    def test_partial_removal_failure_is_not_reported_as_success(self):
        env=self.environment()
        with patch.object(cleanup.shutil,'rmtree',side_effect=OSError('fixture error')):
            result,text=self.remove({ENV_PROMPT:True})
        self.assertEqual(result['environment'],'failed');self.assertIn('may be partial',text)
        self.assertNotIn('Removed software directory: '+str(env),text)

    def test_ownership_is_rechecked_after_confirmation(self):
        env=self.environment()
        class ChangingUI(fixtures.UI):
            def yes(inner,label,default=False):
                if label==ENV_PROMPT:(env/'.whisrs-ibus-bootstrap').write_text('changed')
                return super().yes(label,default)
        ui=ChangingUI({ENV_PROMPT:True})
        result=cleanup.remove_optional(ui,self.f.config,self.source,wizard.read_state())
        self.assertEqual(result['environment'],'refused');self.assertTrue(env.exists())

    def test_valid_but_replaced_directory_requires_new_review(self):
        env=self.environment()
        class ChangingUI(fixtures.UI):
            def yes(inner,label,default=False):
                if label==ENV_PROMPT:
                    env.rename(env.with_name('previous-env'))
                    self.environment()
                return super().yes(label,default)
        result=cleanup.remove_optional(ChangingUI({ENV_PROMPT:True}),self.f.config,self.source,wizard.read_state())
        self.assertEqual(result['environment'],'refused');self.assertTrue(env.exists())

    def test_uninstaller_stops_services_before_software_removal(self):
        wizard.apply(self.f.plan(),self.f.yes(activate=True));env=self.environment();rec=self.recorder()
        def idle_only(target):
            self.assertFalse(self.f.desktop.active)
            self.assertFalse((self.f.home/'.config/systemd/user/whisrs-ibus.service').exists())
            return []
        ui=fixtures.UI({'Proceed with setup cleanup':True,ENV_PROMPT:True,REC_PROMPT:True})
        with patch.object(cleanup,'process_references',side_effect=idle_only):
            result=wizard.uninstall_setup(self.f.config,ui,source=self.source)
        self.assertEqual(result['software_cleanup'],{'environment':'removed','recorder':'removed'})
        self.assertFalse(env.exists());self.assertFalse(rec.exists());self.assertTrue(self.f.config.exists())
        self.assertTrue(self.f.binary.exists())

    def test_installed_uninstaller_preserves_its_environment_without_offering_removal(self):
        wizard.apply(self.f.plan(),self.f.yes());env=self.environment();self.recorder()
        result=wizard.uninstall_setup(self.f.config,fixtures.UI({'Proceed with setup cleanup':True,ENV_PROMPT:True,REC_PROMPT:True}))
        self.assertEqual(result['software_cleanup'],{'environment':'kept','recorder':'kept'});self.assertTrue(env.exists())

    def test_source_bootstrap_can_remove_leftover_environment_without_integration_records(self):
        env=self.environment()
        ui=fixtures.UI({'Setup action':'2','Proceed with setup cleanup':True,ENV_PROMPT:True})
        self.assertEqual(wizard.bootstrap(self.source,ui=ui),0)
        self.assertFalse(env.exists());self.assertTrue(self.f.config.exists())
        self.assertFalse(any('pip' in call or 'apt-get' in call for call in self.f.desktop.calls))

    def test_source_bootstrap_returns_failure_when_requested_software_is_in_use(self):
        env=self.environment()
        with patch.object(cleanup,'process_references',return_value=['1234']):
            result=wizard.bootstrap(self.source,ui=fixtures.UI({'Setup action':'2','Proceed with setup cleanup':True,ENV_PROMPT:True}))
        self.assertEqual(result,1);self.assertTrue(env.exists())


class ProcessReferenceTests(unittest.TestCase):
    def test_scanner_errors_do_not_expose_process_arguments(self):
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);entry=root/'123';entry.mkdir();(entry/'cmdline').write_bytes(b'/private-process-argument\0')
            with patch.object(cleanup,'contains',side_effect=RuntimeError('private-process-argument')):
                with self.assertRaises(RuntimeError) as error:cleanup.process_references(root/'target',root)
            self.assertNotIn('private-process-argument',str(error.exception))

    def test_scanner_detects_paths_and_executables_without_returning_arguments(self):
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);target=root/'environment';target.mkdir();proc=root/'proc';proc.mkdir()
            for pid,args in [('111',[str(target/'bin/python'),'private-token']),('222',['/usr/bin/python3','--config='+str(target/'settings')]),('333',['/usr/bin/python3','unrelated'])]:
                entry=proc/pid;entry.mkdir();(entry/'cmdline').write_bytes(b'\0'.join(arg.encode() for arg in args))
            self.assertEqual(set(cleanup.process_references(target,proc)),{'111','222'})
