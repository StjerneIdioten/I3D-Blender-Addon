"""Independent exports within a single Blender session."""

from importlib import import_module

import bpy
import pytest


def test_repeated_export_uses_current_scene(empty_scene, export_i3d):
    obj = bpy.data.objects.new("FirstExport", None)
    empty_scene.collection.objects.link(obj)
    first = export_i3d()

    bpy.data.objects.remove(obj, do_unlink=True)
    replacement = bpy.data.objects.new("SecondExport", None)
    empty_scene.collection.objects.link(replacement)
    second = export_i3d()

    assert first.path != second.path
    assert first.root.find("Scene/TransformGroup[@name='FirstExport']") is not None
    assert second.root.find("Scene/TransformGroup[@name='FirstExport']") is None
    assert second.root.find("Scene/TransformGroup[@name='SecondExport']") is not None


def test_repeated_merge_group_export_preserves_contributor_uvs_and_colors(empty_scene, export_i3d, addon, monkeypatch):
    shape = import_module(f"{addon.__name__}.node_classes.shape")
    extract = shape.IndexedTriangleSet._extract_mesh_data
    recycled = None

    def extract_with_reused_identity(self, evaluated_mesh):
        nonlocal recycled
        data = extract(self, evaluated_mesh)
        if evaluated_mesh.object.name in {"MergeA", "MergeC"}:
            recycled = data
        return data

    # Make the collision deterministic across Python versions. Padding replaces
    # MergeA's extraction, so that identity can be reused by MergeC.
    monkeypatch.setattr(shape.IndexedTriangleSet, "_extract_mesh_data", extract_with_reused_identity)
    monkeypatch.setattr(shape, "id", lambda data: 0 if data is recycled else id(data), raising=False)

    material = bpy.data.materials.new("MergeMaterial")
    group = empty_scene.i3dio_merge_groups.add()
    group.name = "RepeatedMerge"
    uv0 = ((0, 0), (1, 0), (0, 1))
    uv1 = ((0.25, 0.5), (0.25, 0.75), (0.5, 0.5))
    zero_uv = ((0, 0),) * 3
    white = (1, 1, 1, 1)
    red = (1, 0, 0, 1)
    blue = (0, 0, 1, 1)

    contributors = (
        ("MergeA", (), None),
        ("MergeB", (uv0, uv1), red),
        ("MergeC", (uv0,), None),
        ("MergeD", (), blue),
    )
    expected = {}
    for name, uv_layers, color in contributors:
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        empty_scene.collection.objects.link(obj)
        obj.i3d_merge_group_index = 0
        if group.root is None:
            group.root = obj
        for index, values in enumerate(uv_layers):
            layer = mesh.uv_layers.new(name=f"UV{index}")
            layer.uv.foreach_set("vector", [component for uv in values for component in uv])
        if color is not None:
            layer = mesh.color_attributes.new(name="Paint", type="FLOAT_COLOR", domain="POINT")
            layer.data.foreach_set("color_srgb", color * 3)
            color = tuple(layer.data[0].color_srgb)
            mesh.i3d_attributes.color_export = "IF_PRESENT"
        expected[name] = (
            uv_layers[0] if uv_layers else zero_uv,
            uv_layers[1] if len(uv_layers) > 1 else zero_uv,
            color or white,
        )

    first_order = None
    for _ in range(6):
        root = export_i3d(features_to_export={"MERGE_GROUPS"}).root
        scene = root.find("Scene")
        merge_root = scene.find(".//Shape[@name='MergeA']")
        assert merge_root is not None
        nodes_by_id = {node.get("nodeId"): node.get("name") for node in scene.iter()}
        bind_names = [nodes_by_id[node_id] for node_id in merge_root.get("skinBindNodeIds").split()]
        shape = root.find(f"Shapes/IndexedTriangleSet[@shapeId='{merge_root.get('shapeId')}']")
        vertices = shape.findall("Vertices/v")
        order = []
        for triangle in shape.findall("Triangles/t"):
            corners = [vertices[int(index)] for index in triangle.get("vi").split()]
            assert len(corners) == 3
            bind_index = int(corners[0].get("bi"))
            assert all(int(corner.get("bi")) == bind_index for corner in corners)
            name = bind_names[bind_index]
            order.append(name)
            t0, t1, color = expected[name]
            for corner, expected_t0, expected_t1 in zip(corners, t0, t1, strict=True):
                assert tuple(map(float, corner.get("t0").split())) == pytest.approx(expected_t0), name
                assert tuple(map(float, corner.get("t1").split())) == pytest.approx(expected_t1), name
                assert tuple(map(float, corner.get("c").split())) == pytest.approx(color), name
        assert sorted(order) == sorted(expected)
        if first_order is None:
            first_order = order
        assert order == first_order
