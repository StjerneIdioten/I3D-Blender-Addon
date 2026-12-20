"""
This module contains various small utility functions, that don't really belong anywhere else
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Iterable
from numbers import Real
from pathlib import Path
from typing import Any, TypeVar

import bpy
import mathutils
from idprop.types import IDPropertyArray

BlenderObject = bpy.types.Object | bpy.types.Collection
BlenderObjectT = TypeVar("BlenderObjectT", bound=BlenderObject)

FLOAT_EXPORT_TOLERANCE = 1e-6
_EXPORT_SEQUENCE_TYPES = (
    tuple,
    list,
    mathutils.Vector,
    mathutils.Color,
    mathutils.Euler,
    mathutils.Quaternion,
    bpy.types.bpy_prop_array,
    IDPropertyArray,
)


def _is_number(value: object) -> bool:
    """Return True for real numeric values, but not bools."""
    return isinstance(value, Real) and not isinstance(value, bool)  # bool is a subclass of int


def as_export_tuple(value: object) -> tuple[Any, ...] | None:
    """Copy supported vector-like values into a tuple, or return None for other types."""
    if isinstance(value, _EXPORT_SEQUENCE_TYPES):
        return tuple(value)
    return None


def _isclose_item(a: object, b: object, *, abs_tol: float = FLOAT_EXPORT_TOLERANCE, rel_tol: float = 0.0) -> bool:
    a_is_number = _is_number(a)
    b_is_number = _is_number(b)
    if a_is_number and b_is_number:
        return math.isclose(float(a), float(b), abs_tol=abs_tol, rel_tol=rel_tol)
    if a_is_number or b_is_number:
        return False  # One is a number and the other isn't
    return a == b  # Fallback to equality for non-numeric items


def isclose_value(a: object, b: object, *, abs_tol: float = FLOAT_EXPORT_TOLERANCE, rel_tol: float = 0.0) -> bool:
    """Compare export/default values using a target-format-friendly tolerance.
    Intended for default-value/export checks, not geometric distance checks.
    Rules:
    - Numeric values are compared with math.isclose().
    - Supported vector-like values are compared componentwise.
    - Non-numeric values fall back to normal equality.
    """
    a_seq = as_export_tuple(a)
    b_seq = as_export_tuple(b)
    if a_seq is None and b_seq is None:
        return _isclose_item(a, b, abs_tol=abs_tol, rel_tol=rel_tol)

    if a_seq is None or b_seq is None:
        return False  # One is a sequence and the other isn't

    if len(a_seq) != len(b_seq):
        return False  # Sequences of different lengths are not close

    return all(_isclose_item(x, y, abs_tol=abs_tol, rel_tol=rel_tol) for x, y in zip(a_seq, b_seq))


def ext_user_dir(subpath: str = "", create: bool = True) -> Path:
    """Returns the extension's per-user writable directory (or a subdir).
    Creates missing directories when create=True.
    """
    return Path(bpy.utils.extension_path_user(__package__, path=subpath, create=create))


def normalize_path_separators(filepath: str | Path) -> str:
    """Normalizes slashes for export-style path checks."""
    return str(filepath).replace("\\", "/")


def is_fs_builtin_path(filepath: str | Path) -> bool:
    """Returns True if the path uses the Farming Simulator '$data' prefix.
    This only checks path syntax. It does not check whether the file exists.
    """
    path_str = normalize_path_separators(filepath)
    return path_str == "$data" or path_str.startswith("$data/")


class InvalidGamePathError(ValueError):
    """An invalid or escaping $data reference."""


def i3d_reference_directory(i3d_path: str | Path) -> Path:
    """Return the directory used to interpret relative filenames in the export."""
    directory = Path(i3d_path).absolute().parent
    # Windows normalizes '..' before following junctions. POSIX follows symlinks first.
    return directory if os.name == "nt" else directory.resolve()


def i3d_reference(path: str | Path, directory: Path, *, game_dir: Path | None) -> tuple[Path, Path | None]:
    """Return the I3D reference for the given path base and its source disk path."""
    if is_fs_builtin_path(path):
        relative = Path(normalize_path_separators(path).partition("/")[2])
    else:
        source = Path(path)
        if ".." in source.parts:
            source = source.parent.resolve() / source.name
        if game_dir is None or not source.is_relative_to(game_dir):
            return relative_or_absolute_path(source, directory), source
        relative = source.relative_to(game_dir)

    if relative.anchor or not relative.parts or ".." in relative.parts:
        raise InvalidGamePathError(f"Expected a file path contained within $data: {path}")
    return Path("$data") / relative, game_dir / relative if game_dir is not None else None


def relative_or_absolute_path(filepath: Path, directory: Path) -> Path:
    """Express a file relative to a directory on the same drive or share."""
    try:
        return Path(os.path.relpath(filepath, directory))
    except ValueError:
        return filepath


def runtime_file(path: Path, *, texture: bool = False, game_dir: Path | None = None) -> Path | None:
    """Locate the runtime file, preferring a sibling DDS for PNG texture references."""
    candidates = (path.with_suffix(".dds"), path) if texture and path.suffix.lower() == ".png" else (path,)
    if game_dir is not None:
        root = game_dir.resolve()
        for candidate in candidates:
            if not candidate.resolve().is_relative_to(root):
                raise InvalidGamePathError(f"File {candidate} resolves outside {game_dir}")
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def sort_blender_objects_by_outliner_ordering(objects: Iterable[BlenderObjectT]) -> list[BlenderObjectT]:
    """
    Blenders outliner does not follow a stricly lexographical ordering, but rather what is called a "natural" ordering.
    This function implements the same ordering as per:
    https://github.com/blender/blender/blob/b0e7a6db56caf6669b6fade1622710d70b96483e/source/blender/blenlib/intern/string.c#L727
    with the use of a regex as detailed in this answer on stackoverflow https://stackoverflow.com/a/16090640
    """
    _split_num = re.compile(r'(\d+)')
    return sorted(objects, key=lambda s: [int(t) if t.isdigit() else t.lower() for t in _split_num.split(s.name)])


def get_fs_data_path(as_path: bool = False) -> str | Path:
    """Returns the path to the Farming Simulator data directory."""
    fs_data_path = bpy.context.preferences.addons[__package__].preferences.fs_data_path
    return Path(fs_data_path) if as_path else fs_data_path


def humanize_template(template: str) -> str:
    """Converts a template name to a human-readable format."""
    return re.sub(r'(?<=[a-z0-9])([A-Z])', r' \1', template.replace('_', ' ')).title()
