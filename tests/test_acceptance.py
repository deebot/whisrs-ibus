from array import array
import json
import subprocess
import unittest
from unittest.mock import patch,MagicMock
import test_setup as fixtures
from whisrs_ibus import acceptance,wizard
from whisrs_ibus.config import Settings


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.SetupTests('runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.config.parent.mkdir(parents=True)
        self.f.config.write_text(wizard.config_text(self.f.plan().values))

    def test_default_opt_out_never_records_or_reads_speech_logs(self):
        with patch.object(acceptance,'capture_levels') as capture,patch.object(acceptance,'metadata') as logs:
            result=acceptance.offer(fixtures.UI(),self.f.config)
        self.assertEqual(result,{'live_test':'not_run'})
        capture.assert_not_called();logs.assert_not_called()

    def test_measurement_requires_its_own_explicit_consent(self):
        with patch.object(acceptance,'capture_levels') as capture:
            self.assertFalse(acceptance.calibrate(fixtures.UI(),self.f.config))
        capture.assert_not_called()

    def test_opt_in_live_test_reports_human_checks_separately_and_stores_no_text(self):
        self.f.existing_gnome_pair()
        ui=fixtures.UI({'Run an optional guided live dictation test now (you control microphone start/stop)':True,
                        'Did a revisable draft appear while speaking':True,
                        'Did the underline disappear during the quiet pause':True,
                        'Did Stop keep the final text and end recording':True})
        with patch.object(acceptance.support,'owned_adapter_active',return_value=True),patch.object(acceptance,'metadata',return_value={'final_phrases':1}),patch.object(acceptance,'capture_levels') as capture:
            result=acceptance.offer(ui,self.f.config)
        capture.assert_not_called()
        self.assertEqual(result['live_test'],'user_confirmed')
        path=self.f.home/'.local/state/whisrs-ibus/live-test.json'
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertNotIn('transcript',path.read_text());self.assertNotIn('audio',path.read_text())

    def test_live_failure_can_finish_without_calibration_or_automatic_microphone(self):
        self.f.existing_gnome_pair()
        ui=fixtures.ScriptedUI({'Run an optional guided live dictation test now (you control microphone start/stop)':True,
                               'Live test':['1','3']})
        with patch.object(acceptance.support,'owned_adapter_active',return_value=True),patch.object(acceptance,'metadata',return_value={'final_phrases':0}),patch.object(acceptance,'capture_levels') as capture:
            result=acceptance.offer(ui,self.f.config)
        self.assertEqual(result['live_test'],'needs_attention');capture.assert_not_called()
        self.assertIn('check microphone selection','\n'.join(ui.messages))

    def test_rms_measurement_and_suggestion_require_noise_speech_separation(self):
        self.assertEqual(acceptance.rms_windows(b'\0'*32000),[0.0]*4)
        levels=acceptance.rms_windows(array('h',[3276]*16000).tobytes())
        self.assertAlmostEqual(levels[0],.1,places=3)
        self.assertEqual(acceptance.suggestion([.02]*12,[.2]*20),.03)
        self.assertIsNone(acceptance.suggestion([.05]*12,[.06]*20))
        self.assertIsNone(acceptance.suggestion([0]*12,[0]*20))

    def test_capture_is_bounded_and_process_is_terminated(self):
        process=MagicMock();process.communicate.side_effect=[subprocess.TimeoutExpired('parec',3),(b'\0'*32000,b'')]
        process.poll.return_value=0
        with patch.object(acceptance.shutil,'which',return_value='/usr/bin/parec'),patch.object(acceptance.subprocess,'Popen',return_value=process) as spawn:
            self.assertEqual(acceptance.capture_levels('default',3),[0.0]*4)
        process.terminate.assert_called_once()
        self.assertFalse(any(arg.startswith('--device=') for arg in spawn.call_args.args[0]))
        self.assertEqual(process.communicate.call_args_list[0].kwargs['timeout'],3)

    def test_calibration_saves_only_threshold_and_backups_without_starting_inactive_service(self):
        ui=fixtures.UI({'Measure microphone noise for 3 seconds and speech for 5 seconds (audio stays in memory)':True,
            'Save this threshold with a private backup and restart the idle owned adapter':True})
        before=Settings.load(self.f.config)
        with patch.object(acceptance,'capture_levels',side_effect=[[.02]*12,[.2]*20]):
            self.assertTrue(acceptance.calibrate(ui,self.f.config))
        after=Settings.load(self.f.config)
        self.assertEqual(after.vad_threshold,.03);self.assertEqual(after.model,before.model)
        self.assertFalse(self.f.desktop.active)
        backups=list((self.f.home/'.local/state/whisrs-ibus/setup-backups').glob('config.toml-*'))
        self.assertEqual(len(backups),1)
        self.assertFalse(list(self.f.home.rglob('*.wav')))

    def test_calibration_without_confident_measurement_keeps_original_config(self):
        original=self.f.config.read_text()
        ui=fixtures.UI({'Measure microphone noise for 3 seconds and speech for 5 seconds (audio stays in memory)':True})
        with patch.object(acceptance,'capture_levels',side_effect=[[.05]*12,[.06]*20]):
            self.assertFalse(acceptance.calibrate(ui,self.f.config))
        self.assertEqual(self.f.config.read_text(),original)

    def test_busy_recorder_prevents_microphone_measurement_even_after_consent(self):
        ui=fixtures.UI({'Measure microphone noise for 3 seconds and speech for 5 seconds (audio stays in memory)':True})
        with patch.object(acceptance.Installation,'idle',side_effect=RuntimeError('recorder busy')),patch.object(acceptance,'capture_levels') as capture:
            with self.assertRaisesRegex(RuntimeError,'busy'):acceptance.calibrate(ui,self.f.config)
        capture.assert_not_called()

    def test_failed_calibration_restart_readiness_restores_old_threshold(self):
        original=self.f.config.read_text()
        ui=fixtures.UI({'Measure microphone noise for 3 seconds and speech for 5 seconds (audio stays in memory)':True,
            'Save this threshold with a private backup and restart the idle owned adapter':True})
        with patch.object(acceptance,'capture_levels',side_effect=[[.02]*12,[.2]*20]),patch.object(acceptance.support,'unit_info',return_value={'ActiveState':'active'}),patch.object(acceptance.support,'owned_adapter_active',return_value=True),patch.object(acceptance.Installation,'ready',side_effect=RuntimeError('not ready')):
            with self.assertRaisesRegex(RuntimeError,'not ready'):acceptance.calibrate(ui,self.f.config)
        self.assertEqual(self.f.config.read_text(),original)
        self.assertEqual(sum(call[:4]==['systemctl','--user','restart','whisrs-ibus.service'] for call in self.f.desktop.calls),2)

    def test_log_metadata_never_returns_transcript_content(self):
        output="Final phrase delivered; characters=25\nSession ended: finished\nRecognition metadata: levels={'longest_quiet_ms': 1200}\nprivate unrelated text\n"
        with patch.object(acceptance.support,'run',return_value=fixtures.result(output)):
            result=acceptance.metadata(1234)
        self.assertEqual(result,{'final_phrases':1,'session_ended':True,'longest_quiet_ms':1200})
        self.assertNotIn('private',json.dumps(result))
