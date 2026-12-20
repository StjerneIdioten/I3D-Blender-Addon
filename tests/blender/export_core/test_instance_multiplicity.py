"""Physical collection instances and authored collection links in the same Blender scene."""

from collections import Counter, defaultdict
from importlib.util import find_spec

import bpy
import pytest

# pyright: reportMissingImports=false


@pytest.fixture
def linked_instances(empty_scene):
    master = empty_scene.collection

    def collection(name, *parents):
        item = bpy.data.collections.new(name)
        for parent in parents:
            parent.children.link(item)
        return item

    def obj(name, *collections, parent=None, instance=None, x=0, mesh=False):
        data = None
        if mesh:
            data = bpy.data.meshes.new(name)
            data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        item = bpy.data.objects.new(name, data)
        for folder in collections:
            folder.objects.link(item)
        item.parent = parent
        item.location.x = x
        if instance is not None:
            item.instance_type = "COLLECTION"
            item.instance_collection = instance
        return item

    outer = collection("Outer", master)
    a, b = collection("A", outer), collection("B", outer)
    shared = collection("SharedFolder", a, b)
    inner = collection("Inner")
    inner_folder = collection("I", inner)
    root = obj("Root", outer, a, b, x=1, mesh=True)
    obj("Child", a, b, parent=root, x=2)
    obj("Deep link", shared, x=4)
    obj("Inner leaf", inner, inner_folder, x=3, mesh=True)
    nested = obj("Nested1", outer, b, instance=inner, x=10)
    obj("Nested2", shared, instance=inner, x=20)
    obj("Nested ordinary", outer, a, parent=nested, x=5)
    owners = tuple(obj(name, master, instance=outer, x=100) for name in ("Owner1", "Owner2"))
    obj("Direct ordinary", master, parent=owners[0], x=7)
    return outer, owners


@pytest.mark.parametrize("keep_groups", [False, True])
@pytest.mark.parametrize("relink", [False, True])
def test_expansion_uses_first_link_and_nearest_owner(linked_instances, make_export_context, keep_groups, relink):
    from bl_ext.user_default.i3dio.export_core.ir.node import ObjectSource
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    outer, owners = linked_instances
    if relink:
        a = outer.children["A"]
        outer.children.unlink(a)
        outer.children.link(a)
    ctx = make_export_context(keep_collections_as_transformgroups=keep_groups)
    run_export(ctx, ObjectScope(owners))
    ir = ctx.ir
    for obj in owners:
        (owner,) = ir.nodes_for(obj)
        contents = [node for node in ir.iter_nodes() if node.instance_owner_id == owner.id]
        objects = [node for node in contents if isinstance(node.source, ObjectSource)]
        assert Counter(node.name for node in objects) == Counter(
            ["Root", "Child", "Deep link", "Nested1", "Nested2", "Nested ordinary"]
        )
        members = {node.name: node for node in objects}
        assert members["Child"].parent_id == members["Root"].id
        assert members["Nested ordinary"].parent_id == members["Nested1"].id
        if keep_groups:
            winner = "B" if relink else "A"
            assert ir.scene_nodes[members["Root"].parent_id].name == winner
            shared = [node for node in contents if node.name == "SharedFolder"]
            assert [ir.scene_nodes[node.parent_id].name for node in shared] == [winner, "A" if relink else "B"]
            assert members["Deep link"].parent_id == members["Nested2"].parent_id == shared[0].id
            assert ir.children_ids(shared[1].id) == ()
            assert ir.scene_nodes[members["Nested1"].parent_id].name == "B"
        else:
            assert len(contents) == len(objects)
            assert all(members[name].parent_id == owner.id for name in ("Root", "Deep link", "Nested1", "Nested2"))
        for nested in (members["Nested1"], members["Nested2"]):
            inner = [node for node in ir.iter_nodes() if node.instance_owner_id == nested.id]
            assert [node.name for node in inner] == (["I", "Inner leaf"] if keep_groups else ["Inner leaf"])
            assert inner[-1].parent_id == (inner[0].id if keep_groups else nested.id)


