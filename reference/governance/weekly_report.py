"""三端周报到期检查、认领和完成凭据。只登记，实际成稿由当值会话处理。"""
import datetime as dt
import json
from pathlib import Path
import re

import workspace_control as control


CENTER = Path(__file__).resolve().parent.parent
SHANGHAI = dt.timezone(dt.timedelta(hours=8), 'Asia/Shanghai')
FIRST_DUE = dt.date(2026, 11, 6)
FIRST_START = dt.datetime(2026, 11, 2, tzinfo=SHANGHAI)
WEEK = dt.timedelta(days=7)
RECEIPT_SUFFIX = '-完成凭据.json'
OUTPUT_NAMES = {
    'report_path': '-每周综合总报.md',
    'source_manifest_path': '-来源覆盖.json',
    'review_ref': '-复核.json',
}
ROLE_INSTRUCTIONS = {
    '内阁和尚书省': '实际当值会话统筹，先核欠期与既有稿，使用统一目录和本期占用。',
    '吏部和户部': '按现行周报口径核本期事项和原区证据，三端去重，记录覆盖和缺口。',
    '礼部': '写正式稿和来源覆盖 JSON，保留本期统计窗口、实际状态与原区导航。',
    '刑部和门下省': '真实复核正文和来源，登记 verdict、review_mode 及两文件 SHA256。',
}


def _time(value=None):
    if value is None:
        return dt.datetime.now(SHANGHAI)
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    if value.tzinfo is None:
        return value.replace(tzinfo=SHANGHAI)
    return value.astimezone(SHANGHAI)


def _recorded_time(value):
    stamp = dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError('凭据时间必须含时区')
    return stamp.astimezone(SHANGHAI)


def _due_at(day):
    return dt.datetime.combine(day, dt.time(16), SHANGHAI)


def _latest_due(now):
    day = now.date() - dt.timedelta(days=(now.weekday() - 4) % 7)
    if now < _due_at(day):
        day -= WEEK
    return day if day >= FIRST_DUE else None


def _period(value):
    match = re.fullmatch(r'(?:weekly-)?(\d{4}-\d{2}-\d{2})', value or '')
    if not match:
        raise ValueError('周报期标识必须为 weekly-YYYY-MM-DD 或 YYYY-MM-DD')
    day = dt.date.fromisoformat(match[1])
    if day < FIRST_DUE or day.weekday() != 4:
        raise ValueError('周报期标识必须是首期起已登记规则中的周五')
    return day


def _id(day):
    return f'weekly-{day}'


def _covered(start, day):
    current = max(FIRST_DUE, start.date() - dt.timedelta(days=(start.weekday() - 4) % 7))
    if _due_at(current) <= start:
        current += WEEK
    dates = []
    while current <= day:
        dates.append(current.isoformat())
        current += WEEK
    return dates


def _object(data):
    result = json.loads(data.decode('utf-8-sig'))
    if not isinstance(result, dict) or not result:
        raise ValueError('预期非空 JSON 对象')
    return result


def _read(path):
    return _object(path.read_bytes())


def _inside(root, *parts):
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root):
        raise ValueError(f'路径超出所属目录：{path}')
    return path


def _entry(folder, name):
    path = folder / name
    if path.resolve() != path:
        raise ValueError(f'周报文件必须直接位于指定目录：{path}')
    return path


def _entries(folder):
    try:
        return list(folder.iterdir())
    except FileNotFoundError:
        return []


def _context(workspace, center):
    root = Path(workspace).resolve()
    home = Path(center).resolve() if center is not None else CENTER
    policy = _read(_inside(home, 'development', 'governance-workspaces.json'))
    allowed, excluded = policy['workspaces'], policy['excluded']
    if not isinstance(allowed, list) or not isinstance(excluded, list):
        raise ValueError('工作区白名单或排除清单无效')
    if any(root.is_relative_to(Path(row['path']).resolve()) for row in excluded):
        return root, home, 'excluded'
    if not any(root == Path(row['path']).resolve() for row in allowed):
        return root, home, 'not_enabled'
    return root, home, None


