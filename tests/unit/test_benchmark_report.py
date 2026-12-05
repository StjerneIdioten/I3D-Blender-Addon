"""Check benchmark comparisons using saved JSON without Blender."""

import json

import pytest
from tests.benchmarks.report import comparison_cells, format_duration, load_results, render


@pytest.fixture
def results(tmp_path):
    def load(name, *, median=2.0, case_overrides=None, **run_overrides):
        case = {
            "scenario": "single-material-cube",
            "backend": "legacy",
            "measurement": "raw_i3d_export",
            "measurement_details": {},
            "parameters": {"cuts": 2},
            "input_counts": {"triangles": 108},
            "output_counts": {"triangles": 108, "file_bytes": 8192},
            "median_seconds": median,
            "timings_seconds": [median, median, median],
            **(case_overrides or {}),
        }
        path = tmp_path / f"{name}.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "workload_version": 1,
                    "created_at_utc": "2026-01-01T00:00:00+00:00",
                    "environment": {"blender_version": "5.2.2", "installed_matches_checkout": True},
                    "export_settings": {"apply_modifiers": True},
                    "warmups": 1,
                    "runs": 3,
                    "results": [case],
                    **run_overrides,
                }
            ),
            encoding="utf-8",
        )
        return load_results(path)

    return load


@pytest.mark.parametrize(
    ("case_overrides", "reason"),
    [
        ({"scenario": "multi-material-cube"}, "Scenario absent from baseline"),
        ({"backend": "core"}, "Backend or measurement type differs"),
        ({"measurement": "traversal_resolution"}, "Backend or measurement type differs"),
        ({"parameters": {"cuts": 3}}, "Different parameters"),
        ({"input_counts": {"triangles": 192}}, "Different input counts"),
        ({"measurement_details": {"resolve_passes": ["new-pass"]}}, "Different measurement details"),
        ({"output_counts": {"triangles": 192, "file_bytes": 8192}}, "Different output complexity counts"),
    ],
)
def test_incompatible_case_has_no_comparison(results, case_overrides, reason):
    current = results("current")
    baseline = results("baseline", case_overrides=case_overrides)

    assert comparison_cells(current["results"][0], current, baseline) == ("&mdash;", reason, "&mdash;")


@pytest.mark.parametrize(
    ("run_overrides", "reason"),
    [
        ({"workload_version": 2}, "Different workload version"),
        ({"export_settings": {"apply_modifiers": False}}, "Different export settings"),
    ],
)
def test_incompatible_run_has_no_comparison(results, run_overrides, reason):
    current = results("current")
    baseline = results("baseline", **run_overrides)

    assert comparison_cells(current["results"][0], current, baseline) == ("&mdash;", reason, "&mdash;")


@pytest.mark.parametrize(
    ("median", "style", "change"),
    [
        (1.88, "improved", "-6.0% Faster"),
        (1.9, "neutral", "-5.0% Within tolerance"),
        (2.0, "neutral", "+0.0% Within tolerance"),
        (2.1, "neutral", "+5.0% Within tolerance"),
        (2.12, "slower", "+6.0% Slower"),
    ],
)
def test_change_is_relative_to_baseline_median(results, median, style, change):
    current = results("current", median=median)
    baseline = results("baseline", case_overrides={"output_counts": {"triangles": 108, "file_bytes": 9000}})

    baseline_ms, delta, _ = comparison_cells(current["results"][0], current, baseline)

    assert baseline_ms == "2.000 s"
    assert delta == f'<strong class="{style}">{change}</strong>'


@pytest.mark.parametrize(
    ("seconds", "label"),
    [(1.0, "1.000 s"), (0.25, "250.000 ms"), (0.001, "1.000 ms"), (0.000125, "125.0 µs")],
)
def test_duration_units(seconds, label):
    assert format_duration(seconds) == label


def test_report_separates_exports_from_core_timings(results):
    current = results("current")
    core = results(
        "core",
        case_overrides={"scenario": "empty-hierarchy", "backend": "core", "measurement": "traversal_resolution"},
    )
    current["results"].extend(core["results"])

    markup = render(current)
    timings, details = markup.split("<details>", 1)
    exports, pipeline, _ = timings.split("</section>")
    assert "Complete I3D exports" in exports and "single-material-cube" in exports
    assert "empty-hierarchy" not in exports
    assert "Partial pipeline measurement" in pipeline and "empty-hierarchy" in pipeline
    assert "single-material-cube" not in pipeline
    for label in ("Individual samples", "Workload details", "Environment", "Export settings"):
        assert f"<summary>{label}</summary>" in details
