"""Exercise setup failures with real local HTTP, SQLite and no model downloads."""
import base64
import http.client
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from igris.adapters.hermes_chat import DockerHermesAdapter
from igris.dashboard import make_server
from igris.foreground import Foreground
from igris.guardian.policy import Denied
from igris.mission_control import MissionControl


class DashboardSetupTests(unittest.TestCase):
    def test_quarantine_before_state_or_ops_initialization(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'state'
            with self.assertRaisesRegex(Denied, 'n8n is excluded'):
                MissionControl(state, remember=True, enable_n8n=True)
            self.assertFalse(state.exists())
            result = subprocess.run(
                [sys.executable, '-m', 'igris.mission_control', '--remember',
                 '--accounts-file', str(state/'absent'), '--enable-n8n', '--ops-demo'],
                cwd=ROOT, env={'PYTHONPATH': str(ROOT/'src')}, timeout=10,
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn('n8n is quarantined', result.stderr)

    def test_unprepared_dashboard_retry_and_logout(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        profile = root / 'integrations/hermes-inference/profile.json'
        profile.parent.mkdir(parents=True)
        profile.write_bytes((ROOT/'integrations/hermes-inference/profile.json').read_bytes())
        with patch('platform.system', return_value='Linux'), patch('platform.machine', return_value='x86_64'):
            control = MissionControl(root/'state', remember=True, foreground=Foreground(root/'foreground'),
                                     backend_factory=lambda **kw: DockerHermesAdapter(root=root, **kw))
            self.addCleanup(control.close)
            accounts = {role: (secrets.token_urlsafe(32), role) for role in ('owner','viewer')}
            server = make_server(accounts, control=control)
            self.addCleanup(server.server_close)
            thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            self.addCleanup(thread.join, 3)
            self.addCleanup(server.shutdown)
            csrf = ''
            def request(path, data=None, role='owner', expected=200):
                auth = base64.b64encode((role+':'+accounts[role][0]).encode()).decode()
                headers = {'Authorization':'Basic '+auth, 'Content-Type':'application/json',
                           'Origin':f'http://127.0.0.1:{server.server_port}', 'X-IGRIS-CSRF':csrf}
                conn = http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
                try:
                    conn.request('GET' if data is None else 'POST', path,
                                 None if data is None else json.dumps(data), headers)
                    resp = conn.getresponse()
                    self.assertEqual(resp.status,expected)
                    return json.loads(resp.read())
                finally:
                    conn.close()
            csrf = request('/api/state')['csrf']
            session = request('/api/session', {}, expected=201)['conversation_id']
            for prompt in ('Hello IGRIS', 'Try again'):
                body = {'conversation_id':session,'mode':'chat','prompt':prompt}
                job = request('/api/chat',body,expected=202)['job_id']
                deadline = time.monotonic()+5
                while True:
                    row = next(j for j in request('/api/state')['jobs'] if j['id']==job)
                    if row['status'] not in ('queued','running'):
                        break
                    self.assertLess(time.monotonic(),deadline)
                    time.sleep(.03)
                self.assertEqual(row['status'],'blocked')
                self.assertIn('runtime files',row['result']['mission']['message'])
                self.assertEqual(request('/api/history/'+session)['history'],[])
                self.assertNotIn('jobs',request('/api/state',role='viewer'))
            request('/api/logout',{})
            request('/api/state',expected=401)