def _folder(home):
    return _inside(home, 'output', '每周总报').resolve()


def _state(home):
    return _inside(home, '.workspace-memory').resolve()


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
    if (job.get('kind') != 'weekly_report' or job.get('period_id') != _id(day)
            or job.get('due_at') != _due_at(day).isoformat()
            or job.get('status') not in {'needs_agent', 'in_progress', 'complete'}):
        raise ValueError(f'周报待办身份或状态无效：{path}')
    return job


def _artifacts(folder, day, result, start, end):
    if (result.get('report_type') != 'formal' or result.get('period_start') != start
            or result.get('period_end') != end):
        raise ValueError('交付类型或统计窗与已认领正式期不符')
    data = {}
    for field, expected in _expected(folder, day).items():
        path = Path(result[field])
        if not path.is_absolute() or path != Path(expected) or path.resolve() != path:
            raise ValueError(f'{field} 必须使用本期正式路径：{expected}')
        data[field] = path.read_bytes()
    markdown = data['report_path'].decode('utf-8-sig').strip()
    if not markdown or re.search(r'预览|\bpreview\b', markdown.splitlines()[0], re.I):
        raise ValueError('空稿或标题标为预览，不能登记正式完成')
    manifest = _object(data['source_manifest_path'])
    if (manifest.get('report_type') != 'formal' or manifest.get('period_start') != start
            or manifest.get('period_end') != end):
        raise ValueError('来源覆盖不是同一统计窗的正式报告清单')
    review = _object(data['review_ref'])
    hashes = {
        'report_sha256': control.sha(data['report_path']),
        'source_manifest_sha256': control.sha(data['source_manifest_path']),
        'review_sha256': control.sha(data['review_ref']),
    }
    if (review.get('verdict') != 'pass' or review.get('review_mode') not in {'same_tool', 'independent'}
            or any(review.get(key) != hashes[key] for key in ('report_sha256', 'source_manifest_sha256'))):
        raise ValueError('复核未通过、复核方式无效或未绑定当前正文及来源散列')
    return hashes


def _history(folder, through, now):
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
            hashes = _artifacts(folder, day, receipt, receipt['period_start'], receipt['period_end'])
            if any(receipt.get(key) != value for key, value in hashes.items()):
                raise ValueError('正文、来源或复核散列已变化')
        except PermissionError:
            raise
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise ValueError(f'先核对正式凭据与原件，再恢复连续统计：{path}；{exc}') from exc
        start, latest = end, receipt
    return start, latest


def _occupant(folder, home, ignore_token=None):
    lock_folder = _inside(_state(home), 'locks').resolve()
    for path in _entries(lock_folder):
        if path.suffix == '.json':
            lock = _read(_entry(lock_folder, path.name))
            if lock['token'] != ignore_token and control.overlapping(folder, lock['resource']):
                return lock
    return None


def _complete_status(folder, day, receipt):
    return dict(receipt, receipt_path=str(_receipt_path(folder, day)), needs_agent=False)


def _existing_outputs(folder, start, day):
    suffixes = '|'.join(re.escape(suffix) for suffix in OUTPUT_NAMES.values())
    candidates = []
    for path in sorted(_entries(folder)):
        match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})(?:' + suffixes + ')', path.name)
        if match and FIRST_DUE.isoformat() <= match[1] <= day.isoformat():
            candidate = dt.date.fromisoformat(match[1])
            if _due_at(candidate) > start:
                candidates.append(str(_entry(folder, path.name)))
    return candidates