@pytest.mark.parametrize("scope_name", ["scene", "collection", "selected", "with-children"])
def test_authored_links_exclusions_and_scope(linked_instances, make_export_context, scope_name):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope, ObjectScope

    outer, owners = linked_instances
    outer.all_objects["Nested1"].i3d_attributes.exclude_from_export = True
    ctx = make_export_context()
    scopes = {
        "scene": CollectionScope(ctx.scene.collection),
        "collection": CollectionScope(outer),
        "selected": ObjectScope(owners),
        "with-children": ObjectScope(owners, include_children=True),
    }
    run_export(ctx, scopes[scope_name])
    ir = ctx.ir
    assert not ir.nodes_for(outer.all_objects["Nested1"])
    assert not ir.nodes_for(outer.all_objects["Nested ordinary"])
    roots = ir.nodes_for(outer.all_objects["Root"])
    authored = scope_name in ("scene", "collection")
    assert sum(n.instance_owner_id is None for n in roots) == (3 if authored else 0)
    # Each authored path to Nested2 remains an owner and expands its inner mesh once.
    nested = ir.nodes_for(outer.all_objects["Nested2"])
    assert sum(n.instance_owner_id is None for n in nested) == (2 if authored else 0)
    inner_mesh = outer.all_objects["Nested2"].instance_collection.objects["Inner leaf"]
    assert Counter(n.instance_owner_id for n in ir.nodes_for(inner_mesh)) == Counter(n.id for n in nested)
    outer_ids = [n.id for obj in owners for n in ir.nodes_for(obj)]
    assert len(outer_ids) == (0 if scope_name == "collection" else 2)
    assert Counter(n.instance_owner_id for n in roots if n.instance_owner_id is not None) == Counter(outer_ids)
    direct = ir.nodes_for(ctx.scene.objects["Direct ordinary"])
    if scope_name in ("scene", "with-children"):
        (child,) = direct
        assert child.instance_owner_id is None
        assert child.parent_id == ir.nodes_for(owners[0])[0].id
    else:
        assert not direct


@pytest.mark.parametrize("keep_groups", [False, True])
def test_resolved_instance_worlds_match_depsgraph_multiset(linked_instances, make_export_context, keep_groups):
    from bl_ext.user_default.i3dio.export_core.ir.node import ObjectSource
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    if find_spec("bl_ext.user_default.i3dio.export_core.resolve.transforms") is None:
        pytest.skip("Requires the transform-resolution feature branch")
    outer, owners = linked_instances
    outer.instance_offset = (1.5, -2, 3)
    outer.all_objects["Nested1"].instance_collection.instance_offset = (-1, 2, 0.5)
    for owner in owners:
        owner.rotation_euler = (0.2, -0.1, 0.35)
        owner.scale = (-1.25, 0.8, 1.5)
    bpy.context.scene.unit_settings.scale_length = 0.25
    ctx = make_export_context(keep_collections_as_transformgroups=keep_groups)
    run_export(ctx, ObjectScope(owners))
    # Blender reports the outermost instancer. A source can occur twice inside that owner.
    expected, actual = defaultdict(list), defaultdict(list)
    for entry in ctx.depsgraph.object_instances:
        if entry.is_instance and entry.parent.original in owners:
            world = ctx.conversion_matrix @ entry.matrix_world @ ctx.conversion_matrix_inv
            world.translation *= ctx.unit_scale
            expected[entry.parent.original, entry.object.original].append(world)
    for node in ctx.ir.iter_nodes():
        if node.instance_owner_id is None or not isinstance(node.source, ObjectSource):
            continue
        parent = node
        world = node.matrix_local_export.copy()
        while parent.parent_id is not None:
            parent = ctx.ir.scene_nodes[parent.parent_id]
            if parent.emit:
                world = parent.matrix_local_export @ world
        actual[parent.source.blender_ref, node.source.blender_ref].append(world)

    assert sum(map(len, expected.values())) == 16
    assert actual.keys() == expected.keys()
    for key, reference in expected.items():
        # The two nested owners have distinct positions within each outer owner.
        emitted = sorted(actual[key], key=lambda m: m.translation.x)
        reference = sorted(reference, key=lambda m: m.translation.x)
        for got, want in zip(emitted, reference, strict=True):
            for row, expected_row in zip(got, want, strict=True):
                assert tuple(row) == pytest.approx(tuple(expected_row), abs=2e-5, rel=0)
