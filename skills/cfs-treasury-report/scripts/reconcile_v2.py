"""Independent reference: exact fractions, grouped by each requested projection."""
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from cube import check_controls, requested
from inputs import require, money
from report_v2 import design, value_format, visible


def rate(value):
    # Integer rounding to 12 fraction places, including negative ties.
    q, rem = divmod(abs(value.numerator) * 10**12, value.denominator)
    q += int(2 * rem >= value.denominator)
    return Decimal(-q if value < 0 else q).scaleb(-12)


def reduce_group(metric, rows):
    op = metric["aggregation"]
    if op == "count":
        return Decimal(len(rows))
    if op == "distinct_count":
        return Decimal(len({r.key for r in rows}))
    if op == "distinct_sum":
        distinct = {r.key: r for r in rows}
        require(all(distinct[r.key] == r for r in rows), "去重金额、币种或分组冲突")
        rows = list(distinct.values())
    if op in ("sum", "distinct_sum"):
        total = sum(Fraction(r.value) * Fraction(r.fx) for r in rows)
        return Decimal(total.numerator) / Decimal(total.denominator)
    denom = sum(Fraction(r.weight) * Fraction(r.fx) for r in rows)
    if denom == 0:
        return None
    if op == "ratio":
        top = sum(Fraction(r.value) * Fraction(r.fx) for r in rows)
    else:
        top = sum(Fraction(r.value) * Fraction(r.weight) * Fraction(r.fx) for r in rows)
        if metric["rate_unit"] == "percent":
            denom *= 100
    return rate(top / denom)


def recompute(s, keys):
    source = defaultdict(list)
    dedup = {}
    for fact in s["_facts"]:
        source[fact.measure, fact.currency].append(fact)
        if s["_metrics"][fact.measure]["aggregation"] == "distinct_sum":
            require(dedup.setdefault((fact.measure, fact.key), fact) == fact, "去重事实冲突")
    plans = defaultdict(dict)
    for k in keys:
        indices = tuple(i for i, part in enumerate(k.dims) if part is not None)
        signature = k.measure, k.currency, indices, k.pivot is not None
        plans[signature][tuple(k.dims[i] for i in indices), k.pivot] = k
    output = {}
    for (metric, currency, indices, split), lookup in plans.items():
        grouped = defaultdict(list)
        for r in source[metric, currency]:
            label = tuple(r.dims[i] for i in indices), r.pivot if split else None
            if label in lookup:
                grouped[lookup[label]].append(r)
        for k, group in grouped.items():
            amount = reduce_group(s["_metrics"][metric], group)
            if amount is not None:
                output[k] = amount
    return output


def verify_v2(s, wb):
    plan = design(s)
    targets = plan.targets
    results = recompute(s, requested(s, targets))
    check_controls(s, results, targets)
    gaps = []
    if plan.template:
        require(wb.sheetnames == plan.template.sheetnames, "模板工作表名称或顺序变动")
        for original in plan.template:
            ws = wb[original.title]
            require(set(ws.merged_cells.ranges) == set(original.merged_cells.ranges), "模板合并区域被更改")
            for sheet, other in ((original, ws), (ws, original)):
                for row in sheet:
                    for c in row:
                        if c.value is not None and (ws.title, c.coordinate) not in targets:
                            ref = other[c.coordinate]
                            require(ref.value == c.value and ref.data_type == c.data_type,
                                    f"非映射区 {ws.title}!{c.coordinate} 被更改")
    else:
        require(wb.sheetnames == [plan.title], "输出表数量或名称不符")
        ws = wb[plan.title]
        require(ws.sheet_state == "visible" and not any(d.hidden for d in ws.row_dimensions.values())
                and not any(d.hidden for d in ws.column_dimensions.values()), "生成报表有隐藏行或列")
        require((ws.max_row, ws.max_column) == plan.shape, "报表行列数量不符")
        require({str(m) for m in ws.merged_cells.ranges} == set(plan.merges), "交叉表头合并范围不符")
        for row in ws:
            for cell in row:
                if (ws.title, cell.coordinate) in targets:
                    continue
                require(cell.value == plan.labels.get(cell.coordinate) and cell.data_type != "f",
                        f"{cell.coordinate} 标题、分组、币种或表头不符")
    for (sheet, coord), key in targets.items():
        ws = wb[sheet]
        c = ws[coord]
        tag = f"{sheet}!{coord} {key.measure}"
        if plan.template:
            visible(ws, c)
        expected = results.get(key)
        if expected is None:
            require(c.value is None and c.comment and "数据缺口" in c.comment.text, f"{tag} 缺口须留空批注")
            gaps.append(tag)
            continue
        op = s["_metrics"][key.measure]["aggregation"]
        divisor = s["layout"]["unit_divisor"] if op in ("sum", "distinct_sum") else 1
        require(c.data_type == "n" and c.value is not None, f"{tag} 应为数值")
        actual = money(c.value, tag) * divisor
        require(actual == expected, f"{tag} 实际 {actual}，重算 {expected}")
        fmt = plan.template[sheet][coord].number_format if plan.template else "General"
        require(c.number_format == value_format(op, fmt), f"{tag} 数字格式不符")
    print(f"VERIFY OK: {s['report_date']} 核对 {len(targets)} 个指标单元格，{len(gaps)} 个缺口")
    for gap in gaps:
        print("GAP", gap)
    return gaps
