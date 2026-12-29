"""本区受理与监察案卷。官署是流程职责，实际身份须有独立出处。"""
import json
from pathlib import Path
import re

import government_controls as government
import project_validation as validation
from workspace_control import lock_registry, save, sha


RECORD_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _within(root, path):
    path = Path(path).resolve()
    if not path.is_relative_to(root):
        raise ValueError('受理、监察案卷及流转记录必须留在本区')
    return path


def _office(workspace, *, write=False):
    root = Path(workspace).resolve()
    if not government.enabled(root):
        raise ValueError('本工作区未接入个人官制')
    folder = _within(root, root / '.workspace-memory/governance/oversight')
    if write:
        folder.mkdir(parents=True, exist_ok=True)
        _within(root, folder / '.registry.lock')
    return root, folder


def _record_path(root, folder, kind, identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,95}', identifier):
        raise ValueError('编号应为小写字母、数字及连字符，首位为字母或数字')
    return _within(root, folder / f'{kind}-{identifier}.json')


def _object(data):
    if not isinstance(data, dict):
        raise ValueError('记录必须为 JSON 对象')
    return data


def _read(path):
    return _object(json.loads(path.read_text(encoding='utf-8')))


def _required_text(data, name):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'记录必须明确填写 {name}')
    return value.strip()


def _evidence(root, paths):
    if not isinstance(paths, list) or not paths:
        raise ValueError('需提供本区实际证据文件列表')
    items = (validation.proof(root, path) for path in paths)
    return sorted({item['path']: item for item in items}.values(), key=lambda item: item['path'])


def _check_evidence(root, items):
    if not items or any(validation.proof(root, item['path']) != item for item in items):
        raise ValueError('记录所绑定的证据缺失或已变化，须重新核对')


def _executor(root, value):
    tool, session = government.identity(root, {'executor': value}, required=True)
    evidence = validation.proof(root, value['identity_evidence'])
    return {'tool': tool, 'session_id': session, 'identity_evidence': evidence['path'],
            'identity_snapshot': evidence}


def _identity(root, value):
    if _executor(root, value) != value:
        raise ValueError('身份出处已变化，须重新核对')
    return value['tool'], value['session_id']


def _user_record(root, data):
    data = _object(data)
    if data.get('source') != 'user_message' or data.get('approved') is not True or data.get('revoked'):
        raise ValueError('需记录适用于本事项的用户明确授权及出处')
    return {'source': 'user_message', 'approved': True, 'quote': _required_text(data, 'quote'),
            'evidence': _evidence(root, data.get('evidence'))}


def intake(workspace, data):
    """登记稳定受理编号。待分类记录可补证一次，正式及例外记录保持原样。"""
    data = _object(data)
    root, folder = _office(workspace, write=True)
    path = _record_path(root, folder, 'intake', data.get('id'))
    route = data.get('route')
    if route not in ('formal', 'quick', 'pending'):
        raise ValueError('受理路线应为 formal、quick 或 pending；直接对话无需登记')
    entry = {'id': data['id'], 'task': _required_text(data, 'task'), 'route': route,
             'basis': _required_text(data, 'basis'), 'evidence': _evidence(root, data.get('evidence'))}
    if route == 'quick':
        entry['authorization'] = _user_record(root, data.get('authorization'))
    with lock_registry(folder):
        if path.exists():
            prior = _read(path)
            if all(prior.get(key) == value for key, value in entry.items()):
                return prior
            if prior['task'] != entry['task'] or prior['route'] != 'pending' or route == 'pending':
                raise ValueError('受理编号已存在，不可改写原任务或已定路线')
            entry['initial_intake'] = prior
        entry['recorded_at'] = government.now()
        save(path, entry)
    return entry


