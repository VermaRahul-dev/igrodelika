from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from io_kit.io_backend import IOBackend

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin

BundleLoaderFn = Callable[..., dict[str, Any]]


class WorldAssetStore:
    """Manages tilesets, tilemaps, declarative object prefabs, and world bundles."""

    def __init__(
        self,
        io: IOBackend,
        cache: AssetCache,
        *,
        load_bundle_fn: BundleLoaderFn | None = None,
    ) -> None:
        self.io = io
        self.cache = cache
        self._load_bundle_fn = load_bundle_fn

    def _require_bundle_loader(self) -> BundleLoaderFn:
        if self._load_bundle_fn is None:
            raise RuntimeError('Bundle loader callback is not configured on WorldAssetStore.')
        return self._load_bundle_fn

    # ------------------------------------------------------------------ #
    #  TileMaps & Tilesets
    # ------------------------------------------------------------------ #

    def load_tileset(
        self,
        name: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]:
        key = str(name).strip()
        if not force:
            cached = self.cache.get('tilesets', key)
            if cached is not None and isinstance(cached.value, dict):
                return cached.value.get('tileset', cached.value)

        resolved_path = self.io.resolve(name, kind='tilesets')
        raw = self.io.load(resolved_path, kind='tilesets')
        data = raw.get('tileset', raw) if isinstance(raw, dict) else {}

        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind='tilesets',
                origin=AssetOrigin.FILE,
                value=data,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return data

    def load_map_spec(
        self,
        name: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]:
        key = str(name).strip()
        if not force:
            cached = self.cache.get('tilemaps', key)
            if cached is not None and isinstance(cached.value, dict):
                return cached.value.get('map', cached.value)

        resolved_path = self.io.resolve(name, kind='tilemaps')
        raw = self.io.load(resolved_path, kind='tilemaps')
        data = raw.get('map', raw) if isinstance(raw, dict) else {}

        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind='tilemaps',
                origin=AssetOrigin.FILE,
                value=data,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return data

    # ------------------------------------------------------------------ #
    #  Object Types / Prefabs
    # ------------------------------------------------------------------ #

    def load_object_types(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """Load a manifest containing `object_type` or `object_types` and cache them."""
        loader = self._require_bundle_loader()
        parsed = loader(target, scope=scope, force=force)
        return dict(parsed.get('object_types', {}))

    def load_object_type(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]:
        """Load and return a single object prefab dict by name or path."""
        key = str(target).strip()
        if not force:
            cached = self.cache.get('object_types', key)
            if cached is not None and isinstance(cached.value, dict):
                return cached.value

        loaded = self.load_object_types(target, scope=scope, force=force)
        if key in loaded:
            return loaded[key]
        stem = Path(key).stem
        if stem in loaded:
            return loaded[stem]
        if loaded:
            return next(iter(loaded.values()))
        raise FileNotFoundError(f'No object_type entries found in {target!r}.')

    def get_object_type(self, name: str) -> dict[str, Any] | None:
        """Retrieve a previously cached object prefab dict by name, or None."""
        key = str(name).strip()
        if not key:
            return None
        cached = self.cache.get('object_types', key)
        if cached is not None and isinstance(cached.value, dict):
            return cached.value
        return None

    # ------------------------------------------------------------------ #
    #  World Bundles
    # ------------------------------------------------------------------ #

    def load_world_bundle(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]:
        key = str(target).strip()
        if not force:
            cached = self.cache.get('worlds', key)
            if cached is not None:
                return cached.value

        loader = self._require_bundle_loader()
        parsed = loader(target, scope=scope, force=force)
        worlds_bucket = parsed.get('worlds', {})
        if key in worlds_bucket:
            return worlds_bucket[key]
        stem = Path(key).stem
        if stem in worlds_bucket:
            return worlds_bucket[stem]
        if worlds_bucket:
            return next(iter(worlds_bucket.values()))
        raise FileNotFoundError(f'No world entries found in bundle {target!r}.')


__all__ = [
    'WorldAssetStore',
]
