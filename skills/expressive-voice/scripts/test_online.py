"""Offline regression tests: no credentials, model downloads or paid requests."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import wave
import online


def wav_bytes():
    data = io.BytesIO()
    with wave.open(data, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b'\x00\x01' * 2400)
    return data.getvalue()


class OnlineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.job = {'roles': {'host': {'kind': 'narrator'}},
                    'lines': [{'id': 'host-01', 'role': 'host', 'text': '你好。'}]}

    def load(self):
        path = self.root / 'job.json'
        path.write_text(json.dumps(self.job), encoding='utf-8')
        return online.load_job(path)

    def test_narrator_default_and_character_selection(self):
        self.assertEqual(self.load()['roles']['host']['voice'], 'longanlingxin')
        self.job['roles']['host'] = {'kind': 'character'}
        with self.assertRaises(ValueError):
            self.load()
        self.job['roles']['host']['voice'] = 'chosen_character'
        self.assertEqual(self.load()['roles']['host']['voice'], 'chosen_character')

    def test_explicit_voice_preserved_and_unused_role_can_wait(self):
        self.job['roles']['host']['voice'] = 'user_selected'
        self.job['roles']['student'] = {'kind': 'character', 'voice': None}
        self.assertEqual(self.load()['roles']['host']['voice'], 'user_selected')

    def test_legacy_model_and_sampling_rejected(self):
        self.job['roles']['host']['mode'] = 'custom'
        with self.assertRaises(ValueError):
            self.load()
        del self.job['roles']['host']['mode']
        self.job['seed'] = 12
        with self.assertRaises(ValueError):
            self.load()

    def test_longest_token_without_fixed_length(self):
        for size in (95, 115):
            self.assertEqual(online.extract_api_key('notes\r\n' + 'a' * size + '\n' + 'b' * 24), 'a' * size)
        with self.assertRaises(online.VoiceError):
            online.extract_api_key('missing')

    def test_payload_audio_and_no_credential_forwarding_or_storage(self):
        job = self.load()
        job['roles']['host']['direction'] = '温暖'
        job['lines'][0]['delivery'] = '轻快'
        requests = []
        token = 'fixture-token-' + 'x' * 95
        signed = 'https://audio.example.test/clip.wav?signature=private-fixture'
        def response(req, **kwargs):
            requests.append(req)
            return io.BytesIO(json.dumps({'output': {'audio': {'url': signed}}}).encode()) if len(requests) == 1 else io.BytesIO(wav_bytes())
        with patch.object(online, 'read_api_key', return_value=token), patch.object(online.urllib.request, 'build_opener') as build:
            build.return_value.open.side_effect = response
            online.run(job, self.root / 'out')
        payload = json.loads(requests[0].data)
        self.assertEqual(payload['model'], online.MODEL)
        self.assertEqual(payload['input']['voice'], 'longanlingxin')
        self.assertEqual(set(payload['input']), {'text', 'voice', 'format', 'sample_rate'})
        self.assertEqual(requests[0].get_header('Authorization'), 'Bearer ' + token)
        self.assertIsNone(requests[1].get_header('Authorization'))
        manifest = (self.root / 'out/manifest.json').read_text(encoding='utf-8')
        self.assertNotIn(token, manifest)
        self.assertNotIn('signature', manifest)
        self.assertFalse(json.loads(manifest)['performance_notes_sent'])
        self.assertAlmostEqual(json.loads(manifest)['takes'][0]['seconds'], .1)

    def test_auth_errors_stop_without_response_or_retry(self):
        path = self.root / 'job.json'
        self.load()
        for code in (401, 403):
            log = io.StringIO()
            with patch('sys.argv', ['online.py', str(path), '--out', str(self.root / str(code))]), patch.object(online, 'read_api_key', return_value='private-token'), patch.object(online.urllib.request, 'build_opener') as build, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                build.return_value.open.side_effect = urllib.error.HTTPError('https://private.example', code, 'private-token', {}, io.BytesIO(b'private-body'))
                self.assertEqual(online.main(), 1)
                self.assertEqual(build.return_value.open.call_count, 1)
            self.assertEqual(log.getvalue(), f'HTTP {code}\n')

    def test_validate_only_does_not_read_credentials_or_connect(self):
        self.load()
        with patch('sys.argv', ['online.py', str(self.root / 'job.json'), '--validate-only']), patch.object(online, 'read_api_key') as key, patch.object(online.urllib.request, 'build_opener') as connection:
            self.assertEqual(online.main(), 0)
            key.assert_not_called()
            connection.assert_not_called()

    def test_reject_insecure_audio_url(self):
        with patch.object(online.urllib.request, 'build_opener') as build:
            build.return_value.open.return_value = io.BytesIO(b'{"output":{"audio":{"url":"http://example.test/file.wav"}}}')
            with self.assertRaises(online.VoiceError):
                online.request_audio('hello', 'chosen', 'fixture')
            self.assertEqual(build.return_value.open.call_count, 1)


if __name__ == '__main__':
    unittest.main()
