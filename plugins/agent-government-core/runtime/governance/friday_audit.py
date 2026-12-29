"""周五自检回读的到期检查、认领和完成凭据。采样由系统任务负责；这里只登记，实际回读由当值会话处理。"""
import datetime as dt
from pathlib import Path
import re

import workspace_control as control
import weekly_report

SHANGHAI = weekly_report.SHANGHAI
FIRST_DUE = dt.date(2026, 11, 27)
FIRST_START = dt.datetime(2026, 11, 20, 14, tzinfo=SHANGHAI)
WEEK = dt.timedelta(days=7)
RECEIPT_SUFFIX = '-自检凭据.json'
OUTPUT_NAMES = {
    'report_path': '-周五自检回读报告.md',
    'coverage_path': '-覆盖表.json',
    'review_ref': '-复核.json',
}
READBACK_STATUSES = {'reviewed', 'sampled', 'not_checked', 'no_samples'}
ROLE_INSTRUCTIONS = {
    '当值会话': '先核采样是否就绪和既有回读记录，使用本期占用；同期只做一次。',
    '察院': '逐区核对采样覆盖、待人工与规则失败，列漏建、待核和覆盖缺口。',
    '回读': '沿样本 origin 回读原问、引用原文和本周状态，分别核对意图、检索、回复；抽样只称抽样。',
    '刑部和门下省': '复核回读报告与覆盖表，登记 verdict、review_mode 及两文件 SHA256；已修复项须关联执行编号。',
}
HASH_KEYS = ('report_sha256', 'coverage_sha256', 'review_sha256')

_read = weekly_report._read
_object = weekly_report._object
_recorded_time = weekly_report._recorded_time
_inside = weekly_report._inside
_entries = weekly_report._entries
_context = weekly_report._context
_state = weekly_report._state
_occupant = weekly_report._occupant


def _time(value=None):
    return weekly_report._time(value)


def _entry(folder, name):
    path = folder / name
    if path.resolve() != path:
        raise ValueError(f'自检回读文件必须直接位于指定目录：{path}')
    return path


def _due_at(day):
    return dt.datetime.combine(day, dt.time(14, 30), SHANGHAI)


def _latest_due(now):
    day = now.date() - dt.timedelta(days=(now.weekday() - 4) % 7)
    if now < _due_at(day):
        day -= WEEK
    return day if day >= FIRST_DUE else None


def _period(value):
    match = re.fullmatch(r'(?:audit-)?(\d{4}-\d{2}-\d{2})', value or '')
    if not match:
        raise ValueError('自检期标识必须为 audit-YYYY-MM-DD 或 YYYY-MM-DD')
    day = dt.date.fromisoformat(match[1])
    if day < FIRST_DUE or day.weekday() != 4:
        raise ValueError('自检期标识必须是首期起已登记规则中的周五')
    return day


def _id(day):
    return f'audit-{day}'


def _covered(start, day):
    current = max(FIRST_DUE, start.date() - dt.timedelta(days=(start.weekday() - 4) % 7))
    if _due_at(current) <= start:
        current += WEEK
    dates = []
    while current <= day:
        dates.append(current.isoformat())
        current += WEEK
    return dates


def _folder(home):
    return _inside(home, 'output', '周五自检').resolve()


def _registered(home):
    rows = _read(_inside(home, 'development', 'governance-workspaces.json'))['workspaces']
    if not isinstance(rows, list):
        raise ValueError('工作区白名单无效')
    return sorted(str(Path(row['path']).resolve()) for row in rows)


def _expected(folder, day):
    return {key: str(_entry(folder, f'{day}{suffix}')) for key, suffix in OUTPUT_NAMES.items()}


def _receipt_path(folder, day):
    return _entry(folder, f'{day}{RECEIPT_SUFFIX}')


def _job_path(folder, day):
    return _entry(folder, f'{_id(day)}.json')


