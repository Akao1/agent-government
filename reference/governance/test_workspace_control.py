import json
from pathlib import Path
import tempfile
import unittest
import workspace_control as w


class WorkspaceControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.a, self.b = self.base/'A', self.base/'B'
        self.a.mkdir(); self.b.mkdir()
        self.global_rule = self.base/'global'/'AGENTS.md'
        self.global_rule.parent.mkdir()
        self.global_rule.write_text('用户原有全局规则\n', encoding='utf-8')
        self.cfg = {'workspaces': [{'path': str(p), 'name': p.name} for p in (self.a,self.b)],
                    'global_rules': [str(self.global_rule)], 'memory_root': str(self.base/'navigation')}

    def test_local_apply_preserves_other_workspace_and_plan_has_no_project_text(self):
        private = '乙工作区的私人项目原文'
        (self.b/'AGENTS.md').write_text(private,encoding='utf-8')
        w.prepare(self.base,self.cfg)
        plan=(self.base/'.coordination/deployment/plan.json').read_text(encoding='utf-8')
        self.assertNotIn(private,plan)
        self.assertEqual(list((self.base/'.coordination/deployment').glob('*.txt')),[])
        result=w.apply_plan(self.base,self.cfg,local_only=True,local_root=self.a)
        self.assertFalse(result['complete'])
        self.assertTrue((self.a/'MEMORY.md').exists())
        self.assertEqual((self.b/'AGENTS.md').read_text(encoding='utf-8'),private)
        self.assertFalse((self.b/'MEMORY.md').exists())

    def test_changed_file_rejects_whole_plan(self):
        w.prepare(self.base,self.cfg)
        (self.b/'AGENTS.md').write_text('另一工具刚更新',encoding='utf-8')
        with self.assertRaises(RuntimeError):w.apply_plan(self.base,self.cfg)
        self.assertFalse((self.a/'MEMORY.md').exists())

    def test_apply_is_idempotent_and_backups_stay_with_owner(self):
        (self.a/'AGENTS.md').write_text('甲原有规则',encoding='utf-8')
        w.prepare(self.base,self.cfg)
        first=w.apply_plan(self.base,self.cfg)
        self.assertTrue(first['complete'])
        self.assertEqual((self.a/'AGENTS.md').read_text(encoding='utf-8').count(w.MARKER),1)
        self.assertTrue(any(Path(p).is_relative_to(self.a) for p in first['backups']))
        again=w.prepare(self.base,self.cfg)
        self.assertEqual(again['changes'],[])

    def test_navigation_contains_paths_without_project_status(self):
        (self.a/'PROGRESS.md').write_text('甲机密合同已签约900万元',encoding='utf-8')
        texts=w.prepare(self.base,self.cfg,render_only=True)
        nav=texts[w.key(Path(self.cfg['memory_root'])/'PROGRESS.md')].decode('utf-8')
        self.assertIn(str(self.a/'MEMORY.md'),nav)
        self.assertNotIn('900万元',nav)

    def test_exclusive_claim_does_not_release_other_owner(self):
        state=self.a/'.workspace-memory'
        hold=w.claim([self.a/'MEMORY.md'],'Codex','任务',state=state)
        with self.assertRaises(RuntimeError):w.claim([self.a/'MEMORY.md'],'DSH','任务',state=state)
        self.assertEqual(w.release('wrong',state=state),0)
        self.assertEqual(w.release(hold['token'],state=state),1)

    def test_queue_sync_is_local_and_deduplicated(self):
        a=w.queue('memory','2026-10-20：甲区已确认事实',self.a,self.cfg)
        b=w.queue('memory','2026-10-20：甲区已确认事实',self.a,self.cfg)
        self.assertEqual(a['id'],b['id'])
        self.assertEqual(w.sync(self.a,self.cfg)[0]['status'],'synced')
        self.assertEqual(w.sync(self.a,self.cfg),[])
        self.assertEqual((self.a/'MEMORY.md').read_text(encoding='utf-8').count('甲区已确认事实'),1)
        self.assertFalse((self.b/'MEMORY.md').exists())
        self.assertFalse((Path(self.cfg['memory_root'])/'preferences.md').exists())

    def test_forged_cross_workspace_queue_rejected(self):
        item=w.queue('memory','本区记录',self.a,self.cfg)
        p=self.a/'.workspace-memory/pending'/(item['id']+'.json')
        item['workspace']=str(self.b);w.save(p,item)
        self.assertEqual(w.sync(self.a,self.cfg)[0]['status'],'pending')
        self.assertFalse((self.a/'MEMORY.md').exists())
        self.assertFalse((self.b/'MEMORY.md').exists())

    def test_child_path_resolves_to_owner_and_unregistered_is_rejected(self):
        self.assertEqual(w.workspace_root(self.a/'nested',self.cfg),self.a)
        with self.assertRaises(ValueError):w.workspace_root(self.base/'elsewhere',self.cfg)


if __name__=='__main__':unittest.main(verbosity=2)
