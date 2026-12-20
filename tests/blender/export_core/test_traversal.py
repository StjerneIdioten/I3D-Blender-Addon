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
    assert all(node.instance_owner_id is None for node in ctx.ir.iter_nodes())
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


@pytest.mark.parametrize(
    ("keep_collections", "expected"),
    [
        pytest.param(
            True,
            [
                ("Nested", None),
                ("InsideChild", "Nested"),
                ("InsideParent", None),
                ("CrossCollectionChild", "InsideParent"),
            ],
            id="collection-transform-groups",
        ),
        pytest.param(
            False,
            [("InsideChild", None), ("InsideParent", None), ("CrossCollectionChild", "InsideParent")],
            id="flattened-collections",
        ),
    ],
)
def test_collection_scope_uses_membership_on_both_sides_of_a_parent_link(
    empty_scene, make_export_context, keep_collections, expected
):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    scoped = _collection("Scoped", parent=empty_scene.collection)
    nested = _collection("Nested", parent=scoped)
    outside = _collection("Outside", parent=empty_scene.collection)
    inside_parent = _empty(scoped, "InsideParent")
    outside_parent = _empty(outside, "OutsideParent")
    _empty(outside, "OutsideChild", parent=inside_parent)
    _empty(nested, "InsideChild", parent=outside_parent)
    _empty(nested, "CrossCollectionChild", parent=inside_parent)
    ctx = make_export_context(keep_collections_as_transformgroups=keep_collections)

    run_export(ctx, CollectionScope(scoped))

    assert _hierarchy(ctx.ir) == expected


def test_collection_scope_uses_the_nearest_member_ancestor_when_a_parent_is_outside(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    scoped = _collection("Scoped", parent=empty_scene.collection)
    outside = _collection("Outside", parent=empty_scene.collection)
    root = _empty(scoped, "Root")
    gap = _empty(outside, "Gap", parent=root)
    _empty(scoped, "Child10", parent=gap)
    _empty(scoped, "Child2", parent=root)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(scoped))

    assert _hierarchy(ctx.ir) == [("Root", None), ("Child2", "Root"), ("Child10", "Root")]


def test_collection_scope_still_prunes_a_branch_at_an_excluded_out_of_scope_ancestor(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    scoped = _collection("Scoped", parent=empty_scene.collection)
    outside = _collection("Outside", parent=empty_scene.collection)
    root = _empty(scoped, "Root")
    excluded = _empty(outside, "Excluded", parent=root)
    excluded.i3d_attributes.exclude_from_export = True
    _empty(scoped, "Pruned", parent=excluded)
    _empty(scoped, "Kept", parent=root)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(scoped))

    assert _hierarchy(ctx.ir) == [("Root", None), ("Kept", "Root")]


def test_scene_scope_uses_scene_membership_on_both_sides_of_a_parent_link(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    other_scene = bpy.data.scenes.new("OtherScene")
    parent = _empty(master, "Parent")
    other_parent = _empty(other_scene.collection, "OtherParent")
    _empty(other_scene.collection, "OtherChild", parent=parent)
    _empty(master, "InsideChild", parent=other_parent)
    _empty(master, "OrdinaryChild", parent=parent)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(master))

    assert _hierarchy(ctx.ir) == [("InsideChild", None), ("Parent", None), ("OrdinaryChild", "Parent")]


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


def test_include_children_builds_one_file_wide_lookup_for_all_roots(empty_scene, make_export_context, monkeypatch):
    from bl_ext.user_default.i3dio.export_core import traverse
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    other_scene = bpy.data.scenes.new("OtherScene")
    first = _empty(empty_scene.collection, "Root2")
    second = _empty(empty_scene.collection, "Root10")
    other_scene_child = _empty(other_scene.collection, "OtherSceneChild", parent=first)
    unlinked_child = bpy.data.objects.new("UnlinkedChild", None)
    unlinked_child.parent = other_scene_child
    _empty(empty_scene.collection, "OrdinaryChild", parent=second)
    _empty(empty_scene.collection, "UnselectedRoot")

    build_lookup = traverse._direct_children_by_parent
    build_count = 0

    def count_lookup():
        nonlocal build_count
        build_count += 1
        return build_lookup()

    monkeypatch.setattr(traverse, "_direct_children_by_parent", count_lookup)
    ctx = make_export_context()
    run_export(ctx, ObjectScope((second, unlinked_child, first), include_children=True))

    assert build_count == 1
    assert _hierarchy(ctx.ir) == [
        ("Root2", None),
        ("OtherSceneChild", "Root2"),
        ("UnlinkedChild", "OtherSceneChild"),
        ("Root10", None),
        ("OrdinaryChild", "Root10"),
    ]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        pytest.param("collection", [("Root", None), ("Child", "Root")], id="collection"),
        pytest.param("selected-only", [("Root", None)], id="selected-only"),
        pytest.param("empty-selection", [], id="empty-selection"),
        pytest.param("excluded-root", [], id="excluded-root"),
    ],
)
def test_reverse_lookup_is_skipped_without_descendant_discovery(
    empty_scene, make_export_context, monkeypatch, mode, expected
):
    from bl_ext.user_default.i3dio.export_core import traverse
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope, ObjectScope

    def unexpected_lookup():
        pytest.fail("This scope should not build a file-wide parent lookup")

    monkeypatch.setattr(traverse, "_direct_children_by_parent", unexpected_lookup)
    master = empty_scene.collection
    root = _empty(master, "Root")
    _empty(master, "Child", parent=root)
    root.i3d_attributes.exclude_from_export = mode == "excluded-root"
    scopes = {
        "collection": CollectionScope(master),
        "selected-only": ObjectScope((root,)),
        "empty-selection": ObjectScope((), include_children=True),
        "excluded-root": ObjectScope((root,), include_children=True),
    }
    ctx = make_export_context()

    run_export(ctx, scopes[mode])

    assert _hierarchy(ctx.ir) == expected


