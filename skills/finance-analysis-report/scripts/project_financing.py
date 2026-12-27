"""Reconcile project use separately from product type, one balance or flow at a time."""

from decimal import Decimal, InvalidOperation


def _amount(value):
    try:
        amount = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("Expected a known amount") from error
    if not amount.is_finite() or amount < 0:
        raise ValueError("Expected a finite, non-negative amount")
    return amount


def _identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a non-empty text identifier")
    return value.strip()


def _totals():
    return dict(amount=Decimal(0), project_loan=Decimal(0), unknown_product=Decimal(0))


def _add(totals, amount, product):
    totals["amount"] += amount
    if product is True:
        totals["project_loan"] += amount
    elif product is None:
        totals["unknown_product"] += amount


def project_breakdown(rows):
    """Group validated amounts by (organization, currency) and confirmed project ID.

    Each call handles just one metric and date/window. Project allocations are
    evidenced amounts for this metric. Product status is True, False or None.
    """
    result = {}
    seen = set()
    for row in rows:
        group = (_identifier(row["org"]), _identifier(row["currency"]))
        key = (group, _identifier(row["key"]))
        if key in seen:
            raise ValueError("Duplicate detail key in the same organization and currency")
        seen.add(key)
        amount = _amount(row["amount"])
        product = row.get("project_loan")
        if product is not None and not isinstance(product, bool):
            raise ValueError("Project loan classification must be boolean or unknown")
        entry = result.setdefault(group, dict(_totals(), projects={}, remainders={}))
        _add(entry, amount, product)
        remaining = amount
        for project, part in row.get("allocations", {}).items():
            part = _amount(part)
            remaining -= part
            if remaining < 0:
                raise ValueError("Project allocations exceed the source amount")
            target = entry["projects"].setdefault(_identifier(project), _totals())
            _add(target, part, product)
        if remaining:
            reason = row.get("remainder", "归属待核")
            if reason not in ("跨项目未分摊", "非项目", "归属待核"):
                raise ValueError("Invalid remainder category")
            _add(entry["remainders"].setdefault(reason, _totals()), remaining, product)

    for entry in result.values():
        total = entry["amount"]
        assigned = sum((p["amount"] for p in entry["projects"].values()), Decimal(0))
        entry["assigned_amount"] = assigned
        entry["assigned_share"] = assigned / total if total else None
        entry["project_loan_share"] = entry["project_loan"] / total if total else None
        for project in entry["projects"].values():
            project["share"] = project["amount"] / total if total else None
    return result
