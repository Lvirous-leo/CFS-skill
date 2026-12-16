"""Build and preflight an institution/currency distribution report."""
import copy
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.packaging.custom import StringProperty
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from inputs import read_spec, identity, labels, money, rounded, text, require
from template import region, sum_formula


def aggregate(spec):
    groups = {}
    for src in spec["sources"]:
        seen = set()
        for row in src["_rows"]:
            if src.get("dedup_key"):
                key = text(row[src["dedup_key"]])
                if key in seen:
                    continue
                seen.add(key)
            g = groups.setdefault(identity(src, row), {})
            for col, field in src["metrics"].items():
                g[col] = g.get(col, Decimal(0)) + money(row[field], field)
    return groups


def blocks(spec):
    groups = aggregate(spec)
    shown = labels(groups)
    layout, cols = spec["layout"], spec["columns"][2:]
    names, order = layout.get("name_order", []), layout.get("currency_order", [])
    def rank(key):
        name = key[1]
        return (names.index(name) if name in names else len(names),
                -groups[key].get(cols[0], 0), shown[key])
    for cur in sorted({k[-1] for k in groups}, key=lambda x: (order.index(x) if x in order else len(order), x)):
        if layout.get("currency_filter") and layout["currency_filter"] != cur:
            continue
        keys = sorted((k for k in groups if k[-1] == cur), key=rank)
        items = [(shown[k], groups[k], not k[1]) for k in keys]
        totals = {}
        for _, values, _ in items:
            for col, amount in values.items():
                totals[col] = totals.get(col, Decimal(0)) + amount
        yield cur, items, totals


def literal(cell, value):
    cell.value = value
    cell.data_type = "s"


def institution(cell, name, fallback):
    literal(cell, name)
    if fallback:
        cell.comment = Comment("机构名称缺失，展示原始编码，请核对主数据", "CFS")


def amount_cell(cell, value, divisor):
    cell.comment = None
    if value is None:
        cell.value = None
        cell.comment = Comment("数据缺口：本组无该指标来源行，请核实业务覆盖范围", "CFS")
    else:
        cell.value = value / divisor
    if cell.number_format == "General":
        cell.number_format = "#,##0.00"


