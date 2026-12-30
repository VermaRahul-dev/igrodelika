from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from sound_kit.sound_pool import SoundPool

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin
from ..io.media_asset_io import MediaAssetIO

ReloadHandler = Callable[[AssetEntry[Any], Path, CacheScope], None]
ReloadRegistrar = Callable[[Iterable[str], ReloadHandler], None]


class AudioStore:
    """Manages cached SFX, streaming music tracks, and multi-channel sound pools."""

    def __init__(
        self,
        media: MediaAssetIO,
        cache: AssetCache,
        *,
        register_reload: ReloadRegistrar | None = None,
    ) -> None:
        self.media = media
        self.cache = cache

        if register_reload is not None:
            register_reload(('sfx', 'music'), self._reload_entry)

    # ------------------------------------------------------------------ #
    #  Hot-Reload
    # ------------------------------------------------------------------ #

    def _reload_entry(
        self,
        entry: AssetEntry[Any],
        new_path: Path,
        scope: CacheScope,
    ) -> None:
        if self.media.sounds is None:
            return
        snd, _ = self.media.load_sound(new_path, streaming=(entry.kind == 'music'))
        self.cache.put(
            AssetEntry(
                kind=entry.kind,
                origin=AssetOrigin.FILE,
                value=snd,
                aliases=entry.aliases,
                source_path=new_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )

    # ------------------------------------------------------------------ #
    #  Loading SFX, Music & Sound Pools
    # ------------------------------------------------------------------ #

    def load_sound(
        self,
        target: str | Path,
        kind: str = 'sfx',
        streaming: bool = False,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any:
        if self.media.sounds is None:
            return None

        key = str(target).strip()
        if not force:
            cached = self.cache.get(kind, key)
            if cached is not None:
                return cached.value
            if self.cache.is_missed(kind, key):
                return None

        try:
            snd, resolved_path = self.media.load_sound(target, kind=kind, streaming=streaming)
        except Exception:
            self.cache.mark_missed(kind, key)
            return None

        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind=kind,
                origin=AssetOrigin.FILE,
                value=snd,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return snd

    def load_music(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any:
        return self.load_sound(target, kind='music', streaming=True, scope=scope, force=force)

    def load_pool(
        self,
        target: str | Path,
        channels: int = 4,
        kind: str = 'sfx',
        volume: float = 1.0,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> SoundPool:
        """Load and cache a pool of N independent sound instances."""
        if self.media.sounds is None:
            return SoundPool([], volume=volume)

        count = max(1, int(channels))
        base_key = str(target).strip()
        pool_key = f'pool:{count}:{base_key}'

        if not force:
            cached = self.cache.get(kind, pool_key)
            if cached is not None:
                pool: SoundPool = cached.value
                pool.set_volume(volume)
                return pool
            if self.cache.is_missed(kind, base_key):
                return SoundPool([], volume=volume)

        instances: list[Any] = []
        resolved_path: Path | None = None

        try:
            for _ in range(count):
                snd, resolved_path = self.media.load_sound(target, kind=kind, streaming=False)
                if snd is not None:
                    instances.append(snd)
        except Exception:
            if not instances:
                self.cache.mark_missed(kind, base_key)
                return SoundPool([], volume=volume)

        if not instances or resolved_path is None:
            self.cache.mark_missed(kind, base_key)
            return SoundPool([], volume=volume)

        pool = SoundPool(instances, volume=volume)
        aliases = tuple(
            dict.fromkeys((
                pool_key,
                f'pool:{count}:{resolved_path.stem}',
                f'pool:{count}:{resolved_path}',
            ))
        )
        self.cache.put(
            AssetEntry(
                kind=kind,
                origin=AssetOrigin.FILE,
                value=pool,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return pool


__all__ = [
    'AudioStore',
]