def test_include_children_preserves_root_selection_across_an_excluded_branch(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    master = empty_scene.collection
    root = _empty(master, "Root")
    excluded = _empty(master, "Excluded", parent=root)
    excluded.i3d_attributes.exclude_from_export = True
    leaf = _empty(master, "Leaf", parent=excluded)

    selected_root_and_leaf = make_export_context()
    run_export(selected_root_and_leaf, ObjectScope((root, leaf), include_children=True))
    assert _hierarchy(selected_root_and_leaf.ir) == [("Root", None)]

    selected_leaf_only = make_export_context()
    run_export(selected_leaf_only, ObjectScope((leaf,), include_children=True))
    assert _hierarchy(selected_leaf_only.ir) == [("Leaf", None)]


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


@pytest.mark.parametrize("keep_collections", [False, True], ids=["flattened", "transform-groups"])
def test_collection_instances_expand_the_same_source_into_distinct_subtrees(
    empty_scene, make_export_context, keep_collections
):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    source = _collection("Source")
    first_group = _collection("FirstGroup", parent=source)
    second_group = _collection("SecondGroup", parent=source)
    member = _empty(first_group, "Member")
    second_group.objects.link(member)
    master.objects.link(member)
    later = _empty(master, "Instance10")
    earlier = _empty(master, "Instance2")
    for instance in (later, earlier):
        instance.instance_type = "COLLECTION"
        instance.instance_collection = source
    ctx = make_export_context(keep_collections_as_transformgroups=keep_collections)
    scope = CollectionScope(master)

    run_export(ctx, scope)

    (earlier_node,) = ctx.ir.nodes_for(earlier)
    (later_node,) = ctx.ir.nodes_for(later)
    earlier_member, later_member, direct = ctx.ir.nodes_for(member)
    assert list(ctx.ir.iter_roots()) == [earlier_node, later_node, direct]
    assert all(node.instance_owner_id is None for node in (earlier_node, later_node, direct))
    assert ctx.ir.nodes_for(source) == ()
    expected_order = []
    for index, (instance, occurrence) in enumerate(((earlier_node, earlier_member), (later_node, later_member))):
        expected_order.append(instance.id)
        assert occurrence.instance_owner_id == instance.id
        if keep_collections:
            first, second = ctx.ir.nodes_for(first_group)[index], ctx.ir.nodes_for(second_group)[index]
            assert ctx.ir.children_ids(instance.id) == (first.id, second.id)
            for group in (first, second):
                assert (group.parent_id, group.instance_owner_id) == (instance.id, instance.id)
            assert ctx.ir.children_ids(first.id) == (occurrence.id,)
            assert ctx.ir.children_ids(second.id) == ()
            assert occurrence.parent_id == first.id
            expected_order.extend((first.id, occurrence.id, second.id))
        else:
            assert ctx.ir.children_ids(instance.id) == (occurrence.id,)
            assert occurrence.parent_id == instance.id
            expected_order.append(occurrence.id)

    assert ctx.ir.node_order == [*expected_order, direct.id]
    assert len(set(ctx.ir.node_ids_for(member))) == 3
    if not keep_collections:
        assert ctx.ir.nodes_for(first_group) == ctx.ir.nodes_for(second_group) == ()

    repeated = make_export_context(keep_collections_as_transformgroups=keep_collections)
    run_export(repeated, scope)
    assert _hierarchy(repeated.ir) == _hierarchy(ctx.ir)
    assert [(node.id, node.parent_id, node.instance_owner_id) for node in repeated.ir.iter_nodes()] == [
        (node.id, node.parent_id, node.instance_owner_id) for node in ctx.ir.iter_nodes()
    ]
    for datablock in (member, earlier, later, source, first_group, second_group):
        assert repeated.ir.node_ids_for(datablock) == ctx.ir.node_ids_for(datablock)


@pytest.mark.parametrize("mode", ["scene", "include-children", "selected-only"])
def test_collection_instance_has_both_instanced_contents_and_ordinary_children(empty_scene, make_export_context, mode):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope, ObjectScope

    master = empty_scene.collection
    source = _collection("Source")
    member = _empty(source, "InstancedMember")
    _empty(source, "ParentedMember", parent=member)
    external_parent = _empty(_collection("Outside"), "ExternalParent")
    _empty(source, "ExternalChild", parent=external_parent)
    nested_source = _collection("NestedSource")
    _empty(nested_source, "NestedMember")
    nested = _empty(source, "NestedInstance")
    nested.instance_type = "COLLECTION"
    nested.instance_collection = nested_source
    _empty(source, "NestedOrdinaryChild", parent=nested)
    instance = _empty(master, "Instance")
    instance.instance_type = "COLLECTION"
    instance.instance_collection = source
    _empty(master, "OrdinaryChild", parent=instance)
    _empty(master, "SceneOnly", parent=member)
    ctx = make_export_context()
    scope = (
        CollectionScope(master)
        if mode == "scene"
        else ObjectScope((instance,), include_children=mode == "include-children")
    )

    run_export(ctx, scope)

    expected = [
        ("Instance", None),
        ("ExternalChild", "Instance"),
        ("InstancedMember", "Instance"),
        ("ParentedMember", "InstancedMember"),
        ("NestedInstance", "Instance"),
        ("NestedMember", "NestedInstance"),
        ("NestedOrdinaryChild", "NestedInstance"),
    ]
    if mode != "selected-only":
        expected.append(("OrdinaryChild", "Instance"))
    if mode == "scene":
        expected.append(("SceneOnly", None))
    assert _hierarchy(ctx.ir) == expected
    (instance_id,) = ctx.ir.node_ids_for(instance)
    (nested_id,) = ctx.ir.node_ids_for(nested)
    expected_owners = {
        name: instance_id
        for name in ("ExternalChild", "InstancedMember", "ParentedMember", "NestedInstance", "NestedOrdinaryChild")
    }
    expected_owners["NestedMember"] = nested_id
    assert [(node.name, node.instance_owner_id) for node in ctx.ir.iter_nodes()] == [
        (name, expected_owners.get(name)) for name, _ in expected
    ]


def test_disabling_collection_instancing_keeps_only_ordinary_children(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    source = _collection("Source")
    member = _empty(source, "InstancedMember")
    instance = _empty(master, "Instance")
    instance.instance_type = "COLLECTION"
    instance.instance_collection = source
    instance.instance_type = "NONE"
    assert instance.instance_collection == source
    _empty(master, "OrdinaryChild", parent=instance)
    ctx = make_export_context()

    run_export(ctx, CollectionScope(master))

    assert _hierarchy(ctx.ir) == [("Instance", None), ("OrdinaryChild", "Instance")]
    assert ctx.ir.nodes_for(member) == ()


def test_repeated_scene_traversal_preserves_ids_and_hierarchy(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope

    master = empty_scene.collection
    parent = _empty(master, "Parent")
    _empty(master, "Child10", parent=parent)
    _empty(master, "Child2", parent=parent)
    # Link Child02 after Child2 to exercise a tie in the natural sibling sort.
    _empty(master, "Child02", parent=parent)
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
            ("Child02", "Parent"),
            ("Child2", "Parent"),
            ("Child10", "Parent"),
        ]
    )
    assert [(node.id, node.parent_id) for node in first.ir.iter_nodes()] == [
        (node.id, node.parent_id) for node in second.ir.iter_nodes()
    ]


@pytest.mark.parametrize("mode", ["scene", "include-children", "selected-only"])
def test_scope_preserves_sibling_order_for_case_only_sort_ties(empty_scene, make_export_context, mode):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope, ObjectScope

    master = empty_scene.collection
    parent = _empty(master, "Parent")
    lowercase = bpy.data.objects.new("part2", None)
    uppercase = _empty(master, "Part2", parent=parent)
    master.objects.link(lowercase)
    lowercase.parent = parent
    ctx = make_export_context()
    if mode == "selected-only":
        scope = ObjectScope((parent, uppercase, lowercase))
        expected = [uppercase.name, lowercase.name]
    else:
        scope = CollectionScope(master) if mode == "scene" else ObjectScope((parent,), include_children=True)
        expected = [child.name for child in parent.children]

    run_export(ctx, scope)

    (parent_id,) = ctx.ir.node_ids_for(parent)
    child_names = [ctx.ir.scene_nodes[node_id].name for node_id in ctx.ir.children_ids(parent_id)]
    assert child_names == expected


def test_include_children_preserves_input_order_for_tied_selected_roots(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import ObjectScope

    roots = [_empty(empty_scene.collection, "Tie" + "0" * i + "1") for i in range(12)]
    for order in (roots, list(reversed(roots))):
        ctx = make_export_context()
        run_export(ctx, ObjectScope((*order, order[0]), include_children=True))
        assert [node.source.blender_ref for node in ctx.ir.iter_roots()] == order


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
