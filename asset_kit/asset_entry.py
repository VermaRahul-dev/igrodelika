from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Generic, TypeVar

T = TypeVar('T')

class AssetOrigin(StrEnum):
    """Source or creation method of a cached asset."""

    FILE = 'file'          # Loaded directly from disk (e.g. duck1.png, boss_icon.png)
    REGION = 'region'      # Sub-region sliced from a texture atlas (e.g. duck_sheet:duck_1)
    GLYPH = 'glyph'        # Generated from an icon font (e.g. mdi:bomb)
    CLIP = 'clip'          # Animation clip metadata/frames (e.g. duck, fly_slow)
    PROCEDURAL = 'proc'    # Generated at runtime in code

@dataclass(frozen=True, slots=True)
class GeneratorSpec:
    """Recipe describing a procedurally generated asset (algorithm + parameters)."""

    algorithm: str
    params: dict[str, Any] = field(default_factory=dict)
    context_sensitive: bool = False

    def cache_key(self) -> str:
        """Deterministic lookup key for deduplicating identical generator calls."""
        if not self.params:
            return f'gen:{self.algorithm}'
        items = ','.join(f'{k}={self.params[k]!r}' for k in sorted(self.params))
        return f'gen:{self.algorithm}?{items}'

@dataclass(frozen=True, slots=True)
class AssetEntry(Generic[T]):
    """Single registry entry stored inside AssetCache.

    Attributes:
        kind: Asset category matching PathResolver
              ('textures', 'sfx', 'animations', 'fonts', 'lang', ...).
        origin: How the asset was obtained (AssetOrigin).
        value: The loaded resource instance (Texture, Sound, dict, etc.).
        aliases: All lookup keys pointing to this entry in the cache.
                 The first item (aliases[0]) is treated as the canonical name
                 used for re-resolving on locale/screen/density changes.
        source_path: Physical file path on disk (when origin == AssetOrigin.FILE).
                     Used to detect path changes during runtime context switches
                     or hot-reload checks.
        generator: Recipe metadata (when origin == AssetOrigin.PROCEDURAL).
                   Stores algorithm name and parameters used to build the asset.
    """

    kind: str
    origin: AssetOrigin
    value: T
    aliases: tuple[str, ...] = field(default_factory=tuple)
    source_path: Path | None = None
    generator: GeneratorSpec | None = None

    @property
    def primary_name(self) -> str | None:
        """Return the canonical asset name for re-resolving via PathResolver."""
        return self.aliases[0] if self.aliases else None

    def __repr__(self) -> str:
        val = self.value
        if isinstance(val, dict):
            val_repr = f'dict({len(val)} keys)'
        elif val is None:
            val_repr = 'None'
        else:
            val_repr = type(val).__name__

        gen_part = f', generator={self.generator.algorithm!r}' if self.generator is not None else ''
        return (
            f'AssetEntry(kind={self.kind!r}, origin={self.origin.value!r}, '
            f'value={val_repr}, aliases={self.aliases!r}{gen_part})'
        )

__all__ = [
    'AssetOrigin',
    'GeneratorSpec',
    'AssetEntry',
]
