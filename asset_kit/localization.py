from __future__ import annotations

import ctypes
import locale
import sys
import warnings
import weakref
from pathlib import Path
from typing import Any

from io_kit.io_backend import IOBackend


def _normalize_lang_code(raw: str | None) -> str | None:
    """Convert any locale string (e.g. 'ru_RU', 'Russian_Russia', 'de-DE') to 2-letter ISO code."""
    if not raw or len(raw) < 2:
        return None
    cleaned = raw.strip().split('.')[0].replace('-', '_')
    if cleaned.lower() in ('c', 'posix'):
        return None

    # Преобразует 'Russian_Russia' / 'Russian' -> 'ru_RU', 'German' -> 'de_DE' и т.д.
    base_part = cleaned.split('_')[0].lower()
    aliased = locale.locale_alias.get(cleaned.lower()) or locale.locale_alias.get(base_part)
    if aliased:
        cleaned = aliased.split('.')[0]

    code = cleaned.split('_')[0].lower()
    return code if len(code) == 2 and code.isalpha() else None


def detect_system_locale() -> str:
    """Detect OS language code (2-letter lowercase, e.g. 'ru', 'en', 'de')."""
    # 1. Plyer (Android / iOS)
    try:
        plyer_l10n = __import__('plyer.l10n', fromlist=['l10n'])
        code = _normalize_lang_code(plyer_l10n.language)
        if code:
            return code
    except Exception:
        pass

    # 2. Windows UI Language API (любой язык Windows)
    if sys.platform == 'win32':
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            code = _normalize_lang_code(locale.windows_locale.get(lang_id))
            if code:
                return code
        except Exception:
            pass

    # 3. Стандартная C-локаль (POSIX / macOS / Windows fallback)
    try:
        sys_lang, _ = locale.getlocale()
        if not sys_lang:
            locale.setlocale(locale.LC_CTYPE, '')
            sys_lang, _ = locale.getlocale()
        code = _normalize_lang_code(sys_lang)
        if code:
            return code
    except Exception:
        pass

    # 4. Устаревший фолбэк с подавлением DeprecationWarning
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            sys_lang, _ = locale.getdefaultlocale()
        code = _normalize_lang_code(sys_lang)
        if code:
            return code
    except Exception:
        pass

    return 'en'


def get_plural_category(count: int | float, lang: str | None) -> str:
    """Return CLDR plural category ('one', 'few', 'many') for `count` and `lang`."""
    n = abs(int(count))
    code = (lang or 'en').replace('-', '_').split('_')[0].lower()

    if code in ('ru', 'uk', 'be'):
        mod10 = n % 10
        mod100 = n % 100
        if mod10 == 1 and mod100 != 11:
            return 'one'
        if 2 <= mod10 <= 4 and not (12 <= mod100 <= 14):
            return 'few'
        return 'many'

    return 'one' if n == 1 else 'many'

