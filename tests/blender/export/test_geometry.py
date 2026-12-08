"""Check exported IndexedTriangleSets in triangle-corner order."""

import bpy
import pytest

TRIANGLE = ((0, 0, 0), (1, 0, 0), (0, 1, 0))
IDENTITY_AXES = {"axis_forward": "Y", "axis_up": "Z"}


def _mesh(scene, name, points=TRIANGLE, faces=((0, 1, 2),), materials=(), slots=()):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    for material in materials:
        mesh.materials.append(material)
    if slots:
        # Write the face attribute directly so tests can exercise invalid slots.
        attribute = mesh.attributes.get("material_index") or mesh.attributes.new("material_index", "INT", "FACE")
        attribute.data.foreach_set("value", slots)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def _triangle_strip(scene, name, materials, slots):
    points = [(x + 3 * i, y, z) for i in range(len(slots)) for x, y, z in TRIANGLE]
    faces = [(i, i + 1, i + 2) for i in range(0, len(points), 3)]
    return _mesh(scene, name, points, faces, materials, slots)


def _shape(root, name):
    node = root.find(f"Scene//Shape[@name='{name}']")
    assert node is not None
    geometry = root.find(f"Shapes/IndexedTriangleSet[@shapeId='{node.get('shapeId')}']")
    assert geometry is not None
    return node, geometry


