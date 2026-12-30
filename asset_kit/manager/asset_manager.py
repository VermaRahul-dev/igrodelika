from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from font_kit.font_backend import FontBackend
from font_kit.glyph_backend import GlyphBackend
from graphic_kit.g3d.m3d.model import Model
from graphic_kit.shaders.shader import ShaderAsset
from graphic_kit.textures.texture import Texture
from graphic_kit.textures.texture_backend import TextureBackend
from io_kit.io_backend import IOBackend
from io_kit.path_resolver import PathResolver
from sound_kit.sound_backend import SoundBackend
from sound_kit.sound_pool import SoundPool

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin
from ..bundles.loader import BundleLoader
from ..io.media_asset_io import MediaAssetIO
from ..localization import LocalizationStore
from ..screen_metrics import ScreenMetrics
from ..stores import AudioStore, Scene3DStore, ScriptStore, TextureStore, UIStyleStore, WorldAssetStore

ReloadHandler = Callable[[AssetEntry[Any], Path, CacheScope], None]


class AssetManager:
    """Thin facade coordinating domain asset stores over a single shared `AssetCache`."""

    shared: 'AssetManager | None' = None
    _default_factory: Callable[[], 'AssetManager'] | None = None

    DEFAULT_ROOTS: tuple[str, ...] = PathResolver.DEFAULT_ROOTS
    EXTS_BY_KIND: dict[str, tuple[str, ...]] = PathResolver.EXTS_BY_KIND

    @classmethod
    def set_default_factory(cls, factory: Callable[[], 'AssetManager']) -> None:
        cls._default_factory = factory

    @classmethod
    def default(cls) -> 'AssetManager':
        if cls.shared is not None:
            return cls.shared
        if cls._default_factory is not None:
            return cls._default_factory()
        return cls()

    def __init__(
        self,
        roots: Iterable[str | Path] | None = None,
        extra_paths: dict[str, Iterable[str | Path]] | None = None,
        *,
        resolver: PathResolver | None = None,
        io: IOBackend | None = None,
        media: MediaAssetIO | None = None,
        cache: AssetCache | None = None,
        metrics: ScreenMetrics | None = None,
        texture_backend: TextureBackend | None = None,
        sound_backend: SoundBackend | None = None,
        glyph_backend: GlyphBackend | None = None,
        font_backend: FontBackend | None = None,
        theme_paths: Iterable[str | Path] | None = None,
        style_paths: Iterable[str | Path] | None = None,
        menu_paths: Iterable[str | Path] | None = None,
        lang: str | None = None,
        fallback_lang: str | None = 'en',
        auto_detect_lang: bool = False,
        screen: str | None = None,
        density: str | None = None,
    ) -> None:
        self.metrics = metrics or ScreenMetrics.shared or ScreenMetrics()
        ScreenMetrics.shared = self.metrics

        auto_screen, auto_density = self.metrics.detect_qualifiers()
        screen = auto_screen if screen is None else screen
        density = auto_density if density is None else density

        if io is None:
            from di.engine import Engine
            io = getattr(Engine, 'io', None)

        resolved_resolver = resolver or (io.resolver if io is not None else None)
        if resolved_resolver is None:
            resolved_resolver = PathResolver(
                roots=roots,
                extra_paths=extra_paths,
                lang=lang,
                screen=screen,
                density=density,
            )
        else:
            if lang is not None:
                resolved_resolver.lang = lang
            resolved_resolver.screen = screen
            resolved_resolver.density = density

        PathResolver.shared = resolved_resolver

        if io is None:
            io = IOBackend(resolver=resolved_resolver)
        elif io.resolver is None:
            io.resolver = resolved_resolver

        self.io: IOBackend = io
        self.resolver: PathResolver = resolved_resolver

        if theme_paths is not None:
            self.resolver.set_paths('themes', theme_paths)
        if style_paths is not None:
            self.resolver.set_paths('styles', style_paths)
        if menu_paths is not None:
            self.resolver.set_paths('menus', menu_paths)

        self.media = media or MediaAssetIO(
            io=self.io,
            texture_backend=texture_backend,
            sound_backend=sound_backend,
            glyph_backend=glyph_backend,
        )

        self.cache = cache or AssetCache()
        self._reload_handlers: dict[str, ReloadHandler] = {}

        self.textures = TextureStore(
            self.media,
            self.io,
            self.cache,
            register_reload=self.register_reload_handler,
        )
        self.audio = AudioStore(
            self.media,
            self.cache,
            register_reload=self.register_reload_handler,
        )
        self.scene3d = Scene3DStore(
            self.media,
            self.cache,
            load_texture_fn=self.textures.load,
            load_bundle_fn=self.load_bundle,
        )
        self.ui = UIStyleStore(
            self.io,
            self.cache,
            font_backend=font_backend,
            load_data_fn=self.load_data,
            save_data_fn=self.save_data,
            list_assets_fn=self.list_assets,
            evict_kind_fn=self._evict_kind,
        )
        self.worlds = WorldAssetStore(
            self.io,
            self.cache,
            load_bundle_fn=self.load_bundle,
        )

        self.l10n = LocalizationStore(
            io=self.io,
            lang=lang,
            fallback_lang=fallback_lang,
            auto_detect=auto_detect_lang,
        )
        LocalizationStore.shared = self.l10n
        self.l10n.load('ui_builtin')
        self.l10n.subscribe(self._on_context_changed)

        self.scripts = ScriptStore(self.io, self.cache)
        self.bundles = BundleLoader(io=self.io, media=self.media, cache=self.cache, scripts=self.scripts)

        if AssetManager.shared is None:
            AssetManager.shared = self

    # ------------------------------------------------------------------ #
    #  Runtime Context & Hot Reload
    # ------------------------------------------------------------------ #

    def register_reload_handler(self, kinds: Iterable[str], handler: ReloadHandler) -> None:
        for kind in kinds:
            self._reload_handlers[kind] = handler

    @property
    def lang(self) -> str | None:
        return self.l10n.lang

    @lang.setter
    def lang(self, value: str | None) -> None:
        self.l10n.lang = value

    @property
    def fallback_lang(self) -> str | None:
        return self.l10n.fallback_lang

    @fallback_lang.setter
    def fallback_lang(self, value: str | None) -> None:
        self.l10n.fallback_lang = value

    @property
    def screen(self) -> str | None:
        return self.resolver.screen

    @screen.setter
    def screen(self, value: str | None) -> None:
        if self.resolver.screen != value:
            self.resolver.screen = value
            self._on_context_changed()

    @property
    def density(self) -> str | None:
        return self.resolver.density

    @density.setter
    def density(self, value: str | None) -> None:
        if self.resolver.density != value:
            self.resolver.density = value
            self._on_context_changed()

    def set_context(self, lang: str | None = None, screen: str | None = None, density: str | None = None) -> None:
        self.resolver.screen = screen
        self.resolver.density = density
        if self.l10n.lang != lang:
            self.l10n.lang = lang
        else:
            self._on_context_changed()

    def update_metrics(
        self,
        width: int | None = None,
        height: int | None = None,
        density: float | None = None,
    ) -> None:
        if width is not None:
            self.metrics.width = width
        if height is not None:
            self.metrics.height = height
        if density is not None:
            self.metrics.density = density
        new_screen, new_density = self.metrics.detect_qualifiers()
        self.set_context(lang=self.lang, screen=new_screen, density=new_density)

    def _on_context_changed(self, _lang: str | None = None) -> None:
        self.cache.clear_misses()
        self.textures.regenerate_context_sensitive()

        for scope in (CacheScope.SHARED, CacheScope.LOCAL):
            for entry in list(self.cache.iter_entries(scope=scope)):
                if entry.origin != AssetOrigin.FILE or not entry.primary_name:
                    continue
                handler = self._reload_handlers.get(entry.kind)
                if handler is None:
                    continue
                new_path = self.io.find(entry.primary_name, kind=entry.kind)
                if new_path is not None and new_path != entry.source_path:
                    handler(entry, new_path, scope)

    # ------------------------------------------------------------------ #
    #  Path Resolver & Generic Data Facade
    # ------------------------------------------------------------------ #

    def prepend_paths(self, app_dir: str | Path, kinds: Iterable[str] | None = None) -> None:
        self.resolver.prepend_paths(app_dir, kinds=kinds)
        self.cache.clear_misses()

    def get_paths(self, kind: str) -> list[Path]:
        return self.resolver.get_paths(kind)

    def resolve_path(self, kind: str, path_or_name: str | Path) -> Path:
        return self.io.resolve(path_or_name, kind=kind)

    def find_path(self, kind: str, path_or_name: str | Path) -> Path | None:
        return self.io.find(path_or_name, kind=kind)

    def list_assets(self, kind: str) -> list[str]:
        return self.io.list(kind)

    def resolve_icon(self, path_or_name: str | Path) -> Path:
        return self.resolve_path('icons', path_or_name)

    def find_icon(self, path_or_name: str | Path) -> Path | None:
        return self.find_path('icons', path_or_name)

    def resolve_image(self, path_or_name: str | Path) -> Path:
        return self.resolve_path('images', path_or_name)

    def find_image(self, path_or_name: str | Path) -> Path | None:
        return self.find_path('images', path_or_name)

    def load_data(self, kind: str, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> Any:
        key = str(target).strip()
        if not force:
            cached = self.cache.get(kind, key)
            if cached is not None:
                return cached.value
        resolved_path = self.io.resolve(target, kind=kind)
        obj = self.io.load(resolved_path, kind=kind)
        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(kind=kind, origin=AssetOrigin.FILE, value=obj, aliases=aliases, source_path=resolved_path),
            scope=scope,
            allow_ambiguous=True,
        )
        return obj

    def save_data(self, obj: Any, target: str | Path, kind: str, fmt: str = 'json') -> Path:
        return self.io.save(obj, target, kind=kind, fmt=fmt)

    # ------------------------------------------------------------------ #
    #  Localization Facade
    # ------------------------------------------------------------------ #

    def load_lang(self, bundle_name: str | Path = 'strings') -> dict[str, str]:
        return self.l10n.load(bundle_name)

    def unload_lang(self, bundle_name: str | Path) -> None:
        self.l10n.unload(bundle_name)

    def load_lang_dir(self, dir_path: str | Path) -> dict[str, str]:
        return self.l10n.load_dir(dir_path)

    def tr(self, key: str, default: str | None = None, **kwargs: Any) -> str:
        return self.l10n.tr(key, default=default, **kwargs)

    def trn(self, key: str, count: int | float, default: str | None = None, **kwargs: Any) -> str:
        return self.l10n.trn(key, count=count, default=default, **kwargs)

    # ------------------------------------------------------------------ #
    #  Textures & 2D Animations Facade -> `self.textures`
    # ------------------------------------------------------------------ #

    def load_texture(self, target: str | Path, kinds: Iterable[str] = ('textures', 'images', 'icons'), scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> Texture | None:
        return self.textures.load(target, kinds=kinds, scope=scope, force=force)

    def resolve_texture(self, src: str | Path, region: Iterable[int] | None = None, origin: str = 'top_left', scope: CacheScope = CacheScope.LOCAL) -> Texture | None:
        return self.textures.resolve(src, region=region, origin=origin, scope=scope)

    def resolve_visual(self, src: str | Path, *, region: Iterable[int] | None = None, origin: str = 'top_left', preferred_size: int | None = None, fallback: str | None = None, scope: CacheScope = CacheScope.LOCAL) -> Texture | None:
        return self.textures.resolve_visual(src, region=region, origin=origin, preferred_size=preferred_size, fallback=fallback, scope=scope)

    def resolve_texture_async(self, src: str | Path, callback: Callable[[Texture | None], None], *, region: Iterable[int] | None = None, origin: str = 'top_left', preferred_size: int | None = None, fallback: str | None = None, scope: CacheScope = CacheScope.LOCAL) -> None:
        self.textures.resolve_async(src, callback, region=region, origin=origin, preferred_size=preferred_size, fallback=fallback, scope=scope)

    def save_texture(self, texture: Texture, target: str | Path, kind: str = 'textures', fmt: str = 'png') -> Path:
        return self.textures.save(texture, target, kind=kind, fmt=fmt)

    def get_region(self, ref: str) -> Texture | None:
        return self.textures.get_region(ref)

    def get_animation(self, name: str) -> dict[str, Any] | None:
        return self.textures.get_animation(name)

    def has_animation(self, name: str) -> bool:
        return self.textures.has_animation(name)

    # ------------------------------------------------------------------ #
    #  Audio Facade -> `self.audio`
    # ------------------------------------------------------------------ #

    def load_sound(self, target: str | Path, kind: str = 'sfx', streaming: bool = False, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> Any:
        return self.audio.load_sound(target, kind=kind, streaming=streaming, scope=scope, force=force)

    def load_music(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> Any:
        return self.audio.load_music(target, scope=scope, force=force)

    def load_sound_pool(self, target: str | Path, channels: int = 4, kind: str = 'sfx', volume: float = 1.0, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> SoundPool:
        return self.audio.load_pool(target, channels=channels, kind=kind, volume=volume, scope=scope, force=force)

    # ------------------------------------------------------------------ #
    #  3D Models, Animations & Shaders Facade -> `self.scene3d`
    # ------------------------------------------------------------------ #

    def load_model_bundle(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> Any:
        return self.scene3d.load_model_bundle(target, scope=scope, force=force)

    def load_model(self, target: str | Path, **kwargs: Any) -> Model:
        return self.scene3d.load_model(target, **kwargs)

    def load_animation3d(self, target: str | Path, *, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.scene3d.load_animation3d(target, scope=scope, force=force)

    def load_shader(self, target: str | Path, *, is_2d: bool = False, scope: CacheScope = CacheScope.SHARED, force: bool = False) -> ShaderAsset:
        return self.scene3d.load_shader(target, is_2d=is_2d, scope=scope, force=force)

    def load_shader3d(self, target: str | Path, *, scope: CacheScope = CacheScope.SHARED, force: bool = False) -> ShaderAsset:
        return self.scene3d.load_shader3d(target, scope=scope, force=force)

    def load_shader2d(self, target: str | Path, *, scope: CacheScope = CacheScope.SHARED, force: bool = False) -> ShaderAsset:
        return self.scene3d.load_shader2d(target, scope=scope, force=force)

    # ------------------------------------------------------------------ #
    #  UI, Themes & Styles Facade -> `self.ui`
    # ------------------------------------------------------------------ #

    def configure_themes(self, from_dict: Callable[[dict[str, Any], str], Any], to_dict: Callable[[Any], dict[str, Any]] | None = None, fallback_factory: Callable[[str], Any] | None = None) -> None:
        self.ui.configure_themes(from_dict, to_dict, fallback_factory)

    def configure_styles(self, apply_dict: Callable[[dict[str, Any]], None], reset_fn: Callable[[str | None], None] | None = None) -> None:
        self.ui.configure_styles(apply_dict, reset_fn)

    def configure_menus(self, parse_fn: Callable[[Any], list[dict[str, Any]]], to_dict_fn: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None) -> None:
        self.ui.configure_menus(parse_fn, to_dict_fn)

    @property
    def theme(self) -> Any:
        return self.ui.theme

    @theme.setter
    def theme(self, value: Any) -> None:
        self.ui.theme = value

    def load_theme(self, name: str, force: bool = False) -> Any:
        return self.ui.load_theme(name, force=force)

    def save_theme(self, name: str, theme: Any, path: str | Path | None = None, fmt: str = 'json') -> Path:
        return self.ui.save_theme(name, theme, path=path, fmt=fmt)

    def list_themes(self) -> list[str]:
        return self.ui.list_themes()

    def invalidate_theme(self, name: str | None = None) -> None:
        self.ui.invalidate_theme(name)

    def load_styles_from_file(self, path_or_name: str | Path) -> list[str]:
        return self.ui.load_styles_from_file(path_or_name)

    def load_styles_from_dir(self, path: str | Path | None = None) -> dict[str, dict[str, Any]]:
        return self.ui.load_styles_from_dir(path)

    def save_style(self, name: str, rules: dict[str, Any], path: str | Path | None = None, fmt: str = 'style') -> Path:
        return self.ui.save_style(name, rules, path=path, fmt=fmt)

    def save_styles(self, data: dict[str, dict[str, Any]], path: str | Path) -> Path:
        return self.ui.save_styles(data, path)

    def list_styles(self) -> list[str]:
        return self.ui.list_styles()

    def invalidate_style(self, name: str | None = None) -> None:
        self.ui.invalidate_style(name)

    # ------------------------------------------------------------------ #
    #  Menus & Fonts Facade -> `self.ui`
    # ------------------------------------------------------------------ #

    def load_menubar_from_file(self, path_or_name: str | Path, menubar: Any) -> list[str]:
        return self.ui.load_menubar_from_file(path_or_name, menubar)

    def load_menubar_from_dir(self, path: str | Path, menubar: Any) -> list[str]:
        return self.ui.load_menubar_from_dir(path, menubar)

    def load_menu(self, path_or_name: str | Path, force: bool = False) -> list[dict[str, Any]]:
        return self.ui.load_menu(path_or_name, force=force)

    def save_menu(self, name: str, entries: list[dict[str, Any]], path: str | Path | None = None, fmt: str = 'menu') -> Path:
        return self.ui.save_menu(name, entries, path=path, fmt=fmt)

    def list_menus(self) -> list[str]:
        return self.ui.list_menus()

    def invalidate_menu(self, name: str | None = None) -> None:
        self.ui.invalidate_menu(name)

    def load_font(self, font_name: str, path_or_name: str | Path | None = None, *, bold: str | Path | None = None, italic: str | Path | None = None, bold_italic: str | Path | None = None, scope: CacheScope = CacheScope.SHARED, force: bool = False) -> Path:
        return self.ui.load_font(font_name, path_or_name, bold=bold, italic=italic, bold_italic=bold_italic, scope=scope, force=force)

    # ------------------------------------------------------------------ #
    #  Bundles, Worlds, TileMaps & Object Types -> `self.bundles` / `self.worlds`
    # ------------------------------------------------------------------ #

    def load_bundle(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.bundles.load_and_commit(target, scope=scope, force=force, cache=self.cache)

    def load_atlas(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.load_bundle(target, scope=scope, force=force)

    def register_asset_bundle(self, raw: dict[str, Any], default_name: str = 'default', scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.bundles.parse_and_commit(raw, default_name=default_name, scope=scope, force=force, cache=self.cache)

    def load_tileset(self, name: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.worlds.load_tileset(name, scope=scope, force=force)

    def load_map_spec(self, name: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.worlds.load_map_spec(name, scope=scope, force=force)

    def load_object_types(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, dict[str, Any]]:
        return self.worlds.load_object_types(target, scope=scope, force=force)

    def load_object_type(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.worlds.load_object_type(target, scope=scope, force=force)

    def get_object_type(self, name: str) -> dict[str, Any] | None:
        return self.worlds.get_object_type(name)

    def load_world_bundle(self, target: str | Path, scope: CacheScope = CacheScope.LOCAL, force: bool = False) -> dict[str, Any]:
        return self.worlds.load_world_bundle(target, scope=scope, force=force)

    # ------------------------------------------------------------------ #
    #  Lifecycle & Eviction
    # ------------------------------------------------------------------ #

    def _evict_kind(self, kind: str, name: str | None = None) -> None:
        if name is not None:
            self.cache.remove(kind, name)
            return
        for entry in list(self.cache.iter_entries()):
            if entry.kind == kind and entry.primary_name:
                self.cache.remove(kind, entry.primary_name)

    def unload_level(self) -> list[AssetEntry[Any]]:
        """Evict all `LOCAL` scene/level assets while keeping `SHARED` UI/system assets."""
        self.bundles.clear_manifest_history()
        return self.cache.clear_local()

    def invalidate_all(self) -> list[AssetEntry[Any]]:
        """Clear both `LOCAL` and `SHARED` caches completely."""
        self.bundles.clear_manifest_history()
        return self.cache.clear_all()

    # ------------------------------------------------------------------ #
    #  Lifecycle & Eviction
    # ------------------------------------------------------------------ #

    def load_ai(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any:
        """Load and compile an AI script from `assets/ai/` into `AssetCache`."""
        return self.scripts.load(target, scope=scope, force=force)

    def get_ai(self, name: str) -> Any | None:
        """Return an already cached compiled AI blueprint by name, or `None`."""
        entry = self.cache.get('ai', name)
        return entry.value if entry is not None else None

__all__ = [
    'AssetManager',
]
