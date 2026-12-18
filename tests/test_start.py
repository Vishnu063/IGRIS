"""Exercise the launcher without starting a VM, model, microphone or container."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import start


class LauncherTests(unittest.TestCase):
    def setUp(self):
        output = io.StringIO()
        self.enterContext(redirect_stdout(output))
        self.run = self.enterContext(patch.object(start, 'run', return_value=0))
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.account = self.tmp/'account'
        self.account.touch(mode=0o600)
        self.enterContext(patch.object(start,'accounts',return_value=self.account))

    def test_roles_need_no_running_model(self):
        choices = start.roles()
        self.assertEqual(len({row['role'] for row in choices}),15)
        self.assertTrue(all(row['tools']==[] for row in choices))
        self.run.assert_not_called()

    @patch.object(start,'mac',return_value=True)
    def test_native_start_and_language_selection(self, _mac):
        start.launch('start')
        self.run.assert_called_once_with('scripts/mac_package.py','start','--allow-changes','--specialists')
        for lang in ('en','hi','mr'):
            start.launch('text',lang)
            self.assertNotIn('--allow-microphone',self.run.call_args.args)
            start.launch('voice',lang)
            args=self.run.call_args.args
            self.assertEqual(args[args.index('--language')+1],lang)
            self.assertEqual(args[args.index('--record')+1],'5')
            self.assertIn('--allow-microphone',args)
            self.assertNotIn('--tools',args)

    @patch.object(start,'mac',return_value=True)
    def test_inspection_only_and_cancelled_setup(self, _mac):
        with patch('builtins.input',side_effect=['1','6','no']):
            start.setup()
            start.setup()
        self.run.assert_called_once_with('scripts/mac_package.py','inspect-vm')

    @patch.object(start,'linux_ops',return_value=False)
    def test_no_unreviewed_host(self, _ops):
        with self.assertRaises(SystemExit):
            start.launch('ops')
        self.run.assert_not_called()

    @patch.object(start,'linux_ops',return_value=True)
    @patch.object(start,'mac',return_value=False)
    def test_explicit_ops_target_never_falls_back_to_demo(self, *_):
        with patch.object(Path,'is_socket',return_value=True), patch.object(start.shutil,'which',return_value='docker'), patch.object(Path,'exists',return_value=True):
            start.launch('ops')
            self.assertIn('--ops-demo',self.run.call_args.args)
            start.launch('ops', instance=self.account)
            self.assertNotIn('--ops-demo',self.run.call_args.args)
            self.assertIn('--ops-instance',self.run.call_args.args)
            self.assertIn('on_demand',self.run.call_args.args)
            with self.assertRaises(SystemExit):
                start.launch('ops',instance=self.tmp/'missing')
            self.assertEqual(self.run.call_count,2)

    def test_no_microphone_or_account_use_for_status(self):
        result=subprocess.run([sys.executable,str(ROOT/'start.py'),'status'],cwd=self.tmp,
                              capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('15 verified role definitions',result.stdout)
        self.assertNotIn(str(self.account),result.stdout)
