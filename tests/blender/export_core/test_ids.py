"""ID sequences used by the export context and its resources."""

# pyright: reportMissingImports=false


def test_id_sequences_start_at_one_and_advance_independently():
    from bl_ext.user_default.i3dio.export_core.ids import IdAllocator, IdKind

    ids = IdAllocator()
    assert ids.alloc(IdKind.NODE) == 1
    assert ids.alloc(IdKind.NODE) == 2
    assert ids.alloc(IdKind.SHAPE) == 1
    assert ids.alloc(IdKind.MATERIAL) == 1
    assert ids.alloc(IdKind.FILE) == 1
    assert ids.alloc(IdKind.NODE) == 3
    assert ids.alloc(IdKind.FILE) == 2
    assert ids.alloc(IdKind.MATERIAL) == 2
    assert ids.alloc(IdKind.SHAPE) == 2


def test_allocators_with_the_same_start_keep_separate_sequences():
    from bl_ext.user_default.i3dio.export_core.ids import IdAllocator, IdKind

    first = IdAllocator(start=10)
    second = IdAllocator(start=10)

    assert first.alloc(IdKind.NODE) == 10
    assert first.alloc(IdKind.NODE) == 11
    assert second.alloc(IdKind.NODE) == 10
    assert first.alloc(IdKind.SHAPE) == second.alloc(IdKind.SHAPE) == 10


def test_each_export_context_starts_fresh_id_sequences(make_export_context):
    from bl_ext.user_default.i3dio.export_core.ids import IdKind

    first = make_export_context()
    for kind in IdKind:
        assert first.ids.alloc(kind) == 1
        assert first.ids.alloc(kind) == 2

    second = make_export_context()
    for kind in IdKind:
        assert second.ids.alloc(kind) == 1
        assert first.ids.alloc(kind) == 3
