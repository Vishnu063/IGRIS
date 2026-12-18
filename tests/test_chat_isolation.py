"""Offline checks for the worker boundary and live acceptance diagnostics."""
from contextlib import contextmanager, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, 'path', [str(ROOT/'scripts'), *sys.path]):
    import hermes_chat_worker as worker
    from test_chat_live import check_isolation
    from verify_native_guest import failure_summary


class ChatIsolationTests(unittest.TestCase):
    def test_worker_uses_only_supplied_context_and_returns_actual_reply(self):
        agent = Mock(tools=[], valid_tool_names=set())
        agent.run_conversation.return_value = {'final_response': 'fixture response', 'api_calls': 1}

        @contextmanager
        def session():
            yield agent, {'model_sha256': 'b'*64}, None, None

        for history in ((), (('user', 'Remember Blue'), ('assistant', 'OK'))):
            request = worker.ChatRequest(uuid4().hex, 'Recall it or say ABSENT.', history)
            output = io.StringIO()
            with redirect_stdout(output):
                worker.main(session=session, input_stream=io.BytesIO(json.dumps(request.payload()).encode()))
            self.assertEqual(json.loads(output.getvalue())['text'], 'fixture response')
            args, options = agent.run_conversation.call_args
            self.assertEqual(args, (request.prompt,))
            self.assertEqual(options['conversation_history'], request.payload()['history'])
            self.assertEqual('No earlier messages' in options['system_message'], not history)
            self.assertIn('fallback wording', options['system_message'])
            self.assertNotIn('ABSENT', options['system_message'])

    def test_distinguish_prior_codeword_from_missing_fallback(self):
        words = ['MAPLE12345678', 'MAPLEABCDEF12', 'MAPLE00000000']
        check_isolation('UNKNOWN', words)
        for word in words:
            with self.assertRaisesRegex(AssertionError, 'Prior conversation'):
                check_isolation('UNKNOWN ' + word.lower().replace('maple', 'maple '), words)
        with self.assertRaisesRegex(AssertionError, 'Missing requested fallback'):
            check_isolation('I do not know.', words)

    def test_chat_summary_excludes_reply_and_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'log'
            path.write_text('  File "/private/test_chat_live.py", line 70, in main\n'
                            'AssertionError: Missing requested fallback in fresh conversation. private text\n')
            self.assertEqual(failure_summary(path, 'chat'), ['test_chat_live.py line 70',
                             'Missing requested fallback in fresh conversation', 'AssertionError'])
