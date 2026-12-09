"""监察路径的行为验收，所有证据及工作区均为临时测试样本。"""
from pathlib import Path
import tempfile
import unittest

import government_controls as government
import oversight
import project_validation as validation
from workflow_runner import STAGES
from workspace_control import save


class OversightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.proof = self.root / 'evidence.txt'
        self.proof.write_text('测试事实和授权出处。准予按此处理。', encoding='utf-8')
        self.files = [str(self.proof)]
        self.reporter = self.executor('reporter')
        self.accused = self.executor('original')
        self.reviewer = self.executor('reviewer')
        self.repair = self.executor('repair')
        self.closer = self.executor('closer')

    def executor(self, session, tool='Codex'):
        path = self.root / f'{session}.json'
        save(path, {'origin': 'native_session_export', 'tool': tool, 'session_id': session})
        return {'tool': tool, 'session_id': session, 'identity_evidence': str(path)}

    def approval(self, **fields):
        return dict(source='user_message', approved=True, quote='准予按此处理。', evidence=self.files, **fields)

    def receipt(self, route='formal', **fields):
        return dict(id='receipt-1', task='核对个人工作流', route=route, basis='分拣时的风险判断', evidence=self.files,
                    **fields)

    def run(self, result=None, **fields):
        if result is None or not fields:
            return super().run(result)
        raise AssertionError('use sample_run for workflow fixtures')

    def sample_run(self, identifier='a1', task='核对个人工作流'):
        return {'id': identifier, 'workspace': str(self.root), 'owner': 'Codex', 'task': task,
                'government': government.skeleton(), 'stages': {role: {'status': 'pending'} for role in STAGES}}

    def run_path(self, run):
        return self.root / '.workspace-memory/workflow' / run['id'] / 'run.json'

    def finding(self, identifier='case-1', **fields):
        data = {'id': identifier, 'role': '察院', 'subject': '未记载分拣依据', 'summary': '发现交付缺少原分拣记录',
                'evidence': self.files, 'executor': self.reporter, 'involved': [self.accused]}
        return dict(data, **fields)

    def verification(self, **fields):
        data = {'role': '大理寺', 'verdict': 'substantiated', 'reason': '已核任务记录及规则', 'evidence': self.files,
                'review_mode': 'independent', 'executor': self.reviewer}
        return dict(data, **fields)

    def closure(self, **fields):
        data = {'role': '台院', 'summary': '核对本案整改及抽验', 'review_mode': 'independent',
                'evidence': self.files, 'executor': self.closer}
        return dict(data, **fields)

    def finish(self, run, repair=None):
        source, test = self.root / 'src.txt', self.root / 'test.txt'
        source.write_text('模拟源文件', encoding='utf-8')
        test.write_text('模拟回归脚本', encoding='utf-8')
        run['project'] = validation.bind(self.root, {'adapter': 'files', 'id': 'test-project',
            'source_files': [source.name], 'validation_files': [test.name],
            'required_checks': {'offline': ['behavior'], 'live': ['behavior']}})
        version = validation.current(run['project'])
        release = self.root / 'release.json'
        evidence = [validation.proof(self.root, self.proof)]
        save(release, dict(version, ok=True, scope='live', release_ready=True,
                           project_id='test-project', project_root=str(self.root),
                           checks=[{'name': 'behavior', 'status': 'pass', 'evidence': evidence}]))
        run['stages'] = {role: {'status': 'passed', 'evidence': evidence} for role in STAGES}
        run['stages']['implementer']['executor'] = repair or self.repair
        run['stages']['regression-tester'].update(version)
        run['stages']['release-keeper']['release_report'] = str(release)
        plan = {'decision': '测试流转', 'level': '阁议', 'lead_department': '工部', 'files': [source.name],
                'actions': ['write'], 'risk_rules': [], 'vote_mode': 'same_tool',
                'votes': [{'opinion': '准予测试', 'dissent': [], 'evidence': self.files}],
                'review': {'verdict': 'pass', 'review_mode': 'same_tool', 'evidence': self.files},
                'authorization': self.approval(valid_for='task', task_id=run['id'],
                    scope={'workspace': str(self.root), 'actions': ['write'], 'files': [source.name]})}
        gov = government.plan_record(self.root, run['government'], plan, run['id'])
        run['government'] = government.post_review(self.root, gov, {'item': '测试抽验', 'verdict': 'pass',
            'review_mode': 'same_tool', 'evidence': self.files})
        save(self.run_path(run), run)

    def test_formal_intake_requires_exact_new_run_and_completed_delivery(self):
        self.assertEqual(oversight.audit(self.root)['checked_intakes'], 0)
        self.assertFalse((self.root / '.workspace-memory').exists())
        receipt = oversight.intake(self.root, self.receipt())
        self.assertEqual(oversight.intake(self.root, self.receipt()), receipt)
        old_run = self.sample_run()
        save(self.run_path(old_run), old_run)
        self.assertEqual(oversight.audit(self.root)['findings'][0]['status'], 'missing_run')
        with self.assertRaisesRegex(ValueError, '不能事后'):
            oversight.save_run(self.root, old_run, intake_ref='receipt-1')
        with self.assertRaisesRegex(ValueError, '完全匹配'):
            oversight.save_run(self.root, self.sample_run('a2', '另一个任务'), intake_ref='receipt-1')
        run = oversight.save_run(self.root, self.sample_run('a2'), intake_ref='receipt-1')
        self.assertEqual(oversight.delivery_check(self.root, 'receipt-1')['status'], 'pending')
        with self.assertRaisesRegex(ValueError, '唯一'):
            oversight.save_run(self.root, self.sample_run('a3'), intake_ref='receipt-1')
        self.finish(run)
        self.assertEqual(oversight.delivery_check(self.root, 'receipt-1')['status'], 'ready')
        self.proof.write_text('变化后的证据', encoding='utf-8')
        self.assertEqual(oversight.delivery_check(self.root, 'receipt-1')['status'], 'blocked')

    def test_pending_intake_classifies_with_original_preserved_and_quick_approval(self):
        pending = oversight.intake(self.root, self.receipt('pending'))
        self.assertEqual(oversight.delivery_check(self.root, pending['id'])['status'], 'pending')
        with self.assertRaises(ValueError):
            oversight.intake(self.root, self.receipt('quick'))
        quick = oversight.intake(self.root, self.receipt('quick', authorization=self.approval()))
        self.assertEqual(quick['initial_intake'], pending)
        self.assertEqual(oversight.delivery_check(self.root, quick['id'])['status'], 'ready')
        with self.assertRaisesRegex(ValueError, '完全匹配'):
            oversight.save_run(self.root, self.sample_run(), intake_ref=quick['id'])
        with self.assertRaisesRegex(ValueError, '不可改写'):
            oversight.intake(self.root, self.receipt())

    def test_unknown_parties_only_allow_pending_until_evidence_is_appended(self):
        case = oversight.report(self.root, self.finding(involved=None))
        with self.assertRaisesRegex(ValueError, '仅大理寺核实'):
            oversight.save_run(self.root, self.sample_run(), finding_id=case['id'])
        with self.assertRaisesRegex(ValueError, '待补证'):
            oversight.verify(self.root, case['id'], self.verification())
        with self.assertRaisesRegex(ValueError, '待补证'):
            oversight.verify(self.root, case['id'], self.verification(review_mode='same_tool'))
        pending = oversight.verify(self.root, case['id'], self.verification(
            review_mode='same_tool', verdict='needs_evidence', executor=None))
        self.assertEqual(pending['state'], 'needs_evidence')
        supplement = oversight.report(self.root, self.finding())
        self.assertEqual(supplement['report_history'], [case['report']])
        for conflict in (self.reporter, self.accused):
            with self.subTest(conflict=conflict['session_id']), self.assertRaisesRegex(ValueError, '回避核证'):
                oversight.verify(self.root, case['id'], self.verification(executor=conflict))
        final = oversight.verify(self.root, case['id'], self.verification(verdict='not_substantiated'))
        self.assertEqual(final['state'], 'not_substantiated')
        self.assertEqual(len(final['verification_history']), 2)
        self.assertEqual(oversight.audit(self.root)['findings'], [])

    def test_affected_authorities_require_user_direction_and_distinct_implementer(self):
        for index, authority in enumerate(('内阁', '门下省')):
            with self.subTest(authority=authority):
                finding_id = f'case-{index + 1}'
                case = oversight.report(self.root, self.finding(finding_id, subject=f'{authority}涉案',
                                                                  involved_authorities=[authority]))
                oversight.verify(self.root, finding_id, self.verification())
                self.assertIn('待呈用户指定回避', next(item['issue'] for item in oversight.audit(self.root)['findings']
                                                if item['finding_id'] == finding_id))
                run = self.sample_run(f'a{index + 1}', '核实后另建的整改任务')
                with self.assertRaises(ValueError):
                    oversight.save_run(self.root, run, finding_id=case['id'])
                with self.assertRaisesRegex(ValueError, '绑定本案卷'):
                    oversight.save_run(self.root, run, finding_id=case['id'],
                                       direction=self.approval(finding_id='different', executor=self.repair))
                for conflict in (self.accused, self.executor('different-tool', 'DSH')):
                    with self.assertRaisesRegex(ValueError, '回避要求'):
                        oversight.save_run(self.root, run, finding_id=case['id'],
                                           direction=self.approval(finding_id=case['id'], executor=conflict))
                oversight.save_run(self.root, run, finding_id=case['id'],
                                   direction=self.approval(finding_id=case['id'], executor=self.repair))
                self.finish(run, repair=self.executor('other-repair'))
                with self.assertRaisesRegex(ValueError, '指定的回避安排'):
                    oversight.close(self.root, case['id'], self.closure())

    def test_implementer_registration_enforces_assigned_repair_upfront(self):
        import workflow_runner as runner
        from unittest.mock import patch
        case = oversight.report(self.root, self.finding('case-9', involved_authorities=['内阁']))
        oversight.verify(self.root, 'case-9', self.verification())
        run = oversight.save_run(self.root, self.sample_run('a9', '涉内阁处置整改'), finding_id='case-9',
                                 direction=self.approval(finding_id='case-9', executor=self.repair))
        for role in STAGES[:4]:
            run['stages'][role] = {'status': 'not_applicable' if role == 'experience-designer' else 'passed',
                                   'evidence': [validation.proof(self.root, self.proof)]}
        plan = {'decision': '测试整改', 'level': '密揭', 'lead_department': '兵部', 'files': ['.'],
                'actions': ['write'], 'risk_rules': [], 'vote_mode': 'same_tool',
                'votes': [{'opinion': '准予', 'dissent': '', 'evidence': self.files}],
                'review': {'verdict': 'pass', 'review_mode': 'same_tool', 'evidence': self.files},
                'authorization': self.approval(valid_for='task', task_id='a9',
                    scope={'workspace': str(self.root), 'actions': ['write'], 'files': ['.']})}
        run['government'] = government.plan_record(self.root, run['government'], plan, 'a9')
        save(self.run_path(run), run)
        intruder = self.executor('intruder')
        with patch.object(runner, 'workspace_root', return_value=self.root):
            with self.assertRaisesRegex(ValueError, '指定的回避'):
                runner.complete(self.root, 'a9', 'implementer',
                                {'status': 'passed', 'summary': '冒名登记实施', 'actor': 'Codex',
                                 'evidence': self.files, 'executor': intruder})
            self.assertEqual(runner.load(self.root, 'a9')['stages']['implementer']['status'], 'pending')
            blocked = runner.complete(self.root, 'a9', 'implementer',
                                      {'status': 'blocked', 'summary': '身份不符，如实报告受阻', 'actor': 'Codex',
                                       'evidence': self.files, 'executor': intruder})
            self.assertEqual(blocked['stage'], 'implementer')
            done = runner.complete(self.root, 'a9', 'implementer',
                                   {'status': 'passed', 'summary': '指定回避执行者完成整改', 'actor': 'Codex',
                                    'evidence': self.files, 'executor': self.repair})
            self.assertEqual(done['stage'], 'regression-tester')

    def test_closure_requires_actual_remediation_live_release_and_distinct_reviewer(self):
        case = oversight.report(self.root, self.finding())
        self.assertEqual(oversight.report(self.root, self.finding('duplicate')), case)
        self.assertEqual(oversight.audit(self.root)['checked_findings'], 1)
        oversight.verify(self.root, case['id'], self.verification())
        with self.assertRaisesRegex(ValueError, '实际整改流转'):
            oversight.close(self.root, case['id'], self.closure())
        run = oversight.save_run(self.root, self.sample_run(task='另建整改任务'), finding_id=case['id'])
        with self.assertRaisesRegex(ValueError, '唯一整改流转'):
            oversight.save_run(self.root, self.sample_run('a2', task='另一整改'), finding_id=case['id'])
        with self.assertRaisesRegex(ValueError, '尚未放行'):
            oversight.close(self.root, case['id'], self.closure())
        self.finish(run)
        for conflict in (self.reporter, self.accused, self.reviewer, self.repair):
            with self.subTest(conflict=conflict['session_id']), self.assertRaisesRegex(ValueError, '不同实际实例'):
                oversight.close(self.root, case['id'], self.closure(executor=conflict))
        closed = oversight.close(self.root, case['id'], self.closure())
        self.assertEqual(closed['closure']['run_id'], run['id'])
        self.assertEqual(oversight.close(self.root, case['id'], self.closure()), closed)
        self.assertEqual(oversight.audit(self.root)['findings'], [])
        run['stages']['implementer']['status'] = 'pending'
        save(self.run_path(run), run)
        self.assertEqual(oversight.audit(self.root)['findings'][0]['status'], 'blocked')

    def test_workspace_evidence_cannot_be_borrowed(self):
        outside = Path(__file__).resolve()
        receipt = self.receipt()
        receipt['evidence'] = [str(outside)]
        with self.assertRaisesRegex(ValueError, '本区已有文件'):
            oversight.intake(self.root, receipt)
        forged = dict(self.reporter, session_id='fabricated')
        with self.assertRaisesRegex(ValueError, '未绑定实际工具'):
            oversight.report(self.root, self.finding(executor=forged))


if __name__ == '__main__':
    unittest.main()