def _job(folder, day):
    path = _job_path(folder, day)
    try:
        job = _read(path)
    except FileNotFoundError:
        return None
    if (job.get('kind') != 'friday_audit' or job.get('period_id') != _id(day)
            or job.get('due_at') != _due_at(day).isoformat()
            or job.get('status') not in {'needs_agent', 'in_progress', 'complete'}):
        raise ValueError(f'自检回读待办身份或状态无效：{path}')
    return job


def _sampling(home, day):
    path = _inside(home, '.workspace-memory', 'quality-report.json')
    try:
        value = _read(path).get('generated_at')
        stamp = _recorded_time(value) if value else None
    except (OSError, ValueError, TypeError, KeyError):
        stamp = None
    due = dt.datetime.combine(day, dt.time(14), SHANGHAI)
    return {'path': str(path), 'generated_at': stamp.isoformat() if stamp else None,
            'ready': stamp is not None and stamp >= due}


def _coverage(data, home, start, end, current=True):
    if (data.get('report_type') != 'formal' or data.get('period_start') != start
            or data.get('period_end') != end):
        raise ValueError('覆盖表类型或统计窗与已认领正式期不符')
    rows = data.get('workspaces')
    # 只有提交时才对照当前登记清单。回读历史凭据时清单可能已经变了，散列已把覆盖表固定在提交那一刻。
    if not isinstance(rows, list) or (current
            and sorted(str(Path(row['path']).resolve()) for row in rows) != _registered(home)):
        raise ValueError('覆盖表必须列全 governance-workspaces.json 登记的工作区，无样本的区也要写明')
    for row in rows:
        counts = [row.get(key) for key in
                  ('sample_count', 'rule_checked_count', 'pending_manual_count', 'reviewed_count')]
        if (row.get('readback_status') not in READBACK_STATUSES
                or not isinstance(row.get('sampling_generated_at'), (str, type(None)))
                or any(type(value) is not int or value < 0 for value in counts)):
            raise ValueError(f'覆盖表某区的回读状态或计数无效：{row.get("path")}')
    if not isinstance(data.get('actor'), str) or not data['actor'].strip():
        raise ValueError('覆盖表必须写明实际执行者')
    if data.get('review_mode') not in {'same_tool', 'independent'}:
        raise ValueError('覆盖表必须如实填写 review_mode')
    for key in ('blocked', 'not_checked', 'fixes'):
        if not isinstance(data.get(key), list):
            raise ValueError(f'覆盖表必须列出 {key}，没有则写空列表')
    for fix in data['fixes']:
        if (not isinstance(fix, dict) or not str(fix.get('item', '')).strip()
                or not isinstance(fix.get('run_id'), str)
                or not re.fullmatch(r'[0-9a-f]{32}', fix['run_id'])
                or not isinstance(fix.get('evidence'), list) or not fix['evidence']):
            raise ValueError('已修复项必须关联八阶段执行编号并附证据；未走完流程的只能列入待办')
    return data


def _artifacts(folder, day, result, start, end, home, current=True):
    data = {}
    for field, expected in _expected(folder, day).items():
        path = Path(result[field])
        if not path.is_absolute() or path != Path(expected) or path.resolve() != path:
            raise ValueError(f'{field} 必须使用本期正式路径：{expected}')
        data[field] = path.read_bytes()
    markdown = data['report_path'].decode('utf-8-sig').strip()
    if not markdown or re.search(r'预览|\bpreview\b', markdown.splitlines()[0], re.I):
        raise ValueError('空稿或标题标为预览，不能登记正式完成')
    coverage = _coverage(_object(data['coverage_path']), home, start, end, current)
    review = _object(data['review_ref'])
    hashes = {
        'report_sha256': control.sha(data['report_path']),
        'coverage_sha256': control.sha(data['coverage_path']),
        'review_sha256': control.sha(data['review_ref']),
    }
    if (review.get('verdict') != 'pass' or review.get('review_mode') not in {'same_tool', 'independent'}
            or review['review_mode'] != coverage['review_mode']
            or any(review.get(key) != hashes[key] for key in ('report_sha256', 'coverage_sha256'))):
        raise ValueError('复核未通过、复核方式无效或未绑定当前正文及覆盖表散列')
    return dict(hashes, review_mode=review['review_mode'])