def _task(folder, day, start, root, home, owner):
    outputs = _expected(folder, day)
    existing = _existing_outputs(folder, start, day)
    return {
        'kind': 'weekly_report', 'status': 'needs_agent', 'needs_agent': True,
        'period_id': _id(day), 'due_at': _due_at(day).isoformat(),
        'period_start': start.isoformat(), 'period_end': None,
        'covered_due_dates': _covered(start, day), 'task_file': str(_job_path(folder, day)),
        'role_instructions': ROLE_INSTRUCTIONS, 'expected_outputs': outputs,
        'rules_path': str(_inside(home, 'development', '每周综合总报.md')),
        'existing_outputs': existing,
        'next_action': ('先核既有原件及是否只缺凭据，保留原版本，勿直接覆盖。' if existing
                        else '认领本期后，按冻结窗口核源、成稿及复核。'),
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
        path = _inside(root, '.workspace-memory', 'weekly-report', f'{_id(day)}-待接续.json')
        control.save(path, {'status': 'pending', 'period_id': _id(day),
                            'center_path': str(home / 'output' / '每周总报'),
                            'reason': '中心目录不可写或不可访问，待有权限的当值端复查。'})
        result['pending_path'] = str(path)
    except (OSError, ValueError) as local_error:
        result['pending_error'] = str(local_error)
    return result


def _inspect(folder, day, root, home, owner, now, weekly_job=None, *, ignore_token=None):
    start, latest = _history(folder, day, now)
    if weekly_job:
        try:
            running = _period(weekly_job)
        except (TypeError, ValueError):
            running = None
        if running is not None and running <= day:
            job = _job(folder, running)
            if job or (latest and latest['period_id'] == _id(running)):
                return {'status': 'skipped_weekly_job', 'needs_agent': False, 'period_id': _id(running)}
    if latest and latest['period_id'] == _id(day):
        return _complete_status(folder, day, latest)
    held = _occupant(folder, home, ignore_token)
    if held:
        return {'status': 'in_progress', 'needs_agent': False, 'period_id': _id(day),
                'owner': held.get('owner'), 'next_action': '等待当前占用释放后再核，勿另起报告。'}
    return _task(folder, day, start, root, home, owner)


def check(workspace, *, owner=None, trigger='open', now=None, center=None, weekly_job=None, enqueue=True):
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
        result = _inspect(folder, day, root, home, owner, current, weekly_job)
        if result['status'] != 'needs_agent':
            return result
        if not enqueue:
            result['task_file'] = str(_job_path(folder, day)) if _job(folder, day) else None
            return dict(result, trigger=trigger, enqueued=False)
        folder.mkdir(parents=True, exist_ok=True)
        _entry(folder, '.registry.lock')
        with control.lock_registry(folder):
            result = _inspect(folder, day, root, home, owner, current, weekly_job)
            if result['status'] != 'needs_agent':
                return result
            path = _job_path(folder, day)
            if _job(folder, day):
                return dict(result, trigger=trigger, enqueued=True)
            state = _state(home)
            try:
                token = control.claim([folder], owner or 'weekly-check', f'{_id(day)}-enqueue', state=state)['token']
            except RuntimeError as exc:
                return _blocked('lock_conflict', exc, day)
            try:
                result = _inspect(folder, day, root, home, owner, current, weekly_job, ignore_token=token)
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
                start, latest = _history(folder, day, current)
                if latest and latest['period_id'] == _id(day):
                    control.release(token, state=state)
                    return _complete_status(folder, day, latest)
                old = _job(folder, day)
                task = _task(folder, day, start, root, home, owner.strip())
                end = _time(now).isoformat() if now is None else current.isoformat()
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
            except (OSError, ValueError, TypeError, KeyError):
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
            _, previous = _history(folder, day, current)
            if previous and previous['period_id'] == _id(day):
                return _complete_status(folder, day, previous)
        _entry(folder, '.registry.lock')
        with control.lock_registry(folder):
            start, latest = _history(folder, latest_due, current)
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
            hashes = _artifacts(folder, day, result, job['period_start'], job['period_end'])
            receipt = dict(_expected(folder, day), **hashes, report_type='formal', status='complete',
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
            except (OSError, ValueError) as exc:
                final.update(lock_released=False, release_error=str(exc))
            return final
    except TimeoutError as exc:
        return _blocked('coordination_busy', exc, day)
    except PermissionError as exc:
        return _permission_pending(root, home, day, exc) if day else _blocked('center_unavailable', exc)
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return _blocked('invalid_evidence_or_result', exc, day)