def _draws(root, node, geometry):
    """Resolve each draw's material and its original winding through the index buffer."""
    materials = {element.get("materialId"): element.get("name") for element in root.findall("Materials/Material")}
    material_ids = node.get("materialIds").split()
    vertices = geometry.findall("Vertices/v")
    triangles = geometry.findall("Triangles/t")
    subsets = geometry.findall("Subsets/Subset")
    next_index = next_vertex = 0
    draws = []
    for material_id, subset in zip(material_ids, subsets, strict=True):
        first_index = int(subset.get("firstIndex"))
        num_indices = int(subset.get("numIndices"))
        first_vertex = int(subset.get("firstVertex"))
        num_vertices = int(subset.get("numVertices"))
        assert first_index == next_index and num_indices > 0 and num_indices % 3 == 0
        assert first_vertex == next_vertex and num_vertices > 0
        next_index += num_indices
        next_vertex += num_vertices
        corners = []
        for triangle in triangles[first_index // 3 : next_index // 3]:
            indices = tuple(int(index) for index in triangle.get("vi").split())
            assert len(indices) == 3
            assert all(first_vertex <= index < next_vertex for index in indices)
            corners.append(tuple(vertices[index].attrib for index in indices))
        draws.append((materials[material_id], corners))
    assert next_index == 3 * len(triangles) and next_vertex == len(vertices)
    return draws


def _values(corners, key):
    return [tuple(float(value) for value in corner[key].split()) for corner in corners]


def _generic(obj, domain, values):
    attr = obj.data.attributes.new("generic", "FLOAT", domain)
    attr.data.foreach_set("value", values)


def test_linked_shape_keeps_fallback_subset_between_overrides(empty_scene, export_i3d):
    a, b, override_a, override_b = [bpy.data.materials.new(name) for name in ("A", "B", "OverrideA", "OverrideB")]
    source = _triangle_strip(empty_scene, "Source", (a, None, b), (2, 1, 0, 1))
    linked = bpy.data.objects.new("SourceLinked", source.data)
    empty_scene.collection.objects.link(linked)
    for index, material in ((0, override_a), (2, override_b)):
        linked.material_slots[index].link = "OBJECT"
        linked.material_slots[index].material = material

    result = export_i3d(**IDENTITY_AXES)
    root = result.root
    source_node, geometry = _shape(root, source.name)
    linked_node, _ = _shape(root, linked.name)
    assert source_node.get("shapeId") == linked_node.get("shapeId")

    source_draws = _draws(root, source_node, geometry)
    linked_draws = _draws(root, linked_node, geometry)
    assert [name for name, _ in source_draws] == ["B", "i3d_default_material", "A"]
    assert [name for name, _ in linked_draws] == ["OverrideB", "i3d_default_material", "OverrideA"]
    assert [corners for _, corners in source_draws] == [corners for _, corners in linked_draws]
    for (_, triangles), offsets in zip(source_draws, ((0,), (3, 9), (6,)), strict=True):
        for corners, offset in zip(triangles, offsets, strict=True):
            assert _values(corners, "p") == [(x + offset, y, z) for x, y, z in TRIANGLE]


@pytest.mark.parametrize(("domain", "count"), [("FACE", 1), ("CORNER", 3)])
def test_unsupported_generic_domain_omits_vertex_channel(empty_scene, export_i3d, addon_log, domain, count):
    obj = _mesh(empty_scene, "UnsupportedGeneric")
    _generic(obj, domain, [0.25] * count)

    for _ in range(2):
        root = export_i3d(**IDENTITY_AXES).root
        node, geometry = _shape(root, obj.name)
        [(name, [corners])] = _draws(root, node, geometry)
        assert name == "i3d_default_material"
        assert _values(corners, "p") == list(TRIANGLE)
        assert geometry.find("Vertices").get("generic") is None
        assert all("g" not in corner for corner in corners)
    assert sum(f"has domain '{domain}'" in record.message for record in addon_log.records) == 2


@pytest.mark.parametrize("apply_transforms", [True, False])
def test_merge_children_keeps_point_generics_and_scalar_fallbacks(empty_scene, export_i3d, apply_transforms):
    shared, other = [bpy.data.materials.new(name) for name in ("Shared", "Other")]
    owner = _mesh(empty_scene, "MergeChildrenRoot", materials=(other,))
    owner.location = (10, 0, 0)
    owner.i3d_merge_children.enabled = True
    owner.i3d_merge_children.apply_transforms = apply_transforms
    owner.i3d_merge_children.interpolation_steps = 5

    a = _mesh(empty_scene, "A", materials=(shared,))
    b = _mesh(empty_scene, "B", materials=(shared,))
    nested = _mesh(empty_scene, "BNested", materials=(other,))
    c = _mesh(empty_scene, "C", materials=(shared,))
    a.parent = b.parent = c.parent = owner
    nested.parent = b
    a.location, b.location, c.location = (2, 0, 0), (0, 0, 3), (-2, 0, 0)
    nested.location = (0, 2, 0)
    _generic(a, "POINT", (0.125, 0.25, 0.5))
    _generic(b, "CORNER", (0.75,) * 3)

    root = export_i3d(features_to_export={"MERGE_CHILDREN"}, **IDENTITY_AXES).root
    node, geometry = _shape(root, owner.name)
    assert geometry.find("Vertices").get("generic") == "true"
    assert {shape.get("name") for shape in root.findall("Scene//Shape")} == {owner.name}
    [(name_a, triangles_a), (name_b, triangles_b)] = _draws(root, node, geometry)
    assert (name_a, name_b) == ("Shared", "Other")
    expected = (
        ((2, 0, 0) if apply_transforms else (0, 0, 0), (0.125, 0.25, 0.5)),
        ((0, 0, 3) if apply_transforms else (0, 0, 0), (5 / 32767,) * 3),
        ((-2, 0, 0) if apply_transforms else (0, 0, 0), (10 / 32767,) * 3),
        ((0, 2, 3) if apply_transforms else (0, 2, 0), (5 / 32767,) * 3),
    )
    for corners, (offset, generics) in zip(triangles_a + triangles_b, expected, strict=True):
        assert _values(corners, "p") == [tuple(p + t for p, t in zip(point, offset)) for point in TRIANGLE]
        assert [value[0] for value in _values(corners, "g")] == pytest.approx(generics)
        assert _values(corners, "n") == [(0, 0, 1)] * 3
        assert all("bi" not in corner for corner in corners)
