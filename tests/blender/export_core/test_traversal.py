"""Discovery and hierarchy construction for Blender collection and object scopes."""

import bpy
import pytest

# pyright: reportMissingImports=false


def _collection(name, *, parent=None):
    collection = bpy.data.collections.new(name)
    if parent is not None:
        parent.children.link(collection)
    return collection


def _empty(collection, name, *, parent=None):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def _hierarchy(ir):
    names = {node.id: node.name for node in ir.iter_nodes()}
    return [(node.name, names.get(node.parent_id)) for node in ir.iter_nodes()]


@pytest.mark.parametrize(
    ("keep_collections", "expected"),
    [
        pytest.param(
            True,
            [
                ("BranchZ", None),
                ("Nested", "BranchZ"),
                ("NestedObject", "Nested"),
                ("BranchObject", "BranchZ"),
                ("BranchA", None),
                ("OtherObject", "BranchA"),
                ("Root2", None),
                ("Root10", None),
            ],
            id="collection-transform-groups",
        ),
        pytest.param(
            False,
            [
                ("NestedObject", None),
                ("BranchObject", None),
                ("OtherObject", None),
                ("Root2", None),
                ("Root10", None),
            ],
            id="flattened-collections",
        ),
    ],
)
def test_scene_scope_traverses_nested_collections_and_orders_roots(
    empty_scene, make_export_context, keep_collections, expected
):
    from bl_ext.user_default.i3dio.export_core.ir.node import NodeKind, SourceKind
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    branch_z = _collection("BranchZ", parent=master)
    branch_a = _collection("BranchA", parent=master)
    nested = _collection("Nested", parent=branch_z)
    _empty(nested, "NestedObject")
    _empty(branch_z, "BranchObject")
    _empty(branch_a, "OtherObject")
    _empty(master, "Root10")
    _empty(master, "Root2")
    ctx = make_export_context(keep_collections_as_transformgroups=keep_collections)

    run_export(ctx, CollectionScope(master))

    assert _hierarchy(ctx.ir) == expected
    assert [
        node.name for node in ctx.ir.iter_nodes(kind=NodeKind.TRANSFORM_GROUP, source_kind=SourceKind.COLLECTION)
    ] == (["BranchZ", "Nested", "BranchA"] if keep_collections else [])


