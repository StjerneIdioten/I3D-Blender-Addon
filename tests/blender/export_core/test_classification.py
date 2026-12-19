"""Base scene node classification and its effects on the export IR."""

import logging

import bpy
import pytest

# pyright: reportMissingImports=false


@pytest.mark.parametrize(
    ("object_type", "data_collection", "data_args", "base_kind"),
    [
        ("MESH", "meshes", (), "SHAPE"),
        ("CURVE", "curves", ("CURVE",), "SHAPE"),
        ("EMPTY", None, (), "TRANSFORM_GROUP"),
        ("LIGHT", "lights", ("POINT",), "LIGHT"),
        ("CAMERA", "cameras", (), "CAMERA"),
        ("ARMATURE", "armatures", (), "TRANSFORM_GROUP"),
        ("FONT", "curves", ("FONT",), "TRANSFORM_GROUP"),
    ],
    ids=["mesh", "curve", "empty", "light", "camera", "armature", "unsupported-font"],
)
@pytest.mark.parametrize("setting", ["missing", "enabled", "disabled", "empty-set"])
def test_classifies_object_types(make_export_context, object_type, data_collection, data_args, base_kind, setting):
    from bl_ext.user_default.i3dio.export_core.ir import NodeKind
    from bl_ext.user_default.i3dio.export_core.resolve.kinds import classify_nodes

    data = getattr(bpy.data, data_collection).new(object_type, *data_args) if data_collection else None
    obj = bpy.data.objects.new(object_type, data)
    assert obj.type == object_type
    enabled_types = {"enabled": {object_type}, "disabled": {"MESH", "EMPTY"} - {object_type}, "empty-set": set()}
    settings = {} if setting == "missing" else {"object_types_to_export": enabled_types[setting]}
    ctx = make_export_context(**settings)
    node = ctx.ir.scene_nodes[ctx.builder.add_object(obj, parent_id=None)]
    assert node.kind is NodeKind.UNRESOLVED

    classify_nodes(ctx)

    expected = NodeKind[base_kind] if setting in {"missing", "enabled"} else NodeKind.TRANSFORM_GROUP
    assert node.kind is expected
    assert not obj.is_property_set("i3d_reference")


@pytest.mark.parametrize(
    ("path", "enabled_types", "is_reference", "warns"),
    [
        pytest.param("", {"EMPTY"}, False, False, id="empty-path"),
        pytest.param("//missing/model.i3d", {"EMPTY"}, True, False, id="blender-relative-missing-file"),
        pytest.param("$data/models/model.I3D", {"EMPTY"}, True, False, id="game-path-uppercase-extension"),
        pytest.param("model.i3d.backup", {"EMPTY"}, False, True, id="invalid-extension"),
        pytest.param("model.i3d ", {"EMPTY"}, False, True, id="trailing-space"),
        pytest.param("//model.i3d", set(), False, False, id="explicit-empty-types"),
        pytest.param("//model.txt", {"MESH"}, False, False, id="disabled-empty"),
    ],
)
def test_classifies_reference_empties(make_export_context, addon_log, path, enabled_types, is_reference, warns):
    from bl_ext.user_default.i3dio.export_core.ir.node import ReferencePayload, TransformGroupPayload
    from bl_ext.user_default.i3dio.export_core.resolve.kinds import classify_nodes

    obj = bpy.data.objects.new("Reference", None)
    reference = obj.i3d_reference
    reference.path = path
    reference.runtime_loaded = True
    reference.child_path = "0>1"
    ctx = make_export_context(object_types_to_export=enabled_types)
    node = ctx.ir.scene_nodes[ctx.builder.add_object(obj, parent_id=None)]

    classify_nodes(ctx)

    if is_reference:
        assert node.payload == ReferencePayload(reference_path=path, runtime_loaded=True, child_path="0>1")
    else:
        assert node.payload == TransformGroupPayload()
    warnings = [record.getMessage() for record in addon_log.records if record.levelno == logging.WARNING]
    if warns:
        (warning,) = warnings
        assert repr(path) in warning and "TransformGroup" in warning
    else:
        assert warnings == []
    assert (reference.path, reference.runtime_loaded, reference.child_path) == (path, True, "0>1")
    assert ctx.files.entries() == []
    assert ctx.materials.entries() == []


