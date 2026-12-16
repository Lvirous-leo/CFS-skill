"""Reconcile every saved group, currency subtotal and missing cell with raw source data."""
import sys
from collections import defaultdict
from decimal import Decimal

from openpyxl import load_workbook

from inputs import read_spec, require, identity, labels, money, text
from template import region, sum_formula


def expected(spec):
    # Independently select distinct facts, then total raw values, never rendered rows.
    by_key = defaultdict(lambda: defaultdict(list))
    by_currency = defaultdict(lambda: defaultdict(list))
    target = spec["layout"].get("currency_filter")
    for src in spec["sources"]:
        rows = src["_rows"]
        if src.get("dedup_key"):
            rows = {text(r[src["dedup_key"]]): r for r in rows}.values()
        for record in rows:
            key = identity(src, record)
            if target and key[-1] != target:
                continue
            for col, field in src["metrics"].items():
                by_key[key][col].append(Decimal(str(record[field])))
                by_currency[key[-1]][col].append(Decimal(str(record[field])))
    names = labels(by_key)
    def sums(metrics):
        return {col: sum(numbers, Decimal(0)) for col, numbers in metrics.items()}
    return ({(names[key], key[-1]): sums(v) for key, v in by_key.items()},
            {cur: sums(v) for cur, v in by_currency.items()})


def verify(path, output=None):
    spec = read_spec(path)
    layout = spec["layout"]
    wb = load_workbook(output or spec["output"])
    require("CFSQueryContext" in wb.custom_doc_props.names
            and wb.custom_doc_props["CFSQueryContext"].value == spec["_stamp"],
            "成品与本次查询不符，配置、模板或源数据发生变化，请核对原文件后重新生成"
            if spec.get("version") == 2 else "成品与本次查询的组织、报告日、时点、单位或分页信息不符")
    if spec.get("version") == 2:
        from reconcile_v2 import verify_v2
        return verify_v2(spec, wb)
    ws = wb[spec.get("sheet_name") or wb.sheetnames[0]]
    groups, totals = expected(spec)
    require(ws.sheet_state == "visible", "报表工作表不可隐藏")
    cols = spec["columns"]
    left = spec.get("first_col", 2)
    div = layout.get("unit_divisor", 1)
    fill = bool(spec.get("template_file"))
    bounds = None
    if fill:
        template = load_workbook(spec["template_file"])
        original = template[spec.get("sheet_name") or template.sheetnames[0]]
        require(ws.title == original.title, "模板目标工作表不符")
        bounds = region(spec, original, len(groups))
        start, end = bounds.start, bounds.end
        header = original.iter_rows(max_row=start - 1) if start > 1 else ()
        for row in header:
            for cell in row:
                require(cell.value == ws[cell.coordinate].value, f"模板标题或表头 {cell.coordinate} 被更改")
        if bounds.total:
            require(ws.cell(bounds.total, left + 1).value == next(iter(totals)), "模板总计币种错误")
            require(ws.cell(bounds.total, left).value == original.cell(bounds.total - bounds.growth, left).value,
                    "总计行标签或位置不符")
        require(ws.max_row <= max(end, original.max_row + bounds.growth), "模板末尾多出数据行")
        subtotal_rows = {next(iter(totals)): bounds.total} if bounds.total else {}
    else:
        require(ws.title == (spec.get("sheet_name") or spec["report_name"][:31]), "工作表名称不符")
        require([ws.cell(1, c).value for c in range(2, 2 + len(cols))] == cols, "表头或列顺序不符")
        start, end = 2, ws.max_row
        subtotal_rows = {}
    actual = defaultdict(lambda: defaultdict(Decimal))
    seen, gaps = set(), []
    block = None
    for r in range(start, end + 1):
        name, cur, *cells = [ws.cell(r, c) for c in range(left, left + len(cols))]
        if all(cell.value is None for cell in (name, cur, *cells)):
            continue
        require(not ws.row_dimensions[r].hidden, f"第{r}行被隐藏")
        require(name.data_type != "f" and cur.data_type != "f", f"第{r}行机构或币种变成公式")
        if name.value == "总计":
            require(not fill and block == cur.value and cur.value in totals and cur.value not in subtotal_rows,
                    f"第{r}行多余、重复或未知币种总计")
            subtotal_rows[cur.value] = r
            block = None
            continue
        key = name.value, cur.value
        require(key in groups and key not in seen, f"第{r}行机构币种未知或重复 {key}")
        if not fill and layout.get("totals_per_currency", True):
            require(block in (None, cur.value) and cur.value not in subtotal_rows, f"第{r}行币种与总计区块不符")
            block = cur.value
        seen.add(key)
        for col, cell in zip(cols[2:], cells):
            value = check_cell(cell, groups[key].get(col), div, f"{key} {col}", gaps)
            if value is not None:
                actual[cur.value][col] += value
    require(seen == groups.keys(), f"缺少明细 {list(groups.keys() - seen)[:5]}")
    show = bool(bounds.total) if fill else layout.get("totals_per_currency", True)
    require(set(subtotal_rows) == (set(totals) if show else set()), "总计行币种或数量不一致")
    for cur, metrics in totals.items():
        require(dict(actual[cur]) == metrics, f"{cur} 表内各列明细之和与源数据不符")
        if show:
            require(not ws.row_dimensions[subtotal_rows[cur]].hidden, f"{cur} 总计行被隐藏")
            for c, col in enumerate(cols[2:], left + 2):
                cell = ws.cell(subtotal_rows[cur], c)
                if bounds and c in bounds.formulas:
                    require(cell.data_type == "f" and cell.value == sum_formula(c, start, end)
                            and col in metrics, f"{cell.coordinate} 总计公式范围或指标异常")
                else:
                    check_cell(cell, metrics.get(col), div, f"{cur} 总计 {col}", gaps)
    print(f"VERIFY OK: {spec['report_date']}，核对 {len(seen)} 组，{len(totals)} 币种，"
          f"{len(subtotal_rows)} 个总计行，{len(gaps)} 个缺口")
    for gap in gaps:
        print("GAP", gap)
    return gaps


def check_cell(cell, amount, div, label, gaps):
    where = f"{cell.coordinate} {label}"
    if amount is None:
        require(cell.value is None and cell.comment and "数据缺口" in cell.comment.text,
                f"{where} 缺口必须留空并批注")
        gaps.append(where)
        return None
    require(cell.data_type == "n" and cell.value is not None, f"{where} 应为数值")
    raw = money(cell.value, where) * div
    require(raw == amount, f"{where} 原币金额 {raw} 与来源 {amount} 不一致")
    return raw


if __name__ == "__main__":
    try:
        verify(sys.argv[1])
    except Exception as exc:
        sys.exit(f"VERIFY FAIL: {exc}")
