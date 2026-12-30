from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar, Literal

from .path_resolver import PathResolver
from .text.text_io import TextAssetIO

CodecMode = Literal['dict', 'str', 'bytes']
T = TypeVar('T')


class IOBackend:
    """Unified file & structured data I/O layer.

    Dispatch rule:
      - Pass a `Path` object -> direct file I/O at that exact path (bypasses resolver).
      - Pass a `str` name    -> managed I/O resolved via `PathResolver` using `kind`.
    """

    def __init__(self, resolver: PathResolver | None = None) -> None:
        self.resolver = resolver
        self._codecs: dict[
            str,
            tuple[CodecMode, Callable[[Any], Any], Callable[[Any], Any] | None],
        ] = {}

    def register_codec(
        self,
        kind: str,
        decoder: Callable[[Any], T],
        encoder: Callable[[T], Any] | None = None,
        *,
        mode: CodecMode = 'dict',
    ) -> None:
        """Register domain serializer/deserializer for 'dict', 'str', or 'bytes' payloads."""
        self._codecs[kind] = (mode, decoder, encoder)

    # ------------------------------------------------------------------ #
    #  Path Resolution
    # ------------------------------------------------------------------ #

    def resolve(self, target: str | Path, kind: str | None = None) -> Path:
        """Resolve an existing file path from an exact `Path` or by `str` name + `kind`."""
        if isinstance(target, Path):
            if not target.is_file():
                raise FileNotFoundError(f'File not found: {target}')
            return target
        if self.resolver is None:
            raise RuntimeError('PathResolver is required when passing a str target.')
        if not kind:
            raise ValueError('`kind` is required when resolving a target by str name.')
        return self.resolver.resolve(kind, target)

    def resolve_save_path(
        self,
        target: str | Path,
        kind: str | None = None,
        *,
        fmt: str = 'json',
    ) -> Path:
        """Resolve a target write path without requiring the file to exist yet."""
        if isinstance(target, Path):
            return target
        if self.resolver is None:
            raise RuntimeError('PathResolver is required when saving by str target.')
        if not kind:
            raise ValueError('`kind` is required when saving a target by str name.')
        return self.resolver.resolve_save_path(kind, target, fmt=fmt)

    def find(self, target: str | Path, kind: str | None = None) -> Path | None:
        """Find a file path if it exists, returning None instead of raising."""
        if isinstance(target, Path):
            return target if target.is_file() else None
        if self.resolver is None or not kind:
            return None
        return self.resolver.find(kind, target)

    def list(self, kind: str) -> list[str]:
        """List available asset names for a given `kind`."""
        if self.resolver is None:
            return []
        return self.resolver.list_assets(kind)

    # ------------------------------------------------------------------ #
    #  Unified Load & Save
    # ------------------------------------------------------------------ #

    def load(
        self,
        target: str | Path,
        kind: str | None = None,
        *,
        as_type: type[T] | None = None,
    ) -> Any:
        """Load raw bytes, UTF-8 text, a dictionary, or a decoded domain object."""
        path = self.resolve(target, kind=kind)

        if as_type is bytes:
            return path.read_bytes()
        if as_type is str:
            return path.read_text(encoding='utf-8')
        if as_type is dict:
            return TextAssetIO.load(path)

        if kind is not None and kind in self._codecs:
            mode, decoder, _ = self._codecs[kind]
            if mode == 'bytes':
                raw: Any = path.read_bytes()
            elif mode == 'str':
                raw = path.read_text(encoding='utf-8')
            else:
                raw = TextAssetIO.load(path)
            return decoder(raw)

        return TextAssetIO.load(path)

    def save(
        self,
        data: Any,
        target: str | Path,
        kind: str | None = None,
        *,
        fmt: str = 'json',
    ) -> Path:
        """Save raw bytes, UTF-8 text, a dictionary, or an encoded domain object."""
        path = self.resolve_save_path(target, kind=kind, fmt=fmt)
        path.parent.mkdir(parents=True, exist_ok=True)

        payload: Any = data
        encoder = self._codecs[kind][2] if (kind is not None and kind in self._codecs) else None
        if encoder is not None:
            payload = encoder(data)
        elif hasattr(data, 'to_dict') and callable(data.to_dict):
            payload = data.to_dict()

        if isinstance(payload, bytes):
            path.write_bytes(payload)
            return path

        if isinstance(payload, str):
            path.write_text(payload, encoding='utf-8')
            return path

        if isinstance(payload, dict):
            return TextAssetIO.save(payload, path)

        raise TypeError(
            f'Cannot serialize {type(data).__name__} (kind={kind!r}): '
            f'no encoder registered and object has no to_dict().'
        )



__all__ = [
    'IOBackend',
]