def _history(folder, through, now, home):
    start = FIRST_START
    latest = None
    for path in sorted(_entries(folder)):
        match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})' + re.escape(RECEIPT_SUFFIX), path.name)
        if not match or not FIRST_DUE.isoformat() <= match[1] <= through.isoformat():
            continue
        try:
            day = _period(match[1])
            receipt = _read(_receipt_path(folder, day))
            end = _recorded_time(receipt['period_end'])
            generated = _recorded_time(receipt['generated_at'])
            if (receipt['period_id'] != _id(day) or receipt['status'] != 'complete'
                    or _recorded_time(receipt['due_at']) != _due_at(day)
                    or _recorded_time(receipt['period_start']) != start
                    or _latest_due(end) != day or end <= start
                    or receipt['covered_due_dates'] != _covered(start, day)
                    or not end <= generated <= now
                    or not isinstance(receipt['actor'], str) or not receipt['actor'].strip()):
                raise ValueError('完成状态、期标识、统计窗口连续性或生成时间无效')
            sealed = _artifacts(folder, day, receipt, receipt['period_start'], receipt['period_end'], home,
                                current=False)
            if any(receipt.get(key) != sealed[key] for key in HASH_KEYS):
                raise ValueError('正文、覆盖表或复核散列已变化')
        except PermissionError:
            raise
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise ValueError(f'先核对自检凭据与原件，再恢复连续记录：{path}；{exc}') from exc
        start, latest = end, receipt
    return start, latest


def _complete_status(folder, day, receipt):
    return dict(receipt, receipt_path=str(_receipt_path(folder, day)), needs_agent=False)


def _previous_records(folder, day):
    pattern = r'(\d{4}-\d{2}-\d{2})' + re.escape(OUTPUT_NAMES['coverage_path'])
    return [str(_entry(folder, path.name)) for path in sorted(_entries(folder))
            if re.fullmatch(pattern, path.name) and FIRST_DUE.isoformat() <= path.name[:10] < day.isoformat()]


def _task(folder, day, start, root, home, owner):
    outputs = _expected(folder, day)
    previous = _previous_records(folder, day)
    return {
        'kind': 'friday_audit', 'status': 'needs_agent', 'needs_agent': True,
        'period_id': _id(day), 'due_at': _due_at(day).isoformat(),
        'period_start': start.isoformat(), 'period_end': None,
        'covered_due_dates': _covered(start, day), 'task_file': str(_job_path(folder, day)),
        'sampling': _sampling(home, day),
        'role_instructions': ROLE_INSTRUCTIONS, 'expected_outputs': outputs,
        'rules_path': str(_inside(home, 'development', '周五自检回读.md')),
        'previous_records': previous,
        'next_action': ('先核既有回读记录及是否只缺凭据，保留原版本，勿直接覆盖；已回读过的样本不重复回读。' if previous
                        else '认领本期后，按任务口径逐区回读、复核并回报六类结果。'),
        'claim_args': {'workspace': str(root), 'period_id': _id(day), 'owner': owner},
        'complete_args': {'workspace': str(root), 'period_id': _id(day), 'token': None,
                          'result': dict(outputs, period_start=start.isoformat(), period_end=None,
                                         report_type='formal')},
    }


def _blocked(reason, error, day=None, **extra):
    return dict(status='blocked', needs_agent=False, reason=reason, error=str(error),
                period_id=_id(day) if day else None, **extra)


def _permission_pending(root, home, day, error):
    result = _blocked('center_unavailable', error, day)
    if day is None:
        return result
    try:
        path = _inside(root, '.workspace-memory', 'friday-audit', f'{_id(day)}-待接续.json')
        control.save(path, {'status': 'pending', 'period_id': _id(day),
                            'center_path': str(home / 'output' / '周五自检'),
                            'reason': '中心目录不可写或不可访问，待有权限的当值端复查。'})
        result['pending_path'] = str(path)
    except (OSError, ValueError) as local_error:
        result['pending_error'] = str(local_error)
    return result


