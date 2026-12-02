"""Deterministic workloads for the local Blender exporter benchmarks."""

import bmesh
import bpy

SCENARIOS = ("empty-hierarchy", "single-material-cube", "multi-material-cube", "merge-group")
WORKLOAD_VERSION = 2  # Bump when the generated scenes change.


def subdivided_cube(scene, index, cuts, materials, used_slots):
    name = f"Cube_{index:05d}"
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        bm.loops.layers.uv.new("UVMap")
        bmesh.ops.create_cube(bm, size=2.0, calc_uvs=True)
        bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=cuts, use_grid_fill=True)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    for material in materials:
        mesh.materials.append(material)
    mesh.polygons.foreach_set("material_index", [(face + index) % used_slots for face in range(len(mesh.polygons))])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def build_scene(name, parameters):
    """Build a factory scene and return its verified complexity and hierarchy."""
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    if name == "empty-hierarchy":
        empties = []
        for index in range(parameters["empty_count"]):
            obj = bpy.data.objects.new(f"Empty_{index:05d}", None)
            scene.collection.objects.link(obj)
            if index:
                obj.parent = empties[(index - 1) // parameters["branching_factor"]]
                obj.location = (index % 4, 0.5, 1.0)
            empties.append(obj)
        expected = {"objects": parameters["empty_count"], "roots": 1, "mesh_objects": 0, "triangles": 0}
    else:
        cuts = parameters["cuts"]
        cubes = parameters.get("merge_cubes", 1)
        material_count = 1 if name == "single-material-cube" else 3
        materials = [bpy.data.materials.new(f"Material_{index}") for index in range(material_count)]
        used_slots = min(material_count, 2)
        if name == "merge-group":
            group = scene.i3dio_merge_groups.add()
            group.name = "Benchmark Group"
            for index in range(cubes):
                slots = [materials[index % 3], materials[(index + 1) % 3]]
                obj = subdivided_cube(scene, index, cuts, slots, used_slots)
                obj.i3d_merge_group_index = 0
                obj.location = (3.0 * index, index % 3, 0.5 * (index % 5))
                obj.rotation_euler = (0.1 * (index % 7), 0.2 * (index % 5), 0.3 * (index % 3))
                obj.scale = (1.0 + 0.1 * (index % 5), 1.0, 1.0 + 0.2 * (index % 3))
                if index == 0:
                    group.root = obj
        else:
            subdivided_cube(scene, 0, cuts, materials, used_slots)
        expected = {
            "objects": cubes,
            "roots": cubes,
            "mesh_objects": cubes,
            "quads": cubes * 6 * (cuts + 1) ** 2,
            "triangles": cubes * 12 * (cuts + 1) ** 2,
            "uv_layers": cubes,
            "color_attributes": 0,
            "used_materials": 2 if name == "multi-material-cube" else material_count,
            "unused_material_slots": int(name == "multi-material-cube"),
            "merge_groups": int(name == "merge-group"),
        }

    bpy.context.view_layer.update()
    parents = {obj.name: obj.parent.name if obj.parent else None for obj in scene.objects}
    meshes = [obj.data for obj in scene.objects if obj.type == 'MESH']
    material_names = set()
    unused_slots = 0
    for mesh in meshes:
        used_indices = {polygon.material_index for polygon in mesh.polygons}
        material_names.update(mesh.materials[index].name for index in used_indices)
        unused_slots += len(mesh.materials) - len(used_indices)
    counts = {
        "objects": len(parents),
        "roots": sum(parent is None for parent in parents.values()),
        "mesh_objects": len(meshes),
        "mesh_vertices": sum(len(mesh.vertices) for mesh in meshes),
        "quads": sum(len(mesh.polygons) for mesh in meshes),
        "triangles": sum(len(mesh.loop_triangles) for mesh in meshes),
        "uv_layers": sum(len(mesh.uv_layers) for mesh in meshes),
        "color_attributes": sum(len(mesh.color_attributes) for mesh in meshes),
        "material_slots": sum(len(mesh.materials) for mesh in meshes),
        "used_materials": len(material_names),
        "unused_material_slots": unused_slots,
        "merge_groups": len(scene.i3dio_merge_groups),
    }
    for key, value in expected.items():
        if counts[key] != value:
            raise RuntimeError(f"Generated {name}: expected {value} {key}, got {counts[key]}")
    return counts, parents, material_names
