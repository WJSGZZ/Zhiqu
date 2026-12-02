#!/usr/bin/env python3
"""知衢学生档案：本机文件夹里的个人档案，先提修改建议，本人确认后才写入，每次写入留一版快照。

  init <档案文件夹>                         建档案文件夹（人设、说明、空档案）
  propose --field F --value V --quote 原话   提修改建议（不写入档案）
          [--kind fact|preference|constraint|self_judgment] [--source chat|questionnaire|resume|document]
          [--reason 为什么改] [--unset]      也可用 --changes 文件.json 一次提多处
  pending                                   列出待确认的建议
  accept P0001 --confirm "本人同意时的原话"    写入，生成新版本
  reject P0001 [--note 说明]                 不写入，记录保留
  show [--field F]                          看当前档案
  history [--field F]                       看修改记录
  restore v0003 --confirm "本人原话"          把档案恢复成某一版（作为新的一版，不删历史）
  audit [--brief]                           检查档案和记录是否对得上、有没有被直接改过

除 init 外都用 --dir 指定档案文件夹，默认当前目录。只用 Python 标准库，不联网。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

FORMAT = 1
SKILL = Path(__file__).resolve().parents[1]
KINDS = ('fact', 'preference', 'constraint', 'self_judgment')
KIND_LABELS = {'fact': '事实', 'preference': '偏好', 'constraint': '约束', 'self_judgment': '本人判断'}
SOURCES = ('chat', 'questionnaire', 'resume', 'document')
FIELD_ID = re.compile(r'^[A-Za-z][A-Za-z0-9_-]*$')
PERSONA_MARK = re.compile(r'<!--\s*zhiqu-student persona v(\d+)\s*-->')
CURRENT = Path('档案/当前.json')
HISTORY = Path('档案/历史')
LOG = Path('档案/修改记录.jsonl')
META = Path('.zhiqu/archive.json')


class ArchiveError(Exception):
    pass


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(data):
    return hashlib.sha256(canonical(data).encode('utf-8')).hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_json(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def snapshot_path(root, version):
    return root / HISTORY / f'v{version:04d}.json'


@contextmanager
def locked(root):
    """Exclusive lock that works on macOS, Linux and Windows."""
    path = root / '.zhiqu' / 'lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, 'a+')
    try:
        if os.name == 'nt':
            import msvcrt
            for _ in range(100):
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise ArchiveError('档案正被另一个操作占用，请稍后再试')
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        if os.name == 'nt':
            import msvcrt
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def require_archive(root):
    if not (root / META).is_file() or not (root / CURRENT).is_file():
        raise ArchiveError(f'{root} 不是知衢档案文件夹（缺 {META} 或 {CURRENT}）；先运行 archive.py init')


def load_current(root):
    return read_json(root / CURRENT)


def log_entries(root):
    path = root / LOG
    if not path.is_file():
        return []
    entries = []
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if line.strip():
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ArchiveError(f'修改记录第 {number} 行损坏：{exc}') from exc
    return entries


def append_log(root, entry):
    with open(root / LOG, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def pending(entries):
    decided = {e['proposal'] for e in entries if e.get('type') in ('accept', 'reject')}
    return [e for e in entries if e.get('type') == 'proposal' and e['id'] not in decided]


def persona_template():
    return SKILL / 'persona' / 'AGENTS.md'


def persona_version(text):
    match = PERSONA_MARK.search(text)
    return int(match.group(1)) if match else None


# ---------- init ----------

def init(root):
    root = Path(root).expanduser().resolve()
    if (root / META).exists():
        raise ArchiveError(f'{root} 已经是知衢档案文件夹，不重复初始化')
    root.mkdir(parents=True, exist_ok=True)
    stamp = now()
    # 把入口文件里的 <学生层> 换成本机技能的实际位置，助手照着就能跑脚本、读说明
    template = persona_template().read_text(encoding='utf-8').replace('<学生层>', SKILL.as_posix())
    for sub in ('档案/历史', '档案/问卷', '档案/原件', '进度', '简历/岗位', '简历/比对', '分析', '.zhiqu'):
        (root / sub).mkdir(parents=True, exist_ok=True)
    for name, text in (('AGENTS.md', template), ('CLAUDE.md', '@AGENTS.md\n'),
                       ('使用说明.md', (SKILL / 'templates' / '使用说明.md').read_text(encoding='utf-8'))):
        if not (root / name).exists():
            (root / name).write_text(text, encoding='utf-8')
    settings = root / '.claude' / 'settings.json'
    if not settings.exists():
        write_json(settings, read_json(SKILL / 'templates' / 'claude-settings.json'))
    empty = {'format': FORMAT, 'version': 0, 'updated': stamp, 'fields': {}}
    write_json(snapshot_path(root, 0), empty)
    write_json(root / CURRENT, empty)
    (root / LOG).touch()
    append_log(root, {'type': 'init', 'version': 0, 'at': stamp, 'sha256': digest(empty)})
    write_json(root / META, {'format': FORMAT, 'created': stamp, 'persona_version': persona_version(template)})
    return root


# ---------- propose ----------

def check_change(change, current):
    field = change.get('field')
    if not isinstance(field, str) or not FIELD_ID.match(field):
        raise ArchiveError(f'字段名不合格：{field!r}（字母开头，只含字母、数字、下划线、连字符）')
    if change.get('unset'):
        if field not in current['fields']:
            raise ArchiveError(f'档案里没有字段 {field}，无从删除')
        if not str(change.get('quote') or '').strip():
            raise ArchiveError(f'{field}：删除也要附本人原话作依据')
        return {'field': field, 'unset': True, 'quote': str(change['quote']).strip(),
                'source': change.get('source') or 'chat', 'old': current['fields'][field]}
    if 'value' not in change:
        raise ArchiveError(f'{field}：缺新值')
    kind = change.get('kind') or (current['fields'].get(field) or {}).get('kind')
    if kind not in KINDS:
        raise ArchiveError(f'{field}：要标明是事实、偏好、约束还是本人判断（--kind {"|".join(KINDS)}）')
    source = change.get('source') or 'chat'
    if source not in SOURCES:
        raise ArchiveError(f'{field}：来源只能是 {"、".join(SOURCES)}')
    quote = str(change.get('quote') or '').strip()
    if not quote:
        raise ArchiveError(f'{field}：必须附本人原话或原文件里的原句作依据，不能用转述')
    old = current['fields'].get(field)
    if old and old.get('value') == change['value'] and old.get('kind') == kind:
        raise ArchiveError(f'{field}：新值和现有值一样，不用改')
    return {'field': field, 'value': change['value'], 'kind': kind, 'source': source, 'quote': quote,
            'ref': change.get('ref'), 'old': old}


def propose(root, changes, reason=''):
    require_archive(root)
    if not changes:
        raise ArchiveError('没有要改的内容')
    with locked(root):
        current = load_current(root)
        checked = [check_change(change, current) for change in changes]
        fields = [c['field'] for c in checked]
        if len(set(fields)) != len(fields):
            raise ArchiveError('同一条建议里一个字段只能出现一次')
        entries = log_entries(root)
        number = 1 + sum(1 for e in entries if e.get('type') == 'proposal')
        entry = {'type': 'proposal', 'id': f'P{number:04d}', 'at': now(), 'base_version': current['version'],
                 'changes': checked, 'reason': reason}
        append_log(root, entry)
    return entry


# ---------- accept / reject / restore ----------

def _commit(root, current, new_fields, record):
    version = current['version'] + 1
    data = {'format': FORMAT, 'version': version, 'updated': record['at'], 'fields': new_fields}
    write_json(snapshot_path(root, version), data)
    write_json(root / CURRENT, data)
    record.update({'version': version, 'sha256': digest(data)})
    append_log(root, record)
    return data


def accept(root, proposal_id, confirm):
    require_archive(root)
    if not str(confirm or '').strip():
        raise ArchiveError('写入前要记下本人同意时的原话（--confirm）')
    with locked(root):
        entries = log_entries(root)
        proposal = next((e for e in pending(entries) if e['id'] == proposal_id), None)
        if proposal is None:
            raise ArchiveError(f'没有待确认的建议 {proposal_id}')
        current = load_current(root)
        if proposal['base_version'] != current['version']:
            stale = [c['field'] for c in proposal['changes'] if current['fields'].get(c['field']) != c['old']]
            if stale:
                raise ArchiveError(f'提建议之后档案已经改过（{"、".join(stale)}），请按现在的档案重新提建议')
        fields = dict(current['fields'])
        stamp = now()
        for change in proposal['changes']:
            if change.get('unset'):
                fields.pop(change['field'], None)
                continue
            fields[change['field']] = {
                'value': change['value'], 'kind': change['kind'],
                'source': {k: v for k, v in (('type', change['source']), ('quote', change['quote']),
                                             ('ref', change.get('ref')), ('date', stamp[:10])) if v},
                'since_version': current['version'] + 1, 'proposal': proposal_id}
        data = _commit(root, current, fields, {'type': 'accept', 'proposal': proposal_id, 'at': stamp,
                                               'confirm': confirm.strip()})
    return data, proposal


def reject(root, proposal_id, note=''):
    require_archive(root)
    with locked(root):
        entries = log_entries(root)
        if not any(e['id'] == proposal_id for e in pending(entries)):
            raise ArchiveError(f'没有待确认的建议 {proposal_id}')
        append_log(root, {'type': 'reject', 'proposal': proposal_id, 'at': now(), 'note': note})


def restore(root, version_label, confirm):
    require_archive(root)
    if not str(confirm or '').strip():
        raise ArchiveError('恢复前要记下本人同意时的原话（--confirm）')
    match = re.fullmatch(r'v?(\d+)', version_label)
    if not match:
        raise ArchiveError('版本写成 v0003 这样')
    target = int(match.group(1))
    with locked(root):
        path = snapshot_path(root, target)
        if not path.is_file():
            raise ArchiveError(f'没有第 {target} 版')
        current = load_current(root)
        if target == current['version']:
            raise ArchiveError('档案已经是这一版')
        old = read_json(path)
        return _commit(root, current, old['fields'], {'type': 'restore', 'from_version': target, 'at': now(),
                                                       'confirm': confirm.strip()})


# ---------- audit ----------

def audit(root):
    """Return (errors, notes). Errors mean the archive and its record disagree."""
    require_archive(root)
    errors, notes = [], []
    entries = log_entries(root)
    current = load_current(root)
    snaps = sorted(int(p.stem[1:]) for p in (root / HISTORY).glob('v*.json') if re.fullmatch(r'v\d{4}', p.stem))
    if snaps != list(range(len(snaps))):
        errors.append(f'历史快照版本不连续：{snaps}')
    if not snaps or snaps[-1] != current['version']:
        errors.append(f'当前档案是第 {current["version"]} 版，最新快照却是 {snaps[-1] if snaps else "无"}')
    elif digest(read_json(snapshot_path(root, current['version']))) != digest(current):
        errors.append('当前.json 与最新快照不一致：档案可能被直接改过，没有经过确认流程')
    written = {e['version']: e for e in entries if e.get('type') in ('init', 'accept', 'restore')}
    for version in snaps:
        record = written.get(version)
        if record is None:
            errors.append(f'第 {version} 版没有对应的修改记录')
        elif digest(read_json(snapshot_path(root, version))) != record.get('sha256'):
            errors.append(f'第 {version} 版快照和记录里的指纹不一致：快照可能被改过')
        elif record['type'] in ('accept', 'restore') and not str(record.get('confirm', '')).strip():
            errors.append(f'第 {version} 版没有记下本人同意的原话')
    for field, item in current['fields'].items():
        source = item.get('source') or {}
        if item.get('kind') not in KINDS:
            errors.append(f'{field}：没有标明信息类型')
        if source.get('type') not in SOURCES or not str(source.get('quote', '')).strip():
            errors.append(f'{field}：缺出处或原话')
    waiting = pending(entries)
    if waiting:
        notes.append(f'有 {len(waiting)} 条修改建议等你确认：' + '、'.join(e['id'] for e in waiting))
    meta = read_json(root / META)
    template = persona_template()
    if template.is_file():
        latest = persona_version(template.read_text(encoding='utf-8'))
        installed = persona_version((root / 'AGENTS.md').read_text(encoding='utf-8')) if (root / 'AGENTS.md').is_file() else None
        if installed is None:
            notes.append('档案文件夹里的人设文件 AGENTS.md 不见了或缺版本标记')
        elif latest and installed < latest:
            notes.append(f'人设有新版本（你的是 v{installed}，最新 v{latest}），要不要更新由你决定')
    if meta.get('format') != FORMAT:
        notes.append(f'档案格式版本 {meta.get("format")} 与脚本 {FORMAT} 不同')
    return errors, notes


# ---------- display ----------

def describe(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def show(root, field=None):
    current = load_current(root)
    items = current['fields'] if field is None else {field: current['fields'].get(field)}
    lines = [f'档案第 {current["version"]} 版，更新于 {current["updated"]}']
    for name, item in sorted(items.items()):
        if item is None:
            lines.append(f'- {name}：（档案里没有）')
            continue
        src = item.get('source', {})
        lines.append(f'- {name}【{KIND_LABELS.get(item["kind"], item["kind"])}】{describe(item["value"])}'
                     f'  ——依据（{src.get("type")}，{src.get("date", "")}）：“{src.get("quote", "")}”')
    return '\n'.join(lines)


def history(root, field=None):
    lines = []
    for e in log_entries(root):
        if e['type'] == 'proposal':
            changes = [c for c in e['changes'] if field in (None, c['field'])]
            if not changes:
                continue
            body = '；'.join(f'{c["field"]}：{describe((c["old"] or {}).get("value", "（无）"))} → '
                            + ('（删除）' if c.get('unset') else describe(c['value'])) for c in changes)
            lines.append(f'{e["at"]} {e["id"]} 建议 {body}（依据：“{changes[0]["quote"]}”）')
        elif field is None:
            label = {'init': '建档', 'accept': f'确认 {e.get("proposal")}', 'reject': f'不采纳 {e.get("proposal")}',
                     'restore': f'恢复成第 {e.get("from_version")} 版'}[e['type']]
            extra = f'，本人：“{e["confirm"]}”' if e.get('confirm') else (f'，{e["note"]}' if e.get('note') else '')
            version = f' → 第 {e["version"]} 版' if 'version' in e else ''
            lines.append(f'{e["at"]} {label}{version}{extra}')
    return '\n'.join(lines) or '没有记录'


def parse_value(text, as_json):
    if not as_json:
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ArchiveError(f'--value-json 不是合法 JSON：{exc}') from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('init'); p.add_argument('dir', type=Path)
    def with_dir(name):
        q = sub.add_parser(name); q.add_argument('--dir', type=Path, default=Path('.')); return q
    p = with_dir('propose')
    p.add_argument('--field'); p.add_argument('--value'); p.add_argument('--value-json', action='store_true')
    p.add_argument('--kind', choices=KINDS); p.add_argument('--source', choices=SOURCES, default='chat')
    p.add_argument('--quote'); p.add_argument('--ref'); p.add_argument('--reason', default='')
    p.add_argument('--unset', action='store_true'); p.add_argument('--changes', type=Path)
    with_dir('pending')
    p = with_dir('accept'); p.add_argument('proposal'); p.add_argument('--confirm', required=True)
    p = with_dir('reject'); p.add_argument('proposal'); p.add_argument('--note', default='')
    p = with_dir('show'); p.add_argument('--field')
    p = with_dir('history'); p.add_argument('--field')
    p = with_dir('restore'); p.add_argument('version'); p.add_argument('--confirm', required=True)
    p = with_dir('audit'); p.add_argument('--brief', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            root = init(args.dir)
            print(f'建好了：{root}\n以后在这个文件夹里打开你的 AI 助手，它会读 AGENTS.md 里的说明。先看看《使用说明.md》。')
            return 0
        root = args.dir.expanduser().resolve()
        if args.command == 'propose':
            if args.changes:
                changes = read_json(args.changes)
                if not isinstance(changes, list):
                    raise ArchiveError('--changes 文件应是一个列表')
            else:
                if not args.field:
                    raise ArchiveError('要写 --field，或用 --changes 文件')
                change = {'field': args.field, 'kind': args.kind, 'source': args.source, 'quote': args.quote, 'ref': args.ref}
                if args.unset:
                    change['unset'] = True
                elif args.value is None:
                    raise ArchiveError('要写 --value，或用 --unset 删除')
                else:
                    change['value'] = parse_value(args.value, args.value_json)
                changes = [change]
            entry = propose(root, changes, args.reason)
            print(f'已记下修改建议 {entry["id"]}，还没有写入档案。请把它念给本人，本人同意后再运行：')
            print(f'  archive.py accept {entry["id"]} --confirm "本人同意时的原话"')
            for c in entry['changes']:
                old = describe((c['old'] or {}).get('value', '（无）'))
                new = '（删除）' if c.get('unset') else describe(c['value'])
                print(f'  {c["field"]}：{old} → {new}')
        elif args.command == 'pending':
            waiting = pending(log_entries(root))
            if not waiting:
                print('没有待确认的建议')
            for e in waiting:
                print(f'{e["id"]}（{e["at"]}）：' + '；'.join(
                    f'{c["field"]} → {"（删除）" if c.get("unset") else describe(c["value"])}' for c in e['changes']))
        elif args.command == 'accept':
            data, _ = accept(root, args.proposal, args.confirm)
            print(f'已写入，档案现在是第 {data["version"]} 版')
        elif args.command == 'reject':
            reject(root, args.proposal, args.note)
            print(f'{args.proposal} 不写入，记录保留')
        elif args.command == 'show':
            require_archive(root); print(show(root, args.field))
        elif args.command == 'history':
            require_archive(root); print(history(root, args.field))
        elif args.command == 'restore':
            data = restore(root, args.version, args.confirm)
            print(f'已恢复，档案现在是第 {data["version"]} 版（内容等于你选的那一版，历史都还在）')
        elif args.command == 'audit':
            errors, notes = audit(root)
            if args.brief:
                for line in errors + notes:
                    print(line)
            else:
                print('\n'.join([f'错误：{e}' for e in errors] + [f'提醒：{n}' for n in notes]) or '档案和记录一致')
            return 1 if errors else 0
    except ArchiveError as exc:
        print(f'没有执行：{exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
