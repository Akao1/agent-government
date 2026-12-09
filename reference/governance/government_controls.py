"""官制的最小可核对记录；不授予系统权限，不声称认证平台身份。"""
import copy
import datetime as dt
import json
from pathlib import Path

from project_validation import proof
import workspace_governance

TOOLS = ('Codex', 'ZCode', 'DSH', 'Antigravity')
DEPARTMENTS = ('吏部', '户部', '礼部', '兵部', '刑部', '工部')
ACTIONS = {'read', 'write', 'rule_change', 'archive', 'external_send', 'publish', 'pay', 'resource_open'}
CRITICAL = ACTIONS - {'read', 'write'}
HOME = Path(__file__).resolve().parent.parent


def enabled(workspace):
    """共用接入策略或本区明确接入依据；公司排除优先，不授予写入权限。"""
    root=Path(workspace).resolve()
    profile=workspace_governance.profile(root)
    if profile['status']=='policy_error':raise ValueError('官制接入策略待核，停止按未接入降级：'+profile['error'])
    if profile['status']=='excluded':return False
    if profile['status']=='enabled':return True
    if root.is_relative_to(HOME.resolve()):return True
    marker=root/'.workspace-memory/governance/enabled.json'
    if not marker.is_file():return False
    try:
        data=json.loads(marker.read_text(encoding='utf-8'))
        if not (data.get('enabled') is True and data.get('source')=='user_message'
                and str(data.get('quote','')).strip() and data.get('evidence')):return False
        for value in data['evidence']:proof(root,value)
        return True
    except (OSError,ValueError,TypeError,AttributeError):return False


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def identity(root, result, required=False):
    value = result.get('executor')
    if not value:
        if required:
            raise ValueError('独立复核必须记录实际executor及身份出处，actor/官名不能充当身份')
        return None
    if (not isinstance(value,dict) or value.get('tool') not in TOOLS or
            not isinstance(value.get('session_id'),str) or not value['session_id'].strip()):
        raise ValueError('executor需规范工具名与真实会话ID')
    if required:
        if value['session_id'].casefold() in ('unknown', '未知', 'same_tool'):
            raise ValueError('会话身份未知不能标独立')
        source = proof(root, value.get('identity_evidence', '__missing__'))
        evidence = json.loads(Path(source['path']).read_text(encoding='utf-8'))
        if (not isinstance(evidence,dict) or evidence.get('origin') not in ('native_session_export', 'native_subagent_result') or
                any(evidence.get(k) != value[k] for k in ('tool', 'session_id'))):
            raise ValueError('身份出处未绑定实际工具/会话，不能标独立')
    return (value['tool'], value['session_id'])


def check_review(root, reviewer, implementer):
    mode = reviewer.get('review_mode')
    if mode not in ('same_tool', 'independent'):
        raise ValueError('必须明确复核是否独立')
    if mode == 'independent':
        if identity(root, reviewer, True) == identity(root, implementer, True):
            raise ValueError('同一执行实例不能标记为独立复核；换官名不改变身份')
    else:
        identity(root, reviewer)


def veto_authority(root, record, assigned=None):
    if not isinstance(record, dict) or record.get('authority_role') != '门下省':
        raise ValueError('正式封驳仅由门下省登记；察院可举证提请')
    executor = identity(root, record, required=True)
    if assigned and assigned.get('executor', {}).get('identity_evidence'):
        if executor != identity(root, assigned, required=True):
            raise ValueError('封驳执行者与本案已登记的门下省复核会话不一致')
    return proof(root, record['executor']['identity_evidence'])


def skeleton():
    return {'schema': 1, 'required': True, 'state': 'needs_plan', 'cases': [], 'events': []}


def authorization(root, plan):
    auth = plan.get('authorization', {})
    if not isinstance(auth,dict):return False
    if not (auth.get('source') == 'user_message' and str(auth.get('quote', '')).strip()
            and auth.get('approved') is True and not auth.get('revoked')):
        return False
    if auth.get('valid_for') == 'task':
        if not plan.get('task_id') or auth.get('task_id') != plan['task_id']:
            return False
    elif not (auth.get('valid_for') == 'standing' and auth.get('standing_explicit') is True):
        return False
    for value in auth.get('evidence', []):
        proof(root, value)
    if not auth.get('evidence'):
        return False
    scope = auth.get('scope', {})
    if not isinstance(scope,dict):return False
    if Path(scope.get('workspace', '')).resolve() != Path(root).resolve():
        return False
    if not set(plan['actions']).issubset(set(scope.get('actions', []))):
        return False
    allowed = [(Path(root) / x).resolve() for x in scope.get('files', [])]
    if not all(any((Path(root) / f).resolve().is_relative_to(p) for p in allowed) for f in plan['files']):
        return False
    if auth.get('expires_at'):
        expiry = dt.datetime.fromisoformat(auth['expires_at'].replace('Z', '+00:00'))
        if expiry.tzinfo is None or expiry <= dt.datetime.now(dt.timezone.utc):
            return False
    return True


