from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from io_kit.io_backend import IOBackend

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin

ScriptCompiler = Callable[[str, Path], Any]

class ScriptStore:
    """Domain store for loading, compiling, and caching AI/behavior scripts (`assets/ai/`)."""

    def __init__(self, io: IOBackend, cache: AssetCache) -> None:
        self.io: IOBackend = io
        self.cache: AssetCache = cache
        self._compilers: dict[str, ScriptCompiler] = {}

    def register_compiler(self, ext: str, compiler: ScriptCompiler) -> None:
        """Register a compiler function `(source_text, path) -> compiled_blueprint`."""
        key = str(ext).strip().lower()
        if not key.startswith('.'):
            key = f'.{key}'
        self._compilers[key] = compiler

    def load(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any:
        """Load and compile an AI script by logical name or path."""
        key = str(target).strip()
        if not force:
            cached = self.cache.get('ai', key)
            if cached is not None:
                return cached.value

        resolved = self.io.resolve(target, kind='ai')
        ext = resolved.suffix.lower()
        raw = self.io.load(resolved, as_type=str)

        compiler = self._compilers.get(ext)
        compiled = compiler(raw, resolved) if compiler is not None else raw

        aliases = tuple(dict.fromkeys((key, resolved.stem)))
        self.cache.put(
            AssetEntry(
                kind='ai',
                origin=AssetOrigin.FILE,
                value=compiled,
                aliases=aliases,
                source_path=resolved,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return compiled

__all__ = [
    'ScriptCompiler',
    'ScriptStore',
]
