"""通用版本指纹：对目录内文件做散列，供 knowledge_base 适配器与接入计划绑定实现版本。

作者在用版本会把知识库程序与 development 流程程序一起纳入散列；本通用实现只覆盖
本目录（不递归进隐藏目录与 __pycache__），接口保持一致：revision(base) 与
validation_revision(base) 都返回 20 位十六进制摘要。
"""
import hashlib
from pathlib import Path

_SKIP = {'__pycache__', '.git', '.mimosa'}


def _files(base):
    return sorted(p for p in Path(base).rglob('*')
                  if p.is_file() and not (set(p.parts) & _SKIP) and p.suffix != '.pyc')


def revision(base):
    digest = hashlib.sha256()
    for path in _files(base):
        digest.update(str(path.relative_to(base)).encode('utf-8') + b'\0')
        digest.update(path.read_bytes())
    return digest.hexdigest()[:20]


def validation_revision(base):
    """验证规则或程序文件任一变化，旧验证报告不再放行。"""
    return revision(base)
