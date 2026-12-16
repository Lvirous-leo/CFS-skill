# -*- coding: utf-8 -*-
"""解析 xlsx 模板结构，输出 JSON 供字段映射。
用法: python parse_template.py 模板.xlsx [> structure.json]
"""
import json, sys
from openpyxl import load_workbook


def main():
    wb = load_workbook(sys.argv[1])
    out = {"file": sys.argv[1], "sheets": []}
    for ws in wb.worksheets:
        merges = [str(m) for m in ws.merged_cells.ranges]
        rows = []
        for r in range(1, min(ws.max_row, 20) + 1):
            vals = [ws.cell(r, c).value for c in range(1, min(ws.max_column, 30) + 1)]
            rows.append({"row": r, "values": vals})
        header_row = None
        for rr in rows:
            if sum(1 for v in rr["values"] if isinstance(v, str) and v.strip()) >= 3:
                header_row = rr["row"]
                break
        formulas, formats = [], {}
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas.append({"cell": c.coordinate, "formula": c.value})
                if c.number_format and c.number_format != "General":
                    formats.setdefault(c.number_format, c.coordinate)
        out["sheets"].append({
            "name": ws.title, "max_row": ws.max_row, "max_column": ws.max_column,
            "merged": merges, "header_row_guess": header_row,
            "first_rows": rows, "formulas": formulas[:50],
            "number_formats_sample": formats,
        })
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()