def test_classification_preserves_existing_payloads_and_graph(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import BoneRef, ShapePayload
    from bl_ext.user_default.i3dio.export_core.resolve.kinds import classify_nodes

    bpy.ops.object.armature_add()
    armature = bpy.context.object
    mesh = bpy.data.objects.new("Mesh", bpy.data.meshes.new("Mesh"))
    collection = bpy.data.collections.new("Group")
    ctx = make_export_context()
    group_id = ctx.builder.add_collection(collection, parent_id=None)
    armature_id = ctx.builder.add_object(armature, parent_id=group_id)
    bone_ref = BoneRef(armature, armature.data.bones[0].name)
    bone_id = ctx.builder.add_bone(bone_ref, parent_id=armature_id)
    mesh_id = ctx.builder.add_object(mesh, parent_id=group_id)
    derived_id = ctx.builder.add_derived_shape(name="Attachment", parent_id=bone_id, shape_id=7, source_obj=mesh)
    classified_id = ctx.builder.add_object(mesh, parent_id=mesh_id)
    ctx.ir.scene_nodes[mesh_id].emit = False
    ctx.ir.scene_nodes[classified_id].payload = ShapePayload(
        shape_id=8, material_ids=[11], skin_bind_node_ids=[bone_id]
    )
    existing_payloads = {
        node_id: ctx.ir.scene_nodes[node_id].payload for node_id in (group_id, bone_id, derived_id, classified_id)
    }
    sources = {node.id: node.source for node in ctx.ir.iter_nodes()}
    assert ctx.ir.children_ids(group_id) == (armature_id, mesh_id)

    classify_nodes(ctx)

    assert ctx.ir.scene_nodes[mesh_id].payload == ShapePayload()
    assert ctx.ir.scene_nodes[mesh_id].emit is False
    assert ctx.ir.node_order == [group_id, armature_id, bone_id, mesh_id, derived_id, classified_id]
    assert ctx.ir.children_ids(group_id) == (armature_id, mesh_id)
    assert ctx.ir.children_ids(armature_id) == (bone_id,)
    assert ctx.ir.children_ids(bone_id) == (derived_id,)
    assert ctx.ir.emitted_child_ids(group_id) == [armature_id, classified_id]
    assert ctx.ir.node_ids_for(collection) == (group_id,)
    assert ctx.ir.node_ids_for(mesh) == (mesh_id, derived_id, classified_id)
    assert all(ctx.ir.scene_nodes[node_id].source is source for node_id, source in sources.items())
    assert all(ctx.ir.scene_nodes[node_id].payload is payload for node_id, payload in existing_payloads.items())
    assert ctx.ir.scene_nodes[derived_id].payload == ShapePayload(shape_id=7)
    assert ctx.ir.scene_nodes[classified_id].payload == ShapePayload(
        shape_id=8, material_ids=[11], skin_bind_node_ids=[bone_id]
    )
    ctx.ir.validate_basic(require_resolved=True)


def test_classification_is_idempotent(make_export_context, addon_log):
    from bl_ext.user_default.i3dio.export_core.resolve.kinds import classify_nodes

    obj = bpy.data.objects.new("Invalid Reference", None)
    obj.i3d_reference.path = "//invalid.txt"
    ctx = make_export_context()
    node = ctx.ir.scene_nodes[ctx.builder.add_object(obj, parent_id=None)]

    classify_nodes(ctx)
    payload = node.payload
    classify_nodes(ctx)

    assert node.payload is payload
    warnings = [record for record in addon_log.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "//invalid.txt" in warnings[0].getMessage()


@pytest.mark.parametrize("feature", ["MERGE_GROUPS", "MERGE_CHILDREN", "SKINNED_MESHES"])
def test_specialized_meshes_get_base_payloads(empty_scene, make_export_context, feature):
    from bl_ext.user_default.i3dio.export_core.ir.node import ShapePayload, TransformGroupPayload
    from bl_ext.user_default.i3dio.export_core.resolve.kinds import classify_nodes

    mesh = bpy.data.objects.new("Mesh", bpy.data.meshes.new("Mesh"))
    armature = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    ctx = make_export_context(features_to_export={feature})
    mesh_node = ctx.ir.scene_nodes[ctx.builder.add_object(mesh, parent_id=None)]
    armature_node = ctx.ir.scene_nodes[ctx.builder.add_object(armature, parent_id=None)]

    if feature == "MERGE_GROUPS":
        group = empty_scene.i3dio_merge_groups.add()
        group.name = "Merge Group"
        group.root = mesh
        mesh.i3d_merge_group_index = 0
    elif feature == "MERGE_CHILDREN":
        mesh.i3d_merge_children.enabled = True
        child = bpy.data.objects.new("Child", mesh.data)
        child.parent = mesh
        ctx.builder.add_object(child, parent_id=mesh_node.id)
    else:
        mesh.modifiers.new("Armature", "ARMATURE").object = armature

    classify_nodes(ctx)

    assert mesh_node.payload == ShapePayload()
    assert armature_node.payload == TransformGroupPayload()
    assert mesh_node.emit and armature_node.emit
    if feature == "MERGE_GROUPS":
        assert mesh.i3d_merge_group_index == 0
        assert group.root == mesh
    elif feature == "MERGE_CHILDREN":
        assert mesh.i3d_merge_children.enabled
        assert child.parent == mesh
        (child_node,) = ctx.ir.nodes_for(child)
        assert child_node.payload == ShapePayload()
        assert child_node.parent_id == mesh_node.id and child_node.emit
    else:
        assert mesh.modifiers["Armature"].object == armature


def test_default_pipeline_classifies_traversed_nodes(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import ReferencePayload, ShapePayload
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    ref = bpy.data.objects.new("Reference", None)
    ref.i3d_reference.path = "//reference.i3d"
    mesh = bpy.data.objects.new("Mesh", bpy.data.meshes.new("Mesh"))
    mesh.parent = ref
    empty_scene.collection.objects.link(ref)
    empty_scene.collection.objects.link(mesh)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(empty_scene.collection))

    (ref_node, mesh_node) = ctx.ir.iter_nodes()
    assert ref_node.payload == ReferencePayload(reference_path="//reference.i3d")
    assert mesh_node.payload == ShapePayload()
    assert mesh_node.parent_id == ref_node.id
    assert not ctx.filepath.exists()
