"""Task-oriented flow, staged edits and owned-idle update lifecycle."""
import unittest
from unittest.mock import patch
import test_setup as fixtures
from whisrs_ibus import wizard,onboarding,setup_support as support
from whisrs_ibus.config import Settings
from whisrs_ibus.installation import Installation


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.SetupTests('runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.recorder=patch.object(onboarding,'select_recorder',return_value=(str(self.f.binary),False))
        self.recorder.start();self.addCleanup(self.recorder.stop)

    def existing(self,threshold=.03):
        self.f.config.parent.mkdir(parents=True,exist_ok=True)
        self.f.config.write_text(wizard.config_text(self.f.plan(vad_threshold=threshold).values))

    def test_fresh_guided_local_connection_derives_urls_and_hides_technical_questions(self):
        ui=fixtures.UI({'Shortcut choice':'4'})
        plan=wizard.collect(ui,self.f.config)
        self.assertEqual(plan.values['lemonade_url'],'http://127.0.0.1:13305')
        self.assertEqual(plan.values['upstream_url'],'ws://127.0.0.1:13305/v1/realtime')
        self.assertFalse(plan.bindings);self.assertFalse(self.f.config.exists())
        self.assertIn('derived automatically','\n'.join(ui.messages))

    def test_fresh_tunnel_choice_explains_prerequisite(self):
        ui=fixtures.UI({'Where does the speech connection run?':'2','Shortcut choice':'4'})
        plan=wizard.collect(ui,self.f.config)
        self.assertIn(':13306',plan.values['lemonade_url'])
        self.assertIn('does not create SSH accounts','\n'.join(ui.messages))

    def test_existing_recorder_microphone_is_default_for_new_companion(self):
        recorder=self.f.home/'.config/whisrs/config.toml'
        recorder.parent.mkdir(parents=True,exist_ok=True)
        recorder.write_text('[audio]\ndevice="existing-usb-input"\n')
        plan=wizard.collect(fixtures.UI({'Shortcut choice':'4'}),self.f.config)
        self.assertEqual(plan.microphone,'existing-usb-input')
        self.assertIsNone(plan.recorder_edit)

    def test_keep_existing_microphone_when_sound_server_list_has_other_devices(self):
        recorder=self.f.home/'.config/whisrs/config.toml'
        recorder.parent.mkdir(parents=True,exist_ok=True)
        recorder.write_text('[audio]\ndevice="hw:custom-input"\n')
        with patch.object(wizard.recorder_settings,'devices',return_value=(['another-input'],'another-input')):
            plan=wizard.collect(fixtures.UI({'Shortcut choice':'4'}),self.f.config)
        self.assertEqual(plan.microphone,'hw:custom-input')
        self.assertIsNone(plan.recorder_edit)

    def test_guided_origin_trailing_slash_does_not_duplicate_path_separator(self):
        ui=fixtures.UI({'Lemonade address':'http://127.0.0.1:13305/','Shortcut choice':'4'})
        plan=wizard.collect(ui,self.f.config)
        self.assertEqual(plan.values['upstream_url'],'ws://127.0.0.1:13305/v1/realtime')

    def test_guided_gateway_accepts_https_origin_and_keeps_secrets_out_of_output(self):
        ui=fixtures.UI({'Where does the speech connection run?':'3',
            'Gateway address':'https://gateway.example:13443',
            'Protected speech key file path, or paste for hidden input':'paste','Shortcut choice':'4'})
        plan=wizard.collect(ui,self.f.config)
        self.assertEqual(plan.values['upstream_url'],'wss://gateway.example:13443/v1/realtime')
        self.assertEqual(plan.values['connection'],'gateway')
        self.assertNotIn(plan.key,'\n'.join(ui.messages));self.assertNotIn(plan.key,repr(plan))

    def test_existing_keep_preserves_comments_calibration_and_keys_without_reasking(self):
        self.existing();original=self.f.config.read_text()+'# keep this comment\n';self.f.config.write_text(original)
        ui=fixtures.UI()
        plan=wizard.collect(ui,self.f.config)
        self.assertTrue(plan.reuse_config);self.assertEqual(plan.values['vad_threshold'],.03)
        self.assertFalse(plan.bindings);self.assertEqual(self.f.config.read_text(),original)

    def test_targeted_calibration_edit_does_not_reask_connection(self):
        self.existing()
        ui=fixtures.ScriptedUI({'What would you like to do?':'2','Edit settings':['3','5'],'VAD calibration':'0.04'})
        plan=wizard.collect(ui,self.f.config)
        self.assertEqual(plan.values['vad_threshold'],.04)
        self.assertFalse(plan.reuse_config);self.assertTrue(plan.replace_config)
        self.assertEqual(Settings.load(self.f.config).vad_threshold,.03)
        self.assertEqual(wizard.validation.catalog.call_count,0)

    def test_cancel_staged_edit_leaves_configuration_unchanged(self):
        self.existing();original=self.f.config.read_text()
        ui=fixtures.ScriptedUI({'What would you like to do?':'2','Edit settings':['3','6'],'VAD calibration':'server'})
        self.assertTrue(wizard.collect(ui,self.f.config)['cancelled'])
        self.assertEqual(self.f.config.read_text(),original)

    def test_back_from_connection_does_not_discard_prepared_environment_or_write_config(self):
        ui=fixtures.ScriptedUI({'Lemonade address':['back','http://127.0.0.1:13305'],'Shortcut choice':'4'})
        plan=wizard.collect(ui,self.f.config)
        self.assertEqual(plan.values['connection'],'direct');self.assertFalse(self.f.config.exists())
        self.assertIn('Back to the previous section','\n'.join(ui.messages))

    def test_check_action_and_cancel_action_are_explicit(self):
        self.existing()
        self.assertEqual(wizard.collect(fixtures.UI({'What would you like to do?':'3'}),self.f.config)['action'],'checked')
        self.assertEqual(wizard.collect(fixtures.UI({'What would you like to do?':'4'}),self.f.config),{'cancelled':True,'installed':False})

    def test_owned_idle_update_does_not_pause_until_apply_and_reactivates(self):
        wizard.apply(self.f.plan(),self.f.yes(activate=True))
        self.assertTrue(support.owned_adapter_active(self.f.config))
        plan=self.f.plan(vad_threshold=.03);plan.pause_owned=True;plan.replace_config=True
        plan.config_before=self.f.config.read_text()
        before=self.f.config.read_text()
        cancelled=wizard.apply(plan,fixtures.UI())
        self.assertTrue(cancelled['cancelled'])
        self.assertIn('whisrs-ibus.service',self.f.desktop.active)
        self.assertEqual(self.f.config.read_text(),before)
        applied=wizard.apply(plan,fixtures.UI({'Apply this workstation setup':True}))
        self.assertTrue(applied['enabled']);self.assertEqual(Settings.load(self.f.config).vad_threshold,.03)

    def test_owned_update_installation_failure_restores_old_files_and_activation(self):
        wizard.apply(self.f.plan(),self.f.yes(activate=True))
        old=self.f.config.read_text()
        plan=self.f.plan(vad_threshold=.03);plan.pause_owned=True;plan.replace_config=True;plan.config_before=old
        with patch.object(Installation,'install',side_effect=RuntimeError('fixture installation failure')):
            with self.assertRaisesRegex(RuntimeError,"fixture installation failure"):wizard.apply(plan,self.f.yes())
        self.assertEqual(self.f.config.read_text(),old)
        self.assertIn('whisrs-ibus.service',self.f.desktop.active)

    def test_owned_update_post_install_check_failure_restores_previous_configuration(self):
        wizard.apply(self.f.plan(),self.f.yes(activate=True))
        old=self.f.config.read_text()
        plan=self.f.plan(vad_threshold=.03);plan.pause_owned=True;plan.replace_config=True;plan.config_before=old
        with patch('whisrs_ibus.doctor.inspect',side_effect=lambda settings,**kw:{'ready':settings.vad_threshold is None}):
            result=wizard.apply(plan,self.f.yes())
        self.assertTrue(result['restored_previous']);self.assertTrue(result['enabled'])
        self.assertEqual(self.f.config.read_text(),old)

    def test_configuration_race_is_preserved(self):
        self.existing();plan=wizard.collect(fixtures.UI(),self.f.config)
        self.f.config.write_text(self.f.config.read_text()+'# edited externally\n')
        with self.assertRaisesRegex(RuntimeError,'changed during setup'):wizard.apply(plan,self.f.yes())
        self.assertIn('edited externally',self.f.config.read_text())