def _inspect(folder, day, root, home, owner, now, audit_job=None, *, ignore_token=None):
    start, latest = _history(folder, day, now, home)
    if audit_job:
        try:
            running = _period(audit_job)
        except (TypeError, ValueError):
            running = None
        if running is not None and running <= day:
            job = _job(folder, running)
            if job or (latest and latest['period_id'] == _id(running)):
                return {'status': 'skipped_audit_job', 'needs_agent': False, 'period_id': _id(running)}
    if latest and latest['period_id'] == _id(day):
        return _complete_status(folder, day, latest)
    held = _occupant(folder, home, ignore_token)
    if held:
        return {'status': 'in_progress', 'needs_agent': False, 'period_id': _id(day),
                'owner': held.get('owner'), 'next_action': '等待当前占用释放后再核，勿另起回读。'}
    return _task(folder, day, start, root, home, owner)


def check(workspace, *, owner=None, trigger='open', now=None, center=None, audit_job=None, enqueue=True):
    day = None
    try:
        root, home, skip = _context(workspace, center)
        if skip:
            return {'status': skip, 'needs_agent': False}
        current = _time(now)
        day = _latest_due(current)
        if not day:
            return {'status': 'not_due', 'needs_agent': False, 'due_at': _due_at(FIRST_DUE).isoformat()}
        folder = _folder(home)
        result = _inspect(folder, day, root, home, owner, current, audit_job)
        if result['status'] != 'needs_agent':
            return result
        if not enqueue:
            result['task_file'] = str(_job_path(folder, day)) if _job(folder, day) else None
            return dict(result, trigger=trigger, enqueued=False)
        folder.mkdir(parents=True, exist_ok=True)
        _entry(folder, '.registry.lock')
        with control.lock_registry(folder):
            result = _inspect(folder, day, root, home, owner, current, audit_job)
            if result['status'] != 'needs_agent':
                return result
            path = _job_path(folder, day)
            if _job(folder, day):
                return dict(result, trigger=trigger, enqueued=True)
            state = _state(home)
            try:
                token = control.claim([folder], owner or 'audit-check', f'{_id(day)}-enqueue', state=state)['token']
            except RuntimeError as exc:
                return _blocked('lock_conflict', exc, day)
            try:
                result = _inspect(folder, day, root, home, owner, current, audit_job, ignore_token=token)
                if result['status'] != 'needs_agent':
                    return result
                if not _job(folder, day):
                    control.save(path, dict(result, trigger=trigger, created_at=current.isoformat()))
                return dict(result, trigger=trigger, enqueued=True)
            finally:
                control.release(token, state=state)
    except TimeoutError as exc:
        return _blocked('coordination_busy', exc, day)
    except OSError as exc:
        return (_permission_pending(root, home, day, exc) if enqueue and day
                else _blocked('center_unavailable', exc, day))
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        return _blocked('invalid_evidence_or_policy', exc, day)


def claim_job(workspace, period_id, *, owner, now=None, center=None):
    day = None
    try:
        root, home, skip = _context(workspace, center)
        if skip:
            return {'status': skip, 'needs_agent': False}
        day = _period(period_id)
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError('必须提供实际当值端 owner')
        current = _time(now)
        if _latest_due(current) != day:
            return _blocked('not_current_period', '仅可认领最近已到的应交期，请重新检查。', day)
        folder, state = _folder(home), _state(home)
        folder.mkdir(parents=True, exist_ok=True)
        _entry(folder, '.registry.lock')
        with control.lock_registry(folder):
            result = _inspect(folder, day, root, home, owner, current)
            if result['status'] != 'needs_agent':
                return result
            try:
                token = control.claim([folder], owner.strip(), _id(day), state=state)['token']
            except RuntimeError as exc:
                return _blocked('lock_conflict', exc, day)
            try:
                start, latest = _history(folder, day, current, home)
                if latest and latest['period_id'] == _id(day):
                    control.release(token, state=state)
                    return _complete_status(folder, day, latest)
                old = _job(folder, day)
                task = _task(folder, day, start, root, home, owner.strip())
                end = _time().isoformat() if now is None else current.isoformat()
                if _latest_due(_recorded_time(end)) != day:
                    control.release(token, state=state)
                    return _blocked('not_current_period', '等待占用时应交期已变化，请重新检查。', day)
                task.update(status='in_progress', needs_agent=False, period_end=end,
                            created_at=(old or {}).get('created_at', current.isoformat()),
                            claimed_at=end, owner=owner.strip(), claim_token_sha256=control.sha(token.encode()))
                task['complete_args']['result']['period_end'] = end
                control.save(_job_path(folder, day), task)
                return dict(task, status='claimed', token=token,
                            complete_args=dict(task['complete_args'], token=token))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                control.release(token, state=state)
                raise
    except TimeoutError as exc:
        return _blocked('coordination_busy', exc, day)
    except OSError as exc:
        return _permission_pending(root, home, day, exc) if day else _blocked('center_unavailable', exc)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        return _blocked('invalid_evidence_or_policy', exc, day)