def test_collection_scope_starts_at_the_contents_of_the_requested_collection(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    scoped = _collection("Scoped", parent=master)
    unrelated = _collection("Unrelated", parent=master)
    root = _empty(scoped, "ScopedRoot")
    _empty(scoped, "ScopedChild", parent=root)
    _empty(unrelated, "UnrelatedRoot")
    _empty(master, "SceneRoot")
    ctx = make_export_context(keep_collections_as_transformgroups=True)

    run_export(ctx, CollectionScope(scoped))

    assert _hierarchy(ctx.ir) == [("ScopedRoot", None), ("ScopedChild", "ScopedRoot")]


def test_scene_scope_preserves_parenting_between_objects_in_different_collections(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    child_collection = _collection("Children", parent=master)
    parent_collection = _collection("Parents", parent=master)
    parent = _empty(parent_collection, "Parent")
    _empty(child_collection, "Child", parent=parent)
    ctx = make_export_context(keep_collections_as_transformgroups=True)

    run_export(ctx, CollectionScope(master))

    assert _hierarchy(ctx.ir) == [
        ("Children", None),
        ("Parents", None),
        ("Parent", "Parents"),
        ("Child", "Parent"),
    ]


@pytest.mark.parametrize(
    ("include_children", "expected"),
    [
        pytest.param(False, [("Root", None), ("Leaf", "Root")], id="selected-only"),
        pytest.param(
            True,
            [("Root", None), ("Child2", "Root"), ("Leaf", "Child2"), ("Child10", "Root")],
            id="with-children",
        ),
    ],
)
def test_object_scope_builds_a_single_hierarchy_for_selected_ancestors_and_descendants(
    empty_scene, make_export_context, include_children, expected
):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    master = empty_scene.collection
    root = _empty(master, "Root")
    _empty(master, "Child10", parent=root)
    middle = _empty(master, "Child2", parent=root)
    leaf = _empty(master, "Leaf", parent=middle)
    ctx = make_export_context()

    run_export(ctx, ObjectScope((leaf, root), include_children=include_children))

    assert _hierarchy(ctx.ir) == expected


@pytest.mark.parametrize("include_children", [False, True], ids=["selected-only", "with-children"])
def test_object_scope_treats_a_child_of_an_out_of_scope_parent_as_a_root(
    empty_scene, make_export_context, include_children
):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    parent = _empty(empty_scene.collection, "OutsideParent")
    child = _empty(empty_scene.collection, "SelectedChild", parent=parent)
    ctx = make_export_context()

    run_export(ctx, ObjectScope((child,), include_children=include_children))

    assert _hierarchy(ctx.ir) == [("SelectedChild", None)]


def test_scene_scope_excludes_a_flagged_object_and_its_descendants(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    root = _empty(master, "Root")
    excluded = _empty(master, "Excluded", parent=root)
    excluded.i3d_attributes.exclude_from_export = True
    child = _empty(master, "Child", parent=excluded)
    _empty(master, "Grandchild", parent=child)
    _empty(master, "Kept", parent=root)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(master))

    assert _hierarchy(ctx.ir) == [("Root", None), ("Kept", "Root")]


def test_collection_instances_expand_the_same_source_into_distinct_subtrees(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    source = _collection("Source")
    nested = _collection("Nested", parent=source)
    member = _empty(nested, "Member")
    later = _empty(master, "Instance10")
    earlier = _empty(master, "Instance2")
    for instance in (later, earlier):
        instance.instance_type = "COLLECTION"
        instance.instance_collection = source
    ctx = make_export_context(keep_collections_as_transformgroups=True)

    run_export(ctx, CollectionScope(master))

    earlier_ids = ctx.ir.node_ids_for(earlier)
    later_ids = ctx.ir.node_ids_for(later)
    assert [node.id for node in ctx.ir.iter_roots()] == [*earlier_ids, *later_ids]
    assert ctx.ir.nodes_for(source) == ()
    nested_ids = ctx.ir.node_ids_for(nested)
    member_ids = ctx.ir.node_ids_for(member)
    assert len(set(nested_ids)) == len(set(member_ids)) == 2
    for instance_ids, nested_id, member_id in zip((earlier_ids, later_ids), nested_ids, member_ids, strict=True):
        (instance_id,) = instance_ids
        assert ctx.ir.children_ids(instance_id) == (nested_id,)
        assert ctx.ir.children_ids(nested_id) == (member_id,)


def test_repeated_scene_traversal_preserves_ids_and_hierarchy(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    parent = _empty(master, "Parent")
    _empty(master, "Child10", parent=parent)
    _empty(master, "Child2", parent=parent)
    scope = CollectionScope(master)

    first = make_export_context()
    run_export(first, scope)
    second = make_export_context()
    assert list(second.ir.iter_nodes()) == []
    run_export(second, scope)

    assert (
        _hierarchy(first.ir)
        == _hierarchy(second.ir)
        == [
            ("Parent", None),
            ("Child2", "Parent"),
            ("Child10", "Parent"),
        ]
    )
    assert [(node.id, node.parent_id) for node in first.ir.iter_nodes()] == [
        (node.id, node.parent_id) for node in second.ir.iter_nodes()
    ]


def test_export_pipeline_builds_ir_before_running_default_validation(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    discovered = _empty(master, "Discovered")
    ctx = make_export_context()
    invalid = ctx.builder.add_object(bpy.data.objects.new("Invalid", None), parent_id=None)
    ctx.ir.scene_nodes[invalid].parent_id = 99

    with pytest.raises(KeyError, match="Parent node 99 does not exist"):
        run_export(ctx, CollectionScope(master))

    (node,) = ctx.ir.nodes_for(discovered)
    assert node.parent_id is None
