"""三端共用阶段调度与证据台账。当前工具执行角色，不伪造模型调用。"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import uuid

from workspace_control import workspace_root, save
import government_controls as government
import oversight
import project_validation as validation
import workspace_governance
import weekly_report
import friday_audit

BASE=Path(__file__).resolve().parent
STAGES=('requirement-analyst','retrieval-auditor','solution-architect','experience-designer',
        'implementer','regression-tester','independent-reviewer','release-keeper')


def now():return dt.datetime.now().astimezone().isoformat()


def weekly_followup(run, trigger):
    return weekly_report.check(run['workspace'], owner=run.get('owner'),
                               trigger=trigger, center=BASE.parent)


def audit_followup(run, trigger):
    return friday_audit.check(run['workspace'], owner=run.get('owner'),
                              trigger=trigger, center=BASE.parent)


def folder(workspace,run_id):
    if not run_id or any(c not in '0123456789abcdef-' for c in run_id):raise ValueError('无效执行编号')
    return workspace_root(workspace)/'.workspace-memory/workflow'/run_id


def start(workspace,task,owner,ui=False,project=None,*,intake_ref=None,finding_id=None,direction=None):
    if not task.strip() or owner not in ('Codex','ZCode','DSH','Antigravity'):raise ValueError('任务或工具名称无效')
    root=workspace_root(workspace); run_id=uuid.uuid4().hex
    active=government.enabled(root)
    if direction is not None and finding_id is None:
        raise ValueError('用户直办指示必须关联监督发现编号')
    linked = intake_ref is not None or finding_id is not None
    if linked and not active:
        raise ValueError('本区未接入个人官制，不能写入受管交付或监督案卷')
    external=not root.is_relative_to(BASE.parent)
    if project is None and external and not active:
        raise ValueError('其他工作区开发需用--project指定被测项目，不能默认套知识库验收')
    run={'schema':2,'id':run_id,'workspace':str(root),'task':task,'owner':owner,'started_at':now(),
         'execution_mode':'current_tool','project':validation.unbound(root) if external and project is None else validation.bind(root,project),
         'government':government.skeleton() if active else None,
         'government_profile':'enabled' if active else 'not_enabled',
         'stages':{role:{'status':'pending'} for role in STAGES}}
    if not ui:run['stages']['experience-designer']={'status':'not_applicable','reason':'本任务未请求产品界面变化；架构阶段仍须评估是否涉及界面。'}
    if linked:
        run = oversight.save_run(root, run, intake_ref=intake_ref, finding_id=finding_id, direction=direction)
    else:
        save(folder(root,run_id)/'run.json',run)
    run['weekly_report'] = weekly_followup(run, 'start')
    run['friday_audit'] = audit_followup(run, 'start')
    return run


def load(workspace,run_id):return json.loads((folder(workspace,run_id)/'run.json').read_text(encoding='utf-8'))


def next_stage(run):
    for role in STAGES:
        if run['stages'][role]['status'] not in ('passed','not_applicable'):return role
    return None


def dispatch(run, *, weekly=None, audit=None):
    if weekly is None:
        weekly = weekly_followup(run, 'workflow')
    if audit is None:
        audit = audit_followup(run, 'workflow')
    role=next_stage(run)
    gov=run.get('government')
    intake_ref = run.get('intake_ref')
    if role is None:
        status='completed'
        if gov and gov.get('state')!='ready':status='governance_blocked'
        elif gov and (gov.get('post_release_sample',{}).get('verdict')!='pass' or
                    any(c['state']!='closed' for c in gov.get('cases',[]))):
            status='awaiting_post_review'
        result = {'run_id':run['id'],'status':status,'stage':None,'weekly_report':weekly,'friday_audit':audit}
        if intake_ref is not None:
            result['delivery_check'] = oversight.delivery_check(run['workspace'], intake_ref)
            if status == 'completed' and result['delivery_check']['status'] != 'ready':
                result['status'] = 'delivery_blocked'
        return result
    result={'run_id':run['id'],'stage':role,'status':run['stages'][role]['status'],
            'task':run['task'],'workspace':run['workspace'],'execution_mode':'current_tool',
            'role_instructions':(BASE/'agents'/f'{role}.md').read_text(encoding='utf-8'),
            'required_result':{'summary':'实际完成内容','actor':'实际执行者','status':'passed或blocked',
                               'evidence':['本工作区实际证据文件'],'review_mode':'复核阶段填same_tool或independent'},
            'project':run.get('project',validation.bind(run['workspace'])),
            'government_state':gov.get('state') if gov else run.get('government_profile','legacy_needs_review'),
            'weekly_report':weekly, 'friday_audit':audit,
            'notice':('当前工具实际执行；本命令不调用模型。新任务实现前须govern登记范围与有效授权；旧任务缺记录不倒填。'
                      if gov else '当前工具实际执行；未接入个人官制的工作区按本区现行流程，不要求govern。')}
    if gov:result['workspace_governance']=workspace_governance.rules(run['workspace'])
    if intake_ref is not None:
        result['intake_ref'] = intake_ref
    if run.get('oversight_finding') is not None:
        result['oversight_finding'] = run['oversight_finding']
    if role=='regression-tester':result['required_result']['quality_report']='当前版本真实离线或live验收JSON路径'
    if role=='release-keeper':result['required_result']['release_report']='当前版本全部必需项通过的live验收JSON路径'
    return result


def evidence(root,paths):
    return [validation.proof(root,value) for value in paths]


def local_record(root, path):
    source = validation.proof(root, path)
    record = json.loads(Path(source['path']).read_text(encoding='utf-8'))
    if not isinstance(record, dict):
        raise ValueError('本区记录必须为JSON对象')
    return record


def checked_report(root,value,live=False,project=None):
    return validation.checked(root,value,project,live)


def complete(workspace,run_id,role,result):
    run=load(workspace,run_id); root=Path(run['workspace'])
    if role!=next_stage(run):raise ValueError('不能跳过前置阶段或覆盖已完成阶段')
    if result.get('status') not in ('passed','blocked') or not str(result.get('summary','')).strip() or not result.get('actor'):
        raise ValueError('结果缺少真实状态、摘要或执行者')
    proof=evidence(root,result.get('evidence',[]))
    if result['status']=='passed' and not proof:raise ValueError('阶段通过必须提供实际证据文件')
    if not result.get('executor'):
        result=dict(result,executor={'tool':result['actor'] if result['actor'] in government.TOOLS else run['owner'],
                                    'session_id':'unknown','identity_status':'not_captured'})
    government.identity(root,result)
    if role=='implementer' and result['status']=='passed' and run.get('oversight_finding') is not None:
        oversight.require_assigned_repair(root, run, result)
    if role in STAGES[4:] and result['status']=='passed':government.require_ready(run)
    project=run.get('project',validation.bind(root))
    if role=='independent-reviewer':
        government.check_review(root,result,run['stages']['implementer'])
    if role in ('independent-reviewer','release-keeper') and result['status']=='passed':
        tested=run['stages']['regression-tester'].get('validation_revision')
        if tested!=validation.current(project)['validation_revision']:
            raise ValueError('测试后代码或验证规则已变化，必须重新回归，不能沿用旧结果')
    if role=='release-keeper' and result['status']=='passed':
        checked_report(root,result.get('release_report'),live=True,project=project)
    if role=='regression-tester' and result['status']=='passed':
        report=checked_report(root,result.get('quality_report'),project=project)
        result=dict(result,validation_revision=report['validation_revision'],project_revision=report['revision'])
    run['stages'][role]=dict(result,at=now(),evidence=proof)
    save(folder(root,run_id)/'run.json',run)
    return dispatch(run)


def govern(workspace,run_id,data):
    run=load(workspace,run_id)
    if not government.enabled(run['workspace']):
        raise ValueError('本区未明确接入官制；先按本区原规则工作，不自动写入个人体系')
    if any(run['stages'][r]['status']!='pending' for r in STAGES[4:]):
        raise ValueError('执行已经开始；修改票拟范围前先reopen implementer，不能静默沿用后续验收')
    config=data.get('project') if isinstance(data,dict) else None
    if config is not None:run['project']=validation.bind(run['workspace'],config)
    elif 'project' not in run:
        if not Path(run['workspace']).is_relative_to(BASE.parent):
            raise ValueError('旧任务需在票拟record的project字段显式绑定被测项目')
        run['project']=validation.bind(run['workspace'])
    run['government']=government.plan_record(Path(run['workspace']),run.get('government'),data,run_id)
    run['schema']=2
    save(folder(workspace,run_id)/'run.json',run)
    return dispatch(run)


def bind_project(workspace,run_id,config):
    run=load(workspace,run_id)
    if any(run['stages'][role]['status']!='pending' for role in STAGES[5:]):
        raise ValueError('回归已经登记；先reopen regression-tester再更换项目绑定')
    project=validation.bind(run['workspace'],config)
    run.setdefault('project_history',[]).append({'at':now(),'previous':run.get('project'),
                                               'project':project,'reason':'显式绑定本区验收对象'})
    run['project']=project
    save(folder(workspace,run_id)/'run.json',run)
    return dispatch(run)


def governance_event(workspace,run_id,kind,data):
    run=load(workspace,run_id);root=Path(run['workspace'])
    gov=run.get('government')
    if not gov:raise ValueError('先govern关联真实治理记录；不能把旧任务自动认定已核')
    if kind=='veto':
        if not str(data.get('reason','')).strip() or not data.get('evidence'):
            raise ValueError('封驳须有理由与本区证据')
        snapshots = evidence(root,data['evidence'])
        snapshots.append(government.veto_authority(root, data, gov.get('review')))
        gov['state']='vetoed'
        gov.setdefault('events',[]).append(dict(data,type='veto',at=now(),evidence_snapshot=snapshots))
    elif kind=='case':gov=government.record_case(root,gov,data)
    else:
        if next_stage(run) is not None:raise ValueError('仅在实际发布阶段通过后登记发布后抽验')
        government.check_review(root,data,run['stages']['implementer'])
        gov=government.post_review(root,gov,data)
    run['government']=gov;save(folder(workspace,run_id)/'run.json',run)
    return dispatch(run)


def reopen(workspace,run_id,role,reason):
    if not reason.strip():raise ValueError('退回必须说明实际原因')
    run=load(workspace,run_id);index=STAGES.index(role)
    run.setdefault('history',[]).append({'at':now(),'reason':reason,'from_stage':role,'stages':run['stages']})
    run['stages']={k:(dict(status='pending') if STAGES.index(k)>=index else v) for k,v in run['stages'].items()}
    if run.get('government'):run['government'].pop('post_release_sample',None)
    save(folder(workspace,run_id)/'run.json',run)
    return dispatch(run)


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('start');p.add_argument('--workspace',required=True);p.add_argument('--task',required=True);p.add_argument('--owner',choices=('Codex','ZCode','DSH','Antigravity'),required=True);p.add_argument('--ui',action='store_true');p.add_argument('--project',help='本区项目绑定JSON；已接入个人区可先省略，回归前须显式绑定')
    p.add_argument('--intake', help='独立登记的正式交付编号')
    p.add_argument('--finding', help='大理寺已核实的监督发现编号')
    p.add_argument('--direction', help='需回避时的本区用户直办指示JSON')
    oversight_commands = ('intake', 'delivery-check', 'oversight-report', 'oversight-verify', 'oversight-close')
    for command in oversight_commands:
        p = sub.add_parser(command)
        p.add_argument('--workspace', required=True)
        if command == 'delivery-check':
            p.add_argument('--intake', required=True)
        else:
            p.add_argument('--record', required=True, help='本区原始记录JSON')
        if command in ('oversight-verify', 'oversight-close'):
            p.add_argument('--finding', required=True)
    for command in ('weekly-check', 'weekly-claim', 'weekly-complete'):
        p = sub.add_parser(command)
        p.add_argument('--workspace', required=True)
        if command in ('weekly-check', 'weekly-claim'):
            p.add_argument('--owner', choices=government.TOOLS, required=command == 'weekly-claim')
        if command != 'weekly-check':
            p.add_argument('--period', required=True)
        if command == 'weekly-complete':
            p.add_argument('--token', required=True)
            p.add_argument('--result', required=True)
    for command in ('audit-check', 'audit-claim', 'audit-complete'):
        p = sub.add_parser(command)
        p.add_argument('--workspace', required=True)
        if command in ('audit-check', 'audit-claim'):
            p.add_argument('--owner', choices=government.TOOLS, required=command == 'audit-claim')
        if command != 'audit-check':
            p.add_argument('--period', required=True)
        if command == 'audit-complete':
            p.add_argument('--token', required=True)
            p.add_argument('--result', required=True)
    for command in ('next','status','complete','reopen','govern','veto','case','post-review','bind-project'):
        p=sub.add_parser(command);p.add_argument('--workspace',required=True);p.add_argument('--run',required=True)
        if command=='complete':p.add_argument('--stage',choices=STAGES,required=True);p.add_argument('--result',required=True)
        if command=='reopen':p.add_argument('--stage',choices=STAGES,required=True);p.add_argument('--reason',required=True)
        if command in ('govern','veto','case','post-review'):p.add_argument('--record',required=True)
        if command=='bind-project':p.add_argument('--project',required=True)
    args=parser.parse_args()
    try:
        if args.command=='start':
            root = workspace_root(args.workspace)
            project = local_record(root, args.project) if args.project else None
            direction = local_record(root, args.direction) if args.direction else None
            run = start(root, args.task, args.owner, args.ui, project, intake_ref=args.intake,
                        finding_id=args.finding, direction=direction)
            result = dispatch(run, weekly=run['weekly_report'], audit=run['friday_audit'])
        elif args.command in oversight_commands:
            root = workspace_root(args.workspace)
            if not government.enabled(root):
                raise ValueError('本区未接入个人官制，监督与交付检查仅适用于已接入工作区')
            if args.command == 'delivery-check':
                result = oversight.delivery_check(root, args.intake)
            else:
                record = local_record(root, args.record)
                if args.command == 'intake':
                    result = oversight.intake(root, record)
                elif args.command == 'oversight-report':
                    result = oversight.report(root, record)
                elif args.command == 'oversight-verify':
                    result = oversight.verify(root, args.finding, record)
                else:
                    result = oversight.close(root, args.finding, record)
        elif args.command == 'weekly-check':
            result = weekly_report.check(workspace_root(args.workspace), owner=args.owner,
                                         trigger='manual', center=BASE.parent)
        elif args.command == 'weekly-claim':
            result = weekly_report.claim_job(workspace_root(args.workspace), args.period,
                                             owner=args.owner, center=BASE.parent)
        elif args.command == 'weekly-complete':
            root = workspace_root(args.workspace)
            record = Path(args.result).resolve()
            # The assigned reporter can work from another authorized workspace.
            if not any(record.is_relative_to(parent) for parent in (root, BASE.parent)):
                raise ValueError('周报结果记录必须位于实际工作区或共享报告所属区')
            result = weekly_report.complete_job(root, args.period,
                json.loads(record.read_text(encoding='utf-8')), token=args.token, center=BASE.parent)
        elif args.command=='audit-check':
            result = friday_audit.check(workspace_root(args.workspace), owner=args.owner,
                                        trigger='manual', center=BASE.parent)
        elif args.command=='audit-claim':
            result = friday_audit.claim_job(workspace_root(args.workspace), args.period,
                                            owner=args.owner, center=BASE.parent)
        elif args.command=='audit-complete':
            root = workspace_root(args.workspace)
            record = Path(args.result).resolve()
            if not any(record.is_relative_to(parent) for parent in (root, BASE.parent)):
                raise ValueError('自检回读结果记录必须位于实际工作区或共享报告所属区')
            result = friday_audit.complete_job(root, args.period,
                json.loads(record.read_text(encoding='utf-8')), token=args.token, center=BASE.parent)
        elif args.command=='complete':result=complete(args.workspace,args.run,args.stage,json.loads(Path(args.result).read_text(encoding='utf-8')))
        elif args.command=='reopen':result=reopen(args.workspace,args.run,args.stage,args.reason)
        elif args.command in ('govern','veto','case','post-review'):
            data=json.loads(Path(validation.proof(workspace_root(args.workspace),args.record)['path']).read_text(encoding='utf-8'))
            result=govern(args.workspace,args.run,data) if args.command=='govern' else governance_event(args.workspace,args.run,args.command,data)
        elif args.command=='bind-project':
            config=json.loads(Path(validation.proof(workspace_root(args.workspace),args.project)['path']).read_text(encoding='utf-8'))
            result=bind_project(args.workspace,args.run,config)
        else:
            run=load(args.workspace,args.run);result=run if args.command=='status' else dispatch(run)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if args.command == 'delivery-check' and result.get('status') != 'ready':
            return 2
        if args.command in ('weekly-complete', 'audit-complete') and result.get('status') not in ('complete', 'delivery_pending'):
            return 2
        return 0
    except (OSError,ValueError,KeyError) as exc:print(str(exc),file=sys.stderr);return 2


if __name__=='__main__':sys.exit(main())
