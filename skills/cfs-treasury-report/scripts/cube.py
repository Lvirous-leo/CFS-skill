"""Decimal aggregation. A None dimension or pivot denotes all members of that axis."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from inputs import money, require
from schema_v2 import code, fields, name

RATE_STEP = Decimal("1e-12")


@dataclass(frozen=True)
class Key:
    currency: str
    dims: tuple
    pivot: str | None
    measure: str


def grand(s, cur, metric):
    return Key(cur, (None,) * len(s["dimensions"]), None, metric)


def axes(s):
    """Display detail leaves, closing each requested prefix once, from inside out."""
    leaves = sorted({(f.currency, f.dims) for f in s["_facts"]})
    require(len(leaves) >= s["validation"].get("min_groups", 1), "明细分组数量低于 min_groups")
    levels = [i + 1 for i, d in enumerate(s["dimensions"]) if d["name"] in s["subtotals"]]
    rows = []
    for i, (cur, dims) in enumerate(leaves):
        following = leaves[i + 1] if i + 1 < len(leaves) else (None, ())
        if dims:
            rows.append((cur, dims, "明细"))
        for length in reversed(levels):
            if (cur, dims[:length]) != (following[0], following[1][:length]):
                prefix = dims[:length] + (None,) * (len(dims) - length)
                rows.append((cur, prefix, s["dimensions"][length - 1]["name"] + "小计"))
        if cur != following[0]:
            rows.append((cur, (None,) * len(dims), "总计"))
    pivots = sorted({f.pivot for f in s["_facts"]}) + [None] if "pivot" in s else [None]
    return rows, pivots


def selection(s, entry):
    fields(entry, "sheet cell dimensions pivot currency measure", "sheet cell currency measure", "单元格映射")
    name(entry["sheet"])
    cur = code(entry["currency"])
    require(entry["measure"] in s["_metrics"], "映射指标不存在")
    require(cur in s["_currencies"], f"映射币种 {cur} 没有来源")
    chosen = entry.get("dimensions", {})
    require(isinstance(chosen, dict) and set(chosen) <= {d["name"] for d in s["dimensions"]},
            "映射中存在未知行维度")
    for v in chosen.values():
        name(v)
    if "pivot" in entry:
        require("pivot" in s and name(entry["pivot"]), "未配置交叉维度")
    return Key(cur, tuple(chosen.get(d["name"]) for d in s["dimensions"]),
               entry.get("pivot"), entry["measure"])


def requested(s, targets):
    keys = set(targets.values())
    for cur in s["_currencies"]:
        for metric in s["_metrics"]:
            keys.add(grand(s, cur, metric))
    return keys


def calculate(s, keys):
    # Index by dimension masks so adding more groups does not cause a scan per output cell.
    masks = defaultdict(set)
    for k in keys:
        masks[k.measure].add((tuple(v is not None for v in k.dims), k.pivot is not None))
    sums = defaultdict(Decimal)
    weights = defaultdict(Decimal)
    distinct = defaultdict(set)
    dedup = {}
    for f in s["_facts"]:
        metric = s["_metrics"][f.measure]
        op = metric["aggregation"]
        if op == "distinct_sum":
            pk = f.measure, f.key
            require(dedup.setdefault(pk, f) == f, f"{f.measure} 同一去重键跨组或金额冲突 {f.key}")
        for mask, split in masks[f.measure]:
            dims = tuple(v if keep else None for keep, v in zip(mask, f.dims))
            key = Key(f.currency, dims, f.pivot if split else None, f.measure)
            if key not in keys:
                continue
            if f.key is not None:
                if f.key in distinct[key]:
                    continue
                distinct[key].add(f.key)
            if op in ("count", "distinct_count"):
                sums[key] += 1
            elif op in ("sum", "distinct_sum"):
                sums[key] += f.value * f.fx
            elif op == "weighted_avg":
                factor = Decimal(100) if metric["rate_unit"] == "percent" else Decimal(1)
                weights[key] += f.weight * f.fx
                sums[key] += f.value * f.weight * f.fx / factor
            elif op == "ratio":
                weights[key] += f.weight * f.fx
                sums[key] += f.value * f.fx
    results = {}
    for k, total in sums.items():
        if k not in weights:
            results[k] = total
        elif weights[k]:
            results[k] = (total / weights[k]).quantize(RATE_STEP, rounding=ROUND_HALF_UP)
    return results


def check_controls(s, results, targets):
    for control in s["validation"].get("controls", []):
        key = grand(s, control["currency"], control["measure"])
        expected = money(control["expected"], "控制总额")
        tolerance = money(control.get("tolerance", 0), "容差")
        require(key in results and abs(results[key] - expected) <= tolerance,
                f"{key.currency} {key.measure} 控制总额不符，实际 {results.get(key)}，预期 {expected}")
    require(any(k in results for k in targets.values()), "全部输出均为缺口")
    if s["validation"].get("no_gaps"):
        missing = next((where for where, k in targets.items() if k not in results), None)
        require(missing is None, f"{missing} 存在缺口，no_gaps 禁止交付")
