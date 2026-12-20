"""Resolve phase scheduling, node passes, and error reporting."""

import logging

import bpy
import pytest

# pyright: reportMissingImports=false


def test_explicit_resolve_phases_and_context_passes_run_in_supplied_order(make_export_context):
    from bl_ext.user_default.i3dio.export_core.resolve.runner import ctx_pass, phase, resolve_all

    ctx = make_export_context()
    calls = []

    def record(label):
        def run(received):
            assert received is ctx
            calls.append(label)

        return ctx_pass(label, run)

    resolve_all(
        ctx,
        phases=(
            phase("Z Phase", record("Z Pass"), record("A Pass")),
            phase("A Phase", record("Last Pass")),
        ),
    )

    assert calls == ["Z Pass", "A Pass", "Last Pass"]


@pytest.mark.parametrize("emitted_only", [False, True], ids=["all-nodes", "emitted-only"])
def test_node_pass_visits_nodes_in_ir_order(make_export_context, emitted_only):
    from bl_ext.user_default.i3dio.export_core.resolve.runner import node_pass, phase, resolve_all

    ctx = make_export_context()
    root = ctx.builder.add_object(bpy.data.objects.new("Root", None), parent_id=None)
    hidden = ctx.builder.add_object(bpy.data.objects.new("Hidden", None), parent_id=None)
    child = ctx.builder.add_object(bpy.data.objects.new("Child", None), parent_id=root)
    ctx.ir.scene_nodes[hidden].emit = False
    visited = []

    def collect(received, node):
        assert received is ctx
        visited.append(node.id)

    resolve_all(ctx, phases=(phase("collect", node_pass("nodes", collect, emitted_only=emitted_only)),))

    assert visited == ([root, child] if emitted_only else [root, hidden, child])


def test_failed_resolve_pass_logs_the_exception_and_stops_later_passes(make_export_context, addon_log):
    from bl_ext.user_default.i3dio.export_core.resolve.runner import ctx_pass, phase, resolve_all

    ctx = make_export_context()
    failure = RuntimeError("Resolve callback failed")
    calls = []

    def fail(received):
        calls.append("fail")
        raise failure

    def later(received):
        calls.append("later")

    with pytest.raises(RuntimeError, match="Resolve callback failed") as caught:
        resolve_all(
            ctx,
            phases=(
                phase("prepare", ctx_pass("broken", fail), ctx_pass("later", later)),
                phase("finish", ctx_pass("later", later)),
            ),
        )

    assert caught.value is failure
    assert calls == ["fail"]
    (record,) = [
        record
        for record in addon_log.records
        if record.levelno == logging.ERROR and record.getMessage() == "Resolve pass failed: prepare.broken"
    ]
    assert record.exc_info[1] is failure


def test_default_phases_validate_ir_and_explicit_empty_phases_bypass_validation(make_export_context):
    from bl_ext.user_default.i3dio.export_core.resolve.runner import resolve_all

    ctx = make_export_context()
    node_id = ctx.builder.add_object(bpy.data.objects.new("Orphan", None), parent_id=None)
    # Simulate a pass leaving an invalid relationship in the IR.
    ctx.ir.scene_nodes[node_id].parent_id = 99

    resolve_all(ctx, phases=())
    with pytest.raises(KeyError, match="Parent node 99 does not exist"):
        resolve_all(ctx)


def test_default_phases_reject_unresolved_non_object_nodes(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ir.node import SceneNode, SyntheticSource, UnresolvedPayload
    from bl_ext.user_default.i3dio.export_core.resolve.runner import resolve_all

    ctx = make_export_context()
    ctx.ir.add_node(SceneNode(id=1, name="Synthetic", source=SyntheticSource(), payload=UnresolvedPayload()))

    with pytest.raises(RuntimeError, match="Node 1 is still unresolved"):
        resolve_all(ctx)