def complete_job(workspace, period_id, result, *, token, now=None, center=None):
    day = None
    try:
        root, home, skip = _context(workspace, center)
        if skip:
            return {'status': skip, 'needs_agent': False}
        day = _period(period_id)
        current = _time(now)
        latest_due = _latest_due(current)
        if not latest_due or day > latest_due:
            return _blocked('not_due', '本期尚未到期。', day)
        folder, state = _folder(home), _state(home)
        if _receipt_path(folder, day).is_file():
            _, previous = _history(folder, day, current, home)
            if previous and previous['period_id'] == _id(day):
                return _complete_status(folder, day, previous)
        _entry(folder, '.registry.lock')
        with control.lock_registry(folder):
            start, latest = _history(folder, latest_due, current, home)
            if latest and latest['period_id'] == _id(day):
                return _complete_status(folder, day, latest)
            job = _job(folder, day)
            lock = _occupant(folder, home)
            if (not isinstance(token, str) or not token or not job or not lock
                    or job.get('claim_token_sha256') != control.sha(token.encode())
                    or lock.get('token') != token or lock.get('task') != _id(day)
                    or lock.get('resource') != control.key(folder) or lock.get('owner') != job.get('owner')):
                return _blocked('invalid_claim', '缺少本期真实目录占用或 token 不匹配，请先认领。', day)
            end = _recorded_time(job['period_end'])
            if (job['status'] != 'in_progress' or _recorded_time(job['period_start']) != start
                    or _latest_due(end) != day or end <= start or current < end):
                return _blocked('invalid_window', '冻结统计窗与现有正式水位、应交期或完成时间不符。', day)
            sealed = _artifacts(folder, day, result, job['period_start'], job['period_end'], home)
            receipt = dict(_expected(folder, day), **sealed, report_type='formal', status='complete',
                           period_id=_id(day), due_at=_due_at(day).isoformat(),
                           covered_due_dates=_covered(start, day), period_start=job['period_start'],
                           period_end=job['period_end'], generated_at=current.isoformat(),
                           actor=job['owner'], delivery_status='unconfirmed', delivery_ref=None)
            control.save(_receipt_path(folder, day), receipt)
            final = _complete_status(folder, day, receipt)
            try:
                control.save(_job_path(folder, day), dict(job, status='complete', receipt_path=final['receipt_path']))
            except OSError as exc:
                final['task_update_error'] = str(exc)
            try:
                final['lock_released'] = control.release(token, state=state) == 1
            except (OSError, ValueError, TimeoutError) as exc:
                # 凭据已经写成完成。释放占用失败只如实记录，不把完成状态改报成 blocked。
                final.update(lock_released=False, release_error=str(exc))
            return final
    except TimeoutError as exc:
        return _blocked('coordination_busy', exc, day)
    except PermissionError as exc:
        return _permission_pending(root, home, day, exc) if day else _blocked('center_unavailable', exc)
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return _blocked('invalid_evidence_or_result', exc, day)
