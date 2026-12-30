from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any


from font_kit.glyph_backend import GlyphBackend
from graphic_kit.textures.texture import Texture
from graphic_kit.textures.texture_backend import TextureBackend
from io_kit.io_backend import IOBackend
from sound_kit.sound_backend import SoundBackend


class MediaAssetIO:
    """Platform-agnostic I/O layer for reading and writing binary/media game assets."""

    def __init__(
        self,
        io: IOBackend,
        texture_backend: TextureBackend | None = None,
        sound_backend: SoundBackend | None = None,
        glyph_backend: GlyphBackend | None = None,
       
    ) -> None:
        self.io = io
        self.textures = texture_backend
        self.sounds = sound_backend
        self.glyphs = glyph_backend
        

    # ------------------------------------------------------------------ #
    #  Textures & Glyphs
    # ------------------------------------------------------------------ #

    def load_texture(self, target: str | Path, kind: str = 'textures') -> tuple[Texture, Path]:
        """Load a Texture from an exact `Path` or resolve it by `str` name."""
        if self.textures is None:
            raise RuntimeError('TextureBackend is not configured on MediaAssetIO.')
        path = self.io.resolve(target, kind=kind)
        name = target.stem if isinstance(target, Path) else Path(target).stem
        return self.textures.load(path, name=name), path

    def save_texture(
        self,
        texture: Texture,
        target: str | Path,
        kind: str = 'textures',
        fmt: str = 'png',
    ) -> Path:
        """Save a Texture to an exact `Path` or resolve target path by `str` name."""
        if self.textures is None:
            raise RuntimeError('TextureBackend is not configured on MediaAssetIO.')
        path = self.io.resolve_save_path(target, kind=kind, fmt=fmt)
        path.parent.mkdir(parents=True, exist_ok=True)
        return self.textures.save(texture, path)

    def render_glyph(self, icon_name: str, px_size: int = 64) -> Texture | None:
        """Render an icon font glyph into a Texture."""
        if self.glyphs is None:
            return None
        return self.glyphs.render_glyph(icon_name, px_size)

    # ------------------------------------------------------------------ #
    #  Audio
    # ------------------------------------------------------------------ #

    def load_sound(
        self,
        target: str | Path,
        kind: str = 'sfx',
        streaming: bool = False,
    ) -> tuple[Any, Path]:
        """Load an audio asset from an exact `Path` or resolve it by `str` name."""
        if self.sounds is None:
            raise RuntimeError('SoundBackend is not configured on MediaAssetIO.')
        path = self.io.resolve(target, kind=kind)
        return self.sounds.load(path, streaming=streaming), path

    # ------------------------------------------------------------------ #
    #  Models & Animations
    # ------------------------------------------------------------------ #

    def load_model(
        self,
        target: str | Path,
        kind: str = 'models',
        *,
        flip_v: bool = True,
        auto_bounds: bool = True,
        load_lods: bool = True,
        lod_distances: tuple[float, ...] = (15.0, 35.0, 70.0),
        max_draw_distance: float | None = None,
        texture_loader: Callable[[str | Path], Texture | None] | None = None,
    ) -> tuple[Any, Path]:
        """Load a 3D Model from an exact `Path` or resolve it by `str` name."""
        from .model_loader import ModelLoader

        path = self.io.resolve(target, kind=kind)

        if texture_loader is None and self.textures is not None:
            def _default_tex_loader(tex_target: str | Path) -> Texture | None:
                try:
                    tex, _ = self.load_texture(tex_target)
                    return tex
                except FileNotFoundError:
                    return None
            texture_loader = _default_tex_loader

        model = ModelLoader.load(
            path,
            flip_v=flip_v,
            auto_bounds=auto_bounds,
            load_lods=load_lods,
            lod_distances=lod_distances,
            max_draw_distance=max_draw_distance,
            texture_loader=texture_loader,
        )
        return model, path

    def load_animation3d(
        self,
        target: str | Path,
        kind: str = 'animations3d',
    ) -> tuple[dict[str, Any], Path]:
        """Load standalone 3D skeletal animation clips (.glb) by name or exact Path."""
        from .model_loader import ModelLoader

        path = self.io.resolve(target, kind=kind)
        return ModelLoader.load_animations(path), path

    # ------------------------------------------------------------------ #
    #  Shaders
    # ------------------------------------------------------------------ #

    def load_shader(
        self,
        target: str | Path,
        kind: str = 'shaders',
        *,
        default_vertex: str | None = None,
        default_fragment: str | None = None,
    ) -> tuple[Any, Path]:
        """Load a ShaderAsset from a `.shader` manifest or `.vert`/`.frag` files with optional fallbacks."""
        from graphic_kit.shaders.shader import ShaderAsset

        if isinstance(target, Path):
            path = self.io.resolve(target, kind=kind)
        else:
            path = (
                self.io.find(f'{target}.shader', kind=kind)
                or self.io.find(f'{target}.vert', kind=kind)
                or self.io.find(f'{target}.frag', kind=kind)
            )
            if path is None:
                raise FileNotFoundError(f'Shader {target!r} not found in kind={kind!r}.')

        if path.suffix.lower() == '.shader':
            cfg = self.io.load(path, as_type=dict)
            name = str(cfg.get('name') or path.stem).strip()
            vert_ref = str(cfg.get('vertex') or cfg.get('vs') or f'{path.stem}.vert').strip()
            frag_ref = str(cfg.get('fragment') or cfg.get('fs') or f'{path.stem}.frag').strip()

            vert_local = path.parent / vert_ref
            frag_local = path.parent / frag_ref
            vert_path = vert_local if vert_local.is_file() else self.io.find(vert_ref, kind=kind)
            frag_path = frag_local if frag_local.is_file() else self.io.find(frag_ref, kind=kind)

            vert_src = self.io.load(vert_path, as_type=str) if vert_path is not None else default_vertex
            frag_src = self.io.load(frag_path, as_type=str) if frag_path is not None else default_fragment

            if vert_src is None:
                raise FileNotFoundError(f'Vertex shader {vert_ref!r} not found and no default provided.')
            if frag_src is None:
                raise FileNotFoundError(f'Fragment shader {frag_ref!r} not found and no default provided.')

            raw_uniforms = cfg.get('uniforms')
            uniforms = dict(raw_uniforms) if isinstance(raw_uniforms, dict) else {}
            asset = ShaderAsset(
                name=name,
                vertex_source=vert_src,
                fragment_source=frag_src,
                uniforms=uniforms,
            )
            return asset, path

        stem = path.stem
        vert_path = path if path.suffix.lower() == '.vert' else self.io.find(f'{stem}.vert', kind=kind)
        frag_path = path if path.suffix.lower() == '.frag' else self.io.find(f'{stem}.frag', kind=kind)

        vert_src = self.io.load(vert_path, as_type=str) if vert_path is not None else default_vertex
        frag_src = self.io.load(frag_path, as_type=str) if frag_path is not None else default_fragment

        if vert_src is None:
            raise FileNotFoundError(f'Vertex shader for {stem!r} not found and no default provided.')
        if frag_src is None:
            raise FileNotFoundError(f'Fragment shader for {stem!r} not found and no default provided.')

        asset = ShaderAsset(
            name=stem,
            vertex_source=vert_src,
            fragment_source=frag_src,
        )
        return asset, (vert_path or frag_path or path)



__all__ = [
    'MediaAssetIO',
]
