from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from graphic_kit.textures.texture import Texture
from io_kit.io_backend import IOBackend

from ..asset_cache import CacheScope
from ..io.media_asset_io import MediaAssetIO
from ..stores.script_store import ScriptStore

@dataclass
class BundleParseState:
    """Mutable accumulator populated by section handlers during a single manifest parse."""
    tex_names: list[str] = field(default_factory=list)
    sliced_tex_names: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

@dataclass(frozen=True)
class BundleContext:
    """Immutable run configuration paired with a mutable parse state accumulator."""
    io: IOBackend
    default_name: str
    media: MediaAssetIO | None = None
    scripts: ScriptStore | None = None
    scope: CacheScope = CacheScope.LOCAL
    force: bool = False
    resolve_texture: Callable[[str], Texture | None] = lambda _name: None
    state: BundleParseState = field(default_factory=BundleParseState)

    @property
    def tex_names(self) -> list[str]:
        return self.state.tex_names

    @property
    def sliced_tex_names(self) -> list[str]:
        return self.state.sliced_tex_names

    @property
    def extra(self) -> dict[str, Any]:
        return self.state.extra

class BundleSectionHandler(Protocol):
    """Protocol for stateless manifest section parsers."""
    priority: int
    kind: str

    def can_handle(self, section_key: str) -> bool: ...
    def handle(self, section_key: str, value: Any, ctx: BundleContext) -> dict[str, Any]: ...

__all__ = [
    'BundleContext',
    'BundleParseState',
    'BundleSectionHandler',
]
