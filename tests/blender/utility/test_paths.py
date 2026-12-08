"""Shared I3D reference and runtime resource lookup."""

import os
from pathlib import Path

import pytest


def test_reference_uses_the_explicit_directory(addon, tmp_path):
    author = tmp_path / "author"
    source = author / "textures" / "image.png"
    output = tmp_path / "mod" / "models"

    assert addon.utility.i3d_reference(source, author, game_dir=None) == (Path("textures/image.png"), source)
    reference, physical = addon.utility.i3d_reference(source, output, game_dir=None)
    assert reference.as_posix() == "../../author/textures/image.png"
    assert physical == source


@pytest.mark.skipif(os.name != "nt", reason="Windows drives and UNC shares")
def test_relative_references_use_absolute_fallback_across_volumes(addon):
    utility = addon.utility
    source = Path(r"C:\author\texture.png")
    share_source = Path(r"\\files\assets\author\texture.png")
    assert utility.relative_or_absolute_path(source, Path(r"D:\output")) == source
    assert utility.i3d_reference(source, Path(r"D:\output"), game_dir=None) == (source, source)
    assert utility.relative_or_absolute_path(share_source, Path(r"\\files\mod\output")) == share_source
    result = utility.relative_or_absolute_path(share_source, Path(r"\\files\assets\output"))
    assert result.as_posix() == "../author/texture.png"


@pytest.mark.parametrize("reference", ["$data", "$data/../escape.png", r"$data\..\escape.png", "$data//root.png"])
def test_invalid_game_paths_rejected_without_data_directory(addon, tmp_path, reference):
    with pytest.raises(addon.utility.InvalidGamePathError, match="contained within"):
        addon.utility.i3d_reference(reference, tmp_path, game_dir=None)


def test_game_data_keeps_the_png_reference_and_selects_the_runtime_file(addon, game_data, game_file):
    utility = addon.utility
    png = game_file("data/textures/combined.png", b"original PNG")
    dds = game_file("data/textures/combined.dds", b"runtime DDS")
    reference = Path("$data/textures/combined.png")
    assert utility.i3d_reference(png, game_data, game_dir=game_data) == (reference, png)
    assert utility.i3d_reference(r"$data\textures\combined.png", game_data, game_dir=game_data) == (reference, png)
    assert utility.i3d_reference(reference, game_data, game_dir=None) == (reference, None)
    assert not utility.is_fs_builtin_path("$database/textures/combined.png")
    assert utility.runtime_file(png, texture=True, game_dir=game_data) == dds

    png.unlink()
    assert utility.runtime_file(png, texture=True, game_dir=game_data) == dds
    assert utility.runtime_file(png) is None

    dds.unlink()
    png.write_bytes(b"original PNG")
    assert utility.runtime_file(png, texture=True) == png
    assert utility.runtime_file(dds, texture=True) is None


def test_runtime_file_ignores_a_directory_named_like_a_texture(addon, tmp_path):
    png = tmp_path / "texture.png"
    png.write_bytes(b"original PNG")
    dds = png.with_suffix(".dds")
    dds.mkdir()

    assert addon.utility.runtime_file(png, texture=True) == png
    assert addon.utility.runtime_file(dds, texture=True) is None


def test_game_data_rejects_physical_escapes(addon, game_data, game_file, monkeypatch):
    utility = addon.utility
    outside = game_file("shared/outside.dds", b"outside data")
    dds = game_data / "alias.dds"
    try:
        dds.symlink_to(outside)
    except OSError:
        resolve = Path.resolve
        monkeypatch.setattr(Path, "resolve", lambda path, *a, **kw: outside if path == dds else resolve(path, *a, **kw))

    for path in (dds, dds.with_suffix(".png")):
        with pytest.raises(utility.InvalidGamePathError, match="resolves outside"):
            utility.runtime_file(path, texture=True, game_dir=game_data)
