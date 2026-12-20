"""Scene graph construction, queries, and validation."""

from dataclasses import replace

import bpy
import pytest

# pyright: reportMissingImports=false


def test_ir_preserves_insertion_order_for_nodes_roots_and_siblings(make_export_context):
    ctx = make_export_context()
    root = ctx.builder.add_object(bpy.data.objects.new("RootZ", None), parent_id=None)
    first_child = ctx.builder.add_object(bpy.data.objects.new("ChildZ", None), parent_id=root)
    other_root = ctx.builder.add_object(bpy.data.objects.new("RootA", None), parent_id=None)
    second_child = ctx.builder.add_object(bpy.data.objects.new("ChildA", None), parent_id=root)

    assert [node.id for node in ctx.ir.iter_nodes()] == [root, first_child, other_root, second_child]
    assert [node.id for node in ctx.ir.iter_roots()] == [root, other_root]
    assert ctx.ir.children_ids(root) == (first_child, second_child)
    assert ctx.ir.children_ids(first_child) == ()


def test_builder_indexes_each_node_for_the_same_blender_datablock(make_export_context):
    ctx = make_export_context()
    collection = bpy.data.collections.new("Collection")
    obj = bpy.data.objects.new("Object", None)
    unused = bpy.data.objects.new("Unused", None)
    group = ctx.builder.add_collection(collection, parent_id=None)
    first = ctx.builder.add_object(obj, parent_id=None)
    second = ctx.builder.add_object(obj, parent_id=group)

    assert ctx.ir.node_ids_for(obj) == (first, second)
    assert [(node.id, node.parent_id) for node in ctx.ir.nodes_for(obj)] == [(first, None), (second, group)]
    assert ctx.ir.node_ids_for(collection) == (group,)
    assert ctx.ir.nodes_for(unused) == ()


