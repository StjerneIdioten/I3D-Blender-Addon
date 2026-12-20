"""Flattening emitted scene children in export order."""

import sys

import pytest

# pyright: reportMissingImports=false


@pytest.fixture
def make_ir():
    from bl_ext.user_default.i3dio.export_core.ir import ExportIR, SceneNode
    from bl_ext.user_default.i3dio.export_core.ir.node import SyntheticSource, TransformGroupPayload

    def build(entries):
        ir = ExportIR()
        source = SyntheticSource()
        for node_id, parent_id, emit in entries:
            ir.add_node(
                SceneNode(
                    id=node_id,
                    name=str(node_id),
                    source=source,
                    payload=TransformGroupPayload(),
                    parent_id=parent_id,
                    emit=emit,
                )
            )
        return ir

    return build


def test_emitted_children_stop_at_emitted_descendants(make_ir):
    ir = make_ir([(10, None, True), (30, 10, True), (20, 10, True), (40, 30, True)])

    assert ir.emitted_child_ids(None) == [10]
    assert ir.emitted_child_ids(10) == [30, 20]
    assert ir.emitted_child_ids(30) == [40]
    assert ir.emitted_child_ids(20) == []


def test_emitted_roots_flatten_nested_and_empty_groups_in_order(make_ir):
    ir = make_ir(
        [
            (20, None, True),
            (30, None, False),
            (10, None, True),
            (80, 30, True),
            (60, 30, False),
            (70, 30, True),
            (40, 60, False),
            (50, 60, False),
            (90, 50, True),
            (99, 90, True),
            (100, None, False),
        ]
    )

    assert ir.emitted_child_ids(None) == [20, 80, 90, 70, 10]
    assert ir.emitted_child_ids(30) == [80, 90, 70]
    assert ir.emitted_child_ids(40) == []
    assert ir.emitted_child_ids(100) == []


def test_emitted_children_reflect_reparenting_and_emission_changes(make_ir):
    ir = make_ir([(1, None, True), (2, None, True), (3, 1, False), (4, 3, True), (5, 2, True)])

    assert ir.emitted_child_ids(1) == [4]
    assert ir.emitted_child_ids(2) == [5]

    ir.attach(3, 2)
    assert ir.emitted_child_ids(1) == []
    assert ir.emitted_child_ids(2) == [4, 5]

    ir.scene_nodes[3].emit = True
    assert ir.emitted_child_ids(2) == [3, 5]

    ir.attach(3, None)
    assert ir.emitted_child_ids(None) == [1, 2, 3]
    ir.scene_nodes[3].emit = False
    assert ir.emitted_child_ids(None) == [1, 2, 4]


def test_emitted_children_flatten_beyond_the_recursion_limit(make_ir):
    depth = sys.getrecursionlimit() + 50
    groups = [(node_id, node_id - 1 if node_id else None, False) for node_id in range(depth)]
    ir = make_ir([*groups, (depth, depth - 1, True), (depth + 1, depth - 1, True), (depth + 2, 0, True)])

    assert ir.emitted_child_ids(None) == [depth, depth + 1, depth + 2]


@pytest.mark.parametrize(("depth", "width"), [(2, 1024), (160, 48)], ids=["wide", "deep-with-emitted-siblings"])
def test_emitted_children_match_recursive_order(make_ir, depth, width):
    groups = [(node_id, node_id - 1 if node_id else None, False) for node_id in range(depth)]
    leaves = [(depth + index, depth - 1, True) for index in range(width)]
    siblings = [(depth + width + group_id, group_id, True) for group_id in range(depth)]
    ir = make_ir([*groups, *leaves, *siblings])

    def recursive_children(parent_id):
        child_ids = (node.id for node in ir.iter_roots()) if parent_id is None else ir.children_ids(parent_id)
        result = []
        for child_id in child_ids:
            if ir.scene_nodes[child_id].emit:
                result.append(child_id)
            else:
                result.extend(recursive_children(child_id))
        return result

    for parent_id in (None, *ir.node_order):
        assert ir.emitted_child_ids(parent_id) == recursive_children(parent_id)
