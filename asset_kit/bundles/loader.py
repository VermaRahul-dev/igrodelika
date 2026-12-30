from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from graphic_kit.textures.texture import Texture
from io_kit.io_backend import IOBackend

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin
from ..io.media_asset_io import MediaAssetIO
from ..stores.script_store import ScriptStore
from .context import BundleContext, BundleSectionHandler
from .handlers import (
    AnimationSectionHandler,
    MapSectionHandler,
    ModelSectionHandler,
    ObjectTypeSectionHandler,
    ShaderSectionHandler,
    TextureSectionHandler,
    TilesetSectionHandler,
    WorldSectionHandler,
)


class BundleLoader:
    """Parses bundle manifests into normalized asset dictionaries and commits them to AssetCache."""

    DEFAULT_MANIFEST_KINDS: tuple[str, ...] = (
        'textures',
        'shaders',
        'animations',
        'images',
        'styles',
        'tilesets',
        'tilemaps',
        'models',
        'object_types',
        'worlds',
    )

    DEFAULT_SUFFIX_BY_KIND: dict[str, str] = {
        'models': '.model',
        'worlds': '.world',
        'shaders': '.shader',
        'object_types': '.object',
    }

    ORIGIN_BY_KIND: dict[str, AssetOrigin] = {
        'textures': AssetOrigin.FILE,
        'animations': AssetOrigin.CLIP,
        'tilesets': AssetOrigin.FILE,
        'tilemaps': AssetOrigin.FILE,
        'models': AssetOrigin.FILE,
        'animations3d': AssetOrigin.CLIP,
        'object_types': AssetOrigin.FILE,
        'worlds': AssetOrigin.FILE,
        'shaders': AssetOrigin.FILE,
        'ai': AssetOrigin.FILE,
    }

    def __init__(
        self,
        io: IOBackend,
        media: MediaAssetIO | None = None,
        cache: AssetCache | None = None,
        scripts: ScriptStore | None = None,
        handlers: list[BundleSectionHandler] | None = None,
    ) -> None:
        self.io = io
        self.media = media
        self.cache = cache
        self.scripts = scripts
        self._handlers: list[BundleSectionHandler] = []
        self._loaded_manifests: dict[str, tuple[dict[str, Any], Path]] = {}

        default_handlers = (
            handlers
            if handlers is not None
            else [
                TextureSectionHandler(),
                ShaderSectionHandler(),
                AnimationSectionHandler(),
                TilesetSectionHandler(),
                MapSectionHandler(),
                ModelSectionHandler(),
                ObjectTypeSectionHandler(),
                WorldSectionHandler(),
            ]
        )
        for h in default_handlers:
            self.register_handler(h)

    def register_handler(self, handler: BundleSectionHandler) -> None:
        """Register a section handler sorted by ascending priority."""
        self._handlers.append(handler)
        self._handlers.sort(key=lambda h: getattr(h, 'priority', 100))

    def load(
        self,
        target: str | Path,
        force: bool = False,
    ) -> tuple[dict[str, Any], Path]:
        """Read a manifest file (by name or Path) and return ``(raw_dict, resolved_path)``."""
        key = str(target).strip()
        if not force and key in self._loaded_manifests:
            return self._loaded_manifests[key]

        raw, resolved_path = self._read_manifest(target)
        self._loaded_manifests[str(resolved_path)] = (raw, resolved_path)
        self._loaded_manifests[key] = (raw, resolved_path)
        return raw, resolved_path

    def parse(
        self,
        raw: dict[str, Any],
        *,
        default_name: str = 'default',
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
        cache: AssetCache | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Parse an in-memory manifest dict into ``{kind: {alias: asset_value}}``."""
        if not isinstance(raw, dict):
            return {}

        target_cache = cache if cache is not None else self.cache
        parsed: dict[str, dict[str, Any]] = {}
        ctx = BundleContext(
            io=self.io,
            media=self.media,
            scripts=self.scripts,
            default_name=default_name,
            scope=scope,
            force=force,
            resolve_texture=self._make_resolver(parsed, target_cache),
        )

        for handler in self._handlers:
            norm_fn = getattr(handler, 'normalize_root', None)
            if callable(norm_fn):
                raw = norm_fn(raw)

        if isinstance(raw.get('shared'), dict):
            ctx.extra['__root_shared__'] = raw['shared']

        for handler in self._handlers:
            target_kind = getattr(handler, 'kind', '')
            for section_key, value in raw.items():
                if not handler.can_handle(section_key):
                    continue
                result = handler.handle(section_key, value, ctx)
                if not isinstance(result, dict) or not result:
                    continue

                if target_kind:
                    parsed.setdefault(target_kind, {}).update(result)
                else:
                    for k, v in result.items():
                        if isinstance(v, dict):
                            parsed.setdefault(k, {}).update(v)

        return parsed

    def commit(
        self,
        parsed: dict[str, dict[str, Any]],
        *,
        scope: CacheScope = CacheScope.LOCAL,
        source_path: Path | None = None,
        cache: AssetCache | None = None,
    ) -> dict[str, Any]:
        """Group aliases by object identity and commit parsed bundle assets into AssetCache."""
        target_cache = cache if cache is not None else self.cache
        if target_cache is None:
            raise RuntimeError('AssetCache is required to commit parsed bundle assets.')

        worlds_bucket = parsed.get('worlds')
        if isinstance(worlds_bucket, dict):
            for side_key, target_kind in (
                ('__tilesets__', 'tilesets'),
                ('__animations__', 'animations'),
                ('__models__', 'models'),
                ('__textures__', 'textures'),
                ('__animations3d__', 'animations3d'),
                ('__object_types__', 'object_types'),
            ):
                side_data = worlds_bucket.pop(side_key, None)
                if isinstance(side_data, dict):
                    parsed.setdefault(target_kind, {}).update(side_data)

        tileset_bucket = parsed.get('tilesets')
        if isinstance(tileset_bucket, dict):
            for ts_val in tileset_bucket.values():
                if isinstance(ts_val, dict) and '__animations__' in ts_val:
                    side_anims = ts_val.pop('__animations__')
                    if isinstance(side_anims, dict):
                        parsed.setdefault('animations', {}).update(side_anims)

        models_bucket = parsed.get('models')
        if isinstance(models_bucket, dict):
            side_tex = models_bucket.pop('__textures__', None)
            if isinstance(side_tex, dict):
                parsed.setdefault('textures', {}).update(side_tex)
            side_sh = models_bucket.pop('__shaders__', None)
            if isinstance(side_sh, dict):
                parsed.setdefault('shaders', {}).update(side_sh)
            side_a3d = models_bucket.pop('__animations3d__', None)
            if isinstance(side_a3d, dict):
                parsed.setdefault('animations3d', {}).update(side_a3d)

        for kind, entries in parsed.items():
            if not isinstance(entries, dict):
                continue

            grouped: dict[int, tuple[Any, list[str]]] = {}
            for alias, val in entries.items():
                obj_id = id(val)
                if obj_id not in grouped:
                    grouped[obj_id] = (val, [])
                grouped[obj_id][1].append(str(alias))

            default_origin = self.ORIGIN_BY_KIND.get(kind, AssetOrigin.FILE)
            for val, aliases in grouped.values():
                origin = (
                    AssetOrigin.REGION
                    if (kind == 'textures' and any(':' in a for a in aliases))
                    else default_origin
                )
                target_cache.put(
                    AssetEntry(
                        kind=kind,
                        origin=origin,
                        value=val,
                        aliases=tuple(dict.fromkeys(aliases)),
                        source_path=source_path if origin == AssetOrigin.FILE else None,
                    ),
                    scope=scope,
                    allow_ambiguous=True,
                )

        return parsed

    def load_and_commit(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
        cache: AssetCache | None = None,
    ) -> dict[str, Any]:
        """Load a manifest file, parse all sections, and commit entries into AssetCache."""
        raw, resolved_path = self.load(target, force=force)
        parsed = self.parse(
            raw,
            default_name=resolved_path.stem,
            scope=scope,
            force=force,
            cache=cache,
        )
        return self.commit(parsed, scope=scope, source_path=resolved_path, cache=cache)

    def parse_and_commit(
        self,
        raw: dict[str, Any],
        *,
        default_name: str = 'default',
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
        cache: AssetCache | None = None,
    ) -> dict[str, Any]:
        """Parse an in-memory manifest dict and commit entries into AssetCache."""
        parsed = self.parse(
            raw,
            default_name=default_name,
            scope=scope,
            force=force,
            cache=cache,
        )
        return self.commit(parsed, scope=scope, cache=cache)

    @staticmethod
    def _make_resolver(
        parsed: dict[str, dict[str, Any]],
        cache: AssetCache | None = None,
    ) -> Callable[[str], Texture | None]:
        def _resolve(name: str) -> Texture | None:
            tex_bucket = parsed.get('textures')
            if tex_bucket and name in tex_bucket:
                val = tex_bucket[name]
                if isinstance(val, Texture):
                    return val

            if cache is not None:
                cached = cache.get('textures', name)
                if cached is not None and isinstance(cached.value, Texture):
                    return cached.value
            return None

        return _resolve

    def clear_manifest_history(self) -> None:
        """Clear the record of already-read manifest files."""
        self._loaded_manifests.clear()

    def _read_manifest(self, target: str | Path) -> tuple[dict[str, Any], Path]:
        if isinstance(target, Path):
            path = self.io.resolve(target)
            return self.io.load(path, as_type=dict), path

        if self.io.resolver is None:
            raise RuntimeError('PathResolver is required when loading bundle by str name.')

        has_suffix = bool(Path(target).suffix)
        for kind in self.DEFAULT_MANIFEST_KINDS:
            suffix = self.DEFAULT_SUFFIX_BY_KIND.get(kind, '') if not has_suffix else ''
            lookup = f'{target}{suffix}'
            path = self.io.find(lookup, kind=kind)
            if path is not None:
                return self.io.load(path, as_type=dict), path

        raise FileNotFoundError(f'Asset bundle {target!r} not found.')


__all__ = [
    'BundleLoader',
]
