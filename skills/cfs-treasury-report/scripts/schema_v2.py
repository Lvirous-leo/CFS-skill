"""Validate the declarative report contract and project paginated rows into typed facts."""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from inputs import check_context, load, money, page_rows, require, scope_key, text


@dataclass(frozen=True)
class Fact:
    measure: str
    currency: str
    dims: tuple
    pivot: str | None
    original: str
    fx: Decimal
    value: Decimal
    weight: Decimal | None
    key: tuple | None


def fields(obj, allowed, mandatory="", label="配置"):
    require(isinstance(obj, dict), f"{label} 必须是对象")
    bad = set(obj) - set(allowed.split())
    missing = set(mandatory.split()) - set(obj)
    require(not bad and not missing, f"{label} 未知属性 {sorted(bad)}，缺少属性 {sorted(missing)}")


def name(value):
    require(isinstance(value, str) and value.strip() and value == value.strip(), f"无效名称 {value!r}")
    return value


def code(value):
    require(isinstance(value, str) and re.fullmatch("[A-Z]{3}", value), f"币种代码无效 {value!r}")
    return value


def iso(value):
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value, f"日期须使用 YYYY-MM-DD，收到 {value}")
    return parsed


def key_fields(keys):
    require(isinstance(keys, list) and keys and len({name(k) for k in keys}) == len(keys),
            "去重键需为不重复的字段名数组")


def get(row, field):
    v = row.get(field)
    require(not isinstance(v, (dict, list)) and text(v), f"{field} 缺失或无效")
    return text(v)


def convert(value, kind):
    if kind == "number":
        return money(value, "筛选条件")
    if kind == "date":
        return iso(value)
    require(kind == "text" and not isinstance(value, (tuple, dict, list)) and text(value), "筛选值无效")
    return text(value)


def validate_filters(filters):
    require(isinstance(filters, list), "filters 必须是数组")
    for f in filters:
        fields(f, "field op value type", "field op value", "筛选条件")
        name(f["field"])
        op, value = f["op"], f["value"]
        require(op in ("eq", "ne", "in", "not_in", "gt", "ge", "lt", "le"), f"未知操作符 {op}")
        kind = f.get("type", "text")
        if op in ("in", "not_in"):
            require(isinstance(value, list) and value, f"{op} 需要非空数组")
            for item in value:
                convert(item, kind)
        else:
            require(op in ("eq", "ne") or kind in ("number", "date"), "范围筛选需要 number 或 date")
            convert(value, kind)


def matches(row, filters):
    result = True
    for f in filters:
        kind, op = f.get("type", "text"), f["op"]
        a = convert(get(row, f["field"]), kind)
        if op in ("in", "not_in"):
            found = a in [convert(v, kind) for v in f["value"]]
            result &= found if op == "in" else not found
        else:
            b = convert(f["value"], kind)
            result &= {"eq": a == b, "ne": a != b, "ge": a >= b, "le": a <= b,
                       "gt": a > b, "lt": a < b}[op]
    return result


def dimension(d, row):
    value = get(row, d["field"])
    kind = d.get("transform", "text")
    if kind == "text":
        return value
    if kind == "map":
        require(value in d["values"], f"{d['name']} 未映射 {value}")
        return d["values"][value]
    dt = iso(value)
    return {"year": value[:4], "quarter": f"{dt.year}Q{(dt.month - 1) // 3 + 1}",
            "month": value[:7], "date": value}[kind]


