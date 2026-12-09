"""共享官员方法档案的归属区入口；业务案卷及证据仍留任务区。"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

import workspace_control as control
from project_validation import proof
from government_controls import check_review

OWNER_ROOT = Path(__file__).resolve().parent.parent
RECORDS = Path(__file__).resolve().parent / 'agents/records'
OFFICERS = {'chief': ('内阁/首揆.md', '内阁/log/首揆'),
            'deputy_a': ('内阁/次揆甲.md', '内阁/log/次揆甲'),
            'deputy_b': ('内阁/次揆乙.md', '内阁/log/次揆乙'),
            'censor': ('御史.md', '御史-log/御史'), 'historian': ('翰林.md', '翰林-log/翰林')}


def paths(officer):
    if officer not in OFFICERS:
        raise ValueError('未知官员档案')
    record, log = OFFICERS[officer]
    month = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m')
    return RECORDS / record, RECORDS / (log + '-' + month + '.md')


def claim(officer, owner='Codex'):
    record, log = paths(officer)
    result = control.claim([str(record), str(log)], owner, '官员方法档案写入', workspace=OWNER_ROOT)
    return dict(result, owner_workspace=str(OWNER_ROOT), record=str(record), log=str(log))


def validate_entry(workspace, data):
    if data.get('category') != 'method' or data.get('contains_project_facts') is not False:
        raise ValueError('共享官员档案只接受方法记忆；偏好和项目案卷留原归属区')
    if data.get('classification') not in ('已验证结论', '当时假设'):
        raise ValueError('需标已验证结论或当时假设')
    if not str(data.get('method', '')).strip() or not data.get('task_id') or not data.get('actor'):
        raise ValueError('方法条目需内容、真实执行者及本区任务编号')
    if any(key in data for key in ('case_summary', 'client', 'project_facts', 'preference')):
        raise ValueError('不得把案卷或用户偏好写入共享档案')
    anchor = data.get('ledger_anchor', {})
    actual = proof(workspace, anchor.get('path', '__missing__'))
    if actual['sha256'] != anchor.get('sha256'):
        raise ValueError('台账锚点散列不符')
    return actual


def append(workspace, officer, data, owner='Codex'):
    anchor = validate_entry(workspace, data)
    held = claim(officer, owner)
    try:
        log = Path(held['log'])
        previous = log.read_text(encoding='utf-8') if log.exists() else ''
        # 共享层只存方法与不可解释任务索引，不复制案卷标题、问答或原文。
        ref = hashlib.sha256((str(Path(workspace).resolve()) + '\0' + data['task_id']).encode()).hexdigest()[:20]
        content = {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'classification': data['classification'],
                   'method': data['method'], 'actor': data['actor'], 'review_mode': data.get('review_mode', 'same_tool'),
                   'task_ref': ref, 'ledger_anchor': anchor}
        entry_id=hashlib.sha256(json.dumps({k:v for k,v in content.items() if k!='at'},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if entry_id in previous:
            return {'status':'unchanged','owner_workspace':str(OWNER_ROOT),'path':str(log),'task_ref':ref}
        content['entry_id']=entry_id
        line = '\n- ' + json.dumps(content, ensure_ascii=False) + '\n'
        if not previous:
            line = '# 官员方法起居注\n' + line
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as stream:
            stream.write(line)
        return {'status': 'appended', 'owner_workspace': str(OWNER_ROOT), 'path': str(log), 'task_ref': ref}
    finally:
        control.release(held['token'], workspace=OWNER_ROOT)


def validate_admission(workspace, data):
    if data.get('category') != 'method' or not str(data.get('conclusion', '')).strip():
        raise ValueError('国史仅准入稳定方法结论；偏好只引用原权威源')
    refs = {name: proof(workspace, data.get(name, '__missing__'))
            for name in ('nomination', 'verification', 'approval')}
    nomination, verification, approval = [json.loads(Path(refs[name]['path']).read_text(encoding='utf-8'))
                                         for name in ('nomination', 'verification', 'approval')]
    if not all(isinstance(item,dict) for item in (nomination,verification,approval)):
        raise ValueError('提名、核档与批准必须为记录对象')
    if nomination.get('conclusion') != data['conclusion'] or nomination.get('category') != 'method':
        raise ValueError('翰林提名与结论不一致')
    if verification.get('verdict') != 'pass' or verification.get('nomination_hash') != refs['nomination']['sha256']:
        raise ValueError('御史核档未通过或未绑定提名版本')
    check_review(workspace, verification, nomination)
    if (approval.get('approved') is not True or approval.get('source') != 'user_message'
            or not str(approval.get('quote', '')).strip() or not approval.get('evidence')
            or approval.get('nomination_hash') != refs['nomination']['sha256']
            or approval.get('verification_hash') != refs['verification']['sha256']):
        raise ValueError('缺少与本次提名及核档版本绑定的用户明确朱批')
    if verification['review_mode'] == 'same_tool' and approval.get('acknowledge_same_tool') is not True:
        raise ValueError('核档为same_tool，用户准入记录须明确知悉此限制')
    for name, record in (('提名', nomination), ('核档', verification), ('批准', approval)):
        if not record.get('evidence'):
            raise ValueError(name + '缺真实依据')
        for item in record['evidence']:
            proof(workspace, item)
    return refs


def admit(workspace, officer, data, owner='Codex'):
    refs = validate_admission(workspace, data)
    held = claim(officer, owner)
    try:
        record = Path(held['record'])
        original = record.read_text(encoding='utf-8')
        entry_id=hashlib.sha256(json.dumps({'conclusion':data['conclusion'],'admission':refs},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if entry_id in original:return {'status':'unchanged','record':str(record),'admission':refs}
        line = '\n- ' + json.dumps({'entry_id':entry_id,'classification': '已验证结论', 'conclusion': data['conclusion'],
                                    'category': 'method', 'admission': refs}, ensure_ascii=False) + '\n'
        # 原行与历史标题保留；新准入单列完整链条，避免改写旧记录。
        with record.open('a', encoding='utf-8') as stream:
            if '## 国史准入记录（提名→核档→用户明确批准）' not in original:
                stream.write('\n## 国史准入记录（提名→核档→用户明确批准）\n')
            stream.write(line)
        return {'status': 'admitted', 'record': str(record), 'admission': refs}
    finally:
        control.release(held['token'], workspace=OWNER_ROOT)


def status():
    logs = []
    for path in sorted(RECORDS.rglob('*.md')):
        if path.parent.name not in ('log', '御史-log', '翰林-log'):
            continue
        lines = path.read_text(encoding='utf-8').splitlines()
        entries = sum(line.startswith('- ') for line in lines)
        logs.append({'path': str(path), 'entries': entries, 'lines': len(lines),
                     'history_due': entries > 100 or len(lines) > 200})
    return {'owner_workspace': str(OWNER_ROOT), 'logs': logs,
            'history_due': [item['path'] for item in logs if item['history_due']],
            'note': '仅检测阈值，不自动修史、不代写起居注、不补造历史批准'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    for command in ('claim', 'append', 'admit'):
        p = sub.add_parser(command)
        p.add_argument('--officer', choices=OFFICERS, required=True)
        p.add_argument('--owner', choices=('Codex', 'ZCode', 'DSH', 'Antigravity'), required=True)
        if command != 'claim':
            p.add_argument('--workspace', required=True)
            p.add_argument('--record', required=True)
    args = parser.parse_args()
    if args.command == 'status':
        result = status()
    elif args.command == 'claim':
        result = claim(args.officer, args.owner)
    else:
        record = proof(args.workspace, args.record)
        data = json.loads(Path(record['path']).read_text(encoding='utf-8'))
        result = (append if args.command == 'append' else admit)(args.workspace, args.officer, data, args.owner)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(str(exc))
