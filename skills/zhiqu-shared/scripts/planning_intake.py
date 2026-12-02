#!/usr/bin/env python3
"""读研、求职首次咨询：只读本机问卷或案例目录，显示本人问题与实际作答。"""
import argparse
import json
from pathlib import Path

from profile_store import HEADERS, active_profile, decrypt_profile, parse_profile


def intake(raw):
    """Return the answers as supplied, without promoting them to verified preferences."""
    data = parse_profile(raw)
    if data is None:
        kind = next(kind for kind, header in HEADERS.items()
                    if raw.lstrip('\ufeff \n\r').startswith(header))
    else:
        kind = data['zhiqu']
    if kind not in ('grad', 'career'):
        raise ValueError('首次咨询入口只适用于读研或求职画像')
    if data is None:
        return {'kind': kind, 'legacy_text': raw}

    result = {'kind': kind, 'filled_at': data['filled_at'], 'concern': None,
              'answers': [], 'visible_unanswered': 0 if 'checksum' in data else None}
    if data.get('intake_mode') in ('brief', 'full'):
        result['intake_mode'] = data['intake_mode']
    for section_index, section in enumerate(data['sections']):
        for item_index, item in enumerate(section['items']):
            if 'a' not in item:
                result['visible_unanswered'] += 1
                continue
            answer = {'id': item['id'], 'section': section['title'], 'q': item['q'],
                      'a': item['a'], 'pointer': f'/sections/{section_index}/items/{item_index}/a'}
            if item['id'] == 'worry':
                result['concern'] = answer
            else:
                result['answers'].append(answer)
    # Earlier questionnaires could keep a ranking outside their question list.
    if data['rank'] and not any(row['id'] == 'priority' for row in result['answers']):
        result['answers'].append({'id': 'priority', 'q': '本人填写的排序',
                                  'a': data['rank'], 'pointer': '/rank'})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='问卷文件或已登记的案例目录')
    parser.add_argument('--private-key', help='读取加密问卷时使用的仓库外私钥')
    args = parser.parse_args()
    try:
        raw = (active_profile(args.source) if args.source.is_dir()
               else args.source.read_text(encoding='utf-8'))
        if raw.lstrip().startswith('ZQ1:'):
            raw = decrypt_profile(raw.lstrip(), args.private_key)
        result = intake(raw)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, str(exc) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
