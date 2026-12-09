import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
import workflow_runner as w


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.scope=patch.object(w,'workspace_root',return_value=self.root);self.scope.start();self.addCleanup(self.scope.stop)
        self.proof=self.root/'proof.txt';self.proof.write_text('实际证据',encoding='utf-8')
        self.run=w.start(self.root,'修复已复现问题','Codex',ui=True)
        plan={'decision':'隔离夹具修复','level':'密揭','lead_department':'兵部','cosign_departments':[],
              'actions':['write'],'files':['proof.txt'],'risk_rules':[],'vote_mode':'same_tool',
              'votes':[{'actor':'Codex','opinion':'夹具单票','dissent':'','evidence':[str(self.proof)]}],
              'review':{'verdict':'pass','review_mode':'same_tool','evidence':[str(self.proof)]},
              'authorization':{'source':'user_message','quote':'夹具用户授权','approved':True,
                               'valid_for':'task','task_id':self.run['id'],'evidence':[str(self.proof)],
                               'scope':{'workspace':str(self.root),'actions':['write'],'files':['.']}}}
        w.govern(self.root,self.run['id'],plan)

    def result(self,**kwargs):return dict(status='passed',summary='已验证',actor='Codex',evidence=[str(self.proof)],**kwargs)

    def validation(self):
        version=w.validation.current(w.validation.bind(self.root))
        path=self.root/'quality.json'
        path.write_text(json.dumps({'ok':True,'scope':'offline','revision':version['revision'],
                                   'validation_revision':version['validation_revision'],
                                   'checks':[{'name':'行为回归','status':'pass'}]}),encoding='utf-8')
        return str(path)

    def test_dispatch_advances_and_other_tool_can_continue_same_run(self):
        first=w.dispatch(self.run);self.assertEqual(first['stage'],'requirement-analyst')
        next=w.complete(self.root,self.run['id'],'requirement-analyst',self.result())
        self.assertEqual(next['stage'],'retrieval-auditor')
        state=w.load(self.root,self.run['id']);self.assertEqual(state['stages']['requirement-analyst']['evidence'][0]['sha256'],__import__('hashlib').sha256(self.proof.read_bytes()).hexdigest())
        w.complete(self.root,self.run['id'],'retrieval-auditor',dict(self.result(),actor='ZCode'))
        self.assertEqual(w.dispatch(w.load(self.root,self.run['id']))['stage'],'solution-architect')

    def test_antigravity_owner_is_accepted_and_unregistered_tool_is_rejected(self):
        # 反重力 2026-12-04 接入：owner 与三端同名受理；未登记的工具名在函数与命令行两处都拒绝。
        run=w.start(self.root,'反重力会话发起的夹具任务','Antigravity')
        self.assertEqual(run['owner'],'Antigravity')
        code,started=self.cli('start','--task','隔离夹具','--owner','Antigravity')
        self.assertEqual((code,started['stage']),(0,'requirement-analyst'))
        self.assertEqual(w.load(self.root,started['run_id'])['owner'],'Antigravity')
        with self.assertRaisesRegex(ValueError,'工具名称无效'):w.start(self.root,'隔离任务','OtherTool')
        with patch('sys.argv',['workflow_runner.py','start','--workspace',str(self.root),'--task','隔离夹具','--owner','OtherTool']):
            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stopped:w.main()
        self.assertEqual(stopped.exception.code,2)

    def test_missing_evidence_and_stage_skip_are_rejected(self):
        with self.assertRaises(ValueError):w.complete(self.root,self.run['id'],'implementer',self.result())
        with self.assertRaises(ValueError):w.complete(self.root,self.run['id'],'requirement-analyst',dict(self.result(),evidence=[]))

    def test_blocked_stage_remains_next_and_false_independence_rejected(self):
        w.complete(self.root,self.run['id'],'requirement-analyst',dict(self.result(),status='blocked'))
        self.assertEqual(w.dispatch(w.load(self.root,self.run['id']))['status'],'blocked')
        for role in w.STAGES[:-2]:
            result=self.result()
            if role=='regression-tester':result['quality_report']=self.validation()
            w.complete(self.root,self.run['id'],role,result)
        with self.assertRaises(ValueError):w.complete(self.root,self.run['id'],'independent-reviewer',self.result(review_mode='independent'))
        w.complete(self.root,self.run['id'],'independent-reviewer',self.result(review_mode='same_tool'))
        with self.assertRaises(ValueError):w.complete(self.root,self.run['id'],'release-keeper',self.result())

    def test_reopen_retains_history_and_rechecks_downstream(self):
        w.complete(self.root,self.run['id'],'requirement-analyst',self.result())
        result=w.reopen(self.root,self.run['id'],'requirement-analyst','原问发生明确更正')
        self.assertEqual(result['stage'],'requirement-analyst')
        self.assertEqual(len(w.load(self.root,self.run['id'])['history']),1)

    def cli(self, command, *args):
        out = io.StringIO()
        with patch('sys.argv', ['workflow_runner.py', command, '--workspace', str(self.root), *args]):
            with redirect_stdout(out):
                code = w.main()
        return code, json.loads(out.getvalue())

    def test_missing_intake_run_blocks_cli_delivery_check(self):
        record = self.root / 'intake.json'
        record.write_text(json.dumps({'id': 'cli-formal', 'task': '隔离受管事项', 'route': 'formal',
                                      'basis': '规则变更', 'evidence': [str(self.proof)]}),
                          encoding='utf-8')
        self.assertEqual(self.cli('intake', '--record', str(record))[0], 0)
        code, result = self.cli('delivery-check', '--intake', 'cli-formal')
        self.assertEqual((code, result['status']), (2, 'missing_run'))
        code, run = self.cli('start', '--task', '隔离受管事项', '--owner', 'Codex', '--intake', 'cli-formal')
        self.assertEqual((code, run['intake_ref']), (0, 'cli-formal'))
        self.assertEqual(self.cli('delivery-check', '--intake', 'cli-formal')[1]['status'], 'pending')

    def test_completed_dispatch_keeps_linked_delivery_gate(self):
        run = w.load(self.root, self.run['id'])
        run['intake_ref'] = 'cli-formal'
        for stage in run['stages'].values():
            stage['status'] = 'passed'
        run['government']['post_release_sample'] = {'verdict': 'pass'}
        weekly = {'status': 'not_due'}
        result = w.dispatch(run, weekly=weekly)
        self.assertEqual(result['status'], 'delivery_blocked')
        self.assertEqual(result['delivery_check']['status'], 'blocked')


