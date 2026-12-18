"""Exercise installer transitions without launching Lima or installing anything."""
import io
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, 'path', [str(Path(__file__).resolve().parents[1]/'scripts'), *sys.path]):
    import easy_mac as app


class EasyMacTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))/'private'
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(app,'HOME',self.home))
        self.enterContext(patch.object(app,'native_gate'))
        self.enterContext(patch.object(app,'vm_command',return_value=(['limactl'],{})))
        self.enterContext(patch.object(app.subprocess,'check_output',side_effect=['','a'*40]))
        self.inspect = self.enterContext(patch.object(app,'inspect_policy',return_value={'policy':'PASS','status':'Running'}))
        self.steps = self.enterContext(patch.object(app,'step'))
        self.start = self.enterContext(patch.object(app,'start'))
        self.guest = self.enterContext(patch.object(app,'guest_state'))
        self.enterContext(patch.object(app,'ROOT',self.home.parent))
        (self.home.parent/'.git').mkdir()

    @patch('builtins.input',return_value='no')
    def test_declining_changes_nothing(self, _):
        app.main()
        self.steps.assert_not_called()
        self.start.assert_not_called()

    @patch('builtins.input',return_value='yes')
    def test_fresh_install_requires_verification_before_export(self, _):
        self.guest.side_effect = [{},{'prepared':False,'accounts':False}]
        app.main()
        self.assertEqual([c.args[0] for c in self.steps.call_args_list],
                         ['configure','install-lima','start-vm','bootstrap-guest',
                          'prepare-runtime','create-accounts','verify-guest','export-accounts'])
        self.assertEqual(self.steps.call_args_list[3].args[-1],'a'*40)
        self.start.assert_called_once()

    def existing(self):
        (self.home/'vm-state/igris').mkdir(parents=True)

    def test_restart_does_not_reinstall(self):
        self.existing()
        (self.home/'dashboard-accounts.json').touch()
        app.main()
        self.steps.assert_not_called()
        self.start.assert_called_once()

    @patch('builtins.input',return_value='yes')
    def test_partial_install_reuses_assets_and_stops_on_failed_verification(self, _):
        self.existing()
        self.guest.return_value={'prepared':True,'accounts':True}
        self.steps.side_effect=app.Blocked('test')
        with self.assertRaises(app.Blocked):
            app.main()
        self.steps.assert_called_once_with('verify-guest')
        self.start.assert_not_called()

    @patch('builtins.input',return_value='yes')
    def test_install_consent_never_implies_migration(self, _):
        self.existing()
        self.inspect.return_value={'policy':'BLOCKED_REQUIRES_MIGRATION','recognized_original_yaml':True}
        app.main()
        self.steps.assert_not_called()
        self.start.assert_not_called()

    def test_unrecognized_config_stops(self):
        self.existing()
        self.inspect.return_value={'policy':'BLOCKED_REQUIRES_MIGRATION','recognized_original_yaml':False}
        with self.assertRaises(app.Blocked):
            app.main()
        self.steps.assert_not_called()
        self.start.assert_not_called()
