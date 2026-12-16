"""Workbook layout and rendering for grouped, pivoted and address-mapped reports."""
import re
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter, coordinate_to_tuple

from cube import Key, axes, selection, requested, calculate, check_controls
from inputs import require


@dataclass
class Plan:
    title: str = ""
    template: object = None
    targets: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)
    merges: list = field(default_factory=list)
    kinds: dict = field(default_factory=dict)
    shape: tuple = ()
    first_metric: int = 0


def address(row, col):
    return f"{get_column_letter(col)}{row}"


def value_format(op, original="General"):
    rate = op in ("weighted_avg", "ratio")
    if original != "General":
        require(("%" in original) == rate, f"指标与模板格式 {original} 的百分比口径不符")
        return original
    if rate:
        return "0.00%"
    return "#,##0" if op in ("count", "distinct_count") else "#,##0.00"


def visible(ws, cell):
    require(ws.sheet_state == "visible" and not ws.row_dimensions[cell.row].hidden,
            f"{ws.title}!{cell.coordinate} 位于隐藏工作表或行")
    for dim in ws.column_dimensions.values():
        if dim.hidden:
            dim.reindex()
            require(not dim.min <= cell.column <= dim.max, f"{ws.title}!{cell.coordinate} 位于隐藏列")


def mapped_plan(s):
    wb = load_workbook(s["template_file"])
    plan = Plan(template=wb)
    for entry in s["cell_mapping"]:
        key = selection(s, entry)
        sheet, addr = entry["sheet"], entry["cell"]
        require(isinstance(addr, str) and re.fullmatch("[A-Z]{1,3}[1-9][0-9]*", addr),
                f"单元格地址无效 {addr}")
        r, c = coordinate_to_tuple(addr)
        require(r <= 1048576 and c <= 16384, "地址超出 Excel 范围")
        require(sheet in wb.sheetnames and (sheet, addr) not in plan.targets, f"映射重复或工作表不存在 {sheet}!{addr}")
        ws = wb[sheet]
        cell = ws[addr]
        require(not isinstance(cell, MergedCell) and cell.data_type != "f" and not cell.hyperlink,
                f"{sheet}!{addr} 是公式、链接或非合并区左上角")
        visible(ws, cell)
        require(cell.value is None or cell.data_type == "n", f"{sheet}!{addr} 存在文字、日期或其他受保护内容")
        plan.targets[sheet, addr] = key
    return plan


def design(s):
    s["_currencies"] = {f.currency for f in s["_facts"]}
    rows, pivots = axes(s)
    if "template_file" in s:
        return mapped_plan(s)
    title = s["layout"].get("sheet_name", "融资报表")
    require(isinstance(title, str) and 0 < len(title) <= 31, "工作表名无效")
    plan = Plan(title=title)
    left = ["币种"] + [d["name"] for d in s["dimensions"]] + ["层级"]
    metrics = list(s["_metrics"])
    width = len(left) + len(metrics) * len(pivots)
    height = len(rows) + 4
    require(width <= 16384 and height <= 1048576, "矩阵超出 Excel 范围，请缩小维度")
    plan.shape = (height, width)
    plan.first_metric = len(left) + 1
    unit = {1: "元", 10000: "万元", 100000000: "亿元"}[s["layout"]["unit_divisor"]]
    c = s["currency"]
    scope = s["scope"]
    names = "全租户" if scope["org_ids"] == ["*"] else "、".join(scope["org_ids"])
    if scope["contain"]:
        names += "（含下级）"
    basis = "原币分列"
    if c["mode"] == "convert":
        basis = f"折算至 {c['target']}  ·  汇率日 {c['rate_date']}  ·  {c['reference']}"
    plan.labels["A1"] = s["report_name"]
    plan.labels["A2"] = f"{s['report_date']}   /   {names}   /   {unit}   /   {basis}"
    plan.merges = [f"A{r}:{address(r, width)}" for r in (1, 2)]
    for i, heading in enumerate(left, 1):
        plan.labels[address(3, i)] = heading
        plan.merges.append(f"{address(3, i)}:{address(4, i)}")
    for block, pivot in enumerate(pivots):
        col = plan.first_metric + block * len(metrics)
        caption = "本组指标" if "pivot" not in s else ("跨列合计" if pivot is None else f"{s['pivot']['name']} · {pivot}")
        plan.labels[address(3, col)] = caption
        if len(metrics) > 1:
            plan.merges.append(f"{address(3, col)}:{address(3, col+len(metrics)-1)}")
        for i, metric in enumerate(metrics, col):
            plan.labels[address(4, i)] = metric
    for row, (cur, dims, kind) in enumerate(rows, 5):
        plan.kinds[row] = kind
        for col, label in enumerate([cur, *dims, kind], 1):
            if label is not None:
                plan.labels[address(row, col)] = label
        col = plan.first_metric
        for pivot in pivots:
            for metric in metrics:
                plan.targets[title, address(row, col)] = Key(cur, dims, pivot, metric)
                col += 1
    return plan