class WeeklyWorkflowTests(unittest.TestCase):
    first = '2026-11-06T16:00:00+08:00'
    period = 'weekly-2026-11-06'

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.center = Path(temp.name).resolve()
        self.workspace = self.center / 'allowed-workspace'
        self.workspace.mkdir()
        self.reports = self.center / 'output/每周总报'
        self.weekly = w.weekly_report
        self.write(self.center / 'development/governance-workspaces.json',
                   {'workspaces': [{'path': str(self.workspace)}], 'excluded': []})

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def finish_first(self, clock=None):
        clock = clock or self.first
        claim = self.weekly.claim_job(self.workspace, self.period, owner='ZCode', now=clock, center=self.center)
        self.assertEqual(claim['status'], 'claimed')
        record = claim['complete_args']['result']
        report = Path(record['report_path'])
        report.write_text('# 隔离测试周报\n\n合成内容。\n', encoding='utf-8')
        manifest = Path(record['source_manifest_path'])
        self.write(manifest, {'report_type': 'formal', 'period_start': record['period_start'],
                              'period_end': record['period_end'], 'source_files': []})
        self.write(Path(record['review_ref']), {
            'verdict': 'pass', 'review_mode': 'same_tool',
            'report_sha256': hashlib.sha256(report.read_bytes()).hexdigest(),
            'source_manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()})
        done = self.weekly.complete_job(self.workspace, self.period, record, token=claim['token'],
                                        now=clock, center=self.center)
        self.assertEqual(done['status'], 'complete')
        return done

    def test_weekly_multiple_missed_periods_continue_from_actual_cutoff(self):
        previous = self.finish_first('2026-11-06T16:19:00+08:00')
        clock = '2026-11-20T16:03:00+08:00'
        preview = self.reports / '2026-11-20-本周预览.md'
        preview.write_text('# 预览', encoding='utf-8')
        due = self.weekly.check(self.workspace, owner='DSH', now=clock, center=self.center)
        self.assertEqual(due['status'], 'needs_agent')
        self.assertEqual(due['period_start'], previous['period_end'])
        self.assertEqual(due['covered_due_dates'], ['2026-11-13', '2026-11-20'])
        self.assertTrue(Path(due['task_file']).is_file())

    def test_weekly_future_and_modified_artifacts_do_not_advance_cutoff(self):
        done = self.finish_first('2026-11-06T16:19:00+08:00')
        future = self.weekly.check(self.workspace, now=self.first, center=self.center)
        self.assertEqual(future['status'], 'blocked')
        Path(done['report_path']).write_text('# 被修改的测试周报', encoding='utf-8')
        later = self.weekly.check(self.workspace, now='2026-11-13T16:00:00+08:00', center=self.center)
        self.assertEqual(later['status'], 'blocked')
        self.assertFalse((self.reports / 'weekly-2026-11-13.json').exists())

    def test_weekly_permission_denial_persists_local_retry_only(self):
        with patch.object(self.weekly.control, 'claim', side_effect=PermissionError('fixture shared denial')):
            first = self.weekly.check(self.workspace, owner='DSH', now=self.first, center=self.center)
            second = self.weekly.check(self.workspace, owner='DSH', now=self.first, center=self.center)
        self.assertEqual(first['status'], 'blocked')
        self.assertEqual(first['pending_path'], second['pending_path'])
        self.assertTrue(Path(first['pending_path']).is_relative_to(self.workspace))
        self.assertEqual(json.loads(Path(first['pending_path']).read_text(encoding='utf-8'))['status'], 'pending')
        self.assertFalse(list(self.reports.glob('*.json')))

    def test_weekly_respects_existing_directory_claim_across_periods(self):
        token = self.weekly.control.claim([self.reports], 'ZCode', 'existing fixture claim',
                                          state=self.center / '.workspace-memory')['token']
        self.addCleanup(self.weekly.control.release, token, state=self.center / '.workspace-memory')
        result = self.weekly.check(self.workspace, owner='DSH', now='2026-11-13T16:00:00+08:00',
                                   center=self.center)
        self.assertEqual(result['status'], 'in_progress')
        self.assertEqual(result['owner'], 'ZCode')
        self.assertFalse(self.reports.exists())


class FridayAuditWorkflowTests(unittest.TestCase):
    first = '2026-11-27T14:31:00+08:00'
    period = 'audit-2026-11-27'

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.center = Path(temp.name).resolve()
        self.workspace = self.center / 'allowed-workspace'
        self.workspace.mkdir()
        self.reports = self.center / 'output/周五自检'
        self.state = self.center / '.workspace-memory'
        self.audit = w.friday_audit
        self.write(self.center / 'development/governance-workspaces.json',
                   {'workspaces': [{'path': str(self.workspace)}], 'excluded': []})

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def sample(self, generated='2026-11-27T14:00:05+08:00'):
        self.write(self.state / 'quality-report.json', {'generated_at': generated})

    def artifacts(self, record, workspaces=None, fix=None, title='# 隔离测试自检回读报告'):
        report = Path(record['report_path'])
        report.write_text(title + '\n\n合成内容。\n', encoding='utf-8')
        self.write(Path(record['coverage_path']), {
            'report_type': 'formal', 'period_start': record['period_start'],
            'period_end': record['period_end'], 'actor': 'ZCode', 'review_mode': 'same_tool',
            'workspaces': [{'path': str(self.workspace), 'sampling_generated_at': '2026-11-27T14:00:05+08:00',
                            'sample_count': 3, 'rule_checked_count': 3, 'pending_manual_count': 0,
                            'readback_status': 'reviewed', 'reviewed_count': 3}] if workspaces is None else workspaces,
            'fixes': fix or [], 'blocked': [], 'not_checked': []})
        coverage = Path(record['coverage_path'])
        self.write(Path(record['review_ref']), {
            'verdict': 'pass', 'review_mode': 'same_tool',
            'report_sha256': hashlib.sha256(report.read_bytes()).hexdigest(),
            'coverage_sha256': hashlib.sha256(coverage.read_bytes()).hexdigest()})
        return record

    def finish_first(self, clock=None):
        clock = clock or self.first
        claim = self.audit.claim_job(self.workspace, self.period, owner='ZCode', now=clock, center=self.center)
        self.assertEqual(claim['status'], 'claimed')
        return self.audit.complete_job(self.workspace, self.period,
                                       self.artifacts(claim['complete_args']['result']),
                                       token=claim['token'], now=clock, center=self.center)

    def cli(self, command, *args):
        out = io.StringIO()
        with patch('sys.argv', ['workflow_runner.py', command, '--workspace', str(self.workspace), *args]):
            with redirect_stdout(out):
                code = w.main()
        return code, json.loads(out.getvalue())

    def test_audit_not_due_before_half_past_two_on_first_friday(self):
        self.sample()
        due = self.audit.check(self.workspace, owner='DSH', now='2026-11-27T14:29:00+08:00', center=self.center)
        self.assertEqual((due['status'], due['due_at']), ('not_due', '2026-11-27T14:30:00+08:00'))
        self.assertFalse(self.reports.exists())

    def test_audit_due_after_sampling_and_stale_sampling_is_flagged(self):
        self.sample('2026-11-20T14:00:05+08:00')
        stale = self.audit.check(self.workspace, owner='DSH', now=self.first, center=self.center)
        self.assertEqual(stale['status'], 'needs_agent')
        self.assertEqual((stale['sampling']['ready'], stale['period_id']), (False, self.period))
        self.assertTrue(Path(stale['task_file']).is_file())
        self.sample()
        fresh = self.audit.check(self.workspace, owner='DSH', now='2026-11-27T14:40:00+08:00', center=self.center)
        self.assertTrue(fresh['sampling']['ready'])
        self.assertEqual(fresh['claim_args'], {'workspace': str(self.workspace), 'period_id': self.period,
                                               'owner': 'DSH'})

    def test_audit_complete_then_next_period_continues_from_actual_cutoff(self):
        self.sample()
        done = self.finish_first('2026-11-27T14:35:00+08:00')
        self.assertEqual((done['status'], done['covered_due_dates'], done['lock_released']),
                         ('complete', ['2026-11-27'], True))
        self.assertEqual(done['period_start'], '2026-11-20T14:00:00+08:00')
        again = self.audit.check(self.workspace, owner='DSH', now='2026-11-27T15:00:00+08:00', center=self.center)
        self.assertEqual((again['status'], again['needs_agent']), ('complete', False))
        later = self.audit.check(self.workspace, owner='DSH', now='2026-12-04T14:31:00+08:00', center=self.center)
        self.assertEqual((later['status'], later['period_id'], later['covered_due_dates']),
                         ('needs_agent', 'audit-2026-12-04', ['2026-12-04']))
        self.assertEqual(later['period_start'], done['period_end'])
        self.assertEqual(later['previous_records'], [str(self.reports / '2026-11-27-覆盖表.json')])
        self.assertEqual(self.audit.check(self.workspace, now='2026-12-04T14:31:00+08:00', center=self.center,
                                          audit_job='audit-2026-12-04')['status'], 'skipped_audit_job')

    def test_audit_rejects_missing_workspace_unlinked_fix_and_preview(self):
        self.sample()
        claim = self.audit.claim_job(self.workspace, self.period, owner='ZCode', now=self.first, center=self.center)
        record = claim['complete_args']['result']
        for options in ({'workspaces': []},
                        {'fix': [{'item': '调高了阈值', 'run_id': '', 'evidence': []}]},
                        {'title': '# 预览稿'}):
            done = self.audit.complete_job(self.workspace, self.period, self.artifacts(record, **options),
                                           token=claim['token'], now=self.first, center=self.center)
            self.assertEqual((done['status'], done['reason']), ('blocked', 'invalid_evidence_or_result'))
        self.assertFalse((self.reports / '2026-11-27-自检凭据.json').exists())

    def test_audit_modified_report_blocks_later_checks(self):
        self.sample()
        done = self.finish_first()
        Path(done['report_path']).write_text('# 被修改的测试回读报告', encoding='utf-8')
        later = self.audit.check(self.workspace, now='2026-12-04T14:31:00+08:00', center=self.center)
        self.assertEqual(later['status'], 'blocked')
        self.assertFalse((self.reports / 'audit-2026-12-04.json').exists())

    def test_audit_and_weekly_claims_do_not_block_each_other(self):
        self.sample()
        control = self.audit.control
        token = control.claim([self.center / 'output/每周总报'], 'ZCode', 'fixture weekly claim', state=self.state)['token']
        self.assertEqual(self.audit.check(self.workspace, owner='DSH', now=self.first,
                                          center=self.center)['status'], 'needs_agent')
        control.release(token, state=self.state)
        audit_token = self.audit.claim_job(self.workspace, self.period, owner='DSH', now=self.first,
                                           center=self.center)['token']
        self.addCleanup(control.release, audit_token, state=self.state)
        self.assertEqual(w.weekly_report.check(self.workspace, owner='DSH', now=self.first,
                                               center=self.center)['status'], 'needs_agent')

    def test_audit_cli_wires_check_claim_and_complete(self):
        record = self.workspace / 'result.json'
        record.write_text('{}', encoding='utf-8')
        calls = []

        def named(name, status):
            def run(*args, **kwargs):
                calls.append((name, args, kwargs))
                return {'status': status}
            return run

        with patch.object(w, 'workspace_root', return_value=self.workspace), \
                patch.object(w.friday_audit, 'check', side_effect=named('check', 'needs_agent')), \
                patch.object(w.friday_audit, 'claim_job', side_effect=named('claim_job', 'claimed')), \
                patch.object(w.friday_audit, 'complete_job', side_effect=named('complete_job', 'blocked')):
            codes = [self.cli('audit-check', '--owner', 'ZCode')[0],
                     self.cli('audit-claim', '--owner', 'ZCode', '--period', self.period)[0],
                     self.cli('audit-complete', '--period', self.period, '--token', 'tok', '--result', str(record))[0]]
        self.assertEqual(codes, [0, 0, 2])
        self.assertEqual([call[1] for call in calls],
                         [(self.workspace,), (self.workspace, self.period), (self.workspace, self.period, {})])
        self.assertEqual(calls[0][2]['trigger'], 'manual')
        self.assertEqual(calls[2][2]['token'], 'tok')

    def test_audit_review_binding_is_required(self):
        self.sample()
        claim = self.audit.claim_job(self.workspace, self.period, owner='ZCode', now=self.first, center=self.center)
        record = self.artifacts(claim['complete_args']['result'])
        path = Path(record['review_ref'])
        good = json.loads(path.read_text(encoding='utf-8'))
        for broken in (dict(good, report_sha256='0' * 64), dict(good, coverage_sha256='0' * 64),
                       dict(good, verdict='fail'), dict(good, review_mode='independent')):
            self.write(path, broken)
            done = self.audit.complete_job(self.workspace, self.period, record, token=claim['token'],
                                           now=self.first, center=self.center)
            self.assertEqual((done['status'], done['reason']), ('blocked', 'invalid_evidence_or_result'))
        self.assertFalse((self.reports / '2026-11-27-自检凭据.json').exists())
        self.write(path, good)
        done = self.audit.complete_job(self.workspace, self.period, record, token=claim['token'],
                                       now=self.first, center=self.center)
        self.assertEqual(done['status'], 'complete')

    def test_audit_rejects_foreign_token_and_placeholder_run_id(self):
        self.sample()
        claim = self.audit.claim_job(self.workspace, self.period, owner='ZCode', now=self.first, center=self.center)
        record = self.artifacts(claim['complete_args']['result'])
        wrong = self.audit.complete_job(self.workspace, self.period, record, token='not-the-token',
                                        now=self.first, center=self.center)
        self.assertEqual((wrong['status'], wrong['reason']), ('blocked', 'invalid_claim'))
        record = self.artifacts(claim['complete_args']['result'], fix={
            'item': '调高了阈值', 'run_id': '待补', 'evidence': ['某证据']})
        done = self.audit.complete_job(self.workspace, self.period, record, token=claim['token'],
                                       now=self.first, center=self.center)
        self.assertEqual((done['status'], done['reason']), ('blocked', 'invalid_evidence_or_result'))
        self.audit.control.release(claim['token'], state=self.state)

    def test_audit_registry_change_does_not_block_history(self):
        self.sample()
        done = self.finish_first()
        self.write(self.center / 'development/governance-workspaces.json',
                   {'workspaces': [{'path': str(self.workspace)}, {'path': str(self.center / 'new-area')}],
                    'excluded': []})
        later = self.audit.check(self.workspace, owner='DSH', now='2026-12-04T14:31:00+08:00', center=self.center)
        self.assertEqual((later['status'], later['period_start']), ('needs_agent', done['period_end']))
        again = self.audit.check(self.workspace, now='2026-11-27T15:00:00+08:00', center=self.center)
        self.assertEqual(again['status'], 'complete')
        Path(done['coverage_path']).write_text('{}', encoding='utf-8')
        self.assertEqual(self.audit.check(self.workspace, now='2026-11-27T15:00:00+08:00',
                                          center=self.center)['status'], 'blocked')

    def test_audit_unregistered_and_excluded_workspaces_create_nothing(self):
        other = self.center / 'other-workspace'
        other.mkdir()
        result = self.audit.check(other, owner='DSH', now=self.first, center=self.center)
        self.assertEqual((result['status'], result['needs_agent']), ('not_enabled', False))
        self.write(self.center / 'development/governance-workspaces.json',
                   {'workspaces': [], 'excluded': [{'path': str(other)}]})
        result = self.audit.check(other, owner='DSH', now=self.first, center=self.center)
        self.assertEqual((result['status'], result['needs_agent']), ('excluded', False))
        self.assertFalse(self.reports.exists())

    def test_audit_reports_in_progress_while_another_owner_holds_the_folder(self):
        self.sample()
        token = self.audit.control.claim([self.reports], 'DSH', 'fixture audit claim', state=self.state)['token']
        self.addCleanup(self.audit.control.release, token, state=self.state)
        result = self.audit.check(self.workspace, owner='ZCode', now=self.first, center=self.center)
        self.assertEqual((result['status'], result['owner'], result['needs_agent']),
                         ('in_progress', 'DSH', False))
        self.assertFalse((self.reports / f'{self.period}.json').exists())

    def test_audit_accepts_naive_utc_offset_and_datetime_clocks(self):
        self.sample()
        for clock in ('2026-11-27T14:31:00', '2026-11-27T06:31:00+00:00',
                      dt.datetime(2026, 11, 27, 14, 31)):
            result = self.audit.check(self.workspace, owner='DSH', now=clock, center=self.center, enqueue=False)
            self.assertEqual((result['status'], result['period_id']), ('needs_agent', self.period))
        self.assertFalse(self.reports.exists())


if __name__=='__main__':unittest.main()
