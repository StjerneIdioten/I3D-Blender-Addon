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


def _uv(obj, name, values):
    layer = obj.data.uv_layers.new(name=name)
    layer.uv.foreach_set("vector", [component for uv in values for component in uv])


def _color(obj, domain, values):
    layer = obj.data.color_attributes.new(name="Paint", type="FLOAT_COLOR", domain=domain)
    layer.data.foreach_set("color_srgb", [component for color in values for component in color])
    obj.data.i3d_attributes.color_export = "IF_PRESENT"
    return [tuple(color.color_srgb) for color in layer.data]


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


@pytest.mark.parametrize("alphabetic_uvs", [False, True])
def test_merge_group_preserves_shared_subsets_and_bind_relationships(empty_scene, export_i3d, alphabetic_uvs):
    shared, root_only, child_only = [bpy.data.materials.new(name) for name in ("Shared", "RootOnly", "ChildOnly")]
    a = _triangle_strip(empty_scene, "MergeA", (root_only, shared, shared, None), (1, 0, 2, 3))
    b = _triangle_strip(empty_scene, "MergeB", (shared, child_only, None), (1, 0, 99, -4))
    c = _triangle_strip(empty_scene, "MergeC", (shared, shared, None), (2, 1))
    group = empty_scene.i3dio_merge_groups.add()
    group.name = "SharedSubsets"
    for height, obj in zip((0, 2, 4), (a, b, c), strict=True):
        obj.i3d_merge_group_index = 0
        obj.location = (8, 0, height)
    group.root = a
    _generic(a, "POINT", [0.5] * len(a.data.vertices))

    uv0 = [(0, 0), (1, 0), (0, 1)]
    uv1 = [(0.25, 0.5), (0.5, 0.5), (0.25, 0.75)]
    _uv(b, "Z", uv0 * 4)
    _uv(b, "A", uv1 * 4)
    _uv(c, "UV0", uv0 * 2)
    b_color = _color(b, "POINT", [(1, 0, 0, 1)] * 12)[:3]
    c_color = _color(c, "CORNER", [(0, 1, 0, 1), (0, 0, 1, 1), (0, 1, 1, 1)] * 2)[:3]
    zeros = [(0, 0)] * 3
    first_uv, second_uv = (uv1, uv0) if alphabetic_uvs else (uv0, uv1)
    expected_attributes = {
        "MergeA": (0, zeros, zeros, [(1, 1, 1, 1)] * 3),
        "MergeB": (2, first_uv, second_uv, b_color),
        "MergeC": (4, uv0, zeros, c_color),
    }
    expected_draws = {
        "Shared": [(a.name, 0), (a.name, 2), (b.name, 1), (c.name, 0), (c.name, 1)],
        "RootOnly": [(a.name, 1)],
        "i3d_default_material": [(a.name, 3), (b.name, 2), (b.name, 3)],
        "ChildOnly": [(b.name, 0)],
    }

    for _ in range(2):
        root = export_i3d(features_to_export={"MERGE_GROUPS"}, alphabetic_uvs=alphabetic_uvs, **IDENTITY_AXES).root
        node, geometry = _shape(root, a.name)
        assert geometry.find("Vertices").get("singleblendweights") == "true"
        assert geometry.find("Vertices").get("generic") is None
        names_by_id = {node.get("nodeId"): node.get("name") for node in root.find("Scene").iter()}
        bind_names = [names_by_id[node_id] for node_id in node.get("skinBindNodeIds").split()]
        assert bind_names == [a.name, b.name, c.name]
        draws = _draws(root, node, geometry)
        assert [name for name, _ in draws] == list(expected_draws)
        for name, triangles in draws:
            for corners, (contributor, face) in zip(triangles, expected_draws[name], strict=True):
                height, expected_uv0, expected_uv1, expected_color = expected_attributes[contributor]
                assert _values(corners, "p") == [(x + 3 * face, y, z + height) for x, y, z in TRIANGLE]
                assert _values(corners, "n") == [(0, 0, 1)] * 3
                assert _values(corners, "t0") == expected_uv0
                assert _values(corners, "t1") == expected_uv1
                for color, expected in zip(_values(corners, "c"), expected_color, strict=True):
                    assert color == pytest.approx(expected)
                assert [bind_names[int(corner["bi"])] for corner in corners] == [contributor] * 3
                assert all("g" not in corner for corner in corners)