def test_ir_filters_by_payload_source_type_and_emission(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import NodeKind, SourceKind

    ctx = make_export_context()
    collection = bpy.data.collections.new("Collection")
    mesh = bpy.data.objects.new("Mesh", bpy.data.meshes.new("Mesh"))
    group = ctx.builder.add_collection(collection, parent_id=None)
    empty = ctx.builder.add_object(bpy.data.objects.new("Empty", None), parent_id=group)
    object_node = ctx.builder.add_object(mesh, parent_id=group)
    shape = ctx.builder.add_derived_shape(name="Derived", parent_id=object_node, shape_id=1, source_obj=mesh)
    ctx.ir.scene_nodes[object_node].emit = False
    ctx.ir.scene_nodes[shape].source_object_type_override = "MESH"

    assert [node.id for node in ctx.ir.iter_nodes(kind=NodeKind.UNRESOLVED)] == [empty, object_node]
    assert [node.id for node in ctx.ir.iter_nodes(source_kind=SourceKind.COLLECTION)] == [group]
    assert [node.id for node in ctx.ir.iter_nodes(source_object_type="MESH")] == [object_node, shape]
    assert [node.id for node in ctx.ir.iter_nodes(emitted_only=True)] == [group, empty, shape]
    assert [node.id for node in ctx.ir.iter_nodes(source_kind=SourceKind.OBJECT, emitted_only=True)] == [empty]


def test_builder_creates_a_bone_transform_group_and_a_derived_shape(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import BoneRef, NodeKind, SourceKind

    bpy.ops.object.armature_add()
    armature = bpy.context.object
    bone_ref = BoneRef(armature, armature.data.bones[0].name)
    mesh = bpy.data.objects.new("Mesh", bpy.data.meshes.new("Mesh"))
    ctx = make_export_context()
    armature_id = ctx.builder.add_object(armature, parent_id=None)
    bone_id = ctx.builder.add_bone(bone_ref, parent_id=armature_id)
    shape_id = ctx.builder.add_derived_shape(name="Attachment", parent_id=bone_id, shape_id=7, source_obj=mesh)

    bone = ctx.ir.scene_nodes[bone_id]
    assert bone.name == bone_ref.bone_name
    assert bone.kind is NodeKind.TRANSFORM_GROUP
    assert bone.source.kind is SourceKind.BONE
    assert bone.source.blender_ref == bone_ref
    assert ctx.ir.children_ids(armature_id) == (bone_id,)

    (shape,) = ctx.ir.nodes_for(mesh)
    assert shape.id == shape_id
    assert shape.name == "Attachment"
    assert shape.kind is NodeKind.SHAPE
    assert shape.source.kind is SourceKind.OTHER
    assert shape.payload.shape_id == 7
    assert ctx.ir.children_ids(bone_id) == (shape_id,)


def test_adding_and_reparenting_nodes_updates_previously_queried_hierarchies(make_export_context):
    ctx = make_export_context()
    first = ctx.builder.add_object(bpy.data.objects.new("First", None), parent_id=None)
    second = ctx.builder.add_object(bpy.data.objects.new("Second", None), parent_id=None)
    assert [node.id for node in ctx.ir.iter_roots()] == [first, second]
    assert ctx.ir.children_ids(first) == ()

    moved = ctx.builder.add_object(bpy.data.objects.new("Moved", None), parent_id=first)
    sibling = ctx.builder.add_object(bpy.data.objects.new("Sibling", None), parent_id=second)
    assert ctx.ir.children_ids(first) == (moved,)
    assert ctx.ir.children_ids(second) == (sibling,)

    ctx.ir.attach(moved, second)
    assert ctx.ir.children_ids(first) == ()
    assert ctx.ir.children_ids(second) == (moved, sibling)

    ctx.ir.attach(moved, None)
    assert ctx.ir.children_ids(second) == (sibling,)
    assert [node.id for node in ctx.ir.iter_roots()] == [first, second, moved]


@pytest.mark.parametrize(
    ("node_id", "parent_id", "owner_id", "error", "message"),
    [
        pytest.param(10, None, None, RuntimeError, "already exists", id="duplicate-id"),
        pytest.param(20, 30, None, KeyError, "Parent node ID 30", id="missing-parent"),
        pytest.param(20, 20, None, ValueError, "cannot parent itself", id="self-parent"),
        pytest.param(20, None, 30, KeyError, "Instance owner node 30", id="missing-owner"),
        pytest.param(20, None, 20, ValueError, "cannot own itself", id="self-owner"),
    ],
)
def test_ir_rejects_invalid_nodes_without_adding_them(node_id, parent_id, owner_id, error, message):
    from bl_ext.user_default.i3dio.export_core.ir import ExportIR, SceneNode
    from bl_ext.user_default.i3dio.export_core.ir.node import ObjectSource, TransformGroupPayload

    obj = bpy.data.objects.new("Object", None)
    ir = ExportIR()
    root = SceneNode(id=10, name=obj.name, source=ObjectSource.from_object(obj), payload=TransformGroupPayload())
    ir.add_node(root)

    with pytest.raises(error, match=message):
        ir.add_node(replace(root, id=node_id, parent_id=parent_id, instance_owner_id=owner_id))

    assert list(ir.iter_nodes()) == [root]
    assert ir.node_ids_for(obj) == (root.id,)


def test_ir_rejects_invalid_reparenting_without_changing_the_tree(make_export_context):
    ctx = make_export_context()
    root = ctx.builder.add_object(bpy.data.objects.new("Root", None), parent_id=None)
    child = ctx.builder.add_object(bpy.data.objects.new("Child", None), parent_id=root)
    grandchild = ctx.builder.add_object(bpy.data.objects.new("Grandchild", None), parent_id=child)

    with pytest.raises(KeyError, match="Node ID 99"):
        ctx.ir.attach(99, root)
    with pytest.raises(KeyError, match="Parent node ID 99"):
        ctx.ir.attach(child, 99)
    with pytest.raises(ValueError, match="cannot parent itself"):
        ctx.ir.attach(child, child)
    with pytest.raises(ValueError, match="would create a cycle"):
        ctx.ir.attach(root, grandchild)

    assert [node.id for node in ctx.ir.iter_roots()] == [root]
    assert ctx.ir.children_ids(root) == (child,)
    assert ctx.ir.children_ids(child) == (grandchild,)


def test_emitted_children_flatten_nested_groups_and_preserve_order(make_export_context):
    ctx = make_export_context()
    group = ctx.builder.add_collection(bpy.data.collections.new("Group"), parent_id=None)
    first = ctx.builder.add_object(bpy.data.objects.new("First", None), parent_id=group)
    nested = ctx.builder.add_collection(bpy.data.collections.new("Nested"), parent_id=group)
    second = ctx.builder.add_object(bpy.data.objects.new("Second", None), parent_id=nested)
    grandchild = ctx.builder.add_object(bpy.data.objects.new("Grandchild", None), parent_id=second)
    last = ctx.builder.add_object(bpy.data.objects.new("Last", None), parent_id=None)
    ctx.ir.scene_nodes[group].emit = False
    ctx.ir.scene_nodes[nested].emit = False

    assert ctx.ir.emitted_child_ids(None) == [first, second, last]
    assert ctx.ir.emitted_child_ids(group) == [first, second]
    assert ctx.ir.emitted_child_ids(second) == [grandchild]
    assert ctx.ir.children_ids(group) == (first, nested)


def test_instance_owners_survive_reparenting_and_emission_changes(make_export_context):
    ctx = make_export_context()
    outer = ctx.builder.add_object(bpy.data.objects.new("Outer", None), parent_id=None)
    nested = ctx.builder.add_object(bpy.data.objects.new("Nested", None), parent_id=outer, instance_owner_id=outer)
    member = ctx.builder.add_object(bpy.data.objects.new("Member", None), parent_id=nested, instance_owner_id=nested)
    new_parent = ctx.builder.add_object(bpy.data.objects.new("NewParent", None), parent_id=None)
    ctx.ir.attach(member, new_parent)
    ctx.ir.attach(nested, None)
    ctx.ir.scene_nodes[outer].emit = False
    ctx.ir.scene_nodes[nested].emit = False
    ctx.ir.validate_basic()

    assert ctx.ir.scene_nodes[outer].instance_owner_id is None
    assert ctx.ir.scene_nodes[nested].instance_owner_id == outer
    assert ctx.ir.scene_nodes[member].instance_owner_id == nested
    assert ctx.ir.emitted_child_ids(None) == [new_parent]
    assert ctx.ir.emitted_child_ids(new_parent) == [member]


@pytest.mark.parametrize(
    ("node_order", "message"),
    [
        pytest.param([1, 1], "appears multiple times", id="duplicate-order-entry"),
        pytest.param([1, 2], "exists in node_order but not scene_nodes", id="unknown-order-entry"),
        pytest.param([], "Nodes missing from node_order", id="unlisted-node"),
    ],
)
def test_basic_validation_rejects_inconsistent_node_order(node_order, message):
    from bl_ext.user_default.i3dio.export_core.ir import ExportIR, SceneNode
    from bl_ext.user_default.i3dio.export_core.ir.node import SyntheticSource, TransformGroupPayload

    node = SceneNode(id=1, name="Group", source=SyntheticSource(), payload=TransformGroupPayload())
    ir = ExportIR(scene_nodes={node.id: node}, node_order=node_order)

    with pytest.raises(RuntimeError, match=message):
        ir.validate_basic()


@pytest.mark.parametrize(
    ("owner_ids", "error", "message"),
    [
        pytest.param((None, 1, 99), KeyError, "Instance owner node 99", id="missing-owner"),
        pytest.param((None, 1, 3), ValueError, "cannot own itself", id="self-owner"),
        pytest.param((2, 1, 2), ValueError, "cycle", id="two-node-cycle"),
        pytest.param((2, 3, 1), ValueError, "cycle", id="three-node-cycle"),
    ],
)
def test_basic_validation_rejects_invalid_owner_chains(make_export_context, owner_ids, error, message):
    ctx = make_export_context()
    obj = bpy.data.objects.new("Object", None)
    node_ids = [ctx.builder.add_object(obj, parent_id=None) for _ in owner_ids]
    for node_id, owner_id in zip(node_ids, owner_ids, strict=True):
        ctx.ir.scene_nodes[node_id].instance_owner_id = owner_id

    with pytest.raises(error, match=message):
        ctx.ir.validate_basic()


def test_basic_validation_handles_owner_chains_deeper_than_the_recursion_limit():
    from bl_ext.user_default.i3dio.export_core.ir import ExportIR, SceneNode
    from bl_ext.user_default.i3dio.export_core.ir.node import SyntheticSource, TransformGroupPayload

    root = SceneNode(id=2500, name="Owner", source=SyntheticSource(), payload=TransformGroupPayload())
    nodes = {root.id: root}
    for node_id in range(root.id - 1, 0, -1):
        nodes[node_id] = replace(root, id=node_id, instance_owner_id=node_id + 1)
    ir = ExportIR(scene_nodes=nodes, node_order=list(nodes))

    ir.validate_basic()


def test_resolved_validation_requires_classified_nodes(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import TransformGroupPayload

    ctx = make_export_context()
    obj = bpy.data.objects.new("Object", None)
    node_id = ctx.builder.add_object(obj, parent_id=None)

    ctx.ir.validate_basic()
    with pytest.raises(RuntimeError, match=rf"Node {node_id} is still unresolved"):
        ctx.ir.validate_basic(require_resolved=True)

    ctx.ir.scene_nodes[node_id].payload = TransformGroupPayload()
    ctx.ir.validate_basic(require_resolved=True)
