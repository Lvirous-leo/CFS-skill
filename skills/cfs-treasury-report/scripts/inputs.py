"""Shared input contract. No aggregation or Excel rendering lives here."""
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 60
CENT = Decimal("0.01")
CST = timezone(timedelta(hours=8))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"{path} 重复字段 {key}")
            result[key] = value
        return result
    with open(path, encoding="utf-8-sig") as stream:
        return json.load(stream, parse_float=Decimal, object_pairs_hook=unique)


def text(value):
    return "" if value is None else str(value).strip()


def money(value, context):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{context} 金额缺失或无效，禁止补零") from None
    require(amount.is_finite() and -24 <= amount.as_tuple().exponent <= 24
            and amount.adjusted() <= 24, f"{context} 金额超界或非有限值")
    return amount


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def scope_key(scope):
    require(isinstance(scope, dict), "缺少 scope 组织范围")
    ids = scope.get("org_ids")
    require(isinstance(ids, list) and ids and all(isinstance(i, str) and i.strip() == i and i for i in ids)
            and len(set(ids)) == len(ids) and ("*" not in ids or ids == ["*"]), "org_ids 无效")
    require(type(scope.get("contain")) is bool, "contain 必须为布尔值")
    return frozenset(ids), scope["contain"]


def check_context(spec, src, data):
    name = src["id"]
    scope = scope_key(spec["scope"])
    require(scope_key(data.get("scope")) == scope, f"{name} 查询组织范围或包含下级设置不符")
    require(data.get("report_date") == spec["report_date"], f"{name} 查询报告日与请求不符")
    try:
        fetched = datetime.fromisoformat(data.get("fetched_at", "").replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        raise ValueError(f"{name} 请提供实际取数时间 fetched_at（含时区）") from None
    require(fetched.tzinfo is not None and fetched <= datetime.now(timezone.utc) + timedelta(minutes=5),
            f"{name} fetched_at 缺时区或晚于当前时间")
    day = fetched.astimezone(CST).date()
    target = date.fromisoformat(spec["report_date"])
    mode = src.get("time_basis", "current")
    if mode == "current":
        require(day == target and data.get("snapshot_date", day.isoformat()) == day.isoformat(),
                f"{name} 当前数据时点不符，历史余额须有真实快照")
    elif mode == "snapshot":
        require(data.get("snapshot_date") == target.isoformat() and target <= day
                and text(data.get("snapshot_ref")), f"{name} 快照日期或快照凭证缺失")
    else:
        require(mode == "period" and name not in ("balances", "credit", "query_financing_balances")
                and src.get("period") == data.get("period") and isinstance(src.get("period"), list)
                and len(src["period"]) == 2 and date.fromisoformat(src["period"][0])
                <= date.fromisoformat(src["period"][1]), f"{name} 期间条件缺失、不符或不适用")
    if "*" in scope[0]:
        return None
    allowed = scope[0]
    if scope[1]:
        expanded = spec.get("resolved_org_ids")
        require(isinstance(expanded, list) and all(isinstance(i, str) and i and i != "*" for i in expanded)
                and allowed.issubset(expanded), "含下级时须提供主数据核实的 resolved_org_ids")
        allowed = set(expanded)
    return allowed


def page_rows(src, data):
    name = src["id"]
    kind = src.get("total_kind", "rows")
    require(kind in ("rows", "parents"), f"{name} total_kind 无效")
    total, size, pages = (data.get(k) for k in ("total", "size", "pages"))
    require(all(type(n) is int and n >= 0 for n in (total, size, pages)) and size > 0,
            f"{name} 缺少有效 total / size / pages")
    require(total > 0, f"{name} 空结果，核实权限、筛选条件与业务范围")
    require(pages == (total + size - 1) // size, f"{name} 页数与 total、size 不符")
    blocks = data.get("page_data")
    require(isinstance(blocks, list) and len(blocks) == pages and "records" not in data,
            f"{name} page_data 缺页或同时存在两套明细")
    parents, rows = set(), []
    for number, block in enumerate(blocks, 1):
        tag = f"{name} 第{number}页"
        require(block.get("current") == number and type(block["current"]) is int
                and all(block.get(k, data[k]) == data[k] for k in ("size","pages","total")),
                f"{tag} 分页序号重复、错序或总量变化")
        records = block.get("records")
        require(isinstance(records, list) and all(isinstance(r, dict) for r in records),
                f"{tag} records 不是明细列表")
        count = min(size, total - (number - 1) * size)
        if kind == "rows":
            require(len(records) == count, f"{tag} 明细数 {len(records)} != {count}")
        else:
            keys = {text(r.get(src.get("parent_key", "parentKey"))) for r in records}
            require("" not in keys and not keys.intersection(parents), f"{tag} 主体键缺失或跨页重复")
            require(len(keys) <= count if src.get("filtered_parents") is True else len(keys) == count,
                    f"{tag} 主体数与分页数量不符")
            parents.update(keys)
        rows.extend(records)
    require(rows, f"{name} 所有页均无明细，不能签发空报表")
    return rows


def identity(src, row):
    fields = src["group"]
    def get(key):
        return text(row.get(fields[key])) if fields.get(key) else ""
    name, code, kind, currency = map(get, ("name", "code", "type", "currency"))
    require(name or code, f'{src["id"]} 机构名称和编码同时为空')
    require(re.fullmatch("[A-Z]{3}", currency), f'{src["id"]} 币种缺失或无效 {currency!r}')
    if not kind and code in src.get("bank_codes", []):
        kind = "0"
    return kind, name, code, currency


def labels(keys):
    # The visible name must identify a group even for missing names or homonyms.
    counts = {}
    for kind, name, code, cur in keys:
        k = (name or code, cur)
        counts[k] = counts.get(k, 0) + 1
    result = {}
    for key in keys:
        kind, name, code, cur = key
        label = name or code
        if counts[label, cur] > 1:
            label += f" [{kind or '?'} / {code or '?'}]"
        result[key] = label
    require(len({(v, k[-1]) for k, v in result.items()}) == len(result)
            and "总计" not in result.values(), "机构标识冲突，请先核实机构主数据")
    return result


def checked_rows(spec, src):
    data = load(src["file"])
    require(isinstance(data, dict), "请提供带查询信息和分页的源文件")
    if src["id"] in ("repayments", "query_financing_repayments"):
        require(src.get("total_kind") == "parents", "待还源须按主体分页，设置 total_kind=parents")
    allowed = check_context(spec, src, data)
    src["_context"] = {k: data.get(k) for k in ("fetched_at", "snapshot_date", "snapshot_ref",
                                                "period", "total", "size", "pages")}
    rows = page_rows(src, data)
    unique, dedup = set(), {}
    for index, row in enumerate(rows, 1):
        tag = f'{src["id"]} 第{index}条'
        if allowed is not None:
            require(text(row.get(src.get("org_field", "orgId"))) in allowed, f"{tag} 组织越界或缺失")
        key = identity(src, row)
        amounts = tuple(money(row.get(field), f"{tag} {field}") for field in src["metrics"].values())
        if src.get("row_key"):
            pk = tuple(text(row.get(f)) for f in src["row_key"])
            require("" not in pk and pk not in unique, f"{tag} 明细键缺失或重复 {pk}")
            unique.add(pk)
        if src.get("dedup_key"):
            pk = text(row.get(src["dedup_key"]))
            require(pk and dedup.setdefault(pk, (key, amounts)) == (key, amounts),
                    f"{tag} 去重键为空或同键金额、机构、币种冲突 {pk}")
    return rows


def read_spec(path):
    path = Path(path).resolve()
    spec = load(path)
    require(isinstance(spec, dict) and spec.get("sources"), "缺少 sources")
    if spec.get("version") == 2:
        from schema_v2 import read_v2
        return read_v2(path, spec)
    require(spec.get("version", 1) == 1 and not (set(spec) & {"measures", "dimensions", "pivot",
            "cell_mapping", "currency", "filters", "validation", "subtotals"}), "新配置需要 version=2")
    scope_key(spec.get("scope"))
    require(date.fromisoformat(spec["report_date"]).isoformat() == spec["report_date"], "报告日应为 YYYY-MM-DD")
    cols, layout = spec["columns"], spec["layout"]
    require(len(cols) >= 3 and len(set(cols)) == len(cols), "列名重复或无金额列")
    require(type(layout.get("unit_divisor", 1)) is int and layout.get("unit_divisor", 1) in (1, 10000, 100000000), "金额单位无效")
    require(type(layout.get("totals_per_currency", True)) is bool, "totals_per_currency 必须为布尔值")
    for field in ("template_file", "output"):
        if spec.get(field):
            spec[field] = path.parent / spec[field]
    out = spec["output"].resolve()
    require(out.suffix.lower() == ".xlsx" and out != path, "输出须为独立的 xlsx 文件")
    if spec.get("template_file"):
        require(spec["template_file"].resolve() != out and spec["template_file"].suffix.lower() == ".xlsx",
                "请在 xlsx 模板副本上填数")
        require(spec["data_start_row"] >= 1 and spec.get("first_col", 2) >= 1, "起始位置无效")
    else:
        require(not layout.get("currency_filter") and spec.get("first_col", 2) == 2,
                "重建模式按源币种分组，不支持 currency_filter 或改变起始列")
    sources, mapped, currencies = set(), set(), set()
    for src in spec["sources"]:
        if "row_key" in src:
            require(isinstance(src["row_key"], list) and src["row_key"]
                    and all(isinstance(k, str) and k for k in src["row_key"]), "row_key 须为非空字段数组")
        require(src["id"] not in sources and src["metrics"], "数据源 id 重复或缺少映射")
        sources.add(src["id"])
        require(not mapped.intersection(src["metrics"]), "同一指标有多个来源，请先明确合并规则")
        mapped.update(src["metrics"])
        src["file"] = path.parent / src["file"]
        require(src["file"].resolve() != out, "不能覆盖数据源")
        src["_rows"] = checked_rows(spec, src)
        currencies.update(identity(src, r)[-1] for r in src["_rows"])
    require(mapped == set(cols[2:]), "指标映射与输出列不一致")
    if spec.get("template_file"):
        choice = layout.get("currency_filter")
        require(choice in currencies if choice else len(currencies) == 1, "模板须选定一个有数据的币种")
    # Bind the saved workbook to the validated request even if two runs have equal totals.
    context = [spec["report_date"], sorted(spec["scope"]["org_ids"]), spec["scope"]["contain"],
               sorted(spec.get("resolved_org_ids", [])), layout.get("unit_divisor", 1),
               layout.get("currency_filter"), [(s["id"], s.get("time_basis", "current"), s["_context"])
                                               for s in spec["sources"]]]
    spec["_stamp"] = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
    return spec