def plan_record(root, previous, data, run_id):
    if not isinstance(data,dict):raise ValueError('票拟记录必须为JSON对象')
    data = copy.deepcopy(data)
    data['task_id'] = run_id
    if not str(data.get('decision', '')).strip() or data.get('level') not in ('密揭', '阁议', '会签'):
        raise ValueError('票拟需决定和分级')
    if data.get('lead_department') not in DEPARTMENTS or any(x not in DEPARTMENTS for x in data.get('cosign_departments', [])):
        raise ValueError('主办/会签必须来自六部')
    if not all(isinstance(data.get(key),list) for key in ('actions','files','votes')):
        raise ValueError('actions/files/votes必须为列表')
    if not data.get('actions') or not set(data['actions']).issubset(ACTIONS) or not data.get('files'):
        raise ValueError('需明确允许动作和文件范围')
    for name in data['files']:
        if not (Path(root) / name).resolve().is_relative_to(Path(root).resolve()):
            raise ValueError('票拟文件不能越出任务工作区')
    if set(data['actions']) & CRITICAL and data['level'] != '会签':
        raise ValueError('规则变更、不可逆、对外或付费动作须标会签并核既有明确授权')
    if not isinstance(data.get('risk_rules'), list):
        raise ValueError('需记录条例比对结果；未触及可明确空列表')
    votes = data.get('votes', [])
    if not votes or data.get('vote_mode') not in ('same_tool', 'independent_sessions'):
        raise ValueError('需如实记录票源与审议模式')
    identities = []
    for vote in votes:
        if not isinstance(vote,dict):raise ValueError('每票必须为JSON对象')
        if not str(vote.get('opinion', '')).strip() or 'dissent' not in vote or not vote.get('evidence'):
            raise ValueError('每票需原意见、分歧字段与实际证据，不得只留合成结论')
        for value in vote['evidence']:
            proof(root, value)
        identities.append(identity(root, vote, data['vote_mode'] == 'independent_sessions'))
    if data['vote_mode'] == 'independent_sessions' and (len(votes) < 3 or len(set(identities)) != len(votes)):
        raise ValueError('独立阁议至少三份互异实际会话票；同会话多视角须标same_tool')
    if data['vote_mode'] == 'independent_sessions':
        input_proof = proof(root, data.get('input_snapshot', '__missing__'))
        if any(vote.get('input_hash') != input_proof['sha256'] or vote.get('peer_votes_visible') is not False
               for vote in votes):
            raise ValueError('盲拟需绑定共同输入快照并记录各票未见其他票；不能以不同官名推定盲拟')
    review = data.get('review', {})
    if not isinstance(review, dict) or review.get('verdict') not in ('pass', 'veto') or not review.get('evidence'):
        raise ValueError('需留下实际封驳/放行记录与证据')
    for value in review['evidence']:
        proof(root, value)
    check_review(root, review, votes[0])
    veto_proof = []
    if review['verdict'] == 'veto':
        if not str(review.get('reason', '')).strip():
            raise ValueError('封驳须有理由与本区证据')
        veto_proof.append(veto_authority(root, review, (previous or {}).get('review')))
        state = 'vetoed'
    elif not authorization(root, data):
        state = 'waiting_authorization'
    else:
        state = 'ready'
    old = previous or skeleton()
    evidence_paths = list(data.get('authorization', {}).get('evidence', [])) + list(review['evidence'])
    for vote in votes:
        evidence_paths.extend(vote['evidence'])
    snapshots = [proof(root, value) for value in evidence_paths] + veto_proof
    return dict(data, schema=1, required=True, state=state,
                evidence_snapshot=snapshots, cases=old.get('cases', []), events=old.get('events', []) + [
                    {'at': now(), 'type': 'plan', 'state': state, 'previous_state': old.get('state'),
                     'previous_plan': {k: v for k, v in old.items() if k not in ('events', 'cases')}}])