def render_build(spec, data):
    layout, cols = spec["layout"], spec["columns"]
    div = layout.get("unit_divisor", 1)
    wb = Workbook()
    ws = wb.active
    ws.title = spec.get("sheet_name") or spec["report_name"][:31]
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hfill = PatternFill("solid", fgColor="DCE6F1")
    hfont = Font(name="等线", size=10, bold=True, color="1F3864")
    nfont = Font(name="等线", size=10, color="333399")
    bfont = Font(name="等线", size=10, bold=True, color="1F3864")
    tfont = Font(name="等线", size=10, bold=True, color="333399")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    right = Alignment(horizontal="right", vertical="center")
    left = Alignment(horizontal="left", vertical="center")
    for i, w in enumerate([11, 24, 8] + [20] * (len(cols) - 2), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for i, h in enumerate([""] + cols, 1):
        c = ws.cell(1, i)
        literal(c, h)
        c.font, c.fill, c.border, c.alignment = hfont, hfill, border, center
    ws.row_dimensions[1].height = 24
    row = 2
    for cur, items, totals in data:
        start = row
        for name, values, fallback in items + ([("总计", totals, False)] if layout.get("totals_per_currency", True) else []):
            total = name == "总计"
            institution(ws.cell(row, 2), name, fallback)
            ws.cell(row, 2).font = bfont
            ws.cell(row, 2).alignment = left
            literal(ws.cell(row, 3), cur)
            ws.cell(row, 3).font = nfont
            ws.cell(row, 3).alignment = center
            for j, col in enumerate(cols[2:], 4):
                cell = ws.cell(row, j)
                amount_cell(cell, values.get(col), div)
                cell.font, cell.alignment = (tfont if total else nfont), right
            for c in range(1, len(cols) + 2):
                ws.cell(row, c).border = border
                if total:
                    ws.cell(row, c).fill = PatternFill("solid", fgColor="F2F5FA")
            ws.row_dimensions[row].height = 22 if total else 20
            row += 1
        ws.merge_cells(start_row=start, start_column=1, end_row=row - 1, end_column=1)
        lc = ws.cell(start, 1)
        literal(lc, layout.get("label", spec["report_name"]))
        lc.font, lc.alignment = bfont, center
    ws.freeze_panes = "B2"
    if spec.get("notes"):
        ws2 = wb.create_sheet("说明")
        for r in spec["notes"]:
            ws2.append(r)
        ws2.column_dimensions["A"].width = 22
        ws2.column_dimensions["B"].width = 110
        for rr in ws2.iter_rows():
            for c in rr:
                if c.data_type == "f":
                    c.data_type = "s"
                c.font = Font(name="等线", size=10)
                c.alignment = Alignment(vertical="top", wrap_text=True)
    return wb


def render_fill(spec, data):
    (cur, items, totals), = data
    wb = load_workbook(spec["template_file"])
    ws = wb[spec.get("sheet_name") or wb.sheetnames[0]]
    bounds = region(spec, ws, len(items))
    left = spec.get("first_col", 2)
    div = spec["layout"].get("unit_divisor", 1)
    if bounds.growth:
        at = bounds.end - bounds.growth + 1
        ws.insert_rows(at, bounds.growth)
        if at > bounds.start:
            for r in range(at, at + bounds.growth):
                for c in range(1, ws.max_column + 1):
                    ws.cell(r, c)._style = copy.copy(ws.cell(at - 1, c)._style)
    for r in range(bounds.start, bounds.end + 1):
        for c in range(left, left + len(spec["columns"])):
            cell = ws.cell(r, c)
            cell.value = cell.comment = cell.hyperlink = None
    for r, (name, values, fallback) in enumerate(items, bounds.start):
        institution(ws.cell(r, left), name, fallback)
        literal(ws.cell(r, left + 1), cur)
        for c, col in enumerate(spec["columns"][2:], left + 2):
            amount_cell(ws.cell(r, c), values.get(col), div)
    if bounds.total:
        unit = ws.cell(bounds.total, left + 1)
        require(text(unit.value) in ("", cur), f"{unit.coordinate} 模板总计币种与 {cur} 不一致")
        literal(unit, cur)
        for c, col in enumerate(spec["columns"][2:], left + 2):
            cell = ws.cell(bounds.total, c)
            if c in bounds.formulas:
                require(col in totals, f"{col} 整列无来源，无法保留总计公式")
                if cell.number_format == "General":
                    cell.number_format = "#,##0.00"
                cell.value = sum_formula(c, bounds.start, bounds.end)
                cell.comment = None
            else:
                amount_cell(cell, totals.get(col), div)
        wb.calculation.fullCalcOnLoad = True
        wb.calculation.calcMode = "auto"
    return wb


def build(path):
    from verify import verify
    spec = read_spec(path)
    if spec.get("version") == 2:
        from report_v2 import render_v2
        data = []
        wb = render_v2(spec)
    else:
        data = list(blocks(spec))
        wb = (render_fill if spec.get("template_file") else render_build)(spec, data)
    if "CFSQueryContext" in wb.custom_doc_props.names:
        del wb.custom_doc_props["CFSQueryContext"]
    wb.custom_doc_props.append(StringProperty(name="CFSQueryContext", value=spec["_stamp"]))
    out = spec["output"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out.parent, suffix=".xlsx", delete=False) as handle:
        tmp = Path(handle.name)
    try:
        wb.save(tmp)
        verify(path, tmp)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    print("saved:", out)
    for cur, items, totals in data:
        print(cur, len(items), "行", {k: str(rounded(v / spec["layout"].get("unit_divisor", 1)))
                                      for k, v in totals.items()})


if __name__ == "__main__":
    try:
        build(sys.argv[1])
    except Exception as exc:
        sys.exit(f"BUILD FAIL: {exc}")
