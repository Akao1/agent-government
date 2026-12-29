"""把验收绑定到被测项目。只核报告与证据，不代替执行测试或人工目检。"""
import hashlib
import json
import os
from pathlib import Path
import sys

# knowledge_base适配器指向的已验收程序目录；可用环境变量AGENT_GOVERNANCE_KB覆盖。
# 该目录需提供runtime_version模块（本副本在knowledge-base/下附通用实现）。
KB = Path(os.environ.get('AGENT_GOVERNANCE_KB') or (Path(__file__).resolve().parent / 'knowledge-base'))


def unbound(workspace):
    return {'adapter': 'unbound', 'root': str(Path(workspace).resolve()),
            'reason': '可先需求、设计及实现；回归前用bind-project显式绑定本区被测文件与必需验收'}


def proof(root, value):
    root = Path(root).resolve()
    if not isinstance(value,(str,Path)) or not str(value).strip():
        raise ValueError('需提供非空的本区证据路径')
    path = Path(value)
    path = (root / path).resolve() if not path.is_absolute() else path.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('证据必须是本区已有文件：' + str(path))
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def bind(workspace, config=None):
    if config is None:
        return {'adapter': 'knowledge_base', 'id': 'knowledge-base', 'root': str(KB.resolve())}
    if not isinstance(config,dict):raise ValueError('项目绑定必须为JSON对象')
    config = dict(config)
    if config.get('adapter') == 'knowledge_base':
        if Path(config.get('root', KB)).resolve() != KB.resolve():
            raise ValueError('knowledge_base适配器只能用于真实知识库程序')
        return bind(workspace)
    if config.get('adapter') != 'files' or not str(config.get('id', '')).strip():
        raise ValueError('通用项目需指定files适配器和project id')
    root = Path(config.get('root', workspace)).resolve()
    if not root.is_relative_to(Path(workspace).resolve()):
        raise ValueError('被测项目必须属于任务工作区')
    config['root'] = str(root)
    for group in ('source_files', 'validation_files'):
        if not isinstance(config.get(group), list) or not config[group]:
            raise ValueError('项目需明确' + group)
        config[group] = sorted(set(config[group]))
        for name in config[group]:
            path = Path(name)
            if path.is_absolute() or not (root / path).resolve().is_relative_to(root) or not (root / path).is_file():
                raise ValueError('项目文件必须是根目录内已有的相对文件：' + str(name))
    required = config.get('required_checks', {})
    if not all(isinstance(required.get(scope), list) and required[scope]
               and all(isinstance(name, str) and name.strip() for name in required[scope])
               for scope in ('offline', 'live')):
        raise ValueError('项目需明确offline/live各自必需检查')
    return config


def current(project):
    if project.get('adapter') == 'unbound':
        raise ValueError('被测项目尚未绑定；回归前使用bind-project或govern的project字段，不套知识库报告')
    if project.get('adapter') == 'knowledge_base':
        sys.path.insert(0, str(KB))
        import runtime_version
        return {'revision': runtime_version.revision(KB),
                'validation_revision': runtime_version.validation_revision(KB)}
    root = Path(project['root'])
    prefix = json.dumps(project, sort_keys=True, ensure_ascii=False).encode('utf-8')
    def fingerprint(names):
        digest = hashlib.sha256(prefix)
        for name in sorted(set(names)):
            path = (root / name).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file():
                raise ValueError('项目源文件已缺失或越界：' + name)
            digest.update(name.encode('utf-8') + b'\0' + path.read_bytes())
        return digest.hexdigest()
    return {'revision': fingerprint(project['source_files']),
            'validation_revision': fingerprint(project['source_files'] + project['validation_files'])}


def checked(workspace, value, project=None, live=False):
    project = project or bind(workspace)
    item = proof(workspace, value or '__missing_report__')
    report = json.loads(Path(item['path']).read_text(encoding='utf-8'))
    version = current(project)
    checks = report.get('checks')
    valid = (report.get('ok') is True and all(report.get(k) == v for k, v in version.items())
             and isinstance(checks, list) and bool(checks)
             and all(isinstance(c, dict) and c.get('name') and c.get('status') for c in checks))
    if not valid:
        raise ValueError('当前项目版本必需验收未通过，不能沿用旧报告')
    names = [c['name'] for c in checks]
    if len(set(names)) != len(names):
        raise ValueError('检查名称重复，不能用重复项掩盖缺项')
    if live:
        valid = report.get('scope') == 'live' and report.get('release_ready') is True
        valid = valid and all(c['status'] == 'pass' for c in checks)
    else:
        valid = report.get('scope') in ('offline', 'live') and all(
            c['status'] == 'pass' or (project['adapter'] == 'knowledge_base'
            and c['name'] == '运行验收' and c['status'] == 'not_run') for c in checks)
    if project['adapter'] == 'files':
        valid = valid and report.get('project_id') == project['id']
        valid = valid and Path(report.get('project_root', '')).resolve() == Path(project['root']).resolve()
        valid = valid and set(project['required_checks']['live' if live else 'offline']).issubset(names)
        for check in checks:
            if check['status'] != 'pass':
                continue
            if not check.get('evidence'):
                raise ValueError('项目检查通过须提供实际证据：' + check['name'])
            for entry in check['evidence']:
                if not isinstance(entry,dict) or not entry.get('sha256'):
                    raise ValueError('通用项目证据须带测试当时的path和sha256')
                actual = proof(workspace, entry['path'] if isinstance(entry, dict) else entry)
                if isinstance(entry, dict) and entry.get('sha256') != actual['sha256']:
                    raise ValueError('检查证据已变化，必须重新验证')
    if not valid:
        raise ValueError('报告与被测项目、必需检查或运行范围不一致')
    return report
