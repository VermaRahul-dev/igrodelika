from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any


class PyScriptBlueprint:
    """Compiled AI script blueprint exposing a `think(self, ctx)` function."""

    __slots__ = ('think_fn', 'source_path')

    def __init__(self, think_fn: Callable[[Any, Any], None], source_path: Path | None = None) -> None:
        self.think_fn: Callable[[Any, Any], None] = think_fn
        self.source_path: Path | None = source_path

    def tick(self, owner: Any, ctx: Any) -> None:
        self.think_fn(owner, ctx)


def compile_python_ai(source: str, path: Path) -> PyScriptBlueprint:
    """Compile Python source (native `.py` or transpiled by `syntax`) into `PyScriptBlueprint`."""
    namespace: dict[str, Any] = {}
    code = compile(source, str(path), 'exec')
    exec(code, namespace)
    think_fn = namespace.get('think')
    if not callable(think_fn):
        raise ValueError(f'AI script {path} must define callable `think(self, ctx)`')
    return PyScriptBlueprint(think_fn, source_path=path)


__all__ = [
    'PyScriptBlueprint',
    'compile_python_ai',
]
