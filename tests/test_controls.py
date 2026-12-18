import unittest
from whisrs_ibus import controls
from whisrs_ibus.engine import key_action


def resolve(name):
    return {'Escape':0xff1b,'F12':0xffc9,'space':32}.get(name,ord(name) if len(name)==1 else 0)


class ControlsTests(unittest.TestCase):
    def test_custom_stop_preserves_pending_composition_instead_of_typing(self):
        found={'toggle':[{'binding':'<Control><Alt>w'}],'cancel':[{'binding':'<Super><Shift>d'}]}
        actions=controls.compile_actions(found,resolve)
        self.assertEqual(key_action(ord('W'),4|8,actions),'stop')
        self.assertEqual(key_action(ord('D'),64|1,actions),'cancel')
        self.assertEqual(key_action(ord('d'),(1<<26)|1|2|16,actions),'cancel')
        self.assertEqual(key_action(ord('w'),64|1,actions),'typing')
        self.assertEqual(key_action(ord('w'),4|8|1,actions),'typing')

    def test_terminal_only_mode_does_not_invent_hotkeys(self):
        self.assertEqual(key_action(ord('W'),64|1,{}),'typing')
        self.assertEqual(key_action(0xffe1,0,{}),'modifier')
        self.assertEqual(key_action(ord('w'),1<<30,{}),'release')

    def test_multiple_preserved_bindings_and_named_keys(self):
        actions=controls.compile_actions({'toggle':[{'binding':'<Control>F12'},{'binding':'<Super><Shift>w'}],
                                         'cancel':[{'binding':'<Control>Escape'}]},resolve)
        self.assertEqual(key_action(0xffc9,4,actions),'stop')
        self.assertEqual(key_action(ord('w'),64|1,actions),'stop')
        self.assertEqual(key_action(0xff1b,4,actions),'cancel')

    def test_conflicting_actions_are_not_guessed(self):
        actions=controls.compile_actions({'toggle':[{'binding':'<Control>w'}],
                                         'cancel':[{'binding':'<Control>w'}]},resolve)
        self.assertEqual(key_action(ord('w'),4,actions),'typing')