def _run_path(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[0-9a-f][0-9a-f-]{0,95}', run_id):
        raise ValueError('无效流转编号')
    return _within(root, root / '.workspace-memory/workflow' / run_id / 'run.json')


def _linked(root, field, identifier):
    folder = _within(root, root / '.workspace-memory/workflow')
    matches = []
    for path in sorted(folder.glob('*/run.json')):
        run = _read(_within(root, path))
        if run.get(field) == identifier:
            if Path(run['workspace']).resolve() != root or _run_path(root, run['id']) != path:
                raise ValueError('流转与记录中的工作区或编号不一致')
            matches.append(run)
    if len(matches) > 1:
        raise ValueError('同一受理或案卷存在多个绑定流转，须核对')
    return matches[0] if matches else None


def _load_intake(root, folder, identifier):
    path = _record_path(root, folder, 'intake', identifier)
    entry = _read(path)
    if entry['id'] != identifier:
        raise ValueError('受理编号与记录不符')
    _check_evidence(root, entry['evidence'])
    if entry['route'] == 'quick':
        auth = entry['authorization']
        if auth['source'] != 'user_message' or auth['approved'] is not True or not auth['quote'].strip():
            raise ValueError('简办缺少明确授权')
        _check_evidence(root, auth['evidence'])
    return path, entry


def _completed(root, run):
    from workflow_runner import STAGES

    gov = run.get('government') or {}
    if (gov.get('required') is not True or gov.get('state') != 'ready'
            or gov.get('task_id') != run['id']):
        raise ValueError('关联流转票拟或授权尚未放行')
    government.require_ready(run)
    for name in STAGES:
        stage = run['stages'][name]
        if (name == 'experience-designer' and stage.get('status') == 'not_applicable'
                and stage.get('reason')):
            continue
        if stage.get('status') != 'passed':
            raise ValueError(f'关联流转阶段尚未通过：{name}')
        _check_evidence(root, stage.get('evidence'))
    if any(item['state'] != 'closed' for item in gov.get('cases', [])):
        raise ValueError('关联流转仍有未结事项')
    sample = gov.get('post_release_sample', {})
    if sample.get('verdict') != 'pass':
        raise ValueError('关联流转缺少发布后抽验')
    sample_evidence = _evidence(root, sample.get('evidence'))
    report = validation.checked(root, run['stages']['release-keeper'].get('release_report'),
                                run['project'], live=True)
    if report['validation_revision'] != run['stages']['regression-tester'].get('validation_revision'):
        raise ValueError('关联流转当前版本没有匹配回归记录')
    return sample_evidence


def _intake_run(root, path, entry):
    run = _linked(root, 'intake_ref', entry['id'])
    if run and (run['task'].strip() != entry['task']
                or run['intake_snapshot'] != validation.proof(root, path)):
        raise ValueError('关联流转与原受理记录不符')
    return run


def delivery_check(workspace, intake_ref):
    """核对指定受理的交付路径，普通对话不需要调用。"""
    root, folder = _office(workspace)
    result = {'intake_ref': intake_ref}
    try:
        path, entry = _load_intake(root, folder, intake_ref)
        result['route'] = entry['route']
        if entry['route'] == 'quick':
            return dict(result, status='ready')
        if entry['route'] == 'pending':
            return dict(result, status='pending', issue='受理路线待确认')
        if entry['route'] != 'formal':
            raise ValueError('未知受理路线')
        run = _intake_run(root, path, entry)
        if run is None:
            return dict(result, status='missing_run', issue='正式事项缺少同编号流转')
        result['run_id'] = run['id']
        if any(stage.get('status') in ('pending', 'blocked') for stage in run['stages'].values()):
            return dict(result, status='pending', issue='关联流转尚在办理')
        _completed(root, run)
        return dict(result, status='ready')
    except RECORD_ERRORS as exc:
        return dict(result, status='blocked', issue=str(exc))


def report(workspace, data):
    """察院上报疑点；此记录不构成大理寺结论。"""
    data = _object(data)
    root, folder = _office(workspace, write=True)
    path = _record_path(root, folder, 'finding', data.get('id'))
    if data.get('role') != '察院':
        raise ValueError('仅察院可登记流程监察报告')
    authorities = data.get('involved_authorities', [])
    if not isinstance(authorities, list) or any(name not in ('内阁', '门下省') for name in authorities):
        raise ValueError('特殊回避机关应为内阁或门下省')
    involved = data.get('involved')
    if involved is not None and not isinstance(involved, list):
        raise ValueError('涉案与原执行身份须列为列表；未知填 null')
    parties = None if involved is None else sorted((_executor(root, item) for item in involved),
                                                   key=lambda item: (item['tool'], item['session_id']))
    entry = {'role': '察院', 'subject': _required_text(data, 'subject'),
             'summary': _required_text(data, 'summary'), 'evidence': _evidence(root, data.get('evidence')),
             'executor': _executor(root, data.get('executor')), 'involved': parties,
             'involved_authorities': sorted(set(authorities)), 'intake_ref': data.get('intake_ref')}
    with lock_registry(folder):
        if entry['intake_ref'] is not None:
            _load_intake(root, folder, entry['intake_ref'])
        for existing in sorted(folder.glob('finding-*.json')):
            prior = _read(_within(root, existing))
            old = prior['report']
            key = ('subject', 'intake_ref')
            same_subject = all(entry[name] == old[name] for name in key)
            if existing != path and not (same_subject and entry['evidence'] == old['evidence']):
                continue
            if entry == old:
                return prior
            if (existing != path or not same_subject or entry['executor'] != old['executor']
                    or prior['state'] not in ('reported', 'needs_evidence')
                    or not set(old['involved_authorities']).issubset(entry['involved_authorities'])
                    or not all(item in entry['evidence'] for item in old['evidence'])
                    or (old['involved'] is not None and (parties is None or any(
                        person not in parties for person in old['involved'])))):
                raise ValueError('相同疑点已有案卷，补证须保留原主体、上报身份与证据')
            prior.setdefault('report_history', []).append(old)
            prior.update(report=entry, supplemented_at=government.now())
            save(path, prior)
            return prior
        finding = {'id': data['id'], 'state': 'reported', 'report': entry, 'recorded_at': government.now()}
        save(path, finding)
    return finding


def _load_finding(root, folder, identifier):
    path = _record_path(root, folder, 'finding', identifier)
    finding = _read(path)
    if finding['id'] != identifier:
        raise ValueError('案卷编号与记录不符')
    _check_evidence(root, finding['report']['evidence'])
    return path, finding


def _parties(root, folder, finding):
    report_record = finding['report']
    if report_record['involved'] is None:
        raise ValueError('涉案或原执行身份待补证')
    result = {_identity(root, person) for person in [report_record['executor'], *report_record['involved']]}
    if report_record['intake_ref'] is not None:
        path, entry = _load_intake(root, folder, report_record['intake_ref'])
        original = _intake_run(root, path, entry)
        if original:
            implementer = original['stages'].get('implementer', {})
            if implementer.get('status') in ('passed', 'blocked'):
                result.add(government.identity(root, implementer, required=True))
    return result


def verify(workspace, finding_id, data):
    """大理寺以核证结论推进案卷；身份未明或同一实例只能留待补证。"""
    data = _object(data)
    root, folder = _office(workspace, write=True)
    verdict, mode = data.get('verdict'), data.get('review_mode')
    if (data.get('role') != '大理寺' or verdict not in ('substantiated', 'not_substantiated', 'needs_evidence')
            or mode not in ('independent', 'same_tool')):
        raise ValueError('核证须有大理寺、有效结论及明确的复核模式')
    if verdict != 'needs_evidence' and mode != 'independent':
        raise ValueError('独立身份不足时只能登记待补证')
    executor = None
    if mode == 'independent':
        executor = _executor(root, data.get('executor'))
    else:
        identity = government.identity(root, data)
        if identity:
            executor = {'tool': identity[0], 'session_id': identity[1], 'identity_status': 'not_asserted'}
    entry = {'role': '大理寺', 'verdict': verdict, 'review_mode': mode, 'executor': executor,
             'reason': _required_text(data, 'reason'), 'evidence': _evidence(root, data.get('evidence'))}
    with lock_registry(folder):
        path, finding = _load_finding(root, folder, finding_id)
        if mode == 'independent' and _identity(root, executor) in _parties(root, folder, finding):
            raise ValueError('察院、原执行及涉案实例须回避核证')
        if finding.get('verification') == entry:
            return finding
        if finding['state'] not in ('reported', 'needs_evidence'):
            raise ValueError('案卷已有正式核证结论，禁止覆盖')
        finding.update(state=verdict, verification=entry)
        finding.setdefault('verification_history', []).append(dict(entry, at=government.now()))
        save(path, finding)
    return finding


def _verified_parties(root, folder, finding):
    record = finding['verification']
    if record['verdict'] != 'substantiated' or record['review_mode'] != 'independent':
        raise ValueError('大理寺尚无独立的属实结论')
    _check_evidence(root, record['evidence'])
    parties = _parties(root, folder, finding)
    reviewer = _identity(root, record['executor'])
    if reviewer in parties:
        raise ValueError('大理寺核证与涉案实例存在冲突')
    return parties | {reviewer}


def _finding_snapshot(finding):
    record = {key: finding[key] for key in ('id', 'report', 'verification')}
    return {'sha256': sha(json.dumps(record, sort_keys=True, ensure_ascii=False).encode('utf-8'))}


def save_run(workspace, run, *, intake_ref=None, finding_id=None, direction=None):
    """在一次本区锁内确认唯一绑定并写入新流转；既往流转保持原样。"""
    root, folder = _office(workspace, write=True)
    if Path(run['workspace']).resolve() != root or run.get('owner') not in government.TOOLS:
        raise ValueError('流转必须属于本区及实际执行工具')
    if intake_ref is None and finding_id is None:
        raise ValueError('绑定新流转需提供受理或案卷编号')
    run_path = _run_path(root, run['id'])
    updates = {}
    with lock_registry(folder):
        if run_path.exists():
            raise ValueError('该流转已存在，不能事后绑定或覆盖')
        if intake_ref is not None:
            path, entry = _load_intake(root, folder, intake_ref)
            if entry['route'] != 'formal' or entry['task'] != run['task'].strip():
                raise ValueError('新流转须与原正式受理的任务完全匹配')
            if _intake_run(root, path, entry):
                raise ValueError('该受理已绑定唯一流转')
            updates.update(intake_ref=intake_ref, intake_snapshot=validation.proof(root, path))
        if finding_id is not None:
            _, finding = _load_finding(root, folder, finding_id)
            if finding['state'] != 'substantiated':
                raise ValueError('仅大理寺核实属实的案卷可进入整改流转')
            parties = _verified_parties(root, folder, finding)
            if _linked(root, 'oversight_finding', finding_id):
                raise ValueError('该案卷已绑定唯一整改流转')
            updates.update(oversight_finding=finding_id, finding_snapshot=_finding_snapshot(finding))
            if finding['report']['involved_authorities'] or direction is not None:
                approved = _user_record(root, direction)
                if direction.get('finding_id') != finding_id:
                    raise ValueError('用户决定须明确绑定本案卷')
                executor = _executor(root, direction.get('executor'))
                if executor['tool'] != run['owner'] or _identity(root, executor) in parties:
                    raise ValueError('用户指定的回避执行者与实际工具或回避要求不符')
                updates['oversight_direction'] = dict(approved, finding_id=finding_id, executor=executor)
        elif direction is not None:
            raise ValueError('用户指向须随指定案卷登记')
        save(run_path, dict(run, **updates))
    run.update(updates)
    return run


def close(workspace, finding_id, data):
    """台院用已完成的本案整改及独立复验销案。"""
    data = _object(data)
    root, folder = _office(workspace, write=True)
    if data.get('role') != '台院' or data.get('review_mode') != 'independent':
        raise ValueError('销案须由台院独立复验')
    entry = {'role': '台院', 'review_mode': 'independent', 'summary': _required_text(data, 'summary'),
             'evidence': _evidence(root, data.get('evidence')), 'executor': _executor(root, data.get('executor'))}
    with lock_registry(folder):
        path, finding = _load_finding(root, folder, finding_id)
        if finding['state'] == 'closed' and all(finding['closure'].get(key) == value for key, value in entry.items()):
            _check_closure(root, finding)
            return finding
        if finding['state'] != 'substantiated':
            raise ValueError('仅大理寺核实属实、尚未结案的事项可销案')
        parties = _verified_parties(root, folder, finding)
        run = _linked(root, 'oversight_finding', finding_id)
        if not run or run.get('finding_snapshot') != _finding_snapshot(finding):
            raise ValueError('销案须关联本案实际整改流转')
        sample_evidence = _completed(root, run)
        repair = government.identity(root, run['stages']['implementer'], required=True)
        if repair in parties or _identity(root, entry['executor']) in parties | {repair}:
            raise ValueError('整改和销案须由回避后的不同实际实例完成')
        direction = run.get('oversight_direction')
        if finding['report']['involved_authorities'] or direction is not None:
            if not direction or direction['finding_id'] != finding_id or repair != _identity(root, direction['executor']):
                raise ValueError('实际整改实例须符合用户指定的回避安排')
            _check_evidence(root, direction['evidence'])
        run_path = _run_path(root, run['id'])
        run_file = validation.proof(root, run_path)
        if _read(run_path) != run or validation.proof(root, run_path) != run_file:
            raise ValueError('整改流转在销案复验期间发生变化，须重核')
        release_file = validation.proof(root, run['stages']['release-keeper']['release_report'])
        repair_executor = _executor(root, run['stages']['implementer']['executor'])
        finding.update(state='closed', closure=dict(entry, run_id=run['id'], run_file=run_file,
                                                    release_file=release_file, repair_executor=repair_executor,
                                                    sample_evidence=sample_evidence,
                                                    at=government.now()))
        save(path, finding)
    return finding


def require_assigned_repair(workspace, run, implementer):
    """涉内阁/门下处置案的实施登记门禁：实际整改实例须符合用户指定回避安排，登记即拦，不等销案（2026-11-16 修复缺口）。"""
    root, folder = _office(workspace)
    finding_id = run.get('oversight_finding')
    if finding_id is None:
        return None
    _, finding = _load_finding(root, folder, finding_id)
    direction = run.get('oversight_direction')
    if not finding['report']['involved_authorities'] and direction is None:
        return None
    repair = government.identity(root, implementer, required=True)
    if (not direction or direction['finding_id'] != finding_id
            or repair != _identity(root, direction['executor'])):
        raise ValueError('涉内阁或门下省的处置案，实施登记须由用户指定的回避执行者完成；指定记录缺失或身份不符')
    _check_evidence(root, direction['evidence'])
    return finding


def _check_closure(root, finding):
    record = finding['closure']
    _check_evidence(root, [record['run_file'], record['release_file'], *record['evidence'],
                           *record['sample_evidence']])
    _identity(root, record['executor'])
    _identity(root, record['repair_executor'])


def audit(workspace):
    """巡按只读对账，保留待分类、缺流转与待核案卷的覆盖范围。"""
    root, folder = _office(workspace)
    intakes, cases = sorted(folder.glob('intake-*.json')), sorted(folder.glob('finding-*.json'))
    issues = []
    for path in intakes:
        ref = path.stem.removeprefix('intake-')
        result = delivery_check(root, ref)
        if result['status'] == 'ready' or (result['status'] == 'pending' and result.get('run_id')):
            continue
        issues.append(dict(result, department='吏部', role='察院'))
    for path in cases:
        finding_id = path.stem.removeprefix('finding-')
        try:
            _, finding = _load_finding(root, folder, finding_id)
            state = finding['state']
            if state == 'closed':
                _check_closure(root, finding)
                continue
            if state == 'not_substantiated':
                verification = finding['verification']
                if verification['verdict'] != state or verification['review_mode'] != 'independent':
                    raise ValueError('核证结论缺少独立依据')
                _check_evidence(root, verification['evidence'])
                if _identity(root, verification['executor']) in _parties(root, folder, finding):
                    raise ValueError('大理寺核证与涉案实例存在冲突')
                continue
            if state == 'substantiated':
                _verified_parties(root, folder, finding)
                run = _linked(root, 'oversight_finding', finding_id)
                route = '整改中，待台院复验' if run else ('待呈用户指定回避办理' if finding['report']['involved_authorities'] else '待内阁转办')
                issue = f'属实，{route}'
            else:
                issue = '待大理寺核证' if state == 'reported' else '待补证'
        except RECORD_ERRORS as exc:
            state, issue = 'blocked', str(exc)
        issues.append({'finding_id': finding_id, 'department': '刑部', 'status': state, 'issue': issue})
    return {'checked_intakes': len(intakes), 'checked_findings': len(cases), 'findings': issues}
