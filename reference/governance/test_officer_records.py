import copy
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import officer_records as o
from project_validation import proof


class OfficerRecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup); self.root = Path(temp.name)
        self.owner = self.root / 'shared-owner'; self.owner.mkdir()
        self.task = self.root / 'task'; self.task.mkdir()
        self.records = self.owner / 'records'; self.records.mkdir()
        for p in (patch.object(o, 'OWNER_ROOT', self.owner), patch.object(o, 'RECORDS', self.records),
                  patch.object(o.control, 'workspace_root', return_value=self.owner)):
            p.start(); self.addCleanup(p.stop)
        record, _ = o.paths('chief'); record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text('# 夹具宦历\n', encoding='utf-8')
        self.anchor = self.task / 'ledger.txt'; self.anchor.write_text('fixture task execution', encoding='utf-8')
        self.entry = {'category': 'method', 'contains_project_facts': False, 'classification': '已验证结论',
                      'method': '验证报告必须绑定当前源文件', 'task_id': 'fixture-task', 'actor': 'Codex',
                      'review_mode': 'same_tool', 'ledger_anchor': proof(self.task, self.anchor)}

    def test_different_task_contexts_share_owner_lock(self):
        held = o.claim('chief', 'Codex')
        self.assertEqual(held['owner_workspace'], str(self.owner))
        with self.assertRaises(RuntimeError): o.claim('chief', 'ZCode')
        o.control.release(held['token'], workspace=self.owner)
        other = o.claim('chief', 'ZCode'); o.control.release(other['token'], workspace=self.owner)

    def test_fourth_tool_can_hold_the_owner_lock_but_unregistered_name_is_rejected(self):
        # 反重力 2026-12-04 接入：函数入参与命令行 --owner 同样受理；未登记的工具名被参数校验拒绝。
        held = o.claim('chief', 'Antigravity')
        self.assertEqual(held['owner_workspace'], str(self.owner))
        o.control.release(held['token'], workspace=self.owner)
        out = io.StringIO()
        with patch('sys.argv', ['officer_records.py', 'claim', '--officer', 'chief', '--owner', 'Antigravity']), redirect_stdout(out):
            o.main()
        o.control.release(json.loads(out.getvalue())['token'], workspace=self.owner)
        with patch('sys.argv', ['officer_records.py', 'claim', '--officer', 'chief', '--owner', 'OtherTool']), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as stopped: o.main()
        self.assertEqual(stopped.exception.code, 2)

    def test_append_checks_trace_and_preserves_old_lines(self):
        result = o.append(self.task, 'chief', self.entry)
        text = Path(result['path']).read_text(encoding='utf-8')
        self.assertIn('task_ref', text); self.assertNotIn('fixture-task', text)
        self.assertIn('验证报告必须绑定当前源文件', text)
        self.assertEqual(o.append(self.task,'chief',self.entry)['status'],'unchanged')
        self.assertEqual(Path(result['path']).read_text(encoding='utf-8'),text)
        changed = copy.deepcopy(self.entry); changed['ledger_anchor']['sha256'] = 'wrong'
        with self.assertRaises(ValueError): o.append(self.task, 'chief', changed)

    def test_preferences_and_case_fields_are_not_shared_method_records(self):
        for change in ({'category': 'preference'}, {'contains_project_facts': True}, {'client': 'fixture'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                o.append(self.task, 'chief', dict(self.entry, **change))

    def admission(self):
        nomination = self.task / 'nomination.json'
        nomination.write_text(json.dumps({'category': 'method', 'conclusion': '夹具稳定方法',
                                          'actor': 'Codex', 'evidence': [str(self.anchor)]}), encoding='utf-8')
        verification = self.task / 'verification.json'
        verification.write_text(json.dumps({'verdict': 'pass', 'review_mode': 'same_tool',
                                            'nomination_hash': proof(self.task, nomination)['sha256'],
                                            'evidence': [str(self.anchor)]}), encoding='utf-8')
        approval = self.task / 'approval.json'
        approval.write_text(json.dumps({'approved': True, 'source': 'user_message', 'quote': '夹具用户明确准入并知悉same_tool',
                                        'acknowledge_same_tool': True, 'evidence': [str(self.anchor)],
                                        'nomination_hash': proof(self.task, nomination)['sha256'],
                                        'verification_hash': proof(self.task, verification)['sha256']}), encoding='utf-8')
        return {'category': 'method', 'conclusion': '夹具稳定方法', 'nomination': str(nomination),
                'verification': str(verification), 'approval': str(approval)}

    def test_three_bound_records_required_for_national_admission(self):
        entry = self.admission()
        for key in ('nomination', 'verification', 'approval'):
            data = dict(entry); data.pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError): o.validate_admission(self.task, data)
        self.assertEqual(o.admit(self.task, 'chief', entry)['status'], 'admitted')
        self.assertEqual(o.admit(self.task,'chief',entry)['status'],'unchanged')

    def test_changed_nomination_or_unacknowledged_same_tool_rejected(self):
        entry = self.admission(); nomination = Path(entry['nomination']); nomination.write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError): o.validate_admission(self.task, entry)
        entry = self.admission(); approval = Path(entry['approval']); data = json.loads(approval.read_text()); data.pop('acknowledge_same_tool')
        approval.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError): o.validate_admission(self.task, entry)

    def test_threshold_reports_due_without_fabricating_history(self):
        _, log = o.paths('chief'); log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text('\n'.join('- fixture' for _ in range(101)), encoding='utf-8')
        before = log.read_bytes(); self.assertEqual(o.status()['history_due'], [str(log)])
        self.assertEqual(log.read_bytes(), before)


if __name__ == '__main__': unittest.main(verbosity=2)
