"""Prepare an online-only dialogue job from verified line IDs. No synthesis or credentials."""
import argparse
import json
from pathlib import Path
import re
import sys

from check_script import inspect, text

MODEL = 'qwen-audio-3.0-tts-plus'


def prepare(lines, roles, only=()):
    inspect(lines)
    if not isinstance(roles, dict) or not roles:
        raise ValueError('缺少角色配置')
    wanted = set(only)
    if len(wanted) != len(only) or wanted - {r['id'] for r in lines}:
        raise ValueError('指定补录的编号有重复或缺失')
    job = dict(model=MODEL, candidates=1, roles={}, lines=[])
    for row in lines:
        tag, role = row['id'], row['role']
        if wanted and tag not in wanted:
            continue
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}', tag):
            raise ValueError(f'{tag} 须先建立稳定的英文数字、短横线或下划线编号，以字母或数字开头')
        spec = roles.get(role)
        if (not isinstance(spec, dict) or not set(spec) <= {'kind', 'voice', 'direction'}
                or spec.get('kind') not in {'narrator', 'character'}):
            raise ValueError(f'{role} 缺角色或含不适用的配置')
        entry = dict(spec)
        if entry['kind'] == 'narrator':
            entry.setdefault('voice', 'longanlingxin')
        if not text(entry.get('voice')) or not re.fullmatch('[A-Za-z0-9_-]+', entry['voice']):
            raise ValueError(f'{role} 尚未确认在线音色')
        for key, expected in [('voice',entry['voice']), ('model',MODEL), ('provider','online-qwen')]:
            if row.get(key,expected) != expected:
                raise ValueError(f'{tag} 的 {key} 与当前在线配置不符，请核对')
        job['roles'][role] = entry
        original = row['text'] if 'text' in row else ''.join(row['captions'])
        if not text(original):
            raise ValueError(f'{tag} 缺原文')
        line = dict(id=tag, role=role, text=original, spoken_text=row['tts_text'])
        if 'delivery' in row:
            if not text(row['delivery']):
                raise ValueError(f'{tag} 的表演记录无效')
            line['delivery'] = row['delivery']
        job['lines'].append(line)
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('lines', type=Path)
    parser.add_argument('roles', type=Path)
    parser.add_argument('--only', nargs='+', default=[])
    args = parser.parse_args()
    try:
        rows, roles = (json.loads(p.read_text(encoding='utf-8-sig')) for p in (args.lines,args.roles))
        print(json.dumps(prepare(rows,roles,args.only), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
