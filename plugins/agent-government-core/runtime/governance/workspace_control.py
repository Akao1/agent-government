"""三端共用登记、合作占用、待同步队列及有散列保护的部署。无提权或权限修改。"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid
import time
from contextlib import contextmanager

BASE = Path(__file__).resolve().parent
STATE = BASE / '.coordination'
MARKER = '<!-- shared-workflow-v1 -->'
END = '<!-- /shared-workflow-v1 -->'


def now():
    return dt.datetime.now().astimezone().isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def save(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8'))


def registry():
    return json.loads((BASE / 'workspaces.json').read_text(encoding='utf-8'))


def key(path):
    return str(Path(path).resolve()).casefold()


@contextmanager
def lock_registry(folder, timeout=5):
    """Serialize the overlap check and mutation across all three tools."""
    with (Path(folder)/'.registry.lock').open('a+b') as stream:
        if stream.tell()==0:stream.write(b'0');stream.flush()
        deadline=time.monotonic()+timeout
        while True:
            try:
                stream.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except (OSError,BlockingIOError):
                if time.monotonic()>=deadline:raise TimeoutError('占用登记正在更新，请稍后重试')
                time.sleep(.02)
        try:yield
        finally:
            stream.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(),fcntl.LOCK_UN)


def overlapping(a,b):
    a,b=Path(key(a)),Path(key(b))
    return a.is_relative_to(b) or b.is_relative_to(a)


def claim(files, owner, task, state=None, workspace=None):
    if state is None:
        root = workspace_root(workspace or os.getcwd())
        if any(not Path(p).resolve().is_relative_to(root) for p in files):
            raise ValueError('占用文件必须属于当前工作区')
        state = root / '.workspace-memory'
    token = uuid.uuid4().hex
    folder = Path(state) / 'locks'
    folder.mkdir(parents=True, exist_ok=True)
    resources=sorted({key(p) for p in files})
    if not resources:raise ValueError('必须提供占用路径')
    with lock_registry(folder):
        existing=[json.loads(p.read_text(encoding='utf-8')) for p in folder.glob('*.json')]
        for resource in resources:
            for item in existing:
                if overlapping(resource,item['resource']):
                    raise RuntimeError('文件或上/下级目录已被占用：'+json.dumps(item,ensure_ascii=False))
        held=[]
        try:
            for resource in resources:
                path=folder/(sha(resource.encode())+'.json')
                payload={'token':token,'owner':owner,'task':task,'resource':resource,'created_at':now()}
                with path.open('x', encoding='utf-8') as f:
                    json.dump(payload, f, ensure_ascii=False)
                held.append(path)
            return {'token':token,'owner':owner,'files':len(held)}
        except Exception:
            for path in held:path.unlink()
            raise


def release(token, state=None, workspace=None):
    state = Path(state) if state is not None else workspace_root(workspace or os.getcwd()) / '.workspace-memory'
    folder=state/'locks'
    if not folder.is_dir():return 0
    count = 0
    with lock_registry(folder):
        for path in folder.glob('*.json'):
            if json.loads(path.read_text(encoding='utf-8')).get('token') == token:
                path.unlink()
                count += 1
    return count


def managed(text, block):
    if MARKER in text:
        if text.count(MARKER) != 1 or text.count(END) != 1:
            raise ValueError('共用规则标记不完整或重复，停止覆盖')
        start, finish = text.index(MARKER), text.index(END) + len(END)
        return text[:start] + block + text[finish:]
    return text.rstrip() + '\n\n' + block + '\n'


def entry_block():
    return (MARKER + '\n## 三端共用入口（现行）\n\n'
            '先读取本套程序目录下的 `COMMON.md`，涉及开发/修复/发布再读取 '
            '同目录的 `WORKFLOW.md`。本节覆盖旧文本中冲突的权限、固定工作区、'
            '来源范围、项目记忆位置/读取范围和台账更新指引；项目业务规则继续有效。\n\n'
            '工作区以环境实际cwd为准。先读当前根PROGRESS.md末尾，修改前重读文件并登记占用；'
            '项目记忆写本区MEMORY.md，三端共用；交接/样本/占用就地保存。'
            '项目事实只从本区原件和记忆读取；全局历史项目条目不加载为当前项目记忆，'
            '也不把本区项目状态自动追加到全局偏好。全局稳定偏好仅在用户明确跨区适用时按需读取。'
            '默认检索严格限定当前工作区，用户明确跨区时才扩大。'
            '无权限则保存本工作区待同步队列，不修改权限设置。'
            '事实查询先检索并核原文；任务完成追加实际验证和运行状态。'
            '同一任务以最新明确更正为准。\n' + END)


def clean_legacy(text, path):
    if '.zcode' in str(path):
        text = text.replace('写需切到完全权限（danger-full-access）',
                            '写入受当前会话权限约束，无权限时登记待同步（见现行共用入口）')
    if '.dsh' in str(path):
        text = re.sub(r'## DSH 特有环境说明.*?(?=\n## 综合知识库自动检索)',
                      '## DSH环境边界（现行）\n\n以当前环境实际工作区和权限为准；'
                      '共享记忆无法写入时登记本工作区待同步队列。'
                      '不调整沙箱、ACL或审批设置。旧P92/P93是历史环境记录，不是当前权限操作指引。\n\n',
                      text, flags=re.S)
    return text


def workspace_root(path, cfg=None):
    cfg = cfg or registry()
    path = Path(path).resolve()
    candidates = [Path(w['path']).resolve() for w in cfg['workspaces']
                  if path.is_relative_to(Path(w['path']).resolve())]
    if not candidates:
        raise ValueError('工作区未登记，不能写入其他区记忆：' + str(path))
    return max(candidates, key=lambda p: len(p.parts))


def memory_text(root):
    return ('# 本工作区共享记忆\n\n工作区：' + str(root) + '\n\n'
            'Codex、ZCode、DSH、Antigravity共用本文件。本区事实、决定和待办保存在本区；'
            '不从其他工作区推定本区事实，不自动上传全局记忆。\n\n'
            '先读AGENTS.md、PROGRESS.md末尾及项目现行规则。既有客户备忘录、'
            '写作设定和项目事实文件仍是原位置的权威来源，不复制成另一版本。\n\n'
            '## 已确认事实与决定\n\n尚未整理；不得据此认为此前没有事实或工作。'
            '追加时带日期、来源和明确适用范围。\n\n'
            '## 待办与交接\n\n任务细节见PROGRESS.md；交接见本区HANDOFF.md（需要时追加）。\n')


def prepare(base=BASE, cfg=None, render_only=False):
    cfg = cfg or registry()
    folder = Path(base) / '.coordination' / 'deployment'
    if not render_only:
        folder.mkdir(parents=True, exist_ok=True)
    changes = []
    rendered = {}
    block = entry_block()

    def add(path, content, kind):
        path = Path(path).resolve()
        before = path.read_bytes() if path.exists() else None
        after = content.encode('utf-8')
        rendered[key(path)] = after
        if before == after:
            return
        changes.append({'path': str(path), 'kind': kind, 'before_sha256': sha(before) if before is not None else None,
                        'after_sha256': sha(after)})

    for item in cfg['workspaces']:
        root = Path(item['path'])
        if not root.is_dir():
            raise FileNotFoundError('登记的工作区不存在，不自动创建：' + str(root))
        p = root / 'AGENTS.md'
        text = p.read_text(encoding='utf-8-sig') if p.exists() else '# ' + item['name'] + ' · 工作入口\n'
        add(p, managed(text, block), 'workspace_entry')
        p = root / 'MEMORY.md'
        if not p.exists():
            add(p, memory_text(root.resolve()), 'new_memory')
        p = root / 'PROGRESS.md'
        if not p.exists():
            add(p, '# 工作区任务台账\n\n当前工作区：' + str(root) + '\n\n'
                '原有文件和历史工作未据此认定完成。新任务按日期追加，交接读取最新记录。\n\n'
                '| 日期 | 任务 | 状态 | 证据与下一步 |\n|---|---|---|---|\n'
                '| 2026-10-20 | 三端共用入口接入 | 入口已建立 | '
                '读取本套程序目录下的COMMON.md；代码、接口和界面另行验收。 |\n', 'new_ledger')
    for name in cfg['global_rules']:
        p = Path(name)
        text = p.read_text(encoding='utf-8-sig') if p.exists() else '# 三端共用用户入口\n'
        add(p, managed(clean_legacy(text, p), block), 'global_entry')
    memory = Path(cfg['memory_root']) / 'PROGRESS.md'
    original = memory.read_text(encoding='utf-8-sig') if memory.exists() else '# 全局工作区索引\n'
    begin, end = '<!-- workspace-index-v1 -->', '<!-- /workspace-index-v1 -->'
    rows = [begin, '## 当前工作区导航（仅路径）', '',
            '项目记忆和状态保存在各自工作区；旧状态摘要仅为历史，不作为现行依据。', '',
            '| 工作区 | 台账 | 本区共享记忆 |', '|---|---|---|']
    for item in cfg['workspaces']:
        p = Path(item['path']) / 'PROGRESS.md'
        rows.append('| ' + item['path'] + ' | ' + str(p) + ' | ' + str(p.parent / 'MEMORY.md') + ' |')
    rows.append(end)
    new = '\n'.join(rows)
    if begin in original:
        original = re.sub(re.escape(begin) + '.*?' + re.escape(end), lambda _: new, original, flags=re.S)
    else:
        original = original.split('\n', 1)[0] + '\n\n' + new + '\n\n' + original.partition('\n')[2]
    add(memory, original, 'global_index')
    if render_only:
        return rendered
    result = {'prepared_at': now(), 'changes': changes}
    save(folder / 'plan.json', result)
    return result


def render_changes(cfg):
    return prepare(cfg=cfg, render_only=True)


def allowed_targets(cfg):
    return {key(Path(w['path']) / n) for w in cfg['workspaces'] for n in ('AGENTS.md', 'PROGRESS.md', 'MEMORY.md')} | {
        key(p) for p in cfg['global_rules']} | {key(Path(cfg['memory_root']) / 'PROGRESS.md')}


def apply_plan(base=BASE, cfg=None, local_only=False, local_root=None):
    cfg = cfg or registry()
    folder = Path(base) / '.coordination' / 'deployment'
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    root = Path(local_root or BASE.parent).resolve()
    selected, pending = [], []
    for change in plan['changes']:
        path = Path(change['path']).resolve()
        if key(path) not in allowed_targets(cfg):
            raise ValueError('计划包含未登记的修改目标')
        if local_only and not path.is_relative_to(root):
            pending.append({'path': str(path), 'status': 'pending_permission_context'})
            continue
        actual = sha(path.read_bytes()) if path.exists() else None
        if actual == change['after_sha256']:
            continue
        if actual != change['before_sha256']:
            raise RuntimeError('文件已被其他工具修改，需重新prepare：' + str(path))
        selected.append((path, change))
    # 重新在内存计算内容，不把其他区原文件或备份存入部署区。
    preview = render_changes(cfg)
    selected = [(p, preview[key(p)], change) for p, change in selected]
    if any(sha(after) != change['after_sha256'] for _, after, change in selected):
        raise RuntimeError('计划内容已变化，请重新prepare')
    held = claim([p for p, _, _ in selected], 'deployment', '共用入口部署', Path(base) / '.coordination')
    changed = []
    backup_id = 'deployment-' + uuid.uuid4().hex
    backups = []
    try:
        # 获得占用后再次核对，避免准备和写入之间发生改动。
        for path, after, change in selected:
            before = path.read_bytes() if path.exists() else None
            if (sha(before) if before is not None else None) != change['before_sha256']:
                raise RuntimeError('占用后文件发生改变：' + str(path))
            if before is not None:
                try:
                    owner = workspace_root(path, cfg)
                except ValueError:
                    owner = path.parent
                backup = owner / '.workspace-memory' / 'backups' / backup_id / path.name
                atomic(backup, before)
                backups.append(str(backup))
            atomic(path, after)
            changed.append((path, before))
    except Exception:
        for path, before in reversed(changed):
            if before is None:
                path.unlink()
            else:
                atomic(path, before)
        raise
    finally:
        release(held['token'], Path(base) / '.coordination')
    result = {'at': now(), 'applied': [str(p) for p, _ in changed], 'pending': pending,
              'backups': backups, 'complete': not pending}
    save(folder / 'result.json', result)
    return result


def queue(target, entry, workspace, cfg=None):
    root = workspace_root(workspace, cfg)
    if target not in ('memory', 'pitfalls', 'handoff') or not entry.strip():
        raise ValueError('无效同步目标或空记录')
    ident = sha((target + '\0' + entry.strip()).encode())
    folder = root / '.workspace-memory' / 'pending'
    path = folder / (ident + '.json')
    folder.mkdir(parents=True, exist_ok=True)
    value = {'id': ident, 'workspace': str(root), 'target': target, 'entry': entry.strip(), 'created_at': now(), 'status': 'pending'}
    try:
        with path.open('x', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
    except FileExistsError:
        value = json.loads(path.read_text(encoding='utf-8'))
    return value


def sync(workspace, cfg=None):
    cfg = cfg or registry()
    root = workspace_root(workspace, cfg)
    folders = [root / '.workspace-memory' / 'pending']
    targets = {'memory': 'MEMORY.md', 'pitfalls': 'PITFALLS.md', 'handoff': 'HANDOFF.md'}
    results = []
    for folder in folders:
        for path in folder.glob('*.json'):
            item = json.loads(path.read_text(encoding='utf-8'))
            if item.get('status') != 'pending':
                continue
            token = None
            try:
                if key(item['workspace']) != key(root):
                    raise ValueError('队列所属工作区不匹配')
                target = root / targets[item['target']]
                expected = sha((item['target'] + '\0' + item['entry'].strip()).encode())
                if item['id'] != expected:
                    raise ValueError('待同步记录散列不符')
                token = claim([target], 'memory-sync', item['id'], state=root / '.workspace-memory')['token']
                current = target.read_text(encoding='utf-8-sig') if target.exists() else ''
                if item['entry'] not in current:
                    with target.open('a', encoding='utf-8', newline='') as f:
                        f.write('\n' + item['entry'] + '\n')
                item.update(status='synced', synced_at=now())
                save(path, item)
                results.append({'id': item['id'], 'status': 'synced'})
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                results.append({'id': item.get('id'), 'status': 'pending', 'reason': str(exc)})
            finally:
                if token:
                    release(token, state=root / '.workspace-memory')
    return results


def status():
    cfg = registry()
    # 知识库目录可用环境变量覆盖；未提供sources.json时视为未配置旧版跨区来源。
    kb = Path(os.environ.get('AGENT_GOVERNANCE_KB') or (BASE / 'knowledge-base'))
    sources_file = kb / 'sources.json'
    sources = json.loads(sources_file.read_text(encoding='utf-8'))['sources'] if sources_file.is_file() else []
    output = []
    for item in cfg['workspaces']:
        root = Path(item['path'])
        p = root / 'AGENTS.md'
        text = p.read_text(encoding='utf-8-sig') if p.exists() else ''
        output.append({'path': str(root), 'entry': entry_block() in text,
                       'ledger': (root / 'PROGRESS.md').exists(),
                       'memory': (root / 'MEMORY.md').exists(),
                       'retrieval_mode':'workspace_local',
                       'local_index_exists':(root/'.workspace-memory/knowledge/index-v2.sqlite3').is_file(),
                       'legacy_cross_source_configured':any(root.resolve().is_relative_to(Path(s['path']).resolve()) for s in sources)})
    return {'at': now(), 'workspaces': output,
            'global_entries': [{'path': p, 'entry': Path(p).exists() and entry_block() in Path(p).read_text(encoding='utf-8-sig')}
                               for p in cfg['global_rules']],
            'locks': [json.loads(p.read_text(encoding='utf-8')) for w in cfg['workspaces']
                      for p in (Path(w['path'])/'.workspace-memory/locks').glob('*.json')]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p=sub.add_parser('status');p.add_argument('--check',action='store_true')
    sub.add_parser('prepare')
    p = sub.add_parser('sync'); p.add_argument('--workspace', required=True)
    p = sub.add_parser('apply'); p.add_argument('--local-only', action='store_true')
    p = sub.add_parser('claim'); p.add_argument('--workspace', required=True); p.add_argument('--owner', required=True); p.add_argument('--task', required=True); p.add_argument('--files', nargs='+', required=True)
    p = sub.add_parser('release'); p.add_argument('--workspace', required=True); p.add_argument('--token', required=True)
    p = sub.add_parser('queue'); p.add_argument('--workspace', required=True); p.add_argument('--target', required=True); p.add_argument('--entry', required=True)
    a = parser.parse_args()
    if a.command == 'prepare':
        r = prepare(); r = {'prepared_at': r['prepared_at'], 'changes': len(r['changes'])}
    elif a.command == 'apply': r = apply_plan(local_only=a.local_only)
    elif a.command == 'claim': r = claim(a.files, a.owner, a.task, workspace=a.workspace)
    elif a.command == 'release': r = {'released': release(a.token, workspace=a.workspace)}
    elif a.command == 'queue': r = queue(a.target, a.entry, a.workspace)
    elif a.command == 'sync': r = sync(a.workspace)
    else: r = status()
    print(json.dumps(r, ensure_ascii=False, indent=2))
    if a.command=='status' and a.check:
        if any(not (x['entry'] and x['ledger'] and x['memory']) for x in r['workspaces']) or any(not x['entry'] for x in r['global_entries']):return 2
    if isinstance(r, dict) and r.get('complete') is False: return 2
    if a.command == 'sync' and any(x['status'] != 'synced' for x in r): return 2
    return 0


if __name__ == '__main__':
    try: sys.exit(main())
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)}, ensure_ascii=False))
        sys.exit(1)