def styled_workbook(plan):
    wb = Workbook()
    ws = wb.active
    ws.title = plan.title
    height, width = plan.shape
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = address(5, plan.first_metric)
    ws.print_title_rows = "1:4"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    for c in range(1, width + 1):
        ws.column_dimensions[get_column_letter(c)].width = 11 if c == 1 else 19
    for addr, value in plan.labels.items():
        ws[addr].value = value
        ws[addr].data_type = "s"
    for merged in plan.merges:
        ws.merge_cells(merged)
    palette = {
        "title": ("15334B", "FFFFFF", 15, True), "meta": ("E6F1F1", "234E58", 10, False),
        "header": ("31566B", "FFFFFF", 10, True), "metric": ("DCE8ED", "16374B", 10, True),
        "total": ("15565B", "FFFFFF", 11, True), "partial": ("DAEFE9", "0C5248", 10, True),
        "even": ("F3F7FA", "21394B", 10, False), "odd": ("FFFFFF", "21394B", 10, False)}
    styles = {k: (PatternFill("solid", fgColor=bg), Font(name="等线", size=size, color=fg, bold=bold))
              for k, (bg, fg, size, bold) in palette.items()}
    for r in range(1, height + 1):
        key = {1: "title", 2: "meta", 3: "header", 4: "metric"}.get(r)
        if r >= 5:
            kind = plan.kinds[r]
            key = "total" if kind == "总计" else "partial" if kind.endswith("小计") else "even" if r % 2 == 0 else "odd"
        ws.row_dimensions[r].height = {1: 33, 2: 30, 3: 26, 4: 30}.get(r, 23)
        for col in range(1, width + 1):
            cell = ws.cell(r, col)
            cell.fill, cell.font = styles[key]
            align = "left" if r < 3 else "center" if r < 5 or col < plan.first_metric else "right"
            cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=r <= 4,
                                       indent=0 if align == "center" else 1)
    return wb


def render_v2(s):
    plan = design(s)
    results = calculate(s, requested(s, plan.targets))
    check_controls(s, results, plan.targets)
    wb = plan.template or styled_workbook(plan)
    for (sheet, coord), k in plan.targets.items():
        cell = wb[sheet][coord]
        op = s["_metrics"][k.measure]["aggregation"]
        cell.number_format = value_format(op, cell.number_format)
        if k not in results:
            cell.value = None
            cell.comment = Comment(f"数据缺口：{k.measure} 无匹配明细或分母为零，请复核", "CFS")
        else:
            divisor = s["layout"]["unit_divisor"] if op in ("sum", "distinct_sum") else 1
            cell.value = results[k] / divisor
            if cell.comment and cell.comment.author == "CFS" and "数据缺口" in cell.comment.text:
                cell.comment = None
    if wb.calculation:
        wb.calculation.calcMode = "auto"
        wb.calculation.fullCalcOnLoad = True
    return wb
