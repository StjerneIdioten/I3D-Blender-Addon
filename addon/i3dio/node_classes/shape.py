from collections import ChainMap, OrderedDict
from dataclasses import dataclass
from typing import ClassVar

import bpy
import mathutils
import numpy as np

from .. import addon_logging, xml_i3d
from ..i3d import I3D
from .node import Node, SceneGraphNode


class EvaluatedMesh:
    def __init__(
        self,
        i3d: I3D,
        mesh_object: bpy.types.Object,
        *,
        node: SceneGraphNode | None = None,
        reference_frame: mathutils.Matrix = None,
    ):
        self.i3d = i3d
        self.source_object = mesh_object
        self.node = node
        self.name: str = mesh_object.data.name
        self.object: bpy.types.Object = None
        self.mesh: bpy.types.Mesh = None
        self.logger = addon_logging.get_export_logger_for(self, object_name=self.name)
        self.generate_evaluated_mesh(mesh_object, reference_frame)

    def generate_evaluated_mesh(self, mesh_object: bpy.types.Object, reference_frame: mathutils.Matrix = None) -> None:
        if self.i3d.get_setting('apply_modifiers'):
            self.object = mesh_object.evaluated_get(self.i3d.depsgraph)
            self.logger.debug("is exported with modifiers applied")
        else:
            self.object = mesh_object
            self.logger.debug("is exported without modifiers applied")

        self.mesh = self.object.to_mesh(preserve_all_data_layers=False, depsgraph=self.i3d.depsgraph)

        # If a reference is given transform the generated mesh by that frame to place it somewhere else than center of
        # the mesh origo
        if reference_frame is not None:
            self.mesh.transform(reference_frame.inverted() @ self.object.matrix_world)

        conversion_matrix = self.i3d.conversion_matrix
        if self.i3d.get_setting('apply_unit_scale'):
            self.logger.debug("applying unit scaling")
            conversion_matrix = (
                mathutils.Matrix.Scale(bpy.context.scene.unit_settings.scale_length, 4) @ conversion_matrix
            )

        self.mesh.transform(conversion_matrix)
        if conversion_matrix.is_negative:
            self.mesh.flip_normals()
            self.logger.debug("conversion matrix is negative, flipping normals")

        # Calculates triangles from mesh polygons
        self.mesh.calc_loop_triangles()

    # On hold for the moment, it seems to be triggered at random times in the middle of an export which messes with
    # everything. Further investigation is needed.
    def __del__(self):
        pass
        # self.object.to_mesh_clear()


@dataclass
class MeshExtraction:
    positions: np.ndarray  # (num_verts, 3)
    normals: np.ndarray  # (num_loops, 3) normals per face corner (loop)
    uvs: list[np.ndarray]  # Each layer has shape (num_loops, 2)
    colors: np.ndarray | None  # (num_verts or num_loops, 4) RGBA
    colors_per_point: bool
    loop_vertex_indices: np.ndarray  # (num_loops,) mapping loop to vertex
    blend_indices: np.ndarray | None  # (num_verts, 4) or None
    blend_weights: np.ndarray | None  # (num_verts, 4) or None
    generic_values: np.ndarray | None  # (num_verts,) or None, used for generic meshes (geo nodes)
    triangle_loop_indices: np.ndarray  # (num_tris, 3) indices of loops for each triangle
    tri_material_indices: np.ndarray  # (num_tris,) material slot for each triangle


@dataclass
class LocalMeshResult:
    unique_dots: np.ndarray
    triangles: np.ndarray
    material_indices: np.ndarray
    mesh_obj: bpy.types.Mesh


# The triangle row selection is None when a contribution uses the whole mesh.
_SubsetContribution = tuple[MeshExtraction, float | int | None, np.ndarray | None]


