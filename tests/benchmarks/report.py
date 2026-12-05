"""Generate a standalone HTML report from saved exporter benchmark JSON."""

import argparse
import json
from html import escape
from math import isfinite
from pathlib import Path

SCHEMA_VERSION = 1
COMPARISON_TOLERANCE = 0.05
MEASUREMENT_LABELS = {
    "raw_i3d_export": "Complete I3D exports",
    "traversal_resolution": "Export core traversal and resolution",
}
ENVIRONMENT_KEYS = ("blender_version", "blender_build", "python_version", "os", "architecture", "cpu", "logical_cpus")


def load_results(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported benchmark JSON schema in {path}")
    if not document["results"]:
        raise ValueError(f"No benchmark results in {path}")
    for case in document["results"]:
        samples = case["timings_seconds"]
        if not samples or any(not isfinite(value) or value <= 0 for value in [case["median_seconds"], *samples]):
            raise ValueError(f"Expected positive, finite timings in {path}")
    return document


def find_baseline(case, current, baseline):
    scenarios = [row for row in baseline["results"] if row["scenario"] == case["scenario"]]
    matches = [
        row for row in scenarios if (row["backend"], row["measurement"]) == (case["backend"], case["measurement"])
    ]
    if not matches:
        return None, "Backend or measurement type differs" if scenarios else "Scenario absent from baseline"
    if len(matches) != 1:
        return None, "Multiple baseline rows for this scenario and measurement"
    before = matches[0]
    for key in ("workload_version", "export_settings"):
        if current[key] != baseline[key]:
            return None, f"Different {label(key).lower()}"
    for key in ("parameters", "input_counts", "measurement_details"):
        if case[key] != before[key]:
            return None, f"Different {label(key).lower()}"
    # XML byte length can change with formatting while the exported workload stays the same.
    after_counts = {key: value for key, value in case["output_counts"].items() if key != "file_bytes"}
    before_counts = {key: value for key, value in before["output_counts"].items() if key != "file_bytes"}
    if after_counts != before_counts:
        return None, "Different output complexity counts"
    return before, None


def label(key):
    return key.replace("_", " ").capitalize()


def display(value):
    if value is None:
        return "Unknown"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def properties(values):
    return "<br>".join(
        f"{escape(label(key))} <strong>{escape(display(value))}</strong>" for key, value in values.items()
    )


def table(headers, rows):
    headings = "".join(f'<th scope="col">{escape(name)}</th>' for name in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table"><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>'


def format_duration(seconds):
    if seconds >= 1:
        return f"{seconds:.3f} s"
    if seconds >= 0.001:
        return f"{seconds * 1000:.3f} ms"
    return f"{seconds * 1_000_000:.1f} µs"


def comparison_cells(case, current, baseline):
    before, reason = find_baseline(case, current, baseline)
    if before is None:
        return "&mdash;", escape(reason), "&mdash;"
    old, new = before["median_seconds"], case["median_seconds"]
    fraction = (new - old) / old
    style, status = "neutral", "Within tolerance"
    if new < old * (1 - COMPARISON_TOLERANCE):
        style, status = "improved", "Faster"
    elif new > old * (1 + COMPARISON_TOLERANCE):
        style, status = "slower", "Slower"
    scale = max(old, new)
    bars = (
        f'<span class="bar" style="width:{old / scale:.2%}" title="Baseline {format_duration(old)}"></span>'
        f'<span class="bar {style}" style="width:{new / scale:.2%}" title="Current {format_duration(new)}"></span>'
    )
    return format_duration(old), f'<strong class="{style}">{fraction:+.1%} {status}</strong>', bars


def render(current, baseline=None):
    timing_headers = ["Scenario", "Median"]
    if baseline:
        timing_headers.extend(("Baseline median", "Change", "Baseline / current"))
    timing_groups = {}
    sample_rows = []
    workload_rows = []
    for case in current["results"]:
        name = escape(case["scenario"])
        backend, measurement = case["backend"], case["measurement"]
        case_label = f"{name}<br><small>{escape(backend)}</small>"
        timing_row = [name, f'<strong class="median">{format_duration(case["median_seconds"])}</strong>']
        if baseline:
            timing_row.extend(comparison_cells(case, current, baseline))
        timing_groups.setdefault((backend, measurement), []).append(timing_row)
        samples = ", ".join(format_duration(value) for value in case["timings_seconds"])
        sample_rows.append((case_label, samples))
        workload_rows.append(
            (
                case_label,
                properties(case["parameters"]),
                properties(case["input_counts"]),
                properties(case["output_counts"]),
                properties(case["measurement_details"]) or "&mdash;",
            )
        )

    timing_sections = []
    for (backend, measurement), rows in timing_groups.items():
        heading = escape(MEASUREMENT_LABELS.get(measurement, f"{backend} / {measurement}"))
        partial = measurement == "traversal_resolution"
        style = "timing-group partial" if partial else "timing-group"
        boundary = '<p class="measurement-note">Partial pipeline measurement</p>' if partial else ""
        timing_sections.append(
            f'<section class="{style}"><header><h2>{heading}</h2>{boundary}</header>'
            f"{table(timing_headers, rows)}</section>"
        )
    timings = "\n".join(timing_sections)

    def run_info(document):
        return {
            "created_at_utc": document["created_at_utc"],
            "workload_version": document["workload_version"],
            "warmups": document["warmups"],
            "runs": document["runs"],
            **document["environment"],
        }

    info = run_info(current)
    environment_headers = ["Property", "Current"]
    environment_rows = [[escape(label(key)), escape(display(value))] for key, value in info.items()]
    warnings = []
    if baseline:
        previous_info = run_info(baseline)
        environment_headers.append("Baseline")
        for key, row in zip(info, environment_rows, strict=True):
            row.append(escape(display(previous_info.get(key))))
        for key in (*ENVIRONMENT_KEYS, "warmups", "runs"):
            if info[key] != previous_info[key]:
                warnings.append(f"{label(key)} changed from {display(previous_info[key])} to {display(info[key])}.")

    if current["environment"]["installed_matches_checkout"] is not True:
        warnings.append("The installed exporter could not be matched to the current checkout.")
    if baseline and baseline["environment"]["installed_matches_checkout"] is not True:
        warnings.append("The baseline installed exporter could not be matched to its checkout.")
    warning_list = ""
    if warnings:
        items = "".join(f"<li>{escape(message)}</li>" for message in warnings)
        warning_list = f'<ul class="warnings">{items}</ul>'

    comparison_note = ""
    if baseline:
        baseline_revision = display(baseline["environment"].get("exporter_revision"))
        comparison_note = (
            f'<p class="comparison-note">Baseline exporter <code title="{escape(baseline_revision)}">'
            f"{escape(baseline_revision[:12])}</code>. Change is relative to its median. "
            f"The ±{COMPARISON_TOLERANCE:.0%} tolerance is for display. "
            "Bars are scaled independently for each pair.</p>"
        )
    revision = display(info.get("exporter_revision"))
    revision_status = " (modified)" if info.get("exporter_tree_dirty") else ""
    workload_headers = ("Scenario and backend", "Parameters", "Input counts", "Output counts", "Measurement details")
    settings = current["export_settings"]
    settings_headers = ["Setting", "Current"]
    if baseline:
        previous_settings = baseline["export_settings"]
        settings_headers.append("Baseline")
        settings_rows = [
            (escape(label(key)), escape(display(settings.get(key))), escape(display(previous_settings.get(key))))
            for key in dict.fromkeys((*settings, *previous_settings))
        ]
    else:
        settings_rows = [(escape(label(key)), escape(display(value))) for key, value in settings.items()]
    detail_sections = (
        ("Individual samples", table(("Scenario and backend", "Samples"), sample_rows)),
        ("Workload details", table(workload_headers, workload_rows)),
        ("Environment", table(environment_headers, environment_rows)),
        ("Export settings", table(settings_headers, settings_rows)),
    )
    details = "\n".join(f"<details><summary>{title}</summary>{content}</details>" for title, content in detail_sections)
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>i3dio exporter benchmarks</title>
<style>
  :root {{
    color-scheme: light dark;
    --page: #f5f7fa;
    --surface: #fff;
    --text: #17212b;
    --heading: #eef2f6;
    --border: #d0d8df;
    --warning: #fff4d6;
    --bar: #768390;
    --improved: #146137;
    --slower: #a3242a;
    --neutral: #475569;
    background: var(--page);
    color: var(--text);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --page: #141a21;
      --surface: #1b232d;
      --text: #e6edf3;
      --heading: #232d37;
      --border: #3c4956;
      --warning: #3a2e17;
      --bar: #82909e;
      --improved: #71dda0;
      --slower: #ff9ba3;
      --neutral: #aab9c7;
    }}
  }}
  body {{ font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 72rem; padding: 0 1rem; }}
  h1 {{ margin: 0; font-size: clamp(1.6rem, 5vw, 2.2rem); }}
  h2 {{ margin: 0; font-size: 1.15rem; }}
  .run-summary {{ display: flex; flex-wrap: wrap; gap: .75rem 2rem; background: var(--heading); padding: 1rem; }}
  .run-summary dt {{ color: var(--neutral); font-size: .875rem; }}
  .run-summary dd {{ margin: 0; font-size: 1.15rem; font-weight: 650; }}
  .comparison-note, .measurement-note {{ color: var(--neutral); font-size: .875rem; }}
  .measurement-note {{ margin: .15rem 0 0; }}
  .timing-group, details {{ margin: 1rem 0; background: var(--surface); border: 1px solid var(--border);
                            border-radius: .5rem; }}
  .timing-group.partial {{ border-left: .2rem solid var(--bar); }}
  .timing-group header {{ padding: .8rem 1rem .65rem; }}
  summary {{ cursor: pointer; font-weight: 600; padding: .65rem 1rem; }}
  .table {{ overflow-x: auto; margin: 0 .75rem .75rem; }}
  table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
  th, td {{ padding: .5rem .75rem; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
  th {{ background: var(--heading); }}
  td {{ overflow-wrap: anywhere; }}
  .median {{ white-space: nowrap; font-size: 1.1rem; }}
  .bar {{ display: block; height: .5rem; margin: .25rem 0; background: var(--bar); border-radius: .25rem; }}
  .improved {{ color: var(--improved); }} .bar.improved {{ background: var(--improved); }}
  .slower {{ color: var(--slower); }} .bar.slower {{ background: var(--slower); }}
  .neutral {{ color: var(--neutral); }}
  .warnings {{ background: var(--warning); padding: .6rem 2rem; }}
</style>
<body>
<main>
<h1>i3dio exporter benchmarks</h1>
<dl class="run-summary">
  <div><dt>Blender</dt><dd>{escape(display(info['blender_version']))}</dd></div>
  <div><dt>Exporter revision</dt><dd><code title="{escape(revision)}">{escape(revision[:12])}</code>{revision_status}
  </dd></div>
  <div><dt>Workload version</dt><dd>{escape(display(info['workload_version']))}</dd></div>
  <div><dt>Warm-up runs</dt><dd>{escape(display(info['warmups']))}</dd></div>
  <div><dt>Measured runs</dt><dd>{escape(display(info['runs']))}</dd></div>
</dl>
{warning_list}
{comparison_note}
{timings}
{details}
</main>
</body>
</html>
"""


def write_report(results_path, output_path, baseline_path=None):
    inputs = {path.resolve() for path in (results_path, baseline_path) if path is not None}
    if output_path.resolve() in inputs:
        raise ValueError("HTML output must be different from the input JSON paths")
    current = load_results(results_path)
    baseline = load_results(baseline_path) if baseline_path else None
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render(current, baseline), encoding="utf-8")
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="current benchmark JSON")
    parser.add_argument("--baseline", type=Path, help="optional baseline benchmark JSON")
    parser.add_argument("--output", type=Path, help="HTML path (default: beside the current JSON)")
    args = parser.parse_args()
    try:
        report = write_report(args.results, args.output or args.results.with_suffix(".html"), args.baseline)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(report)


if __name__ == "__main__":
    main()
