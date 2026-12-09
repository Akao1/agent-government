"""隔离行为测试，所有用户、会话、报告和源程序均为明确夹具。"""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import government_controls as g
import project_validation as v
import workflow_runner as w


class GovernmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        mock = patch.object(w, 'workspace_root', return_value=self.root)
        mock.start(); self.addCleanup(mock.stop)
        self.proof = self.root / 'proof.txt'; self.proof.write_text('隔离夹具证据', encoding='utf-8')
        self.run = w.start(self.root, '隔离任务', 'Codex')
        self.plan = {'decision': '修改夹具文件', 'level': '密揭', 'lead_department': '兵部',
                     'cosign_departments': [], 'actions': ['write'], 'files': ['proof.txt'], 'risk_rules': [],
                     'vote_mode': 'same_tool', 'votes': [{'opinion': '单票多视角', 'dissent': '',
                                                        'evidence': [str(self.proof)]}],
                     'review': {'verdict': 'pass', 'review_mode': 'same_tool', 'evidence': [str(self.proof)]},
                     'authorization': {'source': 'user_message', 'quote': '夹具用户授权', 'approved': True,
                                       'valid_for': 'task', 'task_id': self.run['id'], 'evidence': [str(self.proof)],
                                       'scope': {'workspace': str(self.root), 'actions': ['write'], 'files': ['.']}}}

    def ready(self, plan=None):
        w.govern(self.root, self.run['id'], plan or self.plan)
        return w.load(self.root, self.run['id'])

    def result(self, **extra):
        return dict(status='passed', actor='Codex', summary='隔离夹具', evidence=[str(self.proof)], **extra)

    def reach_implementation(self):
        for stage in w.STAGES[:3]:
            w.complete(self.root, self.run['id'], stage, self.result())

    def executor(self, session, tool='Codex'):
        path = self.root / (session + '.json')
        path.write_text(json.dumps({'origin': 'native_session_export', 'tool': tool, 'session_id': session}), encoding='utf-8')
        return {'tool': tool, 'session_id': session, 'identity_evidence': str(path)}

    def veto(self, **changes):
        record = {'authority_role': '门下省', 'reason': '夹具发现范围问题',
                  'evidence': [str(self.proof)], 'executor': self.executor('fixture-menxia')}
        return dict(record, **changes)

    def test_new_task_without_plan_cannot_pass_implementation(self):
        self.reach_implementation()
        with self.assertRaisesRegex(ValueError, '票拟'):
            w.complete(self.root, self.run['id'], 'implementer', self.result())

    def test_valid_authorization_can_continue_without_reapproval(self):
        self.ready(); self.reach_implementation()
        result = w.complete(self.root, self.run['id'], 'implementer', self.result())
        self.assertEqual(result['stage'], 'regression-tester')

    def test_silence_expiry_revocation_wrong_task_and_scope_are_not_authority(self):
        for change in ({'approved': False}, {'revoked': True}, {'quote': ''},
                       {'expires_at': '2000-01-01T00:00:00+00:00'}, {'task_id': 'another-task'},
                       {'scope': {'workspace': str(self.root), 'actions': ['read'], 'files': ['.']}},
                       {'scope': {'workspace': str(self.root), 'actions': ['write'], 'files': ['other.txt']}}):
            with self.subTest(change=change):
                plan = copy.deepcopy(self.plan); plan['authorization'].update(change)
                run = self.ready(plan)
                self.assertEqual(run['government']['state'], 'waiting_authorization')

    def test_explicit_standing_authority_is_reusable_but_not_implicit(self):
        plan = copy.deepcopy(self.plan); plan['authorization'].update(valid_for='standing', standing_explicit=True)
        self.assertEqual(self.ready(plan)['government']['state'], 'ready')
        plan['authorization']['standing_explicit'] = False
        self.assertEqual(self.ready(plan)['government']['state'], 'waiting_authorization')

    def test_critical_action_needs_full_level_and_matching_authorization(self):
        plan = copy.deepcopy(self.plan); plan['actions'] = ['rule_change']
        with self.assertRaises(ValueError): self.ready(plan)
        plan['level'] = '会签'
        self.assertEqual(self.ready(plan)['government']['state'], 'waiting_authorization')
        plan['authorization']['scope']['actions'] = ['rule_change']
        self.assertEqual(self.ready(plan)['government']['state'], 'ready')

    def test_evidence_change_invalidates_plan(self):
        run = self.ready()
        self.proof.write_text('证据已变', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '证据已变化'): g.require_ready(run)

    def test_veto_stops_execution_and_replan_is_explicit(self):
        self.ready(); self.reach_implementation()
        w.governance_event(self.root, self.run['id'], 'veto', self.veto())
        with self.assertRaises(ValueError): w.complete(self.root, self.run['id'], 'implementer', self.result())
        self.ready()
        self.assertEqual(w.complete(self.root, self.run['id'], 'implementer', self.result())['stage'], 'regression-tester')

    def test_only_menxia_can_veto_in_either_entry_point(self):
        self.plan['review']['executor'] = self.executor('fixture-menxia')
        self.ready()
        for record in (self.veto(authority_role='察院'),
                       self.veto(executor=self.executor('fixture-unassigned')),
                       self.veto(executor=None)):
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    w.governance_event(self.root, self.run['id'], 'veto', record)
                plan = dict(self.plan, review=dict(record, verdict='veto', review_mode='same_tool'))
                with self.assertRaises(ValueError):
                    self.ready(plan)
                self.assertEqual(w.load(self.root, self.run['id'])['government']['state'], 'ready')
        valid_review = dict(self.veto(), verdict='veto', review_mode='same_tool')
        self.assertEqual(self.ready(dict(self.plan, review=valid_review))['government']['state'], 'vetoed')

    def test_cannot_silently_change_plan_after_implementation(self):
        self.ready(); self.reach_implementation()
        w.complete(self.root, self.run['id'], 'implementer', self.result())
        with self.assertRaisesRegex(ValueError, 'reopen'): self.ready()

    def test_actor_alias_alone_never_proves_independence(self):
        for alias in ('Codex', 'Codex/侍中', '另一个官名'):
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                g.check_review(self.root, {'actor': alias, 'review_mode': 'independent'}, {'actor': 'Codex'})

    def test_same_actual_session_rejected_even_if_display_name_differs(self):
        actual = self.executor('fixture-one')
        with self.assertRaisesRegex(ValueError, '同一执行实例'):
            g.check_review(self.root, {'actor': '侍中', 'review_mode': 'independent', 'executor': actual},
                           {'actor': '实现者', 'executor': actual})

    def test_distinct_traceable_sessions_can_be_recorded(self):
        g.check_review(self.root, {'review_mode': 'independent', 'executor': self.executor('review-fixture')},
                       {'executor': self.executor('implementation-fixture')})
        with self.assertRaises(ValueError):
            g.check_review(self.root, {'review_mode': 'independent', 'executor': {'tool': 'Codex/侍中', 'session_id': 'r'}}, {})

    def test_fourth_tool_is_a_valid_identity_but_unregistered_names_are_not(self):
        # 反重力 2026-12-04 接入后与三端同名登记；未登记的工具名仍然拒绝。
        self.assertEqual(g.identity(self.root, {'executor': self.executor('fixture-agy', 'Antigravity')}),
                         ('Antigravity', 'fixture-agy'))
        with self.assertRaisesRegex(ValueError, '规范工具名'):
            g.identity(self.root, {'executor': self.executor('fixture-other', 'OtherTool')})

    def test_three_names_do_not_count_as_blind_votes(self):
        plan = copy.deepcopy(self.plan); plan['vote_mode'] = 'independent_sessions'
        plan['votes'] = [dict(plan['votes'][0], actor=name) for name in ('首揆', '次揆甲', '次揆乙')]
        with self.assertRaises(ValueError): self.ready(plan)

    def test_case_needs_repair_and_review_before_closure(self):
        gov = self.ready()['government']
        opened = {'id': 'fixture-case', 'state': 'open', 'evidence': [str(self.proof)]}
        gov = g.record_case(self.root, gov, opened)
        closed = dict(opened, state='closed', review_mode='same_tool')
        with self.assertRaises(ValueError): g.record_case(self.root, gov, closed)
        closed['repair_evidence'] = [str(self.proof)]
        self.assertEqual(g.record_case(self.root, gov, closed)['cases'][0]['state'], 'closed')

    def test_no_inspection_does_not_become_all_clear(self):
        report = g.audit_workspace(self.root)
        self.assertTrue(all(dep['status'] == 'not_checked' for dep in report['departments'] if dep['department'] != '吏部'))
        self.assertNotIn('pass', [dep['status'] for dep in report['departments']])
        self.assertNotEqual(report['status'], 'pass')

    def test_legacy_run_is_not_fabricated_as_governed(self):
        run = w.load(self.root, self.run['id']); run.pop('government')
        run.pop('government_profile',None)
        w.save(w.folder(self.root, run['id']) / 'run.json', run)
        self.assertEqual(w.dispatch(run)['government_state'], 'legacy_needs_review')
        self.assertEqual(g.audit_workspace(self.root)['legacy_without_governance'], 1)

    def test_unconnected_workspace_is_not_opted_in_by_default(self):
        # 明确模拟未列入中央接入清单的区；仅改HOME不能撤销用户已授权的中央接入。
        with patch.object(g,'HOME',self.root/'different-control-home'),patch.object(g.workspace_governance,'profile',return_value={'status':'not_enabled'}):
            self.assertFalse(g.enabled(self.root))
            with self.assertRaisesRegex(ValueError,'未明确接入'): self.ready()
            marker=self.root/'.workspace-memory/governance/enabled.json';marker.parent.mkdir(parents=True,exist_ok=True)
            marker.write_text(json.dumps({'enabled':True,'source':'user_message','quote':'夹具用户明确接入',
                                          'evidence':[str(self.proof)]}),encoding='utf-8')
            self.assertTrue(g.enabled(self.root))

    def test_finished_task_needs_post_release_sample(self):
        run = self.ready()
        for role in w.STAGES: run['stages'][role] = {'status': 'passed', 'actor': 'Codex'}
        self.assertEqual(w.dispatch(run)['status'], 'awaiting_post_review')
        w.save(w.folder(self.root, run['id']) / 'run.json', run)
        result = w.governance_event(self.root, run['id'], 'post-review',
                                    {'verdict': 'pass', 'item': '隔离夹具抽验', 'review_mode': 'same_tool', 'evidence': [str(self.proof)]})
        self.assertEqual(result['status'], 'completed')
        w.governance_event(self.root, run['id'], 'veto', self.veto(reason='夹具后发现问题'))
        self.assertEqual(w.dispatch(w.load(self.root, run['id']))['status'], 'governance_blocked')


class ProjectValidationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup); self.root = Path(temp.name)
        for name in ('app.py', 'test_app.py', 'proof.txt'): (self.root / name).write_text('fixture', encoding='utf-8')
        self.config = {'adapter': 'files', 'id': 'fixture-app', 'root': str(self.root), 'source_files': ['app.py'],
                       'validation_files': ['test_app.py'], 'required_checks': {'offline': ['behavior'], 'live': ['behavior', 'runtime']}}
        self.project = v.bind(self.root, self.config)

    def report(self, live=False):
        data = dict(v.current(self.project), ok=True, project_id=self.project['id'], project_root=str(self.root),
                    scope='live' if live else 'offline', release_ready=live,
                    checks=[{'name': name, 'status': 'pass', 'evidence': [v.proof(self.root, 'proof.txt')]}
                            for name in self.config['required_checks']['live' if live else 'offline']])
        path = self.root / 'report.json'; path.write_text(json.dumps(data), encoding='utf-8')
        return path, data

    def test_actual_project_binding_accepts_matching_report(self):
        path, _ = self.report(); self.assertTrue(v.checked(self.root, path, self.project)['ok'])
        path, _ = self.report(True); self.assertTrue(v.checked(self.root, path, self.project, True)['release_ready'])

    def test_report_for_another_project_or_missing_required_check_rejected(self):
        for patch_data in ({'project_id': 'knowledge-base'}, {'project_root': str(self.root.parent)},
                           {'checks': [{'name': 'unrelated', 'status': 'pass', 'evidence': [v.proof(self.root, 'proof.txt')]}]}):
            path, data = self.report(); data.update(patch_data); path.write_text(json.dumps(data), encoding='utf-8')
            with self.subTest(patch_data=patch_data), self.assertRaises(ValueError): v.checked(self.root, path, self.project)

    def test_changes_to_source_or_test_invalidate_saved_report(self):
        for name in ('app.py', 'test_app.py'):
            path, _ = self.report(); target = self.root / name; target.write_text(target.read_text() + ' changed', encoding='utf-8')
            with self.subTest(name=name), self.assertRaises(ValueError): v.checked(self.root, path, self.project)

    def test_offline_report_cannot_release_and_evidence_is_bound(self):
        path, _ = self.report()
        with self.assertRaises(ValueError): v.checked(self.root, path, self.project, True)
        (self.root / 'proof.txt').write_text('changed evidence', encoding='utf-8')
        with self.assertRaises(ValueError): v.checked(self.root, path, self.project)

    def test_project_manifest_cannot_escape_scope_or_omit_tests(self):
        for change in ({'root': str(self.root.parent)}, {'source_files': ['../outside.py']}, {'validation_files': []}):
            with self.subTest(change=change), self.assertRaises(ValueError): v.bind(self.root, dict(self.config, **change))


if __name__ == '__main__': unittest.main(verbosity=2)