def require_ready(run):
    gov = run.get('government')
    if gov and gov.get('required'):
        if gov.get('state') != 'ready' or not authorization(Path(run['workspace']), gov):
            raise ValueError('票拟未放行、被封驳或授权待补/失效；先处理本区治理记录')
        for item in gov.get('evidence_snapshot', []):
            if proof(run['workspace'], item['path'])['sha256'] != item['sha256']:
                raise ValueError('票拟/授权证据已变化，须重核并更新记录')


def record_case(root, gov, data):
    gov = copy.deepcopy(gov)
    if not data.get('id') or data.get('state') not in ('open', 'closed') or not data.get('evidence'):
        raise ValueError('案件需编号、状态和本区证据')
    for value in data['evidence']:
        proof(root, value)
    cases = gov.setdefault('cases', [])
    previous = next((x for x in cases if x['id'] == data['id']), None)
    if data['state'] == 'closed':
        if not previous or previous['state'] != 'open' or not data.get('repair_evidence'):
            raise ValueError('销案需已有未结项及修复/复验实际证据')
        for value in data['repair_evidence']:
            proof(root, value)
        check_review(root, data, data.get('repair_executor', {}))
    gov['cases'] = [x for x in cases if x['id'] != data['id']] + [dict(data, at=now())]
    gov.setdefault('events', []).append({'at': now(), 'type': 'case', 'record': data,
                                       'previous_record': previous})
    return gov


def post_review(root, gov, data):
    if data.get('verdict') not in ('pass', 'fail') or not data.get('evidence') or not str(data.get('item', '')).strip():
        raise ValueError('发布后抽验需实际抽验项、结论与证据')
    snapshots = [proof(root, value) for value in data['evidence']]
    if data.get('review_mode') not in ('same_tool', 'independent'):
        raise ValueError('抽验须如实标记执行模式')
    updated = copy.deepcopy(gov)
    updated['post_release_sample'] = dict(data, at=now(), evidence_snapshot=snapshots)
    updated.setdefault('events', []).append({'at': now(), 'type': 'post_release_sample', 'record': data})
    return updated


def audit_workspace(root):
    """只读本区工作流；无证据为待核，不因没有机器发现就宣布无事。"""
    import oversight

    root = Path(root).resolve()
    findings, legacy, reviewed = [], 0, 0
    for path in sorted((root / '.workspace-memory/workflow').glob('*/run.json')):
        try:
            run = json.loads(path.read_text(encoding='utf-8'))
            gov = run.get('government')
            if not gov:
                legacy += 1
                continue
            reviewed += 1
            if gov.get('state') != 'ready':
                findings.append({'run': run['id'], 'department': '吏部', 'issue': gov.get('state', 'unknown')})
            else:
                try:require_ready(run)
                except (OSError,ValueError,KeyError,TypeError) as exc:
                    findings.append({'run': run['id'], 'department': '吏部', 'issue': str(exc)})
            for case in gov.get('cases', []):
                if case['state'] != 'closed':
                    findings.append({'run': run['id'], 'department': '刑部', 'issue': '未销案', 'case': case['id']})
            for stage, result in run.get('stages', {}).items():
                for item in result.get('evidence', []):
                    if proof(root, item['path'])['sha256'] != item.get('sha256'):
                        findings.append({'run': run['id'], 'department': '刑部', 'issue': '阶段证据已变化', 'stage': stage})
            release = run.get('stages', {}).get('release-keeper', {})
            if release.get('status') == 'passed' and gov.get('post_release_sample', {}).get('verdict') != 'pass':
                findings.append({'run': run['id'], 'department': '工部', 'issue': '发布后抽验待做'})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            findings.append({'run_file': str(path), 'department': '刑部', 'issue': str(exc)})
    oversight_report = oversight.audit(root)
    findings.extend(oversight_report['findings'])
    return {'at': now(), 'workspace': str(root), 'status': 'needs_review' if findings or legacy else 'not_checked',
            'checked_runs': reviewed, 'legacy_without_governance': legacy, 'findings': findings,
            'oversight': oversight_report,
            'departments': [{'department': dep, 'status': 'findings' if any(x['department'] == dep for x in findings)
                             else 'not_checked', 'note': '机器结构检查不替代六部原文/语义巡按'} for dep in DEPARTMENTS]}