class LocalizationStore:
    """
    Manages translation bundles, key-level fallbacks, CLDR pluralization,
    and live UI widget/callback observers.
    """

    shared: 'LocalizationStore | None' = None

    def __init__(
        self,
        io: IOBackend | None = None,
        lang: str | None = None,
        fallback_lang: str | None = 'en',
        auto_detect: bool = True,
    ):
        if io is None:
            from di.engine import Engine
            io = Engine.io
        if io is None:
            raise RuntimeError('IOBackend must be passed to LocalizationStore or initialized on Engine.io.')

        self.io: IOBackend = io
        self.fallback_lang: str | None = fallback_lang

        if self.resolver is not None:
            if lang is not None:
                self.resolver.lang = lang
            elif auto_detect and self.resolver.lang is None:
                self.resolver.lang = detect_system_locale()

        self._inline_dicts: dict[str, dict[str, str]] = {}
        self._translations: dict[str, str] = {}
        self._loaded_bundles: list[str] = []
        self._loaded_dirs: list[Path] = []
        self._widget_observers: weakref.WeakSet[Any] = weakref.WeakSet()
        self._callbacks: list[weakref.ref] = []

        if LocalizationStore.shared is None:
            LocalizationStore.shared = self

    @property
    def resolver(self):
        return self.io.resolver

    @property
    def lang(self) -> str | None:
        return self.resolver.lang if self.resolver is not None else None

    @lang.setter
    def lang(self, value: str | None) -> None:
        if self.resolver is not None and self.resolver.lang != value:
            self.resolver.lang = value
            self.reload()

    # ------------------------------------------------------------------ #
    #  Loading & Unloading Bundles
    # ------------------------------------------------------------------ #

    def load(self, bundle_name: str | Path = 'strings') -> dict[str, str]:
        """Load a named translation bundle with key-level fallback from `fallback_lang`."""
        name = str(bundle_name)
        if name not in self._loaded_bundles:
            self._loaded_bundles.append(name)

        self._load_single_bundle(name)
        return self._translations

    def unload(self, bundle_name: str | Path) -> None:
        """Remove a bundle from active list and rebuild active translations."""
        name = str(bundle_name)
        if name in self._loaded_bundles:
            self._loaded_bundles.remove(name)
            self.reload()

    def load_dir(self, dir_path: str | Path) -> dict[str, str]:
        """Load all translation files inside a directory (for small apps/widgets)."""
        folder = Path(dir_path)
        if folder not in self._loaded_dirs:
            self._loaded_dirs.append(folder)
        self._load_single_dir(folder)
        return self._translations

    def add_dict(self, data: dict[str, Any]) -> dict[str, str]:
        """Merge an in-memory translation dictionary into active translations."""
        self._flatten_dict(data, prefix='', out=self._translations)
        self._notify_observers()
        return self._translations

    def reload(self) -> None:
        """Clear and reload all registered bundles and directories for the active language."""
        self._translations.clear()
        for name in list(self._loaded_bundles):
            self._load_single_bundle(name)
        for folder in list(self._loaded_dirs):
            self._load_single_dir(folder)
        self._notify_observers()

    def _load_single_bundle(self, name: str) -> None:
        active_lang = self.lang

        if self.fallback_lang and self.fallback_lang != active_lang:
            self._merge_bundle_for_lang(name, self.fallback_lang)

        self._merge_bundle_for_lang(name, active_lang)

    def _merge_bundle_for_lang(self, name: str, target_lang: str | None) -> None:
        if self.resolver is None:
            path = self.io.find(name, kind='lang')
            if path is not None:
                raw = self.io.load(path, as_type=dict)
                self._flatten_dict(raw, prefix='', out=self._translations)
            return

        prev_lang = self.resolver.lang
        self.resolver.lang = target_lang
        try:
            path = self.io.find(name, kind='lang')
            if path is None and target_lang:
                path = self.io.find(target_lang, kind='lang')
            if path is not None:
                raw = self.io.load(path, as_type=dict)
                self._flatten_dict(raw, prefix='', out=self._translations)
        finally:
            self.resolver.lang = prev_lang

    def _load_single_dir(self, base_dir: Path) -> None:
        exts = (
            self.resolver.EXTS_BY_KIND.get('lang', ('.json', '.lang', '.txt'))
            if self.resolver is not None
            else ('.json', '.lang', '.txt')
        )
        langs_to_try: list[str | None] = []
        if self.fallback_lang and self.fallback_lang != self.lang:
            langs_to_try.append(self.fallback_lang)
        langs_to_try.append(self.lang)

        for code in langs_to_try:
            sub = (base_dir / code) if code else base_dir
            if not sub.is_dir():
                continue
            for fp in sorted(sub.iterdir()):
                if fp.is_file() and fp.suffix.lower() in exts:
                    raw = self.io.load(fp, as_type=dict)
                    self._flatten_dict(raw, prefix='', out=self._translations)

    @staticmethod
    def _flatten_dict(data: dict[str, Any], prefix: str, out: dict[str, str]) -> None:
        for k, v in data.items():
            full_key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                LocalizationStore._flatten_dict(v, full_key, out)
            else:
                out[full_key] = str(v)

    # ------------------------------------------------------------------ #
    #  Lookup & Pluralization
    # ------------------------------------------------------------------ #

    def tr(self, key: str, default: str | None = None, **kwargs: Any) -> str:
        """Translate `key` and optionally format named placeholders."""
        text = self._translations.get(key, default if default is not None else key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except KeyError:
                return text
        return text

    def trn(
        self,
        key: str,
        count: int | float,
        default: str | None = None,
        **kwargs: Any,
    ) -> str:
        """Translate pluralized key (`key.one`, `key.few`, `key.many`) using `count`."""
        category = get_plural_category(count, self.lang)
        candidates = (
            f"{key}.{category}",
            f"{key}.many",
            f"{key}.other",
            key,
        )
        template: str | None = None
        for cand in candidates:
            if cand in self._translations:
                template = self._translations[cand]
                break

        if template is None:
            template = default if default is not None else key

        fmt_args = {'count': count, **kwargs}
        try:
            return template.format(**fmt_args)
        except KeyError:
            return template

    # ------------------------------------------------------------------ #
    #  Weak Observers (UI auto-retranslation)
    # ------------------------------------------------------------------ #

    @property
    def has_translations(self) -> bool:
        return bool(self._translations)

    def unsubscribe(self, target: Any) -> None:
        self._widget_observers.discard(target)

    def subscribe(self, target: Any) -> None:
        """Subscribe a widget (with `_update_translation` or `retranslate_ui`) or callable."""
        if callable(target) and not hasattr(target, '_update_translation') and not hasattr(target, 'retranslate_ui'):
            ref = weakref.WeakMethod(target) if hasattr(target, '__self__') else weakref.ref(target)
            self._callbacks.append(ref)
        else:
            self._widget_observers.add(target)

    def _notify_observers(self) -> None:
        lang = self.lang
        for obj in list(self._widget_observers):
            if hasattr(obj, 'on_locale_changed'):
                obj.on_locale_changed(lang)
            elif hasattr(obj, '_update_translation'):
                obj._update_translation()
            elif hasattr(obj, 'retranslate_ui'):
                obj.retranslate_ui()

        alive_refs: list[weakref.ref] = []
        for ref in self._callbacks:
            fn = ref()
            if fn is not None:
                fn(lang)
                alive_refs.append(ref)
        self._callbacks = alive_refs


# ---------------------------------------------------------------------- #
#  Global Shorthand Helpers
# ---------------------------------------------------------------------- #

def _(key: str, default: str | None = None, **kwargs: Any) -> str:
    """Global translation helper delegating to `LocalizationStore.shared`."""
    store = LocalizationStore.shared
    if store is None:
        return default if default is not None else key
    return store.tr(key, default=default, **kwargs)


def _n(key: str, count: int | float, default: str | None = None, **kwargs: Any) -> str:
    """Global plural translation helper delegating to `LocalizationStore.shared`."""
    store = LocalizationStore.shared
    if store is None:
        return default if default is not None else key
    return store.trn(key, count=count, default=default, **kwargs)


__all__ = [
    "_",
    "_n",
    "detect_system_locale",
    "get_plural_category",
    "LocalizationStore",
]
