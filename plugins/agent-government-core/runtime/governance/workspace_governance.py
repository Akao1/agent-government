"""个人工作区官制路由与校验式接入；公司排除、原件就地、权限不足如实阻塞。"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

import workspace_control as control

BASE = Path(__file__).resolve().parent
POLICY = BASE / 'governance-workspaces.json'
ENTRY_MARKER = '<!-- personal-governance-v1 -->'
PROFILES = {
    'knowledge_governance': '知识检索、制度维护、程序运维',
    'writing': '设定与素材溯源、创作连续性、稿件版本和交付',
    'creative_learning': '学习记录、漫剧素材与练习、作品版本和交付',
    'learning': '学习目标、练习证据、掌握程度与复盘',
    'personal_projects': '个人项目、方法沉淀、资料边界和项目验收',
    'video_production': '选题、脚本、素材授权、成片检查；实际对外发布另核授权',
    'general': '按当前任务路由，事实检索、资料交付与程序任务分别验收',
    'software': '需求、代码、行为回归、实际运行与部署',
}
RULES = ('COMMON.md', 'WORKFLOW.md', '官制执行说明.md', '官制总纲.md', '职能分区.md',
         '风险条例.md', '工作区官制接入.md')


def digest(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def policy():
    data = json.loads(POLICY.read_text(encoding='utf-8'))
    if data.get('schema') != 1 or not isinstance(data.get('workspaces'), list) or not isinstance(data.get('excluded'), list):
        raise ValueError('接入策略格式无效')
    roots = [str(Path(x['path']).resolve()).casefold() for x in data['workspaces'] + data['excluded']]
    if len(roots) != len(set(roots)):
        raise ValueError('接入与排除范围不能重复')
    if any(x.get('profile') not in PROFILES for x in data['workspaces']):
        raise ValueError('未知工作区用途')
    auth = data['authorization']
    source = (BASE.parent / auth['path']).resolve()
    if not source.is_relative_to(BASE.parent.resolve()) or digest(source) != auth.get('sha256'):
        raise ValueError('用户接入依据缺失或版本已改变')
    evidence = json.loads(source.read_text(encoding='utf-8'))
    if evidence.get('source') != 'user_message' or evidence.get('approved') is not True or not evidence.get('quote'):
        raise ValueError('缺少用户明确接入依据')
    return data, evidence


def profile(workspace):
    root = Path(workspace).resolve()
    try:
        data, _ = policy()
        # 排除项优先于任何包含该路径的个人区和旧本地标记。
        excluded = [x for x in data['excluded'] if root.is_relative_to(Path(x['path']).resolve())]
        if excluded:
            return dict(max(excluded, key=lambda x: len(x['path'])), status='excluded')
        matched = [x for x in data['workspaces'] if root.is_relative_to(Path(x['path']).resolve())]
        if matched:
            row = max(matched, key=lambda x: len(x['path']))
            return dict(row, status='enabled', focus=PROFILES[row['profile']])
        return {'status': 'not_enabled', 'path': str(root)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {'status': 'policy_error', 'path': str(root), 'error': str(exc)}


def rules(workspace):
    result = profile(workspace)
    if result['status'] == 'enabled':
        result['canonical_sources'] = [{'path': str(BASE / name), 'sha256': digest(BASE / name)} for name in RULES]
        result['precedence'] = '系统与实际权限；用户最新明确更正/有效授权；COMMON/WORKFLOW及本区现行原规则；官制职责视图'
        result['historical_material'] = 'output报告与开源模板可查历史，不替代这些现行原件；本区业务规则继续生效'
    return result


def fingerprint():
    # 接入计划绑定当前已验收实现；知识库目录可用环境变量AGENT_GOVERNANCE_KB覆盖。
    kb = Path(os.environ.get('AGENT_GOVERNANCE_KB') or (BASE / 'knowledge-base'))
    sys.path.insert(0, str(kb))
    import runtime_version
    return runtime_version.validation_revision(kb)


def _changes(root, row, stamp):
    _, auth = policy()
    local_auth = dict(auth, workspace=str(root), profile=row['profile'], recorded_at=stamp,
                      policy_sha256=digest(POLICY))
    auth_path = '.workspace-memory/governance/enrollment-authorization.json'
    marker = {'enabled': True, 'source': 'user_message', 'quote': auth['quote'],
              'evidence': [auth_path], 'profile': row['profile'], 'policy_sha256': digest(POLICY)}
    additions = {
        'AGENTS.md': '\n\n' + ENTRY_MARKER + '\n## 个人官制接入\n\n'
            '本区已按用户明确指示接入。先读本套程序目录下的 `COMMON.md` 与 '
            '`工作区官制接入.md`；按实际cwd选择用途。规则只保留共用原件，'
            '本区业务规则继续有效。原件、MEMORY、台账、案卷和索引均留本区，不另建记忆或执行器。\n'
            '<!-- /personal-governance-v1 -->\n',
        'MEMORY.md': '\n\n<!-- personal-governance-enrollment-v1 -->\n'
            + stamp + ' 用户明确本区接入个人官制；当前用途为“' + row['name'] + '”。'
            '共用入口见AGENTS；本区原业务规则、资料和记忆位置继续有效。\n',
        'PROGRESS.md': '\n\n<!-- personal-governance-enrollment-v1 -->\n'
            + stamp + ' 官制技术入口接入：' + row['name'] + '；用户依据与接入标记在'
            '.workspace-memory/governance/。仅入口和职责路由，本区资料不迁移；'
            '未运行的接口/界面/真实三端验证不记通过。\n',
    }
    result = []
    for name, addition in additions.items():
        path = root / name
        before = path.read_bytes() if path.is_file() else b''
        text = before.decode('utf-8')
        if name == 'AGENTS.md' and row['profile'] == 'video_production':
            text = text.replace('# 公司账号视频 · 工作入口', '# 视频制作 · 工作入口', 1)
        marker_text = ENTRY_MARKER if name == 'AGENTS.md' else '<!-- personal-governance-enrollment-v1 -->'
        if marker_text not in text:
            text += addition
        result.append((name, before, text.encode('utf-8')))
    for name, value in ((auth_path, local_auth), ('.workspace-memory/governance/enabled.json', marker)):
        path = root / name
        before = path.read_bytes() if path.is_file() else b''
        # 已接入且依据相同则保持首次记录时间，重复应用不制造新版本。
        try:
            previous = json.loads(before.decode('utf-8'))
            compare = dict(previous)
            compare.pop('recorded_at', None)
            expected = dict(value)
            expected.pop('recorded_at', None)
            unchanged = compare == expected
        except (ValueError, UnicodeError):
            unchanged = False
        after = before if unchanged else (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        result.append((name, before, after))
    return result


def _hash_bytes(value):
    return hashlib.sha256(value).hexdigest()


def prepare():
    data, _ = policy()
    stamp = control.now()
    result = {'schema': 1, 'id': uuid.uuid4().hex, 'prepared_at': stamp,
              'validation_revision': fingerprint(), 'policy_sha256': digest(POLICY), 'items': [],
              'excluded': data['excluded']}
    for row in data['workspaces']:
        root = Path(row['path']).resolve()
        if not root.is_dir():
            raise ValueError('登记工作区不存在：' + str(root))
        changes = _changes(root, row, stamp)
        result['items'].append(dict(row, files=[{'path': name, 'existed': (root / name).is_file(), 'before': _hash_bytes(before),
                                                'after': _hash_bytes(after)} for name, before, after in changes]))
    return result


def apply_item(item, plan):
    root = Path(item['path']).resolve()
    row = profile(root)
    if row['status'] != 'enabled' or Path(row['path']).resolve() != root:
        raise ValueError('禁止向未接入区、子目录或公司排除区应用')
    if any(item.get(k) != row[k] for k in ('name', 'profile')):
        raise ValueError('工作区用途已变化，请重新准备')
    changes = _changes(root, row, plan['prepared_at'])
    expected = item['files']
    if [x['path'] for x in expected] != [x[0] for x in changes]:
        raise ValueError('应用文件清单被修改')
    # 不接受计划携带任意正文或路径；从当前已验收实现重新生成正文。
    for entry, (name, before, after) in zip(expected, changes):
        if _hash_bytes(before) == entry['after']:
            continue
        if ((root / name).is_file() != entry.get('existed') or
                _hash_bytes(before) != entry['before'] or _hash_bytes(after) != entry['after']):
            raise ValueError('原文件已变化，停止覆盖：' + str(root / name))
    if all(_hash_bytes(before) == entry['after'] for entry, (_, before, _) in zip(expected, changes)):
        return {'status': 'done', 'unchanged': True, 'workspace': str(root)}
    token = control.claim([root / 'AGENTS.md', root / 'MEMORY.md', root / 'PROGRESS.md',
                           root / '.workspace-memory/governance',
                           root / '.workspace-memory/backups/governance-enrollment'],
                          'governance-enrollment', '用户明确授权个人工作区官制接入', state=root / '.workspace-memory')
    try:
        for entry, (name, before, after) in zip(expected, changes):
            path = root / name
            actual = path.read_bytes() if path.is_file() else b''
            if _hash_bytes(actual) == entry['after']:
                continue
            if actual != before or path.is_file() != entry.get('existed'):
                raise ValueError('登记占用后文件已变化，停止覆盖：' + str(path))
            backup = root / '.workspace-memory/backups/governance-enrollment' / plan['id'] / name
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                backup.write_bytes(before)
            elif backup.read_bytes() != before:
                raise ValueError('已有备份内容冲突，停止覆盖')
            control.atomic(path, after)
        return {'status': 'done', 'workspace': str(root), 'backup': str(root / '.workspace-memory/backups/governance-enrollment' / plan['id']),
                'knowledge_sync': 'pending_finalization', 'continuity': 'pending_finalization'}
    finally:
        control.release(token['token'], state=root / '.workspace-memory')


def apply(plan):
    if (plan.get('schema') != 1 or plan.get('validation_revision') != fingerprint()
            or plan.get('policy_sha256') != digest(POLICY)):
        raise ValueError('共用实现、验收或策略已变化，旧计划失效')
    if len(plan.get('id', '')) != 32 or any(c not in '0123456789abcdef' for c in plan['id']):
        raise ValueError('无效接入计划编号')
    dt.datetime.fromisoformat(plan['prepared_at'])
    data, _ = policy()
    if [str(Path(x['path']).resolve()) for x in plan['items']] != [str(Path(x['path']).resolve()) for x in data['workspaces']]:
        raise ValueError('计划工作区范围被修改')
    results = []
    for item in plan['items']:
        try:
            result = apply_item(item, plan)
        except (OSError, ValueError, RuntimeError) as exc:
            result = {'status': 'blocked', 'workspace': item['path'], 'error': type(exc).__name__ + ': ' + str(exc)}
        results.append(result)
    return {'schema': 1, 'plan_id': plan['id'], 'at': control.now(), 'results': results,
            'excluded': data['excluded'], 'complete': all(x['status'] == 'done' for x in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('check', 'rules'):
        p = sub.add_parser(command)
        p.add_argument('--workspace', default=str(Path.cwd()))
    p = sub.add_parser('prepare'); p.add_argument('--output', required=True)
    p = sub.add_parser('apply'); p.add_argument('--plan', required=True); p.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            result = prepare(); control.save(Path(args.output), result)
        elif args.command == 'apply':
            result = apply(json.loads(Path(args.plan).read_text(encoding='utf-8')))
            # 作者在用版本此处会接入个人收尾程序就地刷新知识库；公开副本不包含该程序。
            control.save(Path(args.output), result)
        else:
            result = rules(args.workspace) if args.command == 'rules' else profile(args.workspace)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get('complete', True) and result.get('status') not in ('policy_error',) else 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr); return 2


if __name__ == '__main__':
    sys.exit(main())
