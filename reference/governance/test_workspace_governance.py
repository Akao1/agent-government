"""真实临时文件上的接入/公司隔离/兼容行为；所有业务内容均为明确夹具。"""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import government_controls as g
import project_validation as v
import workflow_runner as w
import workspace_governance as s


class WorkspaceGovernanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.personal = self.base / 'writing'
        self.video = self.base / 'video'
        self.company = self.base / 'company'
        for root in (self.personal, self.video, self.company):
            root.mkdir()
            for name in ('AGENTS.md', 'MEMORY.md', 'PROGRESS.md'):
                (root / name).write_text('夹具原有业务规则与历史，不得丢失\n', encoding='utf-8')
        (self.video / 'AGENTS.md').write_text('# 公司账号视频 · 工作入口\n\n夹具原规则\n', encoding='utf-8')
        self.auth = self.base / 'auth.json'
        self.auth.write_text(json.dumps({'source': 'user_message', 'approved': True,
                                        'quote': '夹具授权个人区接入、公司不变',
                                        'clarification': '夹具视频更名并接入'}), encoding='utf-8')
        self.policy = self.base / 'policy.json'
        self.data = {'schema': 1, 'authorization': {'path': str(self.auth.relative_to(s.BASE.parent)),
                                                   'sha256': s.digest(self.auth)},
                     'excluded': [{'path': str(self.company), 'reason': '夹具公司排除'}],
                     'workspaces': [{'path': str(self.personal), 'name': '夹具写作', 'profile': 'writing'},
                                    {'path': str(self.video), 'name': '视频制作', 'profile': 'video_production'}]}
        self.policy.write_text(json.dumps(self.data), encoding='utf-8')
        mock = patch.object(s, 'POLICY', self.policy)
        mock.start(); self.addCleanup(mock.stop)

    def test_shared_policy_enables_personal_profiles_but_company_override_wins(self):
        self.assertTrue(g.enabled(self.personal))
        self.assertEqual(s.profile(self.video)['profile'], 'video_production')
        marker = self.company / '.workspace-memory/governance/enabled.json'
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({'enabled': True, 'source': 'user_message', 'quote': '旧夹具标记',
                                      'evidence': ['AGENTS.md']}), encoding='utf-8')
        self.assertFalse(g.enabled(self.company))
        self.assertFalse(g.enabled(self.company / 'nested'))
        self.assertNotIn('canonical_sources', s.rules(self.company))

    def test_changed_user_authority_fails_closed(self):
        self.auth.write_text('changed fixture', encoding='utf-8')
        self.assertEqual(s.profile(self.personal)['status'], 'policy_error')
        with self.assertRaisesRegex(ValueError, '接入策略待核'): g.enabled(self.personal)
        with patch.object(w, 'workspace_root', return_value=self.personal):
            with self.assertRaisesRegex(ValueError, '接入策略待核'): w.start(self.personal, '不得降级为无治理任务', 'Codex')
        self.assertFalse((self.personal / '.workspace-memory').exists())
        with self.assertRaises(ValueError): s.prepare()

    def test_current_rule_lookup_uses_originals_instead_of_output_templates(self):
        sources = s.rules(self.personal)['canonical_sources']
        self.assertTrue(sources)
        self.assertTrue(all(Path(x['path']).parent == s.BASE and x['sha256'] for x in sources))
        self.assertFalse(any('output' in x['path'] for x in sources))

    def test_apply_keeps_originals_renames_video_and_is_idempotent(self):
        originals = {p: p.read_bytes() for root in (self.personal, self.video, self.company)
                     for p in root.glob('*.md')}
        plan = s.prepare()
        self.assertNotIn(str(self.company), [x['path'] for x in plan['items']])
        result = s.apply(plan)
        self.assertTrue(result['complete'])
        for p, before in originals.items():
            if p.parent == self.company:
                self.assertEqual(p.read_bytes(), before)
            elif not (p.parent == self.video and p.name == 'AGENTS.md'):
                self.assertTrue(p.read_bytes().startswith(before))
            backup = p.parent / '.workspace-memory/backups/governance-enrollment' / plan['id'] / p.name
            if p.parent != self.company:
                self.assertEqual(backup.read_bytes(), before)
        self.assertTrue((self.video / 'AGENTS.md').read_text(encoding='utf-8').startswith('# 视频制作 · 工作入口'))
        self.assertFalse((self.company / '.workspace-memory').exists())
        after = {p: p.read_bytes() for root in (self.personal, self.video) for p in root.rglob('*') if p.is_file()}
        second = s.apply(plan)
        self.assertTrue(all(x.get('unchanged') for x in second['results']))
        self.assertTrue(all(p.read_bytes() == value for p, value in after.items()))

    def test_modified_target_stops_that_workspace_without_overwriting_it(self):
        plan = s.prepare()
        path = self.personal / 'MEMORY.md'
        path.write_text('另一端新加入的真实夹具记录', encoding='utf-8')
        result = s.apply(plan)
        self.assertFalse(result['complete'])
        self.assertEqual(result['results'][0]['status'], 'blocked')
        self.assertEqual(path.read_text(encoding='utf-8'), '另一端新加入的真实夹具记录')
        self.assertNotIn(s.ENTRY_MARKER, (self.personal / 'AGENTS.md').read_text(encoding='utf-8'))
        self.assertEqual(result['results'][1]['status'], 'done')

    def test_forged_company_target_and_changed_validation_are_rejected(self):
        plan = s.prepare()
        forged = copy.deepcopy(plan)
        forged['items'][0]['path'] = str(self.company)
        with patch.object(s.control, 'claim') as claim:
            with self.assertRaises(ValueError): s.apply(forged)
            with self.assertRaises(ValueError): s.apply_item(forged['items'][0], plan)
            claim.assert_not_called()
        plan['validation_revision'] = 'stale'
        with self.assertRaises(ValueError): s.apply(plan)

    def test_new_empty_file_after_prepare_is_not_treated_as_missing(self):
        plan = s.prepare()
        path = self.personal / '.workspace-memory/governance/enabled.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'')
        result = s.apply(plan)
        self.assertEqual(result['results'][0]['status'], 'blocked')
        self.assertEqual(path.read_bytes(), b'')
        self.assertNotIn(s.ENTRY_MARKER, (self.personal / 'AGENTS.md').read_text(encoding='utf-8'))

    def test_partial_permission_failure_can_resume_same_plan_without_duplication(self):
        plan = s.prepare()
        atomic = s.control.atomic
        def interrupted(path, value):
            if path == self.personal / 'MEMORY.md':
                raise PermissionError('fixture interruption')
            return atomic(path, value)
        with patch.object(s.control, 'atomic', side_effect=interrupted):
            result = s.apply(plan)
        self.assertEqual(result['results'][0]['status'], 'blocked')
        self.assertIn(s.ENTRY_MARKER, (self.personal / 'AGENTS.md').read_text(encoding='utf-8'))
        result = s.apply(plan)
        self.assertTrue(result['complete'])
        self.assertEqual((self.personal / 'AGENTS.md').read_text(encoding='utf-8').count(s.ENTRY_MARKER), 1)

    def test_existing_lock_blocks_apply_and_is_never_removed(self):
        plan = s.prepare()
        claim = s.control.claim([self.personal / 'AGENTS.md'], 'ZCode', '夹具在办任务', state=self.personal / '.workspace-memory')
        try:
            result = s.apply(plan)
            self.assertEqual(result['results'][0]['status'], 'blocked')
            locks = list((self.personal / '.workspace-memory/locks').glob('*.json'))
            self.assertEqual(len(locks), 1)
            self.assertEqual(json.loads(locks[0].read_text(encoding='utf-8'))['token'], claim['token'])
        finally:
            s.control.release(claim['token'], state=self.personal / '.workspace-memory')

    def test_permission_denied_is_blocked_without_faking_completion(self):
        plan = s.prepare()
        with patch.object(s.control, 'claim', side_effect=PermissionError('fixture denied')):
            result = s.apply(plan)
        self.assertFalse(result['complete'])
        self.assertTrue(all(x['status'] == 'blocked' for x in result['results']))
        self.assertFalse((self.personal / '.workspace-memory/governance').exists())

    def _external_runner(self):
        shared = self.base / 'control/development'
        (shared / 'agents').mkdir(parents=True)
        for stage in w.STAGES:
            (shared / 'agents' / (stage + '.md')).write_text('夹具角色契约', encoding='utf-8')
        for mock in (patch.object(w, 'BASE', shared), patch.object(w, 'workspace_root', side_effect=lambda path: Path(path).resolve())):
            mock.start(); self.addCleanup(mock.stop)

    def test_old_personal_start_plans_without_project_but_cannot_pass_regression(self):
        self._external_runner()
        run = w.start(self.personal, '夹具新项目', 'Codex')
        self.assertEqual(run['project']['adapter'], 'unbound')
        with self.assertRaisesRegex(ValueError, '尚未绑定'):
            v.current(run['project'])
        proof = self.personal / 'proof.txt'; proof.write_text('夹具要求与实际记录', encoding='utf-8')
        result = {'status': 'passed', 'summary': '夹具实际检查', 'actor': 'Codex', 'evidence': [str(proof)]}
        plan = {'decision': '夹具修改', 'level': '密揭', 'lead_department': '兵部', 'cosign_departments': [],
                'actions': ['write'], 'files': ['.'], 'risk_rules': [], 'vote_mode': 'same_tool',
                'votes': [{'opinion': '夹具单票', 'dissent': '', 'evidence': [str(proof)]}],
                'review': {'verdict': 'pass', 'review_mode': 'same_tool', 'evidence': [str(proof)]},
                'authorization': {'source': 'user_message', 'quote': '夹具本任务授权', 'approved': True,
                                  'valid_for': 'task', 'task_id': run['id'], 'evidence': [str(proof)],
                                  'scope': {'workspace': str(self.personal), 'actions': ['write'], 'files': ['.']}}}
        w.govern(self.personal, run['id'], plan)
        for stage in w.STAGES[:3] + ('implementer',):
            w.complete(self.personal, run['id'], stage, result)
        fake = self.personal / 'wrong-report.json'; fake.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '尚未绑定'):
            w.complete(self.personal, run['id'], 'regression-tester', dict(result, quality_report=str(fake)))
        for name in ('app.py', 'test_app.py'):
            (self.personal / name).write_text('explicit test fixture', encoding='utf-8')
        config = {'adapter': 'files', 'id': 'fixture', 'root': str(self.personal),
                  'source_files': ['app.py'], 'validation_files': ['test_app.py'],
                  'required_checks': {'offline': ['behavior'], 'live': ['runtime']}}
        w.bind_project(self.personal, run['id'], config)
        bound = w.load(self.personal, run['id'])['project']
        report = dict(v.current(bound), ok=True, scope='offline', project_id='fixture', project_root=str(self.personal),
                      checks=[{'name': 'behavior', 'status': 'pass', 'evidence': [v.proof(self.personal, proof)]}])
        path = self.personal / 'report.json'; path.write_text(json.dumps(report), encoding='utf-8')
        w.complete(self.personal, run['id'], 'regression-tester', dict(result, quality_report=str(path)))
        with self.assertRaisesRegex(ValueError, 'reopen'):
            w.bind_project(self.personal, run['id'], config)
        w.reopen(self.personal, run['id'], 'regression-tester', '夹具重新验收')
        w.bind_project(self.personal, run['id'], config)

    def test_company_old_start_keeps_previous_rejection_without_writes(self):
        self._external_runner()
        with self.assertRaisesRegex(ValueError, '其他工作区'):
            w.start(self.company, '夹具公司旧调用', 'Codex')
        self.assertFalse((self.company / '.workspace-memory').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
