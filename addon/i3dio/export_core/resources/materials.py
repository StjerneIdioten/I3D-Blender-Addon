from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..ids import IdAllocator, IdKind
from .base import IdEntryTable

if TYPE_CHECKING:
    import bpy


DEFAULT_MATERIAL_NAME = "i3d_default_material"


@dataclass(frozen=True, slots=True)
class MaterialKey:
    material_ptr: int  # 0 for None/export-side default material
    export_name: str  # final Material@name (slot override or datablock name)


@dataclass(slots=True)
class MaterialEntry:
    id: int
    key: MaterialKey
    blender_material: bpy.types.Material | None


@dataclass(slots=True)
class MaterialTable(IdEntryTable[MaterialKey, MaterialEntry]):
    """Deduplicates materials and provides stable material IDs."""

    ids: IdAllocator

    def _make_entry(
        self, *, key: MaterialKey, blender_material: bpy.types.Material | None
    ) -> tuple[int, MaterialEntry]:
        mid = self.ids.alloc(IdKind.MATERIAL)
        return mid, MaterialEntry(id=mid, key=key, blender_material=blender_material)

    def _make_key(self, mat: bpy.types.Material | None, export_name: str | None) -> MaterialKey:
        if mat is None:
            return MaterialKey(0, export_name or DEFAULT_MATERIAL_NAME)
        return MaterialKey(mat.as_pointer(), export_name or mat.name)

    @property
    def default_id(self) -> int:
        return self.get_or_add(None)

    def get_or_add(self, mat: bpy.types.Material | None, *, export_name: str | None = None) -> int:
        key = self._make_key(mat, export_name)
        mat_id, _, _ = self.get_or_create(key, lambda: self._make_entry(key=key, blender_material=mat))

        return mat_id
