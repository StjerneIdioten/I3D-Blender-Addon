"""Export context setup and coordinate conversion helpers."""

import math

import pytest
from mathutils import Matrix, Vector


def test_context_reads_scene_scale_settings_and_enabled_features(empty_scene, make_export_context):
    empty_scene.unit_settings.scale_length = 0.25
    ctx = make_export_context(features_to_export={"MERGE_GROUPS"})

    assert ctx.unit_scale == 0.25
    assert ctx.setting("keep_collections_as_transformgroups", True) is False
    assert ctx.setting("copy_files", True) is True
    assert ctx.has_feature("MERGE_GROUPS")
    assert not ctx.has_feature("ANIMATIONS")


def test_context_converts_transforms_and_forward_matrices_to_export_axes(make_export_context):
    ctx = make_export_context()
    # The fixture converts Blender's Y-forward, Z-up basis to -Z forward, Y up.
    translation = Matrix.Translation((1, 2, 3))
    identity = Matrix.Identity(4)
    rotation = Matrix.Rotation(math.pi / 2, 4, "Z")

    converted_translation = ctx.to_export(translation)
    assert tuple(converted_translation.translation) == pytest.approx((1, 3, -2))
    assert tuple(ctx.to_export(rotation) @ Vector((1, 0, 0))) == pytest.approx((0, 0, -1), abs=1e-6)
    assert ctx.to_export(identity) == identity

    forward = ctx.to_export_forward(identity)
    assert tuple(forward @ Vector((0, 1, 0))) == pytest.approx((0, 0, -1))
    assert tuple(forward @ Vector((0, 0, 1))) == pytest.approx((0, 1, 0))
    assert tuple(ctx.to_export_forward(rotation) @ Vector((1, 0, 0))) == pytest.approx((0, 0, -1), abs=1e-6)
