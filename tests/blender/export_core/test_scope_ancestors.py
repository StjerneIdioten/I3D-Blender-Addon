"""Scope-specific behavior when objects share omitted ancestors."""

import bpy

# pyright: reportMissingImports=false


def test_shared_omitted_ancestors_resolve_per_scope(empty_scene, make_export_context):
    from bl_ext.user_default.i3dio.export_core.pipeline import run_export
    from bl_ext.user_default.i3dio.export_core.scope import CollectionScope, ObjectScope

    master = empty_scene.collection
    other_scene = bpy.data.scenes.new("OtherScene")

    def empty(name, collection, parent=None):
        obj = bpy.data.objects.new(name, None)
        collection.objects.link(obj)
        obj.parent = parent
        return obj

    root = empty("Root", master)
    excluded = empty("Excluded", other_scene.collection, root)
    excluded.i3d_attributes.exclude_from_export = True
    shared = empty("Shared", other_scene.collection, excluded)
    fork = empty("Fork", other_scene.collection, shared)
    blocked10 = empty("Blocked10", master, shared)
    blocked2 = empty("Blocked2", master, fork)
    bridge = empty("Bridge", other_scene.collection, root)
    kept = empty("Kept", master, bridge)

    def hierarchy(scope):
        ctx = make_export_context()
        run_export(ctx, scope)
        nodes = ctx.ir.scene_nodes
        return [
            (node.name, nodes[node.parent_id].name if node.parent_id is not None else None) for node in nodes.values()
        ]

    members = (blocked10, kept, blocked2, root)
    assert hierarchy(CollectionScope(master)) == [("Root", None), ("Kept", "Root")]
    assert hierarchy(ObjectScope(members)) == [
        ("Root", None),
        ("Blocked2", "Root"),
        ("Blocked10", "Root"),
        ("Kept", "Root"),
    ]
    assert hierarchy(ObjectScope(members, include_children=True)) == [
        ("Root", None),
        ("Bridge", "Root"),
        ("Kept", "Bridge"),
    ]
    assert hierarchy(ObjectScope((blocked10, blocked2), include_children=True)) == [
        ("Blocked2", None),
        ("Blocked10", None),
    ]

    assert (blocked10.parent, blocked2.parent, kept.parent) == (shared, fork, bridge)
