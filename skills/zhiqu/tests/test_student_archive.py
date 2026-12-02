"""学生档案：未经确认不能写入，版本可恢复，绕过脚本的改动能被查出。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'zhiqu-student' / 'scripts' / 'archive.py'
sys.path.insert(0, str(SCRIPT.parent))
import archive  # noqa: E402


class StudentArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = archive.init(Path(self.tmp.name) / '知衢档案')

    def propose(self, field='min_salary', value='税前 6000 元/月', quote='低于六千就不考虑了', kind='constraint'):
        return archive.propose(self.root, [{'field': field, 'value': value, 'kind': kind, 'quote': quote}])

    def test_init_creates_persona_and_empty_version_zero(self):
        for name in ('AGENTS.md', 'CLAUDE.md', '使用说明.md', '.zhiqu/archive.json', '档案/历史/v0000.json', '.claude/settings.json'):
            self.assertTrue((self.root / name).exists(), name)
        self.assertEqual((self.root / 'CLAUDE.md').read_text(encoding='utf-8').strip(), '@AGENTS.md')
        self.assertEqual(archive.load_current(self.root)['version'], 0)
        self.assertEqual(archive.audit(self.root), ([], []))
        with self.assertRaises(archive.ArchiveError):
            archive.init(self.root)

    def test_proposal_does_not_change_archive_until_accepted(self):
        entry = self.propose()
        self.assertEqual(archive.load_current(self.root)['fields'], {})
        self.assertEqual([e['id'] for e in archive.pending(archive.log_entries(self.root))], [entry['id']])
        errors, notes = archive.audit(self.root)
        self.assertEqual(errors, [])
        self.assertIn(entry['id'], notes[0])
        data, _ = archive.accept(self.root, entry['id'], '对，就这样改')
        self.assertEqual(data['version'], 1)
        item = data['fields']['min_salary']
        self.assertEqual(item['source']['quote'], '低于六千就不考虑了')
        self.assertEqual(item['kind'], 'constraint')
        self.assertEqual(archive.audit(self.root), ([], []))

    def test_rejects_missing_quote_kind_confirm_and_no_op(self):
        with self.assertRaises(archive.ArchiveError):
            self.propose(quote='  ')
        with self.assertRaises(archive.ArchiveError):
            archive.propose(self.root, [{'field': 'major', 'value': '会计', 'quote': '我学会计'}])
        with self.assertRaises(archive.ArchiveError):
            archive.propose(self.root, [{'field': '专业', 'value': '会计', 'kind': 'fact', 'quote': '我学会计'}])
        entry = self.propose()
        with self.assertRaises(archive.ArchiveError):
            archive.accept(self.root, entry['id'], '')
        archive.accept(self.root, entry['id'], '好')
        with self.assertRaises(archive.ArchiveError):
            self.propose()  # 新值和旧值一样
        with self.assertRaises(archive.ArchiveError):
            archive.accept(self.root, entry['id'], '好')  # 已经确认过

    def test_stale_proposal_is_refused_after_conflicting_write(self):
        first = self.propose(value='税前 6000 元/月')
        second = self.propose(value='税前 7000 元/月', quote='其实七千以下都不去')
        archive.accept(self.root, second['id'], '对')
        with self.assertRaises(archive.ArchiveError) as caught:
            archive.accept(self.root, first['id'], '对')
        self.assertIn('min_salary', str(caught.exception))
        # 不冲突的旧建议仍可写入
        other = self.propose(field='city_first', value='南京', kind='preference', quote='最好留在南京')
        self.propose(field='major', value='会计学', kind='fact', quote='我是会计学专业')
        later = archive.pending(archive.log_entries(self.root))[-1]
        archive.accept(self.root, later['id'], '是')
        archive.accept(self.root, other['id'], '是')
        self.assertEqual(set(archive.load_current(self.root)['fields']), {'min_salary', 'city_first', 'major'})

    def test_reject_keeps_record_without_writing(self):
        entry = self.propose()
        archive.reject(self.root, entry['id'], '本人说先不改')
        self.assertEqual(archive.load_current(self.root)['version'], 0)
        self.assertIn('不采纳', archive.history(self.root))
        self.assertEqual(archive.pending(archive.log_entries(self.root)), [])

    def test_multi_field_change_and_unset_are_one_version(self):
        entry = archive.propose(self.root, [
            {'field': 'x_family_support_years', 'value': '1 年', 'kind': 'constraint', 'quote': '家里只能再支持我一年'},
            {'field': 'earning_year', 'value': '2027 年', 'kind': 'constraint', 'quote': '家里只能再支持我一年'}])
        data, _ = archive.accept(self.root, entry['id'], '对')
        self.assertEqual(data['version'], 1)
        self.assertEqual(len(data['fields']), 2)
        gone = archive.propose(self.root, [{'field': 'earning_year', 'unset': True, 'quote': '挣钱时间先不定'}])
        data, _ = archive.accept(self.root, gone['id'], '嗯')
        self.assertNotIn('earning_year', data['fields'])
        with self.assertRaises(archive.ArchiveError):
            archive.propose(self.root, [{'field': 'x_a', 'value': 1, 'kind': 'fact', 'quote': 'q'},
                                        {'field': 'x_a', 'value': 2, 'kind': 'fact', 'quote': 'q'}])

    def test_restore_adds_a_version_and_keeps_history(self):
        for value, quote in (('税前 6000 元/月', '六千'), ('税前 8000 元/月', '八千')):
            archive.accept(self.root, self.propose(value=value, quote=quote)['id'], '好')
        data = archive.restore(self.root, 'v1', '还是改回六千吧')
        self.assertEqual(data['version'], 3)
        self.assertEqual(data['fields']['min_salary']['value'], '税前 6000 元/月')
        self.assertTrue((self.root / '档案/历史/v0002.json').is_file())
        self.assertEqual(archive.audit(self.root)[0], [])
        with self.assertRaises(archive.ArchiveError):
            archive.restore(self.root, 'v3', '好')
        with self.assertRaises(archive.ArchiveError):
            archive.restore(self.root, 'v9', '好')

    def test_audit_catches_edits_that_bypass_the_script(self):
        archive.accept(self.root, self.propose()['id'], '好')
        current = self.root / '档案/当前.json'
        data = json.loads(current.read_text(encoding='utf-8'))
        data['fields']['min_salary']['value'] = '税前 9000 元/月'
        current.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        errors, _ = archive.audit(self.root)
        self.assertTrue(any('直接改过' in e for e in errors), errors)
        # 连快照一起改，记录里的指纹也会对不上
        (self.root / '档案/历史/v0001.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        errors, _ = archive.audit(self.root)
        self.assertTrue(any('指纹不一致' in e for e in errors), errors)

    def test_audit_reports_outdated_persona(self):
        agents = self.root / 'AGENTS.md'
        agents.write_text(archive.PERSONA_MARK.sub('<!-- zhiqu-student persona v0 -->', agents.read_text(encoding='utf-8')), encoding='utf-8')
        _, notes = archive.audit(self.root)
        self.assertTrue(any('人设有新版本' in n for n in notes), notes)

    def test_command_line_round_trip(self):
        run = lambda *args: subprocess.run([sys.executable, str(SCRIPT), *args, '--dir', str(self.root)],
                                           capture_output=True, text=True)
        out = run('propose', '--field', 'grade', '--value', '大三', '--kind', 'fact', '--quote', '我大三')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('P0001', out.stdout)
        refused = run('propose', '--field', 'grade', '--value', '大四', '--kind', 'fact')
        self.assertEqual(refused.returncode, 2)
        self.assertIn('原话', refused.stderr)
        self.assertEqual(run('accept', 'P0001', '--confirm', '对').returncode, 0)
        self.assertIn('大三', run('show').stdout)
        self.assertEqual(run('audit').returncode, 0)
        self.assertIn('确认 P0001', run('history').stdout)


if __name__ == '__main__':
    unittest.main()
