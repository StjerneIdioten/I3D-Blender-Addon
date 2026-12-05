"""Fixtures for building export IR with the installed extension."""

import bpy
import pytest
from bpy_extras.io_utils import axis_conversion


@pytest.fixture
def make_export_context(empty_scene, tmp_path):
    from bl_ext.user_default.i3dio.export_core.ctx import ExportContext  # pyright: ignore[reportMissingImports]

    def create(**settings):
        return ExportContext.create(
            filepath=tmp_path / "export.i3d",
            depsgraph=bpy.context.evaluated_depsgraph_get(),
            scene=empty_scene,
            conversion_matrix=axis_conversion(to_forward="-Z", to_up="Y").to_4x4(),
            settings={"keep_collections_as_transformgroups": False, "features_to_export": (), **settings},
        )

    return create