def check_config(s):
    fields(s, "version report_name report_date scope resolved_org_ids output sources dimensions measures "
           "filters pivot subtotals currency validation layout template_file cell_mapping",
           "version report_name report_date scope output sources dimensions measures")
    require(s["version"] == 2, "此引擎仅支持 version=2")
    name(s["report_name"])
    iso(s["report_date"])
    scope_key(s["scope"])
    layout = s.setdefault("layout", {})
    fields(layout, "unit_divisor sheet_name")
    div = layout.setdefault("unit_divisor", 1)
    require(type(div) is int and div in (1, 10000, 100000000), "金额单位无效")
    require(isinstance(s["dimensions"], list), "dimensions 需为数组")
    dims = list(s["dimensions"])
    if "pivot" in s:
        dims.append(s["pivot"])
    for d in dims:
        fields(d, "name field transform values", "name field", "维度")
        name(d["field"])
        require(d.get("transform", "text") in ("text", "map", "year", "quarter", "month", "date"),
                "未知维度转换")
        if d.get("transform") == "map":
            require(isinstance(d.get("values"), dict) and d["values"], "字典映射缺少 values")
            for v in d["values"].values():
                name(v)
        else:
            require("values" not in d, "仅 map 使用 values")
    names = [name(d["name"]) for d in dims]
    require(len(set(names)) == len(names), "维度名称重复")
    levels = s.setdefault("subtotals", [])
    intermediate = [d["name"] for d in s["dimensions"][:-1]]
    require(isinstance(levels, list) and all(n in intermediate for n in levels)
            and len(set(levels)) == len(levels) and (s["dimensions"] or not levels), "小计只能选择非末级行维度")
    fixed = "template_file" in s
    require(fixed == ("cell_mapping" in s) and (not fixed or (s["cell_mapping"] and not levels)),
            "固定模板须同时提供 template_file 和非空 cell_mapping，小计通过映射选择")
    require(isinstance(s["sources"], list) and s["sources"], "缺少数据源")
    require(isinstance(s["measures"], list) and s["measures"], "缺少指标")
    ids = set()
    for src in s["sources"]:
        fields(src, "id file row_key aliases org_field currency_field total_kind parent_key filtered_parents "
               "time_basis period filters", "id file", "数据源")
        require(name(src["id"]) not in ids, "数据源重名")
        ids.add(src["id"])
        if "row_key" in src:
            key_fields(src["row_key"])
        for k, v in src.get("aliases", {}).items():
            name(k)
            name(v)
        if src["id"] in ("repayments", "query_financing_repayments"):
            require(src.get("total_kind") == "parents", "待还须按主体分页")
        validate_filters(src.get("filters", []))
    required = {"sum": "field", "distinct_sum": "field key", "count": "", "distinct_count": "key",
                "weighted_avg": "field weight rate_unit", "ratio": "field denominator"}
    measures = {}
    for m in s["measures"]:
        op = m.get("aggregation")
        require(op in required, f"未知聚合方式 {op}")
        fields(m, "name source aggregation filters " + required[op],
               "name source aggregation " + required[op], "指标")
        require(name(m["name"]) not in measures and m["source"] in ids, "指标重名或源不存在")
        for key in ("field", "weight", "denominator"):
            if key in m:
                name(m[key])
        if "key" in m:
            key_fields(m["key"])
        if "rate_unit" in m:
            require(m["rate_unit"] in ("percent", "fraction"), "利率须明确 percent 或 fraction")
        validate_filters(m.get("filters", []))
        measures[m["name"]] = m
    require({m["source"] for m in s["measures"]} == ids, "存在未引用的数据源")
    validate_filters(s.get("filters", []))
    c = s.setdefault("currency", {"mode": "original"})
    if c.get("mode") == "original":
        fields(c, "mode")
    else:
        fields(c, "mode target rate_date rates reference", "mode target rate_date rates reference", "汇率")
        require(c["mode"] == "convert", "未知币种模式")
        code(c["target"])
        name(c["reference"])
        require(iso(c["rate_date"]) <= iso(s["report_date"]), "汇率日晚于报告日")
        require(isinstance(c["rates"], dict), "汇率应按原币提供")
        for unit, rate in c["rates"].items():
            r = money(rate, "汇率")
            require(r > 0 and (code(unit) != c["target"] or r == 1), "汇率须大于零且本币汇率为 1")
    validation = s.setdefault("validation", {})
    fields(validation, "no_gaps min_groups controls")
    require(type(validation.get("no_gaps", False)) is bool and type(validation.get("min_groups", 1)) is int
            and validation.get("min_groups", 1) >= 1, "校验选项无效")
    for check in validation.get("controls", []):
        fields(check, "measure currency expected tolerance", "measure currency expected", "控制总额")
        require(check["measure"] in measures and code(check["currency"]), "控制总额指标无效")
        money(check["expected"], "控制总额")
        require(money(check.get("tolerance", 0), "容差") >= 0, "容差不能为负")
    return measures


def project(s, src, rows, allowed, measures):
    seen = set()
    c = s["currency"]
    for index, raw in enumerate(rows, 1):
        tag = f"{src['id']} 第{index}条"
        if allowed is not None:
            require(text(raw.get(src.get("org_field", "orgId"))) in allowed, f"{tag} 组织越界或缺失")
        if "row_key" in src:
            pk = tuple(get(raw, k) for k in src["row_key"])
            require(pk not in seen, f"{tag} 重复明细键 {pk}")
            seen.add(pk)
        if not matches(raw, src.get("filters", [])):
            continue
        row = dict(raw)
        for alias, actual in src.get("aliases", {}).items():
            require(alias not in raw or actual == alias, f"{tag} 别名 {alias} 会覆盖原字段")
            row[alias] = raw.get(actual)
        if not matches(row, s.get("filters", [])):
            continue
        active = [m for m in measures if matches(row, m.get("filters", []))]
        if not active:
            continue
        original = code(get(raw, src.get("currency_field", "currencyCode")))
        target = c.get("target", original)
        fx = Decimal(1)
        if target != original:
            require(original in c["rates"], f"{tag} 缺少 {original}→{target} 汇率")
            fx = money(c["rates"][original], "汇率")
        dims = tuple(dimension(d, row) for d in s["dimensions"])
        pivot = dimension(s["pivot"], row) if "pivot" in s else None
        for m in active:
            key = tuple(get(row, k) for k in m["key"]) if "key" in m else None
            value = money(row.get(m["field"]), f"{tag} {m['field']}") if "field" in m else Decimal(1)
            weight = None
            for k in ("weight", "denominator"):
                if k in m:
                    weight = money(row.get(m[k]), f"{tag} {m[k]}")
            if "weight" in m:
                require(weight >= 0, f"{tag} 权重不能为负")
            yield Fact(m["name"], target, dims, pivot, original, fx, value, weight, key)


def read_v2(path, s):
    measures = check_config(s)
    digest = hashlib.sha256(path.read_bytes())
    out = (path.parent / s["output"]).resolve()
    require(out.suffix.lower() == ".xlsx" and out != path, "输出须为独立 xlsx")
    s["output"] = out
    if "template_file" in s:
        tpl = (path.parent / s["template_file"]).resolve()
        require(tpl != out and tpl.suffix.lower() == ".xlsx", "禁止覆盖模板")
        s["template_file"] = tpl
        digest.update(tpl.read_bytes())
    facts = []
    for src in s["sources"]:
        file = (path.parent / src["file"]).resolve()
        require(out != file, "禁止覆盖数据源")
        data = load(file)
        digest.update(file.read_bytes())
        allowed = check_context(s, src, data)
        rows = page_rows(src, data)
        selected = [m for m in measures.values() if m["source"] == src["id"]]
        facts.extend(project(s, src, rows, allowed, selected))
    require(facts, "筛选后没有明细")
    s["_stamp"] = digest.hexdigest()
    s["_facts"] = facts
    s["_metrics"] = measures
    return s
