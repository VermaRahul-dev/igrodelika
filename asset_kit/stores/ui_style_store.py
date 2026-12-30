from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from font_kit.font_backend import FontBackend
from io_kit.io_backend import IOBackend

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin

DataLoaderFn = Callable[..., Any]
DataSaverFn = Callable[..., Path]
AssetListerFn = Callable[[str], list[str]]
CacheEvictorFn = Callable[[str, str | None], None]


class UIStyleStore:
    """Manages SHARED UI assets: themes, style rules, menubars, menus, and fonts."""

    def __init__(
        self,
        io: IOBackend,
        cache: AssetCache,
        *,
        font_backend: FontBackend | None = None,
        load_data_fn: DataLoaderFn | None = None,
        save_data_fn: DataSaverFn | None = None,
        list_assets_fn: AssetListerFn | None = None,
        evict_kind_fn: CacheEvictorFn | None = None,
    ) -> None:
        self.io = io
        self.cache = cache
        self._font_backend = font_backend
        self._load_data_fn = load_data_fn
        self._save_data_fn = save_data_fn
        self._list_assets_fn = list_assets_fn
        self._evict_kind_fn = evict_kind_fn

        self._active_theme: Any = None
        self._theme_fallback_factory: Callable[[str], Any] | None = None
        self._style_applier: Callable[[dict[str, Any]], None] | None = None
        self._style_resetter: Callable[[str | None], None] | None = None

    # ------------------------------------------------------------------ #
    #  Domain Hooks Registration
    # ------------------------------------------------------------------ #

    def configure_themes(
        self,
        from_dict: Callable[[dict[str, Any], str], Any],
        to_dict: Callable[[Any], dict[str, Any]] | None = None,
        fallback_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.io.register_codec('themes', lambda data: from_dict(data, ''), to_dict)
        self._theme_fallback_factory = fallback_factory

    def configure_styles(
        self,
        apply_dict: Callable[[dict[str, Any]], None],
        reset_fn: Callable[[str | None], None] | None = None,
    ) -> None:
        self._style_applier = apply_dict
        self._style_resetter = reset_fn

    def configure_menus(
        self,
        parse_fn: Callable[[Any], list[dict[str, Any]]],
        to_dict_fn: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    ) -> None:
        self.io.register_codec('menus', parse_fn, to_dict_fn)

    # ------------------------------------------------------------------ #
    #  Internal Helpers
    # ------------------------------------------------------------------ #

    def _load_shared_data(self, kind: str, target: str | Path, force: bool = False) -> Any:
        if self._load_data_fn is not None:
            return self._load_data_fn(kind, target, scope=CacheScope.SHARED, force=force)
        key = str(target).strip()
        if not force:
            cached = self.cache.get(kind, key)
            if cached is not None:
                return cached.value
        resolved_path = self.io.resolve(target, kind=kind)
        obj = self.io.load(resolved_path, kind=kind)
        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind=kind,
                origin=AssetOrigin.FILE,
                value=obj,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=CacheScope.SHARED,
            allow_ambiguous=True,
        )
        return obj

    def _save_shared_data(self, obj: Any, target: str | Path, kind: str, fmt: str) -> Path:
        if self._save_data_fn is not None:
            return self._save_data_fn(obj, target, kind=kind, fmt=fmt)
        return self.io.save(obj, target, kind=kind, fmt=fmt)

    def _list(self, kind: str) -> list[str]:
        if self._list_assets_fn is not None:
            return self._list_assets_fn(kind)
        return self.io.list(kind)

    def _evict(self, kind: str, name: str | None = None) -> None:
        if self._evict_kind_fn is not None:
            self._evict_kind_fn(kind, name)
            return
        if name is not None:
            self.cache.remove(kind, name)
            return
        for entry in list(self.cache.iter_entries()):
            if entry.kind == kind and entry.primary_name:
                self.cache.remove(kind, entry.primary_name)

    # ------------------------------------------------------------------ #
    #  Menubars & Menus
    # ------------------------------------------------------------------ #

    def load_menubar_from_file(self, path_or_name: str | Path, menubar: Any) -> list[str]:
        from ..menu_parser import MenuParser

        data = self.io.load(path_or_name, kind='menus', as_type=dict)
        loaded: list[str] = []
        for name, value in data.items():
            if not isinstance(value, dict):
                continue
            try:
                entries = MenuParser.parse_items_dict(value)
                menubar.add_menu(name, entries)
                loaded.append(name)
            except (ValueError, FileNotFoundError):
                continue
        return loaded

    def load_menubar_from_dir(self, path: str | Path, menubar: Any) -> list[str]:
        folder = Path(path)
        if not folder.is_dir():
            return []
        exts = (
            self.io.resolver.EXTS_BY_KIND.get('menus', ('.menu', '.json', '.txt'))
            if self.io.resolver is not None
            else ('.menu', '.json', '.txt')
        )
        names: list[str] = []
        for p in sorted(folder.iterdir()):
            if not (p.is_file() and p.suffix.lower() in exts):
                continue
            try:
                menubar.add_menu(p.stem, p)
                names.append(p.stem)
            except (ValueError, FileNotFoundError):
                continue
        return names

    def load_menu(self, path_or_name: str | Path, force: bool = False) -> list[dict[str, Any]]:
        return self._load_shared_data('menus', path_or_name, force=force)

    def save_menu(
        self,
        name: str,
        entries: list[dict[str, Any]],
        path: str | Path | None = None,
        fmt: str = 'menu',
    ) -> Path:
        target: str | Path = Path(path) if path is not None else name
        saved_path = self._save_shared_data(entries, target, kind='menus', fmt=fmt)
        self.cache.put(
            AssetEntry(
                kind='menus',
                origin=AssetOrigin.FILE,
                value=entries,
                aliases=tuple(dict.fromkeys((name, saved_path.stem, str(saved_path)))),
                source_path=saved_path,
            ),
            scope=CacheScope.SHARED,
            allow_ambiguous=True,
        )
        return saved_path

    def list_menus(self) -> list[str]:
        return self._list('menus')

    def invalidate_menu(self, name: str | None = None) -> None:
        self._evict('menus', name)

    # ------------------------------------------------------------------ #
    #  Themes
    # ------------------------------------------------------------------ #

    @property
    def theme(self) -> Any:
        return self._active_theme

    @theme.setter
    def theme(self, value: Any) -> None:
        self._active_theme = value

    def load_theme(self, name: str, force: bool = False) -> Any:
        if not force:
            cached = self.cache.get('themes', name)
            if cached is not None:
                return cached.value
        try:
            return self._load_shared_data('themes', name, force=force)
        except FileNotFoundError:
            if self._theme_fallback_factory is None:
                raise
            theme = self._theme_fallback_factory(name)
            self.cache.put(
                AssetEntry(
                    kind='themes',
                    origin=AssetOrigin.PROCEDURAL,
                    value=theme,
                    aliases=(name,),
                ),
                scope=CacheScope.SHARED,
                allow_ambiguous=True,
            )
            return theme

    def save_theme(
        self,
        name: str,
        theme: Any,
        path: str | Path | None = None,
        fmt: str = 'json',
    ) -> Path:
        if hasattr(theme, 'name'):
            theme.name = name
        target: str | Path = Path(path) if path is not None else name
        saved_path = self._save_shared_data(theme, target, kind='themes', fmt=fmt)
        self.cache.put(
            AssetEntry(
                kind='themes',
                origin=AssetOrigin.FILE,
                value=theme,
                aliases=tuple(dict.fromkeys((name, saved_path.stem, str(saved_path)))),
                source_path=saved_path,
            ),
            scope=CacheScope.SHARED,
            allow_ambiguous=True,
        )
        return saved_path

    def list_themes(self) -> list[str]:
        return self._list('themes')

    def invalidate_theme(self, name: str | None = None) -> None:
        self._evict('themes', name)


    # ------------------------------------------------------------------ #
    #  Styles
    # ------------------------------------------------------------------ #

    def load_styles_from_file(self, path_or_name: str | Path) -> list[str]:
        path = self.io.resolve(path_or_name, kind='styles')
        data = self.io.load(path, kind='styles', as_type=dict)
        if self._style_applier is not None:
            self._style_applier(data)
        self._cache_style_rules(data, source_path=path)
        return list(data.keys())

    def load_styles_from_dir(self, path: str | Path | None = None) -> dict[str, dict[str, Any]]:
        if path is not None:
            dirs = [Path(path)]
        elif self.io.resolver is not None:
            dirs = self.io.resolver.get_paths('styles')
        else:
            dirs = []

        exts = (
            self.io.resolver.EXTS_BY_KIND.get('styles', ('.style', '.json', '.txt'))
            if self.io.resolver is not None
            else ('.style', '.json', '.txt')
        )
        loaded: dict[str, dict[str, Any]] = {}

        for folder in dirs:
            if not folder.is_dir():
                continue
            for file_path in sorted(folder.iterdir()):
                if file_path.is_file() and file_path.suffix.lower() in exts:
                    try:
                        data = self.io.load(file_path, as_type=dict)
                        if self._style_applier is not None:
                            self._style_applier(data)
                        self._cache_style_rules(data, source_path=file_path)
                        loaded.update(data)
                    except Exception:
                        continue
        return loaded

    def save_style(
        self,
        name: str,
        rules: dict[str, Any],
        path: str | Path | None = None,
        fmt: str = 'style',
    ) -> Path:
        target: str | Path = Path(path) if path is not None else name
        saved_path = self.io.save({name: rules}, target, kind='styles', fmt=fmt)
        if self._style_applier is not None:
            self._style_applier({name: rules})
        self._cache_style_rules({name: rules}, source_path=saved_path)
        return saved_path

    def save_styles(self, data: dict[str, dict[str, Any]], path: str | Path) -> Path:
        saved_path = self.io.save(data, Path(path))
        if self._style_applier is not None:
            self._style_applier(data)
        self._cache_style_rules(data, source_path=saved_path)
        return saved_path

    def _cache_style_rules(self, data: dict[str, Any], source_path: Path | None = None) -> None:
        for style_name, rules in data.items():
            if isinstance(rules, dict):
                self.cache.put(
                    AssetEntry(
                        kind='styles',
                        origin=AssetOrigin.FILE,
                        value=dict(rules),
                        aliases=(str(style_name),),
                        source_path=source_path,
                    ),
                    scope=CacheScope.SHARED,
                    allow_ambiguous=True,
                )

    def list_styles(self) -> list[str]:
        return self._list('styles')

    def invalidate_style(self, name: str | None = None) -> None:
        self._evict('styles', name)
        if self._style_resetter is not None:
            self._style_resetter(name)

    # ------------------------------------------------------------------ #
    #  Fonts
    # ------------------------------------------------------------------ #

    def load_font(
        self,
        font_name: str,
        path_or_name: str | Path | None = None,
        *,
        bold: str | Path | None = None,
        italic: str | Path | None = None,
        bold_italic: str | Path | None = None,
        scope: CacheScope = CacheScope.SHARED,
        force: bool = False,
    ) -> Path:
        if not force:
            cached = self.cache.get('fonts', font_name)
            if cached is not None:
                return cached.value

        target = path_or_name if path_or_name is not None else font_name
        path = target if isinstance(target, Path) else self.io.resolve(target, kind='fonts')

        bold_p = (bold if isinstance(bold, Path) else self.io.resolve(bold, kind='fonts')) if bold else None
        italic_p = (italic if isinstance(italic, Path) else self.io.resolve(italic, kind='fonts')) if italic else None
        bi_p = (
            (bold_italic if isinstance(bold_italic, Path) else self.io.resolve(bold_italic, kind='fonts'))
            if bold_italic
            else None
        )

        if self._font_backend is not None:
            self._font_backend.register(
                font_name,
                path,
                bold=bold_p,
                italic=italic_p,
                bold_italic=bi_p,
            )

        self.cache.put(
            AssetEntry(
                kind='fonts',
                origin=AssetOrigin.FILE,
                value=path,
                aliases=(font_name,),
                source_path=path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return path


__all__ = [
    'UIStyleStore',
]
