"""Determine the writable region from the untouched template."""
from dataclasses import dataclass
from openpyxl.utils import get_column_letter
from inputs import require, text


@dataclass
class Region:
    start: int
    end: int
    total: int | None
    growth: int
    formulas: set


def sum_formula(col, start, end):
    col = get_column_letter(col)
    return f"=SUM({col}{start}:{col}{end})"


def region(spec, ws, count):
    layout = spec["layout"]
    start, left = spec["data_start_row"], spec.get("first_col", 2)
    right = left + len(spec["columns"]) - 1
    marked = [r for r in range(start, ws.max_row + 1) if text(ws.cell(r, left).value) == "总计"]
    total = layout.get("totals_row")
    require(len(marked) < 2 and (not marked or not total or marked[0] == total),
            "总计行冲突，多区块表请走复杂模板流程")
    if marked:
        total = marked[0]
    if total is not None:
        require(start < total <= ws.max_row, "模板总计行无效")
        end = total - 1
    else:
        end = layout.get("data_end_row", ws.max_row)
        require(end >= start - 1, "无总计行时请指定 data_end_row")
        if "data_end_row" not in layout:
            for r in range(start, end + 1):
                vals = [ws.cell(r, c).value for c in range(left, right + 1)]
                require(not any(v is not None for v in vals) or
                        (vals[1] and any(isinstance(v, (float, int)) for v in vals[2:])),
                        "无总计行且数据边界不明确，请指定 layout.data_end_row，避免覆盖落款")
    growth = max(0, count - (end - start + 1))
    for merged in ws.merged_cells.ranges:
        require(merged.max_row < start or merged.min_row > (total or end)
                or merged.max_col < left or merged.min_col > right,
                f"写入区存在合并单元格 {merged}，请走复杂模板流程")
        require(not growth or merged.max_row <= end, "插行影响下方合并区域，请先调整模板")
    formulas = set()
    for r in range(start, end + 1):
        for c in range(left, right + 1):
            cell = ws.cell(r, c)
            require(cell.data_type != "f", f"{cell.coordinate} 是明细公式，禁止覆盖")
    if total:
        for c in range(left + 2, right + 1):
            cell = ws.cell(total, c)
            if cell.data_type == "f":
                value = cell.value.upper().replace("$", "").replace(" ", "")
                require(value == sum_formula(c, start, end), f"{cell.coordinate} 非标准求和公式，请单独处理")
                formulas.add(c)
    if growth:
        for sheet in ws.parent.worksheets:
            for row in sheet:
                for cell in row:
                    if cell.data_type == "f":
                        require(sheet == ws and cell.row == total and cell.column in formulas,
                                f"插行可能改变 {sheet.title}!{cell.coordinate} 引用，请走复杂模板流程")
    return Region(start, end + growth, total + growth if total else None, growth, formulas)
