from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asset_kit.manager.asset_manager import AssetManager

from ..graphic3d import Graphic3D, Mesh3DHandle, Node3DHandle, Shader3DHandle
from .lighting_sync import SceneLightingSync
from .lod_manager import SceneLodManager


@dataclass(slots=True)
class _EntityNode3D:
    entity: Any
    node: Node3DHandle
    meshes: list[tuple[Mesh3DHandle, Any]] = field(default_factory=list)


class Scene3DRenderer:
    """Backend-agnostic 3D scene renderer synchronizing unified `World` entities with Graphic3D."""

    def __init__(
        self,
        g3d: Graphic3D,
        assets: AssetManager | None = None,
        *,
        lit_shader: str = 'lit3d',
        skinned_shader: str = 'skinned3d',
        fov: float = 60.0,
        near: float = 0.05,
        far: float = 180.0,
    ) -> None:
        self.g3d = g3d
        self.assets = assets or AssetManager.default()
        self.fov: float = float(fov)
        self.near: float = float(near)
        self.far: float = float(far)

        self.cam_pos: list[float] = [0.0, 1.6, 4.0]
        self.yaw: float = 0.0
        self.pitch: float = 0.0

        self._skinned_shader_name: str = skinned_shader
        self._skinned_shader: Shader3DHandle | None = None

        shader_lit = self.assets.load_shader(lit_shader)
        self._lit_shader: Shader3DHandle | None = self.g3d.create_shader(shader_lit)
        if self._lit_shader is not None:
            self.g3d.set_lit_shader(self._lit_shader)

        self._world: Any = None
        self._static_models: list[
            tuple[Any, tuple[float, float, float], float, float, tuple[float, float, float]]
        ] = []

        self._lod_manager = SceneLodManager(update_threshold=1.5)
        self._regular_nodes: list[_EntityNode3D] = []
        self._skinned_nodes: list[_EntityNode3D] = []
        self._custom_shaders: dict[str, Shader3DHandle] = {}
        self._custom_shader_nodes: list[tuple[_EntityNode3D, Shader3DHandle]] = []
        self._sky_node: Node3DHandle | None = None

    @property
    def canvas(self) -> Any:
        return self.g3d.native_canvas

    def set_viewport(self, width: float, height: float) -> None:
        aspect = float(width) / float(height or 1.0)
        self.g3d.set_perspective(self.fov, aspect, self.near, self.far)

    def add_static_model(
        self,
        model: Any,
        *,
        pos: tuple[float, float, float] = (0.0, 0.0, 0.0),
        scale: float = 1.0,
        rot_y: float = 0.0,
        offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> None:
        self._static_models.append((model, pos, float(scale), float(rot_y), offset))

    def clear_static_models(self) -> None:
        self._static_models.clear()
        self._lod_manager.clear()

    def attach_world(self, world: Any) -> None:
        self._world = world
        active_cam = getattr(world, 'active_camera', None)
        if active_cam is not None:
            self.cam_pos = [active_cam.x, active_cam.y, active_cam.z]
            self.yaw = active_cam.yaw
            self.pitch = active_cam.pitch

        env = getattr(world, 'environment', None)
        world_statics = getattr(env, 'static_models', None) if env is not None else getattr(world, 'static_models', None)
        if isinstance(world_statics, list):
            self._static_models.clear()
            for model, pos, scale, rot_y, offset in world_statics:
                self.add_static_model(model, pos=pos, scale=scale, rot_y=rot_y, offset=offset)

        self.rebuild()

    def _get_or_create_custom_shader(self, shader_asset: Any) -> tuple[str, Shader3DHandle | None]:
        sh_key = getattr(shader_asset, 'name', str(id(shader_asset)))
        sh_handle = self._custom_shaders.get(sh_key)
        if sh_handle is None:
            sh_handle = self.g3d.create_shader(shader_asset)
            if sh_handle is not None:
                self._custom_shaders[sh_key] = sh_handle
        return sh_key, sh_handle

    def _apply_uniforms(self, sh_handle: Shader3DHandle | None, uniforms: Any) -> None:
        if not uniforms:
            return
        target = sh_handle if sh_handle is not None else self._lit_shader
        if target is None:
            return
        if hasattr(uniforms, 'items'):
            for u_name, u_val in uniforms.items():
                self.g3d.set_shader_uniform(target, u_name, u_val)

    def _sync_sky_uniforms(self, sh_handle: Shader3DHandle, *, is_sky: bool = False) -> None:
        if self._world is None:
            return
        env = getattr(self._world, 'environment', None)
        if env is None:
            return

        if is_sky and env.sky_uniforms:
            self._apply_uniforms(sh_handle, env.sky_uniforms)
            return

        self.g3d.set_shader_uniform(sh_handle, 'u_time', float(env.elapsed_time))
        self.g3d.set_shader_uniform(sh_handle, 'u_wind_speed', (float(env.wind[0]), float(env.wind[2])))
        self.g3d.set_shader_uniform(sh_handle, 'u_cloud_coverage', float(env.cloud_coverage))

        cycle = getattr(env, 'sky_cycle', None)
        if cycle is not None:
            is_day = cycle.sun_dir[1] >= -0.05
            active_dir = cycle.sun_dir if is_day else cycle.moon_dir
            if is_day:
                active_col = cycle.sun_color
            else:
                m_strength = 0.45 * abs(float(getattr(cycle, 'moon_phase', 0.5)))
                mc = cycle.moon_color
                active_col = (
                    mc[0] * m_strength,
                    mc[1] * m_strength,
                    mc[2] * m_strength,
                    1.0,
                )
            self.g3d.set_shader_uniform(sh_handle, 'u_sun_dir', active_dir)
            self.g3d.set_shader_uniform(sh_handle, 'u_sun_color', active_col)
            self.g3d.set_shader_uniform(sh_handle, 'u_ambient', float(cycle.ambient))

    def rebuild(self) -> None:
        """Rebuild render nodes for static scene models and unified `World` entities."""
        self.g3d.clear()
        self._regular_nodes.clear()
        self._skinned_nodes.clear()
        self._custom_shader_nodes.clear()
        self._custom_shaders.clear()
        self._lod_manager.clear()
        self._skinned_shader = None
        self._sky_node = None

        cam_tuple = (self.cam_pos[0], self.cam_pos[1], self.cam_pos[2])
        self.g3d.set_camera(cam_tuple, self.yaw, self.pitch)
        SceneLightingSync.sync(self.g3d, self._world)

        regular_entities: list[Any] = []
        skinned_entities: list[Any] = []
        custom_shader_entities: list[tuple[Any, Any]] = []

        if self._world is not None:
            for ent in self._world.entities:
                vis = getattr(ent, 'visual3d', None)
                if ent.destroyed or vis is None or not vis.visible or vis.render_model is None:
                    continue
                primary = getattr(vis.render_model, 'primary_part', None)
                part_shader = getattr(primary, 'shader', None) if primary is not None else None
                if vis.is_skinned_gpu:
                    skinned_entities.append(ent)
                elif part_shader is not None:
                    custom_shader_entities.append((ent, part_shader))
                else:
                    regular_entities.append(ent)

        # 1. Основной проход: статика + обычные / CPU-анимированные модели
        custom_static_models: list[
            tuple[Any, Any, Any, tuple[float, float, float], float, float, tuple[float, float, float]]
        ] = []
        self.g3d.begin_pass(None)
        for base_model, pos, sc, ry, off in self._static_models:
            variants = self._lod_manager.register_group(base_model, pos, sc, ry, off, cam_tuple)
            for var_model, is_active in variants:
                eff_scale = sc if is_active else 0.0
                primary = getattr(var_model, 'primary_part', None)
                part_shader = getattr(primary, 'shader', None) if primary is not None else None
                if part_shader is not None:
                    custom_static_models.append((part_shader, base_model, var_model, pos, eff_scale, ry, off))
                else:
                    node = self._emit_static_model(
                        var_model, pos, eff_scale, ry, off, shader_handle=self._lit_shader
                    )
                    self._lod_manager.attach_node(base_model, var_model, node)

        for ent in regular_entities:
            self._regular_nodes.append(
                self._emit_entity(ent, track_cpu_meshes=True, bind_bones=False, shader_handle=self._lit_shader)
            )
        self.g3d.end_pass()

        # 2. Проход для GPU-skinned моделей
        if skinned_entities:
            first_vis = skinned_entities[0].visual3d
            primary = getattr(first_vis.model, 'primary_part', None)
            char_shader = (
                primary.shader
                if primary is not None and getattr(primary, 'shader', None) is not None
                else self.assets.load_shader(self._skinned_shader_name)
            )
            self._skinned_shader = self.g3d.create_shader(char_shader)
            self.g3d.begin_pass(self._skinned_shader, clear_depth=False)
            for ent in skinned_entities:
                self._skinned_nodes.append(
                    self._emit_entity(
                        ent, track_cpu_meshes=False, bind_bones=True, shader_handle=self._skinned_shader
                    )
                )
            self.g3d.end_pass()

        # 3. Проход для купола неба из `world.environment`
        env = getattr(self._world, 'environment', None) if self._world is not None else None
        sky_model = getattr(env, 'sky_model', None) if env is not None else None
        sky_part = getattr(sky_model, 'primary_part', None) if sky_model is not None else None
        sky_shader = getattr(sky_part, 'shader', None) if sky_part is not None else None

        if sky_model is not None and sky_shader is not None:
            _, sh_handle = self._get_or_create_custom_shader(sky_shader)
            if sh_handle is not None:
                self.g3d.begin_pass(sh_handle, clear_depth=False, upload_lights=False)
                # ВАЖНО: после begin_pass, чтобы ctx.clear() не стёр uniforms
                self._sync_sky_uniforms(sh_handle, is_sky=True)
                sky_pos = (self.cam_pos[0], -3.0, self.cam_pos[2]) if env.sky_follow_camera else (0.0, -3.0, 0.0)
                self._sky_node = self._emit_static_model(
                    sky_model, sky_pos, 1.0, 0.0, (0.0, 0.0, 0.0), shader_handle=sh_handle
                )
                self.g3d.end_pass()

        # 4. Проход для статики и сущностей со своим шейдером (grass и др.)
        if custom_shader_entities or custom_static_models:
            grouped: dict[str, tuple[Shader3DHandle, bool, list[Any], list[Any]]] = {}

            for shader_asset, base_model, var_model, pos, eff_scale, ry, off in custom_static_models:
                sh_key, sh_handle = self._get_or_create_custom_shader(shader_asset)
                if sh_handle is not None:
                    grouped.setdefault(sh_key, (sh_handle, True, [], []))[3].append(
                        (base_model, var_model, pos, eff_scale, ry, off)
                    )

            for ent, shader_asset in custom_shader_entities:
                sh_key, sh_handle = self._get_or_create_custom_shader(shader_asset)
                if sh_handle is not None:
                    grouped.setdefault(sh_key, (sh_handle, True, [], []))[2].append(ent)

            for sh_handle, need_lights, ents, statics in grouped.values():
                self.g3d.begin_pass(sh_handle, clear_depth=False, upload_lights=need_lights)
                # ВАЖНО: после begin_pass, чтобы ctx.clear() не стёр u_sun_dir/u_sun_color/u_ambient
                self._sync_sky_uniforms(sh_handle, is_sky=False)

                for base_model, var_model, pos, eff_scale, ry, off in statics:
                    node = self._emit_static_model(
                        var_model, pos, eff_scale, ry, off, shader_handle=sh_handle
                    )
                    self._lod_manager.attach_node(base_model, var_model, node)

                for ent in ents:
                    node_rec = self._emit_entity(
                        ent, track_cpu_meshes=False, bind_bones=False, shader_handle=sh_handle
                    )
                    self._custom_shader_nodes.append((node_rec, sh_handle))

                self.g3d.end_pass()

    def sync(self) -> None:
        """Synchronize camera transforms, lighting, LODs, entity transforms, and skeletal pose buffers."""
        need_rebuild = False

        if self._world is not None:
            expected_count = sum(
                1
                for e in self._world.entities
                if not e.destroyed
                and getattr(e, 'visual3d', None) is not None
                and e.visual3d.visible
                and e.visual3d.render_model is not None
            )
            current_count = (
                len(self._regular_nodes)
                + len(self._skinned_nodes)
                + len(self._custom_shader_nodes)
            )
            if expected_count != current_count:
                need_rebuild = True

            active_cam = self._world.active_camera
            if active_cam is not None:
                self.cam_pos = [active_cam.x, active_cam.y, active_cam.z]
                self.yaw = active_cam.yaw
                self.pitch = active_cam.pitch

        if need_rebuild:
            self.rebuild()

        cam_tuple = (self.cam_pos[0], self.cam_pos[1], self.cam_pos[2])
        self._lod_manager.update(self.g3d, cam_tuple)

        self.g3d.set_camera(cam_tuple, self.yaw, self.pitch)
        SceneLightingSync.sync(self.g3d, self._world)

        for rec in self._regular_nodes:
            self._sync_node_transform(rec)
            vis = getattr(rec.entity, 'visual3d', None)
            anim = getattr(vis, 'animator', None) if vis is not None else None
            if anim is not None and not anim.gpu_skinning:
                for mesh_handle, part in rec.meshes:
                    if part.mesh is not None and part.mesh.vertices is not None:
                        self.g3d.update_mesh_vertices(mesh_handle, part.mesh.vertices)

        for rec in self._skinned_nodes:
            self._sync_node_transform(rec)

        if self._custom_shaders:
            for sh_key, sh_handle in self._custom_shaders.items():
                self._sync_sky_uniforms(sh_handle, is_sky=(sh_key in ('sky', 'sky3d')))

            for rec, sh_handle in self._custom_shader_nodes:
                self._sync_node_transform(rec)
                vis = getattr(rec.entity, 'visual3d', None)
                self._apply_uniforms(sh_handle, getattr(vis, 'shader_uniforms', None))

        if self._sky_node is not None and self._world is not None:
            env = getattr(self._world, 'environment', None)
            if env is not None and env.sky_follow_camera:
                self.g3d.update_node(
                    self._sky_node,
                    (self.cam_pos[0], -3.0, self.cam_pos[2]),
                    (0.0, 0.0, 0.0),
                    (1.0, 1.0, 1.0),
                )

        self.g3d.request_update()

    def _sync_node_transform(self, rec: _EntityNode3D) -> None:
        tf = rec.entity.transform
        self.g3d.update_node(
            rec.node,
            (tf.tx, tf.ty, tf.tz),
            (tf.rx, tf.ry, tf.rz),
            (tf.sx, tf.sy, tf.sz),
        )

    def _emit_static_model(
        self,
        model: Any,
        pos: tuple[float, float, float],
        scale: float,
        rot_y: float,
        offset: tuple[float, float, float],
        *,
        shader_handle: Shader3DHandle | None = None,
    ) -> Node3DHandle:
        node = self.g3d.create_node(
            pos=pos,
            rot_xyz=(0.0, rot_y, 0.0),
            scale=(scale, scale, scale),
            offset=offset,
        )
        for part in model.iter_parts():
            if part.mesh is None or part.mesh.vertices is None:
                continue

            self._apply_uniforms(shader_handle, getattr(part, 'shader_uniforms', None))

            instances = getattr(part, 'instances', None)
            if instances is not None and len(instances) > 0:
                self.g3d.add_instanced_mesh(
                    node,
                    part.mesh,
                    instances,
                    texture=part.texture,
                    color=tuple(part.color),  # type: ignore[arg-type]
                    mode=part.draw_mode,
                    double_sided=bool(part.double_sided),
                )
            else:
                self.g3d.add_mesh(
                    node,
                    part.mesh,
                    texture=part.texture,
                    color=tuple(part.color),  # type: ignore[arg-type]
                    mode=part.draw_mode,
                    double_sided=bool(part.double_sided),
                    dynamic=False,
                )
        self.g3d.close_node(node)
        return node

    def _emit_entity(
        self,
        entity: Any,
        *,
        track_cpu_meshes: bool,
        bind_bones: bool,
        shader_handle: Shader3DHandle | None = None,
    ) -> _EntityNode3D:
        tf = entity.transform
        vis = entity.visual3d
        off = getattr(vis, 'model_offset', (0.0, 0.0, 0.0))
        node = self.g3d.create_node(
            pos=(tf.tx, tf.ty, tf.tz),
            rot_xyz=(tf.rx, tf.ry, tf.rz),
            scale=(tf.sx, tf.sy, tf.sz),
            offset=off,
        )

        if bind_bones:
            anim = getattr(vis, 'animator', None)
            if anim is not None and getattr(anim, 'gpu_skinning', False):
                self.g3d.set_node_bones(node, anim.skin_matrices, anim.max_bones)

        self._apply_uniforms(shader_handle, getattr(vis, 'shader_uniforms', None))

        tracked: list[tuple[Mesh3DHandle, Any]] = []
        for part in vis.render_model.iter_parts():
            if part.mesh is None or part.mesh.vertices is None:
                continue

            self._apply_uniforms(shader_handle, getattr(part, 'shader_uniforms', None))

            instances = getattr(part, 'instances', None)
            if instances is not None and len(instances) > 0:
                self.g3d.add_instanced_mesh(
                    node,
                    part.mesh,
                    instances,
                    texture=part.texture,
                    color=tuple(part.color),  # type: ignore[arg-type]
                    mode=part.draw_mode,
                    double_sided=bool(part.double_sided),
                )
            else:
                handle = self.g3d.add_mesh(
                    node,
                    part.mesh,
                    texture=part.texture,
                    color=tuple(part.color),  # type: ignore[arg-type]
                    mode=part.draw_mode,
                    double_sided=bool(part.double_sided),
                    dynamic=track_cpu_meshes,
                )
                if track_cpu_meshes and handle is not None:
                    tracked.append((handle, part))

        self.g3d.close_node(node)
        return _EntityNode3D(entity=entity, node=node, meshes=tracked)