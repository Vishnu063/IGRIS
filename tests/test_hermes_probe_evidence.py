"""A failed probe must never leave an earlier PASS as its latest evidence."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class ProbeEvidenceTests(unittest.TestCase):
    def test_failed_preflight_invalidates_previous_pass_before_docker(self):
        spec = importlib.util.spec_from_file_location('inference_probe_test', ROOT/'scripts/run_hermes_inference_probe.py')
        probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
        from igris.adapters.hermes_chat import RuntimeAssetsUnavailable
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/'runtime').mkdir(mode=0o700)
            destination = root/'runtime/hermes-inference-evidence.json'
            destination.write_text('{"status":"PASS","origin":"old_test_result"}')
            (root/'integrations/hermes-inference').mkdir(parents=True)
            (root/'integrations/hermes-inference/profile.json').write_bytes((ROOT/'integrations/hermes-inference/profile.json').read_bytes())
            # Exercise the x86 cloud probe's missing-assets path independently of the host.
            with patch.object(probe, 'ROOT', root), patch.object(probe.sys, 'argv', ['probe']), \
                    patch.object(probe.platform, 'machine', return_value='x86_64'), \
                    patch.object(probe.platform, 'system', return_value='Linux'), \
                    patch.object(probe.sys, 'platform', 'linux'), patch.object(probe.subprocess, 'run') as docker:
                with self.assertRaises(RuntimeAssetsUnavailable): probe.run()
                docker.assert_not_called()
            current = json.loads(destination.read_text())
            self.assertEqual(current['status'], 'FAIL')
            self.assertEqual(current['error_class'], 'RuntimeAssetsUnavailable')
            self.assertNotEqual(current['origin'], 'old_test_result')
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)

            with patch.object(probe, 'ROOT', root), patch.object(probe.sys, 'argv', ['probe']), \
                    patch.object(probe.platform, 'machine', return_value='aarch64'), \
                    patch.object(probe.subprocess, 'run') as docker:
                with self.assertRaisesRegex(SystemExit, 'Manual Linux cloud probe only'):
                    probe.run()
                docker.assert_not_called()
            self.assertEqual(json.loads(destination.read_text())['status'], 'FAIL')