@pytest.mark.parametrize("apply_modifiers", [True, False])
def test_geometry_nodes_exports_evaluated_positions_material_and_generic(empty_scene, export_i3d, apply_modifiers):
    source, evaluated = [bpy.data.materials.new(name) for name in ("SourceMat", "EvaluatedMat")]
    obj = _mesh(empty_scene, "GeometryNodes", materials=(source,))
    tree = bpy.data.node_groups.new("Evaluated Geometry", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    input_ = tree.nodes.new("NodeGroupInput")
    transform = tree.nodes.new("GeometryNodeTransform")
    transform.inputs["Translation"].default_value = (0, 0, 2)
    material = tree.nodes.new("GeometryNodeSetMaterial")
    material.inputs["Material"].default_value = evaluated
    store = tree.nodes.new("GeometryNodeStoreNamedAttribute")
    store.domain = "POINT"
    store.data_type = "FLOAT"
    store.inputs["Name"].default_value = "generic"
    store.inputs["Value"].default_value = 0.375
    output = tree.nodes.new("NodeGroupOutput")
    nodes = (input_, transform, material, store, output)
    for previous, next_node in zip(nodes, nodes[1:]):
        tree.links.new(previous.outputs["Geometry"], next_node.inputs["Geometry"])
    obj.modifiers.new("Evaluated Geometry", "NODES").node_group = tree

    root = export_i3d(apply_modifiers=apply_modifiers, **IDENTITY_AXES).root
    node, geometry = _shape(root, obj.name)
    [(name, [corners])] = _draws(root, node, geometry)
    if apply_modifiers:
        assert name == evaluated.name
        assert _values(corners, "p") == [(x, y, z + 2) for x, y, z in TRIANGLE]
        assert _values(corners, "g") == [(0.375,)] * 3
    else:
        assert name == source.name
        assert _values(corners, "p") == list(TRIANGLE)
        assert all("g" not in corner for corner in corners)


def _armature(scene, bones=("BoneA", "BoneB")):
    armature = bpy.data.armatures.new("Rig")
    rig = bpy.data.objects.new("Rig", armature)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    if bones:
        bpy.ops.object.mode_set(mode="EDIT")
        for z, name in enumerate(bones):
            bone = armature.edit_bones.new(name)
            bone.head, bone.tail = (0, 0, z), (0, 1, z)
        bpy.ops.object.mode_set(mode="OBJECT")
    return rig


@pytest.mark.parametrize(
    ("bones", "vertex_groups", "weighted_vertices"),
    [
        ((), (("BoneA", 1.0),), [0, 1, 2]),
        (("BoneA",), (), [0, 1, 2]),
        (("BoneA",), (("Unmatched", 1.0),), [0, 1, 2]),
        (("BoneA",), (("BoneA", None),), [0, 1, 2]),
        (("BoneA",), (("BoneA", None), ("Unmatched", 1.0)), [0, 1, 2]),
        (("BoneA",), (("BoneA", 0.0),), [0, 1, 2]),
        (("BoneA",), (("BoneA", 1.0),), [3]),
    ],
    ids=(
        "no-bones",
        "no-groups",
        "unmatched",
        "empty",
        "weights-only-in-unmatched-group",
        "zero-weights",
        "loose-vertex",
    ),
)
def test_armature_with_no_positive_matching_weights_exports_without_skinning(
    empty_scene, export_i3d, addon_log, bones, vertex_groups, weighted_vertices
):
    rig = _armature(empty_scene, bones)
    obj = _mesh(empty_scene, "Unweighted", (*TRIANGLE, (2, 0, 0)))
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    for name, weight in vertex_groups:
        group = obj.vertex_groups.new(name=name)
        if weight is not None:
            group.add(weighted_vertices, weight, "REPLACE")

    root = export_i3d(features_to_export={"SKINNED_MESHES"}, **IDENTITY_AXES).root
    node, geometry = _shape(root, obj.name)
    assert node.get("skinBindNodeIds") is None
    assert geometry.find("Vertices").get("blendweights") is None
    [(material, [corners])] = _draws(root, node, geometry)
    assert material == "i3d_default_material"
    assert _values(corners, "p") == list(TRIANGLE)
    assert all("bi" not in corner and "bw" not in corner for corner in corners)
    assert any("Exporting without skinning" in record.getMessage() for record in addon_log.records)


def test_skin_weights_and_bone_indices_remain_distinct_in_weld(empty_scene, export_i3d):
    rig = _armature(empty_scene)

    obj = _mesh(empty_scene, "Skinned", TRIANGLE * 4, ((0, 1, 2), (3, 4, 5), (6, 7, 8), (9, 10, 11)))
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    a = obj.vertex_groups.new(name="BoneA")
    b = obj.vertex_groups.new(name="BoneB")
    for start, weight in ((0, 0.8), (3, 0.6), (6, 0.2)):
        vertices = list(range(start, start + 3))
        a.add(vertices, weight, "REPLACE")
        b.add(vertices, 1 - weight, "REPLACE")

    root = export_i3d(features_to_export={"SKINNED_MESHES"}, **IDENTITY_AXES).root
    node, geometry = _shape(root, obj.name)
    names_by_id = {element.get("nodeId"): element.get("name") for element in root.find("Scene").iter()}
    binds = [names_by_id[node_id] for node_id in node.get("skinBindNodeIds").split()]
    assert set(binds) == {"BoneA", "BoneB"}
    [(material, triangles)] = _draws(root, node, geometry)
    assert material == "i3d_default_material"
    assert len(triangles) == 4
    expected = (("BoneA", "BoneB", 0.8), ("BoneA", "BoneB", 0.6), ("BoneB", "BoneA", 0.8))
    for corners, (first, second, weight) in zip(triangles[:3], expected, strict=True):
        assert _values(corners, "p") == list(TRIANGLE)
        for corner in corners:
            indices = [int(index) for index in corner["bi"].split()]
            assert [binds[index] for index in indices[:2]] == [first, second]
            assert list(map(float, corner["bw"].split())) == pytest.approx((weight, 1 - weight, 0, 0))
    assert _values(triangles[3], "p") == list(TRIANGLE)
    assert _values(triangles[3], "bw") == [(0, 0, 0, 0)] * 3
    for corner in triangles[3]:
        assert all(0 <= int(index) < len(binds) for index in corner["bi"].split())


def test_tessellated_merge_group_preserves_seams_and_subset_local_draws(empty_scene, export_i3d):
    a, b = [bpy.data.materials.new(name) for name in ("A", "B")]
    points = (
        (0, 0, 0),
        (1, 0, 0),
        (1, 1, 0),
        (0, 1, 0),
        (3, 0, 0),
        (5, 0, 0),
        (5, 1, 0),
        (4, 0.5, 0),
        (3, 1, 0),
    )
    # Coincident quads isolate UV, normal, and color differences at the same point.
    # The last quad repeats the full key across material subsets.
    quad = (0, 1, 2, 3)
    faces = (quad,) * 5 + ((4, 5, 6, 7, 8),)
    parent = _mesh(empty_scene, "MergeQuads", points, faces, (a, b), (1, 1, 1, 1, 0, 0))
    child = _mesh(empty_scene, "PureTriangle", materials=(b,))
    child.location.z = 2
    group = empty_scene.i3dio_merge_groups.add()
    group.name = "MixedTessellation"
    group.root = parent
    parent.i3d_merge_group_index = child.i3d_merge_group_index = 0

    base_uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    uvs = base_uvs * 5 + [(0, 0)] * 5
    uvs[4] = (0.25, 0)
    _uv(parent, "UV", uvs)
    normals = [(0, 0, 1)] * len(uvs)
    normals[8] = (0, 0.6, 0.8)
    parent.data.polygons.foreach_set("use_smooth", [True] * len(faces))
    parent.data.normals_split_custom_set(normals)
    rgba = [(1, 1, 1, 1)] * len(uvs)
    rgba[12] = (1, 0, 0, 1)
    colors = _color(parent, "CORNER", rgba)
    parent.data.calc_loop_triangles()

    root = export_i3d(features_to_export={"MERGE_GROUPS"}, **IDENTITY_AXES).root
    node, geometry = _shape(root, parent.name)
    names_by_id = {element.get("nodeId"): element.get("name") for element in root.find("Scene").iter()}
    bind_names = [names_by_id[bind_id] for bind_id in node.get("skinBindNodeIds").split()]
    assert bind_names == [parent.name, child.name]
    draws = _draws(root, node, geometry)
    assert [name for name, _ in draws] == [b.name, a.name]
    for slot, (_, actual) in zip((1, 0), draws, strict=True):
        expected = [triangle for triangle in parent.data.loop_triangles if triangle.material_index == slot]
        parent_corners = actual[:-1] if slot == 1 else actual
        for corners, triangle in zip(parent_corners, expected, strict=True):
            for corner, loop in zip(corners, triangle.loops, strict=True):
                vertex = parent.data.vertices[parent.data.loops[loop].vertex_index]
                assert _values((corner,), "p") == [tuple(vertex.co)]
                assert _values((corner,), "n")[0] == pytest.approx(parent.data.corner_normals[loop].vector, abs=2e-6)
                assert _values((corner,), "t0") == [uvs[loop]]
                assert _values((corner,), "c")[0] == pytest.approx(colors[loop])
                assert bind_names[int(corner["bi"])] == parent.name
        if slot == 1:
            child_corners = actual[-1]
            assert _values(child_corners, "p") == [(x, y, z + 2) for x, y, z in TRIANGLE]
            assert _values(child_corners, "n") == [(0, 0, 1)] * 3
            assert _values(child_corners, "t0") == [(0, 0)] * 3
            assert _values(child_corners, "c") == [(1, 1, 1, 1)] * 3
            assert [bind_names[int(corner["bi"])] for corner in child_corners] == [child.name] * 3
