from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
import re
from typing import Any

from graphic_kit.textures.texture import Texture
from io_kit.io_backend import IOBackend

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin, GeneratorSpec
from ..io.media_asset_io import MediaAssetIO

_MDI_BARE_NAME_RE = re.compile(r'^[a-zA-Z][a-zA-Z0-9-]*$')

ReloadHandler = Callable[[AssetEntry[Any], Path, CacheScope], None]
ReloadRegistrar = Callable[[Iterable[str], ReloadHandler], None]
TextureGeneratorFn = Callable[..., Texture]
AsyncScheduler = Callable[[Callable[[], None]], None]


class TextureStore:
    """Manages 2D textures, atlas sub-regions, MDI font glyphs, 2D animations, and procedural textures."""

    def __init__(
        self,
        media: MediaAssetIO,
        io: IOBackend,
        cache: AssetCache,
        *,
        register_reload: ReloadRegistrar | None = None,
        scheduler: AsyncScheduler | None = None,
    ) -> None:
        self.media = media
        self.io = io
        self.cache = cache
        self._scheduler = scheduler
        self._generators: dict[str, TextureGeneratorFn] = {}

        if register_reload is not None:
            register_reload(('textures', 'images', 'icons'), self._reload_entry)

    # ------------------------------------------------------------------ #
    #  Procedural Generators
    # ------------------------------------------------------------------ #

    def register_generator(self, algorithm: str, fn: TextureGeneratorFn) -> None:
        """Register a procedural texture builder (e.g. from `graphic_kit`)."""
        self._generators[algorithm.strip()] = fn

    def generate(
        self,
        algorithm: str,
        *,
        name: str | None = None,
        scope: CacheScope = CacheScope.LOCAL,
        context_sensitive: bool = False,
        force: bool = False,
        **params: Any,
    ) -> Texture:
        """Generate (or retrieve cached) procedural Texture using `GeneratorSpec`."""
        algo = algorithm.strip()
        spec = GeneratorSpec(
            algorithm=algo,
            params=dict(params),
            context_sensitive=context_sensitive,
        )
        canonical = spec.cache_key()
        lookup_key = name.strip() if name else canonical

        if not force:
            cached = self.cache.get('textures', lookup_key) or self.cache.get('textures', canonical)
            if cached is not None:
                return cached.value

        gen_fn = self._generators.get(algo)
        if gen_fn is None:
            raise KeyError(f'Texture generator {algo!r} is not registered.')

        tex = gen_fn(**params)
        aliases = tuple(dict.fromkeys(a for a in (lookup_key, canonical, f'gen:{algo}') if a))

        self.cache.put(
            AssetEntry(
                kind='textures',
                origin=AssetOrigin.PROCEDURAL,
                value=tex,
                aliases=aliases,
                generator=spec,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return tex

    def regenerate_context_sensitive(self) -> None:
        """Rebuild cached procedural textures marked with `context_sensitive=True`."""
        for scope in (CacheScope.SHARED, CacheScope.LOCAL):
            for entry in list(self.cache.iter_entries(scope=scope)):
                if (
                    entry.kind == 'textures'
                    and entry.origin == AssetOrigin.PROCEDURAL
                    and entry.generator is not None
                    and entry.generator.context_sensitive
                ):
                    gen_fn = self._generators.get(entry.generator.algorithm)
                    if gen_fn is None:
                        continue
                    tex = gen_fn(**entry.generator.params)
                    self.cache.put(
                        AssetEntry(
                            kind='textures',
                            origin=AssetOrigin.PROCEDURAL,
                            value=tex,
                            aliases=entry.aliases,
                            generator=entry.generator,
                        ),
                        scope=scope,
                        allow_ambiguous=True,
                    )

    # ------------------------------------------------------------------ #
    #  Hot-Reload
    # ------------------------------------------------------------------ #

    def _reload_entry(
        self,
        entry: AssetEntry[Any],
        new_path: Path,
        scope: CacheScope,
    ) -> None:
        if self.media.textures is None:
            return
        tex, _ = self.media.load_texture(new_path)
        tex = tex.clone(name=entry.primary_name)
        self.cache.put(
            AssetEntry(
                kind=entry.kind,
                origin=AssetOrigin.FILE,
                value=tex,
                aliases=entry.aliases,
                source_path=new_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )

    # ------------------------------------------------------------------ #
    #  Loading, Regions, MDI Icons & Visual Resolution
    # ------------------------------------------------------------------ #

    def _resolve_mdi_icon(
        self,
        key: str,
        scope: CacheScope = CacheScope.SHARED,
        force: bool = False,
    ) -> Texture | None:
        icon_spec = key[4:].strip() if key.startswith('mdi:') else key.strip()
        if not icon_spec:
            return None

        name, sep, size_str = icon_spec.partition('@')
        clean_name = name.strip()
        if not clean_name or '/' in clean_name or '\\' in clean_name or '.' in clean_name:
            return None

        px_size = int(size_str) if (sep and size_str.isdigit() and int(size_str) > 0) else 64
        canonical = f'mdi:{clean_name}@{px_size}'

        if not force:
            cached = self.cache.get('textures', canonical)
            if cached is not None:
                return cached.value
            if self.cache.is_missed('textures', canonical):
                return None

        tex = self.media.render_glyph(clean_name, px_size)
        if tex is None:
            self.cache.mark_missed('textures', canonical)
            return None

        aliases_list = [canonical, key]
        if not sep:
            aliases_list.append(f'mdi:{clean_name}')

        self.cache.put(
            AssetEntry(
                kind='textures',
                origin=AssetOrigin.GLYPH,
                value=tex,
                aliases=tuple(dict.fromkeys(aliases_list)),
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return tex

    def load(
        self,
        target: str | Path,
        kinds: Iterable[str] = ('textures', 'images', 'icons'),
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Texture | None:
        key = str(target).strip()
        if not key:
            return None

        if not force:
            cached = self.cache.get('textures', key)
            if cached is not None:
                return cached.value
            if self.cache.is_missed('textures', key):
                return None

        if key.startswith('gen:'):
            algo = key[4:].strip()
            if algo in self._generators:
                return self.generate(algo, name=key, scope=scope, force=force)
            self.cache.mark_missed('textures', key)
            return None

        if key.startswith('mdi:'):
            tex = self._resolve_mdi_icon(key, scope=CacheScope.SHARED, force=force)
            if tex is None:
                self.cache.mark_missed('textures', key)
            return tex

        if self.media.textures is not None:
            resolved: Path | None = None
            if isinstance(target, Path):
                resolved = target if target.is_file() else None
            else:
                for kind in kinds:
                    resolved = self.io.find(key, kind=kind)
                    if resolved is not None:
                        break

            if resolved is not None:
                resolved_str = str(resolved)
                if not force:
                    existing = self.cache.get('textures', resolved_str)
                    if existing is not None:
                        return existing.value

                try:
                    tex, _ = self.media.load_texture(resolved)
                except Exception:
                    self.cache.mark_missed('textures', key)
                    return None

                aliases = tuple(dict.fromkeys((key, resolved.stem, resolved_str)))
                self.cache.put(
                    AssetEntry(
                        kind='textures',
                        origin=AssetOrigin.FILE,
                        value=tex,
                        aliases=aliases,
                        source_path=resolved,
                    ),
                    scope=scope,
                    allow_ambiguous=True,
                )
                return tex

        if _MDI_BARE_NAME_RE.fullmatch(key):
            tex = self._resolve_mdi_icon(key, scope=CacheScope.SHARED, force=force)
            if tex is not None:
                return tex

        self.cache.mark_missed('textures', key)
        return None

    def resolve(
        self,
        src: str | Path,
        region: Iterable[int] | None = None,
        origin: str = 'top_left',
        scope: CacheScope = CacheScope.LOCAL,
    ) -> Texture | None:
        key = str(src).strip()
        if not key:
            return None

        if key.startswith('mdi:'):
            return self._resolve_mdi_icon(key, scope=CacheScope.SHARED)

        reg_list = list(region) if region else []
        if len(reg_list) == 4:
            rx, ry, rw, rh = (int(v) for v in reg_list)
            norm_origin = str(origin or 'top_left').strip().lower()
            rect_key = f'{key}#rect:{rx},{ry},{rw},{rh}:{norm_origin}'

            cached_rect = self.cache.get('textures', rect_key)
            if cached_rect is not None:
                return cached_rect.value

            base_tex = self.load(src, scope=scope)
            if base_tex is None or self.media.textures is None:
                return None

            sub_tex = self.media.textures.get_sub_region(
                base_tex, rx, ry, rw, rh, origin=norm_origin, name=rect_key
            )
            if sub_tex is not None:
                self.cache.put(
                    AssetEntry(
                        kind='textures',
                        origin=AssetOrigin.REGION,
                        value=sub_tex,
                        aliases=(rect_key,),
                    ),
                    scope=scope,
                    allow_ambiguous=True,
                )
            return sub_tex

        return self.load(src, scope=scope)

    def resolve_visual(
        self,
        src: str | Path,
        *,
        region: Iterable[int] | None = None,
        origin: str = 'top_left',
        preferred_size: int | None = None,
        fallback: str | None = None,
        scope: CacheScope = CacheScope.LOCAL,
    ) -> Texture | None:
        """Unified texture/icon resolver (files, atlas regions, MDI glyphs, procedural, fallback)."""
        key = str(src or '').strip()
        if key:
            if not key.startswith(('mdi:', 'gen:')) and preferred_size and _MDI_BARE_NAME_RE.fullmatch(key):
                has_file = any(
                    self.io.find(key, kind=k) is not None
                    for k in ('icons', 'textures', 'images')
                )
                if not has_file:
                    tex = self._resolve_mdi_icon(
                        f'mdi:{key}@{int(preferred_size)}',
                        scope=CacheScope.SHARED,
                    )
                    if tex is not None:
                        return tex

            if key.startswith('mdi:') and '@' not in key and preferred_size:
                key = f'{key}@{int(preferred_size)}'

            tex = self.resolve(key, region=region, origin=origin, scope=scope)
            if tex is not None:
                return tex

        if fallback:
            fb_key = str(fallback).strip()
            if fb_key and fb_key != key:
                return self.resolve_visual(
                    fb_key,
                    preferred_size=preferred_size,
                    fallback=None,
                    scope=CacheScope.SHARED,
                )
        return None

    def resolve_async(
        self,
        src: str | Path,
        callback: Callable[[Texture | None], None],
        *,
        region: Iterable[int] | None = None,
        origin: str = 'top_left',
        preferred_size: int | None = None,
        fallback: str | None = None,
        scope: CacheScope = CacheScope.LOCAL,
    ) -> None:
        """Resolve visual synchronously or defer execution via configured `scheduler`."""
        def _task() -> None:
            tex = self.resolve_visual(
                src,
                region=region,
                origin=origin,
                preferred_size=preferred_size,
                fallback=fallback,
                scope=scope,
            )
            callback(tex)

        if self._scheduler is not None:
            self._scheduler(_task)
        else:
            _task()

    def save(
        self,
        texture: Texture,
        target: str | Path,
        kind: str = 'textures',
        fmt: str = 'png',
    ) -> Path:
        return self.media.save_texture(texture, target, kind=kind, fmt=fmt)

    def get_region(self, ref: str) -> Texture | None:
        cached = self.cache.get('textures', str(ref).strip())
        return cached.value if cached is not None else None

    # ------------------------------------------------------------------ #
    #  2D Sprite / UV Animations
    # ------------------------------------------------------------------ #

    def get_animation(self, name: str) -> dict[str, Any] | None:
        cached = self.cache.get('animations', str(name).strip())
        return cached.value if cached is not None else None

    def has_animation(self, name: str) -> bool:
        key = str(name or '').strip()
        if not key:
            return False
        return self.cache.get('animations', key) is not None


__all__ = [
    'TextureStore',
]
