"""Online Qwen speech synthesis; no local models or external executables."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request
import wave

MODEL = 'qwen-audio-3.0-tts-plus'
NARRATOR_VOICE = 'longanlingxin'
ENDPOINT = 'https://token-plan.maas.qianwenaiapi.com/api/v1/services/audio/tts/SpeechSynthesizer'


class VoiceError(Exception):
    """Messages contain safe diagnostics only, never service bodies or credentials."""


def extract_api_key(raw_value):
    matches = re.findall(r'[A-Za-z0-9._-]{24,}', raw_value or '')
    if not matches:
        raise VoiceError('No valid single-line API token found')
    return max(matches, key=len)


def read_api_key():
    raw_value = os.environ.get('TOKEN_PLAN_API_KEY')
    if not raw_value and os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as registry:
                raw_value = winreg.QueryValueEx(registry, 'TOKEN_PLAN_API_KEY')[0]
        except OSError:
            raise VoiceError('API token unavailable') from None
    if not isinstance(raw_value, str):
        raise VoiceError('API token unavailable')
    return extract_api_key(raw_value)


def load_job(path):
    job = json.loads(Path(path).read_text(encoding='utf-8'))
    if job.get('model', MODEL) != MODEL:
        raise ValueError('Use the configured online Qwen model; local models are unsupported')
    job['model'] = MODEL
    roles, lines = job.get('roles', {}), job.get('lines', [])
    if not isinstance(roles, dict) or not roles or not isinstance(lines, list) or not lines:
        raise ValueError('roles and lines must be nonempty')
    if type(job.get('candidates', 1)) is not int or not 1 <= job.get('candidates', 1) <= 3:
        raise ValueError('candidates must be an integer from 1 to 3')
    if any(k in job for k in ('seed', 'temperature', 'top_p', 'max_tokens')):
        raise ValueError('Remove local sampling parameters; they are not supported by this adapter')
    seen = set()
    for line in lines:
        name = line.get('id', '')
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}', name) or name in seen:
            raise ValueError('Line IDs must be unique and safe filenames')
        seen.add(name)
        if line.get('role') not in roles:
            raise ValueError('Unknown role')
        for field in ('text', 'spoken_text'):
            if (field == 'text' or field in line) and (not isinstance(line.get(field), str) or not line[field].strip()):
                raise ValueError('Speech text must be nonempty')
    used_roles = {line['role'] for line in lines}
    for name, role in roles.items():
        if any(k in role for k in ('mode', 'model', 'speaker', 'reference_audio', 'reference_text', 'voice_description')):
            raise ValueError('Migrate legacy roles to kind/voice; local design and cloning are unsupported')
        kind = role.get('kind', 'character')
        if kind not in ('narrator', 'character'):
            raise ValueError('Role kind must be narrator or character')
        if kind == 'narrator' and not role.get('voice'):
            role['voice'] = NARRATOR_VOICE
        voice = role.get('voice')
        if name in used_roles and (not isinstance(voice, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', voice)):
            raise ValueError('Select a service-supported voice for every speaking character')
    return job


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_audio(text, voice, key):
    body = {'model': MODEL, 'input': {'text': text, 'voice': voice, 'format': 'wav', 'sample_rate': 24000}}
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                    headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, method='POST')
    # Do not forward authorization to redirects or to the returned audio URL.
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=100) as response:
            result = json.load(response)
        audio_url = result['output']['audio']['url']
        url = urllib.parse.urlsplit(audio_url)
        if url.scheme != 'https' or not url.hostname or url.username or url.password:
            raise VoiceError('Invalid audio download URL')
        with opener.open(urllib.request.Request(audio_url), timeout=100) as response:
            data = response.read()
        with wave.open(io.BytesIO(data), 'rb') as audio:
            if audio.getnframes() <= 0:
                raise VoiceError('Empty audio response')
            metadata = {'sample_rate': audio.getframerate(), 'seconds': audio.getnframes() / audio.getframerate()}
        return data, metadata
    except urllib.error.HTTPError as error:
        # Includes 401/403: no response body, traceback, retry, or fallback.
        raise VoiceError('HTTP ' + str(error.code)) from None
    except VoiceError:
        raise
    except Exception:
        raise VoiceError('TTS request or audio validation failed') from None


def run(job, output):
    key = read_api_key()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    manifest = {'status': 'needs_listening_review', 'backend': 'online-qwen', 'model': MODEL,
                'performance_notes_sent': False, 'takes': []}
    for line in job['lines']:
        role = job['roles'][line['role']]
        spoken = line.get('spoken_text', line['text'])
        for take in range(job.get('candidates', 1)):
            name = f"{line['id']}-{take + 1}"
            data, metadata = request_audio(spoken, role['voice'], key)
            audio = name + '.wav'
            temporary = output / (name + '.tmp.wav')
            temporary.write_bytes(data)
            temporary.replace(output / audio)
            manifest['takes'].append({'id': line['id'], 'role': line['role'], 'voice': role['voice'],
                'text': line['text'], 'spoken_text': spoken, 'audio': audio, 'raw': audio,
                'direction': role.get('direction', ''), 'delivery': line.get('delivery', ''),
                'review': 'needs_listening_review', **metadata})
            temp = output / 'manifest.tmp.json'
            temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temp.replace(output / 'manifest.json')
            print(f'Saved {name}.wav; listening review pending', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    try:
        job = load_job(args.job)
        if args.validate_only:
            print('Valid online voice job; no credentials read or requests sent')
            return 0
        if args.out is None:
            parser.error('--out is required for generation')
        run(job, args.out)
        return 0
    except VoiceError as error:
        print(str(error))
    except (ValueError, OSError):
        print('Invalid job or output path; no diagnostic values logged')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