class IndexedTriangleSet(Node):
    """
    Represents a collection of triangles (possibly merged from multiple meshes) to be exported as a single
    IndexedTriangleSet element in the I3D file. Handles mesh data extraction, attribute packing, material assignment,
    vertex deduplication, and final XML output.
    """

    ELEMENT_TAG: ClassVar[str] = 'IndexedTriangleSet'
    NAME_FIELD_NAME: ClassVar[str] = 'name'
    ID_FIELD_NAME: ClassVar[str] = 'shapeId'

    def __init__(
        self,
        id_: int,
        i3d: I3D,
        evaluated_mesh: EvaluatedMesh,
        *,
        shape_name: str | None = None,
        is_merge_group: bool = False,
        is_generic: bool = False,
        bone_mapping: ChainMap = None,
    ):
        self.id: int = id_
        self.i3d: I3D = i3d
        self.evaluated_mesh: EvaluatedMesh = evaluated_mesh
        self.shape_name: str = shape_name or self.evaluated_mesh.name
        self.bounding_volume_object: bpy.types.Object | None = (
            self.evaluated_mesh.source_object.data.i3d_attributes.bounding_volume_object
        )

        self.is_geo_nodes_generic: bool = False
        self.is_generic: bool = is_generic
        self.is_merge_group: bool = is_merge_group
        self.bone_mapping: ChainMap = bone_mapping

        self.pending_meshes: list[dict] = []
        self.bind_index: int = 0

        self.material_ids: list[int] = []
        self.subset_slot_indices: list[int | None] = []
        self.tangent: bool = False
        self.final_skin_bind_node_ids: list[int] = []

        self.final_has_uvs: bool = False
        self.final_max_uv_layers: int = 0
        self.should_pad_colors: bool = False
        self.export_colors: bool = False

        self.final_vertices = np.array([])
        self.final_triangles = np.array([])
        self.final_subsets = []
        super().__init__(id_, i3d, None)

    def _create_xml_element(self) -> None:
        super()._create_xml_element()
        self.xml_elements['vertices'] = xml_i3d.SubElement(self.element, 'Vertices')
        self.xml_elements['triangles'] = xml_i3d.SubElement(self.element, 'Triangles')
        self.xml_elements['subsets'] = xml_i3d.SubElement(self.element, 'Subsets')

    @property
    def name(self):
        return self.shape_name

    @property
    def element(self):
        return self.xml_elements['node']

    @element.setter
    def element(self, value):
        self.xml_elements['node'] = value

    def append_from_evaluated_mesh(self, mesh_to_append: EvaluatedMesh, generic_value: float = None):
        """Appends mesh data from another EvaluatedMesh to the pending queue."""
        if self.is_generic:
            self.logger.debug(f"Queueing mesh {mesh_to_append.mesh.name!r} with generic value '{generic_value}'")
            self.pending_meshes.append(
                {
                    'evaluated_mesh': mesh_to_append,
                    'id_value': generic_value or 0.0,  # The generic value
                }
            )
            return
        if self.is_merge_group:
            self.logger.debug(f"Queueing mesh {mesh_to_append.mesh.name!r} with bind index '{self.bind_index}'")
            self.pending_meshes.append(
                {
                    'evaluated_mesh': mesh_to_append,
                    'id_value': self.bind_index,  # The index into the final skinBindNodeIds list
                }
            )
            self.bind_index += 1
            return
        self.logger.warning("Cannot add a mesh to an IndexedTriangleSet that is neither a merge group nor generic.")

    def _extract_mesh_data(self, evaluated_mesh: EvaluatedMesh) -> MeshExtraction | None:
        """Extracts mesh data from a Blender mesh object and returns it in a structured format."""
        mesh = evaluated_mesh.mesh
        obj = evaluated_mesh.object
        num_verts = len(mesh.vertices)
        num_loops = len(mesh.loops)
        num_tris = len(mesh.loop_triangles)

        if not all([num_verts, num_loops, num_tris]):
            self.logger.warning(
                f"Object {obj.name!r} (mesh {mesh.name!r}) has no vertices, loops, or triangles. Skipping extraction."
            )
            return None

        # Vertex positions
        positions = np.empty((num_verts, 3), dtype=np.float32)
        mesh.attributes['position'].data.foreach_get('vector', positions.ravel())
        # Loop data
        loop_vertex_indices = np.empty(num_loops, dtype=np.int32)
        mesh.loops.foreach_get('vertex_index', loop_vertex_indices)
        normals = np.empty((num_loops, 3), dtype=np.float32)
        mesh.corner_normals.foreach_get('vector', normals.ravel())
        # Triangles
        tri_loop_indices = np.empty(num_tris * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get('loops', tri_loop_indices)
        tri_loop_indices = tri_loop_indices.reshape(num_tris, 3)
        if (material_indices := mesh.attributes.get('material_index')) is None:
            tri_material_indices = np.zeros(num_tris, dtype=np.int32)
        else:
            face_material_indices = np.empty(len(mesh.polygons), dtype=np.int32)
            material_indices.data.foreach_get('value', face_material_indices)
            triangle_faces = np.empty(num_tris, dtype=np.int32)
            mesh.loop_triangle_polygons.foreach_get('value', triangle_faces)
            tri_material_indices = face_material_indices[triangle_faces]

        uvs = []
        uv_layers = mesh.uv_layers
        uv_keys = list(uv_layers.keys())
        if self.i3d.get_setting('alphabetic_uvs'):
            uv_keys.sort()
        for uv_key in uv_keys[: self.final_max_uv_layers]:
            uv = np.empty((num_loops, 2), dtype=np.float32)
            uv_layers[uv_key].uv.foreach_get('vector', uv.ravel())
            uvs.append(uv)

        colors = None
        colors_per_point = False
        if len(mesh.color_attributes):
            # Fallback to first layer if no active color layer is set
            color_layer = mesh.color_attributes.active_color or mesh.color_attributes[0]
            domain = color_layer.domain
            if domain in {'POINT', 'CORNER'}:
                colors_per_point = domain == 'POINT'
                colors = np.empty((num_verts if colors_per_point else num_loops, 4), dtype=np.float32)
                color_layer.data.foreach_get('color_srgb', colors.ravel())
            else:
                self.logger.warning(f"Unsupported color domain '{domain}' for mesh {mesh.name!r}.")

        generic_values = None
        if (generic_layer := mesh.attributes.get('generic')) is not None:
            if generic_layer.domain != 'POINT':
                self.logger.warning(
                    f"'generic' attribute on object {obj.name!r} has domain '{generic_layer.domain}', "
                    "but only 'POINT' domain is supported. Attribute will be ignored."
                )
            elif not self.is_merge_group and self.bone_mapping is None:
                if generic_layer.data_type in {'FLOAT', 'INT', 'INT8', 'BOOLEAN'}:
                    generic_values = np.empty(num_verts, dtype=np.float32)
                    generic_layer.data.foreach_get('value', generic_values)
                else:
                    self.logger.warning(
                        f"'generic' attribute on object {obj.name!r} has type '{generic_layer.data_type}'. "
                        "Only scalar attributes are supported. Attribute will be ignored."
                    )

        # NOTE: Vertex groups are stored on the object and not the mesh
        vert_bone_indices, vert_bone_weights = self._extract_skinning_data(mesh, obj, loop_vertex_indices)

        return MeshExtraction(
            positions=positions,
            normals=normals,
            uvs=uvs,
            colors=colors,
            colors_per_point=colors_per_point,
            loop_vertex_indices=loop_vertex_indices,
            blend_indices=vert_bone_indices,
            blend_weights=vert_bone_weights,
            generic_values=generic_values,
            triangle_loop_indices=tri_loop_indices,
            tri_material_indices=tri_material_indices,
        )

    def _extract_skinning_data(
        self, mesh: bpy.types.Mesh, mesh_object: bpy.types.Object, loop_vertex_indices: np.ndarray
    ) -> tuple[np.ndarray | None, np.ndarray | None]:
        """Extracts, processes, and normalizes skinning data for up to 4 bone influences."""
        if not self.bone_mapping:
            return None, None  # Not a skinned mesh
        if not mesh_object.vertex_groups:
            self.logger.debug(
                f"Object {mesh_object.name!r} (mesh {mesh.name!r}) has no vertex groups. Skipping skinning."
            )
            return None, None  # Was initialized as skinned mesh, but has no vertex groups
        num_verts = len(mesh.vertices)

        # Map Blenders vertex groups to the final bone indices for the i3d file
        vg_map = {
            vg.index: self.bone_mapping[vg.name] for vg in mesh_object.vertex_groups if vg.name in self.bone_mapping
        }
        if not vg_map:
            self.logger.debug(
                f"Object {mesh_object.name!r} (mesh {mesh.name!r}) is skinned "
                "but has no vertex groups matching the armature bones."
            )
            return None, None

        # The 'skinBindNodeIds' attribute must be sorted by node ID. This creates the final mapping.
        bind_node_ids = sorted(vg_map.values())
        node_id_to_final_index = {node_id: i for i, node_id in enumerate(bind_node_ids)}

        # Extract all raw weight data from the mesh vertices
        groups_per_vert = np.array([len(v.groups) for v in mesh.vertices], dtype=np.int32)
        if (total_weights_count := groups_per_vert.sum()) == 0:
            self.logger.debug(
                f"Object {mesh_object.name!r} (mesh {mesh.name!r}) has no skinning weights. "
                "Skipping skinning data extraction."
            )
            return None, None

        # Pre-allocate lists and fill them with zeros
        all_weights_list = [0.0] * total_weights_count
        all_group_indices_list = [0] * total_weights_count

        cursor = 0
        for i, vert in enumerate(mesh.vertices):
            if (num_groups := groups_per_vert[i]) == 0:
                continue
            vert_weights = np.empty(num_groups, dtype=np.float32)
            vert.groups.foreach_get('weight', vert_weights)
            vert_indices = np.empty(num_groups, dtype=np.int32)
            vert.groups.foreach_get('group', vert_indices)
            # Place the weights and indices in the final lists
            all_weights_list[cursor : cursor + num_groups] = vert_weights
            all_group_indices_list[cursor : cursor + num_groups] = vert_indices
            cursor += num_groups

        # Convert the final lists to numpy arrays
        all_weights = np.array(all_weights_list, dtype=np.float32)
        all_group_indices = np.array(all_group_indices_list, dtype=np.int32)

        # Process weights per-vertex to filter, sort, and truncate to the top 4 influences
        final_indices = np.zeros((num_verts, 4), dtype=np.int32)
        final_weights = np.zeros((num_verts, 4), dtype=np.float32)

        weight_cursor = 0
        for i in range(num_verts):
            num_groups = groups_per_vert[i]
            if num_groups == 0:
                continue  # No weights for this vertex

            vert_weights = all_weights[weight_cursor : weight_cursor + num_groups]
            vert_group_indices = all_group_indices[weight_cursor : weight_cursor + num_groups]

            influences = []
            for j in range(num_groups):
                vg_idx = vert_group_indices[j]
                if vg_idx in vg_map:
                    node_id = vg_map[vg_idx]
                    final_idx = node_id_to_final_index[node_id]
                    influences.append((vert_weights[j], final_idx))  # weight, final bone index

            # Sort by weight descending and take the top 4
            influences.sort(key=lambda x: x[0], reverse=True)

            num_to_take = min(4, len(influences))
            for k in range(num_to_take):
                weight, index = influences[k]
                final_weights[i, k] = weight
                final_indices[i, k] = index

            weight_cursor += num_groups

        # Normalize weights so each vertex's influences sum to 1.0
        row_sums = final_weights.sum(axis=1, keepdims=True)
        if not (row_sums[loop_vertex_indices] > 0).any():
            return None, None
        # Avoid division by zero for vertices with no valid weights assigned
        np.divide(final_weights, row_sums, out=final_weights, where=row_sums != 0)
        self.final_skin_bind_node_ids = bind_node_ids
        return final_indices, final_weights

    def _get_vertex_buffer_dtype(self) -> np.dtype:
        """Creates the numpy dtype for the final packed vertex buffer."""
        fields = [
            ('position', '(3,)f4'),  # Vector of 3 floats for position
            ('normal', '(3,)f4'),  # Vector of 3 floats for normal
        ]
        for i in range(self.final_max_uv_layers):
            fields.append((f'uv{i}', '(2,)f4'))  # Each UV layer is a vector of 2 floats
        if self.export_colors:
            fields.append(('color', '(4,)f4'))  # RGBA color as a vector of 4 floats
        if self.is_merge_group or self.is_generic or self.is_geo_nodes_generic:
            fields.append(('id', 'f4'))
        if self.final_skin_bind_node_ids:
            fields.extend(
                [
                    ('blend_indices', '(4,)i4'),  # Vector of 4 ints
                    ('blend_weights', '(4,)f4'),  # Vector of 4 floats
                ]
            )
        return np.dtype(fields)

    def _warn_about_missing_layers(self, mesh_data: MeshExtraction, obj_name: str) -> None:
        """Warn when a contributor uses the subset's UV or color defaults."""
        group_type = "Shape"
        if self.is_merge_group:
            group_type = "Merge Group"
        elif self.is_generic:
            group_type = "Merge Children (generic)"

        if self.final_has_uvs:
            if not mesh_data.uvs:
                self.logger.warning(
                    f"{group_type} Inconsistency: Object {obj_name!r} has no UV layers, "
                    f"but other meshes in the group do. Padding with defaults."
                )
            elif len(mesh_data.uvs) < self.final_max_uv_layers:
                self.logger.warning(
                    f"{group_type} Inconsistency: Object {obj_name!r} has fewer UVs than expected. "
                    f"Padding with zeros to match {self.final_max_uv_layers} UV layers."
                )

        if self.should_pad_colors and mesh_data.colors is None:
            self.logger.warning(
                f"{group_type} Inconsistency: Object {obj_name!r} has no color attributes, "
                f"but other meshes in the group do. Padding with defaults."
            )

    def _get_fallback_material(
        self, obj_name: str, slots: list[bpy.types.Material | None], slot_index: int
    ) -> bpy.types.Material:
        """Choose the legacy fallback and warn once for the first missing slot."""
        materials = {material for material in slots if material is not None}
        if materials:
            self.logger.warning(
                f"Object {obj_name!r} has a triangle referencing an empty or out-of-bounds material slot "
                f"(index {slot_index}). Using fallback/default material."
            )
            if len(materials) == 1:
                return next(iter(materials))
        return self.i3d.get_default_material().blender_material

    def _group_mesh_triangles(
        self, obj_name: str, slots: list[bpy.types.Material | None], triangle_slots: np.ndarray
    ) -> list[tuple[bpy.types.Material, np.ndarray | None]]:
        """Return each used material and its triangle rows in first-use order."""
        min_slot = int(triangle_slots.min())
        max_slot = int(triangle_slots.max())
        num_slots = len(slots)
        if min_slot == max_slot:
            material = slots[min_slot] if 0 <= min_slot < num_slots else None
            if material is None:
                material = self._get_fallback_material(obj_name, slots, min_slot)
            return [(material, None)]

        # Give repeated material names one label. The extra slot represents
        # out-of-bounds indices, which use the same fallback as empty slots.
        labels_by_name: dict[str, int] = {}
        slot_labels = np.full(num_slots + 1, -1, dtype=np.int32)
        for index, material in enumerate(slots):
            if material is not None:
                slot_labels[index] = labels_by_name.setdefault(material.name, len(labels_by_name))

        slot_rows = triangle_slots
        if min_slot < 0 or max_slot >= num_slots:
            slot_rows = np.where((triangle_slots >= 0) & (triangle_slots < num_slots), triangle_slots, num_slots)
        labels = slot_labels[slot_rows]
        resolved_slots = slots
        if labels.min() < 0:
            missing = labels < 0
            fallback = self._get_fallback_material(obj_name, slots, int(triangle_slots[missing.argmax()]))
            labels[missing] = labels_by_name.setdefault(fallback.name, len(labels_by_name))
            resolved_slots = [material if material is not None else fallback for material in slots] + [fallback]

        if len(labels_by_name) == 1:
            return [(resolved_slots[slot_rows[0]], None)]

        groups = []
        for label in range(len(labels_by_name)):
            rows = np.flatnonzero(labels == label)
            if rows.size:
                first = rows[0]
                groups.append((first, resolved_slots[slot_rows[first]], rows))
        groups.sort(key=lambda group: group[0])
        return [(material, rows) for _, material, rows in groups]

    def _pack_subset(
        self, contributions: list[_SubsetContribution], dtype: np.dtype
    ) -> tuple[np.ndarray, np.ndarray | None]:
        """Pack referenced corners and map tessellated triangle corners back to their rows."""
        tessellated = [data.triangle_loop_indices.size > data.loop_vertex_indices.size for data, _, _ in contributions]
        triangle_to_dot = None
        if any(tessellated):
            num_corners = sum(
                data.triangle_loop_indices.size if rows is None else rows.size * 3 for data, _, rows in contributions
            )
            triangle_to_dot = np.empty(num_corners, dtype=np.intp)

        corner_rows = []
        next_corner = num_dots = 0
        for (data, _, rows), compact in zip(contributions, tessellated, strict=True):
            tri_loops = data.triangle_loop_indices if rows is None else data.triangle_loop_indices[rows]
            loops = tri_loops.reshape(-1)
            if triangle_to_dot is not None:
                end = next_corner + loops.size
                mapping = triangle_to_dot[next_corner:end]
                if compact:
                    referenced = np.zeros(data.loop_vertex_indices.size, dtype=bool)
                    referenced[loops] = True
                    # The cumulative count gives the one-based packed row of
                    # each referenced loop, in ascending loop-index order.
                    mapping[:] = np.cumsum(referenced, dtype=np.int32)[loops]
                    mapping += num_dots - 1
                    loops = np.flatnonzero(referenced)
                else:
                    mapping[:] = np.arange(num_dots, num_dots + loops.size, dtype=np.intp)
                next_corner = end
            corner_rows.append(loops)
            num_dots += loops.size

        subset_dots = np.empty(num_dots, dtype=dtype)
        start = 0
        for (data, id_value, _), loops in zip(contributions, corner_rows, strict=True):
            end = start + loops.size
            dots = subset_dots[start:end]
            vertices = data.loop_vertex_indices[loops]
            dots['position'] = data.positions[vertices]
            dots['normal'] = data.normals[loops]

            for i in range(self.final_max_uv_layers):
                dots[f'uv{i}'] = data.uvs[i][loops] if i < len(data.uvs) else 0.0
            if self.export_colors:
                color_indices = vertices if data.colors_per_point else loops
                dots['color'] = data.colors[color_indices] if data.colors is not None else 1.0
            if data.generic_values is not None:
                dots['id'] = data.generic_values[vertices]
            elif self.is_merge_group or self.is_generic:
                dots['id'] = id_value
            elif self.bone_mapping is not None and data.blend_indices is not None:
                dots['blend_indices'] = data.blend_indices[vertices]
                dots['blend_weights'] = data.blend_weights[vertices]
            start = end
        return subset_dots, triangle_to_dot

    def _process_meshes(self, meshes_to_process: list[dict]) -> None:
        """
        Processes all meshes and groups triangles by final material subset,
        producing packed, unique vertices and triangle indices for export.
        """
        self.logger.info(f"Starting Subset-by-Subset processing of {len(meshes_to_process)} mesh blocks.")
        self.final_skin_bind_node_ids.clear()

        # Max 4 UV layers allowed per mesh
        self.final_max_uv_layers = min(
            4,
            max(
                (
                    len(m['evaluated_mesh'].mesh.uv_layers)
                    for m in meshes_to_process
                    if m['evaluated_mesh'].mesh.uv_layers
                ),
                default=0,
            ),
        )
        self.final_has_uvs = self.final_max_uv_layers > 0
        self.should_pad_colors = any((len(m['evaluated_mesh'].mesh.color_attributes) > 0 for m in meshes_to_process))
        # Padding only needed if there are multiple meshes to process
        needs_padding = len(meshes_to_process) > 1

        # Group ALL triangles from ALL meshes by material
        self.logger.debug("Grouping all triangles by final material subset...")

        # Extract mesh data in its original domains. Apply defaults when packing.
        extracted_mesh_data: list[tuple[dict, MeshExtraction]] = []
        for entry in meshes_to_process:
            ev: EvaluatedMesh = entry['evaluated_mesh']
            object_name = ev.object.name
            mesh_data = self._extract_mesh_data(ev)
            if not mesh_data:
                self.logger.warning(f"Object {object_name!r} has no valid mesh data. Skipping.")
                continue
            if needs_padding:
                self._warn_about_missing_layers(mesh_data, object_name)
            extracted_mesh_data.append((entry, mesh_data))

        self.is_geo_nodes_generic = any(data.generic_values is not None for _, data in extracted_mesh_data)

        # Keep a list of contiguous contributions per material, in the order
        # in which their triangles are first encountered.
        subsets: dict[str, tuple[bpy.types.Material, list[_SubsetContribution]]] = {}
        root = self.evaluated_mesh.object
        blender_slots = [slot.material for slot in root.material_slots]
        for entry, mesh_data in extracted_mesh_data:
            obj = entry['evaluated_mesh'].object
            slots = blender_slots if obj == root else [slot.material for slot in obj.material_slots]
            for material, rows in self._group_mesh_triangles(obj.name, slots, mesh_data.tri_material_indices):
                _, contributions = subsets.setdefault(material.name, (material, []))
                contributions.append((mesh_data, entry['id_value'], rows))

        # Keep one entry per subset. A fallback material may have no source slot.
        self.subset_slot_indices = [
            blender_slots.index(material) if material in blender_slots else None for material, _ in subsets.values()
        ]
        self.logger.debug(f"Subset slot indices: {self.subset_slot_indices!r}")

        self.logger.debug(f"Found {len(subsets)} unique materials across all processed meshes.")
        self.material_ids = [self.i3d.add_material(material) for material, _ in subsets.values()]
        self.tangent = self.tangent or any(self.i3d.materials[mat_id].is_normalmapped() for mat_id in self.material_ids)

        def _decide_color_for_mesh(mesh_mode: str, override: str, shader_requires: bool, has_color_attr: bool) -> bool:
            mode = 'IF_PRESENT' if override == 'FORCE_IF_PRESENT' else 'AUTO' if override == 'FORCE_AUTO' else mesh_mode
            if mode == 'IF_PRESENT':
                return has_color_attr
            return shader_requires and has_color_attr

        override = self.i3d.get_setting('vertex_color_override')
        _mat_requires_color = any(self.i3d.materials[mat_id].requires_color_attribute() for mat_id in self.material_ids)
        _should_export_color = False
        _missing_auto = []
        _always_missing = []
        for entry in meshes_to_process:
            _ev: EvaluatedMesh = entry['evaluated_mesh']
            mesh_mode = _ev.source_object.data.i3d_attributes.color_export  # "ALWAYS" or "AUTO"
            has_color_attr = len(_ev.mesh.color_attributes) > 0
            eff_mode = 'ALWAYS' if override == 'FORCE_ALWAYS' else 'AUTO' if override == 'FORCE_AUTO' else mesh_mode

            if eff_mode == 'AUTO' and _mat_requires_color and not has_color_attr:
                _missing_auto.append(_ev.object.name)
            elif eff_mode == 'ALWAYS' and _mat_requires_color and not has_color_attr:
                _always_missing.append(_ev.object.name)

            _should_export_color = _should_export_color or _decide_color_for_mesh(
                mesh_mode, override, _mat_requires_color, has_color_attr
            )

        self.export_colors = _should_export_color
        if _missing_auto:
            self.logger.warning(
                "Materials require vertex colors but these meshes have no color attribute: {:s}. "
                "Add a color layer or set Vertex Colors=Always.".format(", ".join(sorted(set(_missing_auto)))),
            )
        if _always_missing:
            self.logger.warning(
                "Vertex Colors=Always but these meshes have no color attribute: {:s}. "
                "Add a color layer or set Vertex Colors=Auto.".format(", ".join(sorted(set(_always_missing)))),
            )

        dot_dtype = self._get_vertex_buffer_dtype()

        # Process material subsets to create contiguous buffers
        self.logger.debug("Processing subsets one by one to create contiguous vertex buffer...")

        final_vertices_list = []
        final_triangles_list = []
        final_subsets_info = []
        vertex_offset = 0
        triangle_offset = 0

        for mat_name, (_, contributions) in subsets.items():
            subset_dots, triangle_to_dot = self._pack_subset(contributions, dot_dtype)

            # Perform the weld on this single, complete subset. This creates the unique vertices for this subset.
            unique_verts_in_subset, inverse_indices = np.unique(subset_dots, return_inverse=True)

            if triangle_to_dot is not None:
                inverse_indices = inverse_indices[triangle_to_dot]
            new_triangles = inverse_indices.reshape(-1, 3)
            if vertex_offset:
                new_triangles += vertex_offset

            # Append results and update offsets
            final_vertices_list.append(unique_verts_in_subset)
            final_triangles_list.append(new_triangles)

            subsets_info = {
                'firstIndex': triangle_offset,
                'numVertices': len(unique_verts_in_subset),
                'firstVertex': vertex_offset,
                'numIndices': len(new_triangles) * 3,
            }

            if slot_name := self.i3d.materials[mat_name].get_slot_name():
                self.logger.debug(f"Subset for {mat_name!r} have slot name: {slot_name!r}")
                subsets_info['materialSlotName'] = slot_name

            final_subsets_info.append(subsets_info)

            vertex_offset += len(unique_verts_in_subset)
            triangle_offset += len(new_triangles) * 3

            self.logger.debug(
                f"Processed {len(unique_verts_in_subset)} unique vertices and "
                f"{len(new_triangles)} triangles for material {mat_name!r}."
            )
            # Clean up large arrays for this subset
            del subset_dots, triangle_to_dot, unique_verts_in_subset, inverse_indices, new_triangles

        # Finalize and Cache
        if len(final_vertices_list) == 1:
            self.final_vertices = final_vertices_list[0]
            self.final_triangles = final_triangles_list[0]
        else:
            self.final_vertices = np.concatenate(final_vertices_list) if final_vertices_list else np.array([])
            self.final_triangles = np.concatenate(final_triangles_list) if final_triangles_list else np.array([])
        self.final_subsets = final_subsets_info

        self.logger.info("Finished mesh processing.")

    def process_and_write_mesh_data(self):
        """
        This is the main workhorse. It processes mesh data (either single or merged)
        and writes the final results to the XML elements.
        """
        self.logger.debug(f"Starting final processing for shape {self.name!r}")

        # Gather all meshes to process
        meshes_to_process = []
        if self.is_merge_group or self.is_generic:
            meshes_to_process = self.pending_meshes
        else:  # Standard mesh case
            meshes_to_process = [{'evaluated_mesh': self.evaluated_mesh, 'id_value': None}]

        if not meshes_to_process:
            self.logger.warning(f"No meshes to process for shape {self.name!r}.")
            return
        self._process_meshes(meshes_to_process)

        # Write the final mesh data to XML
        final_verts = self.final_vertices
        if final_verts.size == 0:
            self.logger.warning(f"No vertices to export for shape {self.name!r}.")
            return

        self._write_attribute('count', final_verts.shape[0], 'vertices')
        self._write_attribute('normal', True, 'vertices')
        if self.tangent:  # Dependant on if the mesh has a normal map connected in the material or not
            self._write_attribute('tangent', True, 'vertices')
        if self.final_has_uvs:
            # Determine the actual number of UV layers present
            final_verts_dtype = self.final_vertices.dtype
            for i in range(self.final_max_uv_layers):
                if f'uv{i}' in final_verts_dtype.names:
                    self._write_attribute(f"uv{i}", True, 'vertices')
        if self.export_colors:
            self._write_attribute('color', True, 'vertices')

        if self.is_generic or self.is_geo_nodes_generic:
            self.logger.debug(f"Setting generic to True for shape {self.name!r}")
            self._write_attribute('generic', True, 'vertices')
        elif self.is_merge_group:
            self.logger.debug(f"Setting singleblendweights to True for merge group {self.name!r}")
            self._write_attribute('singleblendweights', True, 'vertices')
        elif self.final_skin_bind_node_ids:
            self.logger.debug(f"Setting blendweights to True for skinned shape {self.name!r}")
            self._write_attribute('blendweights', True, 'vertices')

        self._process_bounding_volume()

        for vert_row in final_verts:
            vertex_attributes = {
                'p': " ".join(f"{v:.6g}" for v in vert_row['position']),
                'n': " ".join(f"{v:.6g}" for v in vert_row['normal']),
            }

            if self.final_has_uvs:
                for i in range(self.final_max_uv_layers):
                    if f'uv{i}' in final_verts.dtype.names:
                        vertex_attributes[f't{i}'] = " ".join(f"{v:.6g}" for v in vert_row[f'uv{i}'])

            # Cannot have merge groups or generic in combination with skinning
            if 'id' in final_verts.dtype.names:
                if self.is_generic or self.is_geo_nodes_generic:
                    vertex_attributes['g'] = f"{vert_row['id']}"
                elif self.is_merge_group:
                    vertex_attributes['bi'] = f"{int(vert_row['id'])}"
            elif self.final_skin_bind_node_ids:
                vertex_attributes['bw'] = " ".join(f"{w:.6g}" for w in vert_row['blend_weights'])
                vertex_attributes['bi'] = " ".join(str(i) for i in vert_row['blend_indices'])

            if self.export_colors:
                vertex_attributes['c'] = " ".join(f"{v:.6g}" for v in vert_row['color'])

            xml_i3d.SubElement(self.xml_elements['vertices'], 'v', vertex_attributes)
        self._write_attribute('count', self.final_triangles.shape[0], 'triangles')
        for tri in self.final_triangles:
            xml_i3d.SubElement(self.xml_elements['triangles'], 't', {'vi': "{0} {1} {2}".format(*tri[:3])})

        self._write_attribute('count', len(self.final_subsets), 'subsets')
        for subset_info in self.final_subsets:
            attrs = {k: str(v) for k, v in subset_info.items()}
            xml_i3d.SubElement(self.xml_elements['subsets'], 'Subset', attrs)

        self.evaluated_mesh.node._write_attribute('materialIds', ' '.join(map(str, self.material_ids)))
        self.logger.debug(f"Added {len(self.material_ids)} material IDs for shape {self.evaluated_mesh.node.name!r}")

        self.logger.info(
            f"Exported {self.final_vertices.shape[0]} vertices, {self.final_triangles.shape[0]} triangles"
            f" and {len(self.final_subsets)} subsets for shape {self.name!r}."
        )

    def populate_xml_element(self):
        if self.is_merge_group or self.is_generic:
            # Defer merge groups and generic shapes until children are appended
            self.logger.debug(f"Deferring population of {self.name!r} until all meshes are appended.")
            if self not in self.i3d.deferred_shapes_to_populate:
                self.i3d.deferred_shapes_to_populate.append(self)
            return

        # For single meshes, we can process them immediately
        self.logger.debug(f"Processing mesh {self.evaluated_mesh.name!r}")
        self.process_and_write_mesh_data()

    def _process_bounding_volume(self):
        if self.bounding_volume_object is None:
            return
        # Calculate the bounding volume center from the corners of the bounding box
        bv_center = mathutils.Vector([sum(x) for x in zip(*self.bounding_volume_object.bound_box)]) * 0.125
        # Transform the bounding volume center to world coordinates
        bv_center_world = self.bounding_volume_object.matrix_world @ bv_center
        # Get the translation offset between the bounding volume center in world coordinates
        # and the data objects world coordinates
        bv_center_offset = bv_center_world - self.evaluated_mesh.object.matrix_world.to_translation()
        # Get the bounding volume center in coordinates relative to the data object using it
        bv_center_relative = self.evaluated_mesh.object.matrix_world.to_3x3().inverted() @ bv_center_offset

        self._write_attribute("bvCenter", bv_center_relative @ self.i3d.conversion_matrix.inverted())
        self._write_attribute("bvRadius", max(self.bounding_volume_object.dimensions) / 2)


class ControlVertex:
    def __init__(self, position):
        self._position = position
        self._str = ''
        self._make_hash_string()

    def _make_hash_string(self):
        self._str = f"{self._position}"

    def __str__(self):
        return self._str

    def __hash__(self):
        return hash(self._str)

    def __eq__(self, other):
        return f"{self!s}" == f'{other!s}'

    def position_for_xml(self):
        return "{0:.6g} {1:.6g} {2:.6g}".format(*self._position)


class EvaluatedNurbsCurve:
    def __init__(
        self, i3d: I3D, shape_object: bpy.types.Object, name: str = None, reference_frame: mathutils.Matrix = None
    ):
        if name is None:
            self.name = shape_object.data.name
        else:
            self.name = name
        self.i3d = i3d
        self.object = None
        self.curve_data = None
        self.logger = addon_logging.get_export_logger_for(self, object_name=self.name)
        self.control_vertices = []
        self.generate_evaluated_curve(shape_object, reference_frame)

    def generate_evaluated_curve(self, shape_object: bpy.types.Object, reference_frame: mathutils.Matrix = None):
        self.object = shape_object

        self.curve_data = self.object.to_curve(depsgraph=self.i3d.depsgraph)

        # If a reference is given transform the generated mesh by that frame to place it somewhere else than center of
        # the mesh origo
        if reference_frame is not None:
            self.curve_data.transform(reference_frame.inverted() @ self.object.matrix_world)

        conversion_matrix = self.i3d.conversion_matrix
        if self.i3d.get_setting('apply_unit_scale'):
            self.logger.debug("applying unit scaling")
            conversion_matrix = (
                mathutils.Matrix.Scale(bpy.context.scene.unit_settings.scale_length, 4) @ conversion_matrix
            )

        self.curve_data.transform(conversion_matrix)


class NurbsCurve(Node):
    ELEMENT_TAG: ClassVar[str] = 'NurbsCurve'
    NAME_FIELD_NAME: ClassVar[str] = 'name'
    ID_FIELD_NAME: ClassVar[str] = 'shapeId'

    def __init__(self, id_: int, i3d: I3D, evaluated_curve_data: EvaluatedNurbsCurve, shape_name: str | None = None):
        self.id: int = id_
        self.i3d: I3D = i3d
        self.evaluated_curve_data: EvaluatedNurbsCurve = evaluated_curve_data
        self.control_vertex: OrderedDict[ControlVertex, int] = OrderedDict()
        self.spline_type = None
        self.spline_form = None
        if shape_name is None:
            self.shape_name = self.evaluated_curve_data.name
        else:
            self.shape_name = shape_name
        super().__init__(id_, i3d, None)

    @property
    def name(self):
        return self.shape_name

    @property
    def element(self):
        return self.xml_elements['node']

    @element.setter
    def element(self, value):
        self.xml_elements['node'] = value

    def process_spline(self, spline):
        if spline.type == 'BEZIER':
            points = spline.bezier_points
            self.spline_type = "cubic"
        elif spline.type == 'NURBS':
            points = spline.points
            self.spline_type = "cubic"
        elif spline.type == 'POLY':
            points = spline.points
            self.spline_type = "linear"
        else:
            self.logger.warning(f"{spline.type} is not supported! Export of this curve is aborted.")
            return

        for loop_index, point in enumerate(points):
            ctrl_vertex = ControlVertex(point.co.xyz)
            self.control_vertex[ctrl_vertex] = loop_index

        self.spline_form = "closed" if spline.use_cyclic_u else "open"

    def populate_from_evaluated_nurbscurve(self):
        spline = self.evaluated_curve_data.curve_data.splines[0]
        self.process_spline(spline)

    def write_control_vertices(self):
        for control_vertex in list(self.control_vertex.keys()):
            vertex_attributes = {'c': control_vertex.position_for_xml()}

            xml_i3d.SubElement(self.element, 'cv', vertex_attributes)

    def populate_xml_element(self):
        if len(self.evaluated_curve_data.curve_data.splines) == 0:
            self.logger.warning("has no splines! Export of this curve is aborted.")
            return

        self.populate_from_evaluated_nurbscurve()
        if self.spline_type:
            self._write_attribute('type', self.spline_type, 'node')
        if self.spline_form:
            self._write_attribute('form', self.spline_form, 'node')
        self.logger.debug(f"Has '{len(self.control_vertex)}' control vertices")
        self.write_control_vertices()


class ShapeNode(SceneGraphNode):
    ELEMENT_TAG: ClassVar[str] = 'Shape'

    def __init__(self, id_: int, shape_object: bpy.types.Object | None, i3d: I3D, parent: SceneGraphNode | None = None):
        self.shape_id: int | None = None
        super().__init__(id_=id_, blender_object=shape_object, i3d=i3d, parent=parent)

        self._create_shape()  # Create shape immediately upon initialization

    def _create_shape(self) -> None:
        """Creates the associated shape data (IndexTriangleSet or NurbsCurve) and stores its ID."""
        self.logger.debug(f"Creating shape data for object {self.blender_object.name!r}")
        if self.blender_object.type == 'CURVE':
            # Create and add the NurbsCurve data object to the i3d file
            self.shape_id = self.i3d.add_curve(EvaluatedNurbsCurve(self.i3d, self.blender_object))
            # Keep reference to the NurbsCurve element
            self.xml_elements['NurbsCurve'] = self.i3d.shapes[self.shape_id].element
        else:
            # Create and add the EvaluatedMesh data object to the i3d file
            self.shape_id = self.i3d.add_shape(EvaluatedMesh(self.i3d, self.blender_object, node=self))
            # Keep reference to the IndexedTriangleSet element
            self.xml_elements['IndexedTriangleSet'] = self.i3d.shapes[self.shape_id].element

    @property
    def _transform_for_conversion(self) -> mathutils.Matrix:
        return self.i3d.to_i3d(self._get_object_matrix())

    def is_instance(self) -> bool:
        """Return True if this shape node is an instance (not the source/original) of a processed mesh."""
        shape: IndexedTriangleSet = self.i3d.shapes.get(self.shape_id)
        if not shape:
            return False
        return shape.evaluated_mesh.source_object is not self.blender_object

    def populate_xml_element(self) -> None:
        if self.blender_object.type == 'MESH' and self.is_instance():
            # For mesh instances: Remap material IDs using slot indices to match subset order from original mesh
            shape: IndexedTriangleSet = self.i3d.shapes[self.shape_id]
            self.logger.debug(
                f"Instance detected: Original={shape.evaluated_mesh.source_object.name}, "
                f"Instance={self.blender_object.name}, shape_id={self.shape_id}"
            )
            blender_slots = [slot.material for slot in self.blender_object.material_slots]
            material_ids = shape.material_ids.copy()
            for index, slot_idx in enumerate(shape.subset_slot_indices):
                if slot_idx is None:
                    continue
                material = blender_slots[slot_idx] if slot_idx < len(blender_slots) else None
                if material is None:
                    material = self.i3d.get_default_material().blender_material
                material_ids[index] = self.i3d.add_material(material)
            self.logger.debug(f"writing {len(material_ids)} material IDs for instanced shape")
            self._write_attribute('materialIds', ' '.join(map(str, material_ids)))

        self._write_attribute('shapeId', self.shape_id)
        super().populate_xml_element()
