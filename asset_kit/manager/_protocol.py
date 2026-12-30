from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from graphic_kit.textures.texture import Texture
from io_kit.io_backend import IOBackend
from io_kit.path_resolver import PathResolver

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry
from ..bundles.loader import BundleLoader
from ..io.media_asset_io import MediaAssetIO
from ..localization import LocalizationStore
from ..screen_metrics import ScreenMetrics

ReloadHandler = Callable[[AssetEntry[Any], Path, CacheScope], None]


class AssetManagerProtocol(Protocol):
    EXTS_BY_KIND: dict[str, tuple[str, ...]]
    metrics: ScreenMetrics
    resolver: PathResolver
    io: IOBackend
    media: MediaAssetIO
    cache: AssetCache
    bundles: BundleLoader
    l10n: LocalizationStore

    def register_reload_handler(self, kinds: Iterable[str], handler: ReloadHandler) -> None: ...
    def resolve_path(self, kind: str, path_or_name: str | Path) -> Path: ...
    def get_paths(self, kind: str) -> list[Path]: ...
    def list_assets(self, kind: str) -> list[str]: ...
    def load_data(
        self,
        kind: str,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any: ...
    def save_data(
        self,
        obj: Any,
        target: str | Path,
        kind: str,
        fmt: str = 'json',
    ) -> Path: ...
    def _evict_kind(self, kind: str, name: str | None = None) -> None: ...
    def load_texture(
        self,
        target: str | Path,
        kinds: Iterable[str] = ('textures', 'images', 'icons'),
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Texture | None: ...
    def load_bundle(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]: ...
    def _commit_parsed_bundle(
        self,
        parsed: dict[str, dict[str, Any]],
        *,
        scope: CacheScope = CacheScope.LOCAL,
        source_path: Path | None = None,
    ) -> dict[str, Any]: ...
