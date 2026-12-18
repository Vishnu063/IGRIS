"""Offline recovery tests. No model downloads, VM startup or Docker daemon."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys,'path',[str(ROOT/'scripts'),*sys.path]):
    import easy_mac as app
    import prepare_arm64_runtime as prepare
    from verify_native_guest import failure_summary


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.runtime = self.root/'runtime'
        self.folder = self.runtime/'arm64'
        self.folder.mkdir(mode=0o700,parents=True)
        self.profile = {'model_file':'fixture.gguf'}
        for name in ('cpython3149.tar.gz','llama-b11960.tar.gz','fixture.gguf',
                     'python3149/python/bin/python3.14','llama-b11960/llama-b11960/llama-server'):
            path = self.runtime/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b'fixture')
        self.link = self.runtime/'hermes-venv/bin/python'
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to(self.runtime/'python3149/python/bin/python3.14')

    def test_only_build_stage_reused(self):
        self.assertTrue(prepare.resume_build(self.runtime,self.profile))
        (self.folder/'profile.json').write_text('preserve')
        with self.assertRaises(RuntimeError):
            prepare.resume_build(self.runtime,self.profile)
        self.assertEqual((self.folder/'profile.json').read_text(),'preserve')

    def test_redirected_python_or_missing_cache_denied(self):
        self.link.unlink()
        self.link.symlink_to(sys.executable)
        with self.assertRaises(RuntimeError):
            prepare.resume_build(self.runtime,self.profile)
        (self.runtime/'fixture.gguf').unlink()
        with self.assertRaisesRegex(RuntimeError,'cache'):
            prepare.resume_build(self.runtime,self.profile)

    def test_prepare_retry_checks_assets_and_packages_then_only_rebuilds_image(self):
        import igris.adapters.native_runtime as native
        from shutil import copyfile
        for name in ('packaging/macos/assets.json', 'integrations/hermes-inference/Dockerfile.arm64'):
            (self.root/name).parent.mkdir(parents=True,exist_ok=True)
            copyfile(ROOT/name,self.root/name)
        recipe=(self.root/'integrations/hermes-inference/Dockerfile.arm64').read_text()
        self.assertNotIn('libgomp1=',recipe)
        self.assertIn('dpkg-query -W libgomp1',recipe)
        def fake_build(cmd, **kwargs):
            if 'build' in cmd:
                Path(cmd[cmd.index('--iidfile')+1]).write_text('sha256:'+'b'*64)
        with patch.object(prepare,'ROOT',self.root), patch.object(prepare.platform,'system',return_value='Linux'), \
                patch.object(prepare.platform,'machine',return_value='aarch64'), \
                patch.object(sys,'argv',['prepare','--allow-downloads']), \
                patch.object(native,'require_daemon_limits'), patch.object(prepare,'verify',return_value={}), \
                patch.object(prepare,'arm_profile',return_value=dict(self.profile,model_repository='example',model_revision='1',model_sha256='a'*64,model_bytes=7)), \
                patch.object(prepare,'elf_machine'), patch.object(prepare,'fetch') as verify_cache, \
                patch.object(prepare,'unpack') as extract, \
                patch.object(prepare.subprocess,'check_output',return_value='aarch64'), \
                patch.object(prepare.subprocess,'run',side_effect=fake_build) as run:
            prepare.main()
            extract.assert_not_called()
            self.assertEqual(verify_cache.call_count,3)
            self.assertEqual(len(run.call_args_list),2)
            self.assertEqual(run.call_args_list[0].args[0][-2:],['pip','check'])
            self.assertIn('build',run.call_args_list[1].args[0])
            self.assertEqual(json.loads((self.folder/'profile.json').read_text())['container_image'],'sha256:'+'b'*64)

    def test_only_known_guest_revision_with_interrupted_build_is_upgraded(self):
        new='1'*40
        before=dict(commit=app.BUILD_FAILURE_REVISION,partial=True,prepared=False,
                    accounts=False,tools=False,receipt=False)
        with patch.object(app,'inspect_instance',return_value={'status':'Running'}), \
             patch.object(app.subprocess,'run') as run, \
             patch.object(app.subprocess,'check_output') as probe:
            for extra in ({'accounts':True},{'receipt':True},{'prepared':True},{'commit':'2'*40}):
                probe.return_value=json.dumps(dict(before,**extra))
                with self.assertRaises(app.Blocked):
                    app.guest_state('lima',{},new,repair=True)
            run.assert_not_called()
            probe.side_effect=[json.dumps(before),json.dumps(dict(before,commit=new))]
            self.assertEqual(app.guest_state('lima',{},new,repair=True)['commit'],new)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-2:],[app.BUILD_FAILURE_REVISION,new])

    def test_retry_after_regression_preserves_accounts_runtime_and_no_receipt(self):
        for old in (app.REGRESSION_REVISION,app.CHAT_REVISION,app.TERMINAL_REVISION):
            with self.subTest(old=old):
                self.check_prepared_retry(old)

    def check_prepared_retry(self, old):
        current='a'*40
        before=dict(commit=old,partial=True,prepared=True,accounts=True,tools=True,receipt=False)
        with patch.object(app,'inspect_instance',return_value={'status':'Running'}), \
                patch.object(app.subprocess,'run') as run, patch.object(app.subprocess,'check_output') as probe:
            for invalid in ({'receipt':True},{'accounts':False},{'tools':False},{'prepared':False}):
                probe.return_value=json.dumps(dict(before,**invalid))
                with self.assertRaises(app.Blocked):
                    app.guest_state('lima',{},current,repair=True)
            run.assert_not_called()
            probe.side_effect=[json.dumps(before),json.dumps(dict(before,commit=current))]
            result=app.guest_state('lima',{},current,repair=True)
            self.assertEqual(result,dict(before,commit=current))
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-2:],[old,current])

    def test_failure_summary_does_not_show_messages_paths_or_parameters(self):
        path=self.root/'log'
        path.write_text('ERROR: test_example (test_guest.Group.test_example) (param=private)\n'
                        '  File "/home/private"\nRuntimeError: private data\n')
        self.assertEqual(failure_summary(path,'regression'),['ERROR: test_guest.test_example','RuntimeError'])
        self.assertEqual(failure_summary(path,'chat'),['RuntimeError'])

    def test_real_detached_git_update_preserves_cache_and_refuses_dirty_checkout(self):
        repo=self.root/'IGRIS'
        repo.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args],text=True,stderr=subprocess.PIPE).strip()
        git('init','-q')
        (repo/'.gitignore').write_text('runtime/\n')
        def commit(content):
            (repo/'recipe').write_text(content)
            git('add','.gitignore','recipe')
            git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm',content)
            return git('rev-parse','HEAD')
        old=commit('old')
        new=commit('fixed')
        git('checkout','-q','--detach',old)
        self.runtime.rename(repo/'runtime')
        script=app.UPGRADE.replace('https://github.com/Vishnu063/IGRIS.git',str(repo))
        def attempt():
            return subprocess.run([sys.executable,'-c',script,old,new],env=dict(os.environ,HOME=str(self.root)),
                                  capture_output=True,timeout=15)
        (repo/'recipe').write_text('local edits')
        self.assertNotEqual(attempt().returncode,0)
        self.assertEqual((repo/'recipe').read_text(),'local edits')
        (repo/'recipe').write_text('old')
        result=attempt()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(git('rev-parse','HEAD'),new)
        self.assertEqual((repo/'runtime/fixture.gguf').read_bytes(),b'fixture')
