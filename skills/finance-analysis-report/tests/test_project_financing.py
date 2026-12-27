import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from project_financing import project_breakdown


def row(key, amount, **extra):
    return dict({"org": "施工方", "currency": "CNY", "key": key, "amount": amount}, **extra)


class ProjectFinancingTests(unittest.TestCase):
    def test_construction_example_separates_product_from_use(self):
        rows = [
            row("1", 400, project_loan=True, allocations={"甲": 400}),
            row("2", 600, project_loan=False, allocations={"甲": 200, "乙": 200},
                remainder="跨项目未分摊"),
        ]
        group = project_breakdown(rows)["施工方", "CNY"]
        self.assertEqual(group["project_loan_share"], Decimal("0.4"))
        self.assertEqual(group["assigned_share"], Decimal("0.8"))
        self.assertEqual(group["projects"]["甲"]["share"], Decimal("0.6"))
        self.assertEqual(group["projects"]["甲"]["project_loan"], 400)
        self.assertEqual(group["remainders"]["跨项目未分摊"]["amount"], 200)
        self.assertEqual(group["amount"], 1000)

    def test_missing_project_does_not_hide_product_or_infer_use(self):
        group = project_breakdown([
            row("A", 80, project_loan=True),
            row("B", 10, allocations={"甲": 10}),
            row("C", 10, project_loan=False, remainder="非项目"),
        ])["施工方", "CNY"]
        self.assertEqual(group["remainders"]["归属待核"]["project_loan"], 80)
        self.assertEqual(group["unknown_product"], 10)
        self.assertEqual(group["projects"]["甲"]["project_loan"], 0)
        self.assertEqual(group["assigned_amount"], 10)
        self.assertEqual(group["remainders"]["非项目"]["amount"], 10)

    def test_org_currency_and_installments_are_independent(self):
        result = project_breakdown([
            row("D-1", "89.90", allocations={"甲": "89.90"}),
            row("D-2", "0.10"),
            row("D-1", 70, org="业主", allocations={"甲": 70}),
            row("D-1", 40, currency="USD", allocations={"甲": 40}),
        ])
        self.assertEqual(len(result), 3)
        self.assertEqual(result["施工方", "CNY"]["amount"], 90)
        self.assertEqual(result["施工方", "CNY"]["remainders"]["归属待核"]["amount"],
                         Decimal("0.10"))

    def test_invalid_mapping_or_amount_cannot_inflate_projects(self):
        for rows in ([row("D", 50), row("D", 50)],
                     [row("D", 50, allocations={"甲": 30, "乙": 30})],
                     [row("D", 50, allocations={"甲": -1})],
                     [row("D", 50, allocations={"": 50})],
                     [row("D", None)], [row("D", "NaN")],
                     [row("D", 50, project_loan="否")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                project_breakdown(rows)

    def test_zero_denominator_omits_ratios(self):
        group = project_breakdown([row("D", 0)])["施工方", "CNY"]
        self.assertIsNone(group["project_loan_share"])
        self.assertIsNone(group["assigned_share"])
