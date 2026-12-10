import csv
import math
import os
from pathlib import Path

from openpyxl import load_workbook
import pyarrow.parquet as pq

from ..config import canonical, file_sha


def describe(path: Path):
    ext = path.suffix.lower()
    folded = path.stem.lower()
    if "task_1_2" in folded:
        domain = ("DEMO-CELL-V1", "SAMPLE_CANDIDATE", "PyBaMM", "Nội bộ đồ án", "REPLAY;TRAIN",
                  "Chọn một bản sau đối chiếu nội dung")
    elif "task_1_4" in folded:
        domain = ("DEMO-CELL-V1", "ACTIVE_SCENARIO_WINDOW", "PyBaMM", "Nội bộ đồ án", "TRAIN;DQ_TEST",
                  "Duyệt proxy có hiệu ứng V/T; dropout thuộc DQ")
    elif "task_1_3" in folded:
        domain = ("DEMO-CELL-V1", "SCENARIO", "PyBaMM", "Nội bộ đồ án", "REVIEW_REQUIRED",
                  "Phenotype lão hóa theo kịch bản")
    elif folded == "charging and discharging":
        domain = ("REVIEW_REQUIRED", "NO_FAULT_LABEL", "10.17632/7dkmgbspfg.2", "CC BY 4.0 (nguồn công bố)",
                  "REVIEW_REQUIRED", "Nhiệt độ môi trường; xác minh tệp, cấp đo, đơn vị và mapping riêng")
    else:
        domain = ("", "", "", "", "REVIEW_REQUIRED", "Tài liệu tham chiếu hoặc chưa xác nhận nguồn")
    return dict(zip(("profile", "label_scope", "provenance", "license", "purposes", "notes"), domain))


def values_summary(samples, header):
    keys = [key for key in header if any(word in key.lower() for word in ("time", "voltage", "temperature", "soc", "cycle"))]
    return {"time_candidates": canonical([k for k in keys if "time" in k.lower()]),
            "head_middle_tail": canonical([{k: str(row.get(k, "")) for k in keys} for row in samples])}


def details(path: Path):
    ext = path.suffix.lower()
    if ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            delim = csv.Sniffer().sniff(f.readline(), delimiters=",;\t").delimiter
            f.seek(0)
            reader = csv.DictReader(f, delimiter=delim)
            header = reader.fieldnames or []
            count = sum(1 for _ in reader)
            f.seek(0)
            stats = {k: [None, None] for k in ("time_s", "cell_voltage_v", "cell_temperature_c", "soc_estimate") if k in header}
            samples = []
            for i, row in enumerate(csv.DictReader(f, delimiter=delim), 1):
                if i in {1, (count + 1) // 2, count}:
                    samples.append(row)
                for key, limits in stats.items():
                    try:
                        value = float(row[key])
                    except (ValueError, TypeError):
                        continue
                    if not math.isfinite(value):
                        continue
                    limits[0] = value if limits[0] is None else min(limits[0], value)
                    limits[1] = value if limits[1] is None else max(limits[1], value)
        yield {"rows": count, "header": canonical(header), "delimiter": delim, "encoding": "utf-8-sig",
               "column_ranges": canonical(stats), **values_summary(samples, header)}
    elif ext == ".parquet":
        p = pq.ParquetFile(path)
        header = p.schema.names
        stats = {}
        for i, key in enumerate(header):
            if key not in {"time_s", "cell_voltage_v", "cell_temperature_c", "soc_estimate"}:
                continue
            values = [p.metadata.row_group(g).column(i).statistics for g in range(p.num_row_groups)]
            extrema = [(v.min, v.max) for v in values if v and v.has_min_max]
            if extrema:
                stats[key] = [min(x[0] for x in extrema), max(x[1] for x in extrema)]
        yield {"rows": p.metadata.num_rows, "header": canonical(header), "column_ranges": canonical(stats),
               **values_summary([], header)}
    elif ext == ".xlsx":
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            for page in book.worksheets:
                reader = page.values
                header = [str(v).strip() for v in next(reader, ())]
                n = page.max_row - 1 if page.max_row else 0
                samples, count = [], 0
                stats = {k: [None, None] for k in ("Time", "Voltage_measured", "Ambient_Temperature", "soc") if k in header}
                indexes = {k: header.index(k) for k in stats}
                for i, row in enumerate(reader, 1):
                    if any(v is not None for v in row):
                        count += 1
                    if i in {1, (n + 1) // 2, n}:
                        samples.append(dict(zip(header, row)))
                    for key, idx in indexes.items():
                        val = row[idx]
                        if isinstance(val, (float, int)):
                            pair = stats[key]
                            pair[0] = val if pair[0] is None else min(pair[0], val)
                            pair[1] = val if pair[1] is None else max(pair[1], val)
                yield {"sheet": page.title, "rows": count, "header": canonical(header), "column_ranges": canonical(stats),
                       **values_summary(samples, header)}
        finally:
            book.close()
    else:
        yield {}


def inventory(root: Path, output: Path):
    fields = ("path", "bytes", "sha256", "format", "sheet", "encoding", "delimiter", "header", "rows",
              "time_candidates", "profile", "label_scope", "provenance", "license", "purposes", "notes",
              "head_middle_tail", "column_ranges")
    entries = []
    skip = {"ev_battery_platform", "node_modules", "__pycache__", "diagrams"}
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in skip)
        for name in sorted(names):
            path = Path(current) / name
            if path.resolve() == output.resolve() or path.suffix.lower() not in {
                ".csv", ".xlsx", ".parquet", ".md", ".pdf", ".tex", ".json", ".zip", ".sql", ".drawio", ".py", ".yaml", ".png",
            }:
                continue
            standard = {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size,
                        "sha256": file_sha(path), "format": path.suffix[1:].lower(), **describe(path)}
            try:
                entries.extend({**standard, **detail} for detail in details(path))
            except Exception as exc:
                entries.append({**standard, "purposes": "REVIEW_REQUIRED", "notes": str(exc)})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(entries)
    return len(entries)

