import sys
import unittest
from decimal import Decimal
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from top10_aggregation import (
    aggregate_top_n,
    full_data_hhi,
    rate_components,
    weighted_average_rate,
)


class TopTenAggregationTests(unittest.TestCase):
    def test_ten_rows_are_all_displayed_without_other(self):
        rows = [{"name": "项目%02d" % i, "amount": Decimal(i)} for i in range(1, 11)]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("amount",),
            sort_key=lambda row: (-row["amount"], row["name"]),
        )

        self.assertEqual(len(result["display_rows"]), 10)
        self.assertEqual(result["other_count"], 0)
        self.assertFalse(any(row["name"].startswith("其他") for row in result["display_rows"]))

    def test_eleven_rows_become_top_ten_plus_other(self):
        rows = [{"name": "项目%02d" % i, "amount": Decimal(i)} for i in range(1, 12)]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("amount",),
            sort_key=lambda row: (-row["amount"], row["name"]),
        )

        self.assertEqual(len(result["display_rows"]), 11)
        self.assertEqual(result["display_rows"][-1]["name"], "其他（1项）")
        self.assertEqual(result["display_rows"][-1]["amount"], Decimal("1"))
        self.assertEqual(result["full_totals"]["amount"], Decimal("66"))

    def test_other_and_total_use_snapshot_rate_components(self):
        # Ten zero-rate debts still contribute weight. The last two use different bases.
        rows = [
            {"name": str(i), **rate_components(5, 0, 365, 365)}
            for i in range(10)
        ] + [
            {"name": "A", **rate_components(200 - 100, "0.03", 180, 360)},
            {"name": "B", **rate_components(100, "0.06", 365, 365)},
        ]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("weighted_interest", "weighted_principal"),
            sort_key=lambda row: row["name"],
        )

        other = result["display_rows"][-1]
        self.assertEqual(other["weighted_interest"], Decimal("7.5"))
        self.assertEqual(other["weighted_principal"], Decimal("150"))
        self.assertEqual(weighted_average_rate(other), Decimal("0.05"))
        self.assertEqual(weighted_average_rate(result["full_totals"]), Decimal("0.0375"))

    def test_snapshot_missing_is_not_zero(self):
        self.assertEqual(weighted_average_rate(rate_components(100, 0, 90, 360)), 0)
        self.assertIsNone(weighted_average_rate({"weighted_interest": 0, "weighted_principal": 0}))
        for args in ((100, None, 90, 360), (100, "NaN", 90, 365), (100, "0.03", 90, None),
                     (100, "0.03", 90, 0), (100, "0.03", -1, 360), (0, "0.03", 90, 360)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                rate_components(*args)

    def test_generic_weighted_metric(self):
        rows = [{"name": name, "amount": amount, "days": days}
                for name, amount, days in (("A", 10, 5), ("B", 2, 15), ("C", 3, 20))]
        result = aggregate_top_n(
            rows, label_field="name", additive_fields=("amount",),
            weighted_fields={"days": ("days", "amount")},
            sort_key=lambda row: row["name"], limit=1,
        )
        self.assertEqual(result["display_rows"][-1]["days"], Decimal("18"))

    def test_hhi_uses_full_rows_not_aggregated_other(self):
        rows = [{"name": str(i), "amount": Decimal("10")} for i in range(11)]

        expected = Decimal(1) / Decimal(11)
        self.assertLess(abs(full_data_hhi(rows, "amount") - expected), Decimal("1e-26"))

    def test_overdue_records_sort_before_larger_non_overdue_records(self):
        rows = [
            {"name": "正常大额", "overdue": False, "amount": Decimal("1000")},
            {"name": "逾期小额", "overdue": True, "amount": Decimal("1")},
        ]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("amount",),
            sort_key=lambda row: (not row["overdue"], -row["amount"], row["name"]),
            limit=1,
        )

        self.assertEqual(result["display_rows"][0]["name"], "逾期小额")
        self.assertEqual(result["display_rows"][-1]["name"], "其他（1项）")

    def test_sorting_is_stable_for_equal_amounts(self):
        rows = [
            {"name": "B", "amount": Decimal("10")},
            {"name": "A", "amount": Decimal("10")},
            {"name": "C", "amount": Decimal("10")},
        ]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("amount",),
            sort_key=lambda row: (-row["amount"], row["name"]),
        )

        self.assertEqual([row["name"] for row in result["display_rows"]], ["A", "B", "C"])

    def test_zero_weight_returns_unavailable_weighted_metric(self):
        rows = [
            {"name": "A", "amount": Decimal("0"), "days": Decimal("3")},
            {"name": "B", "amount": Decimal("0"), "days": Decimal("4")},
        ]

        result = aggregate_top_n(
            rows,
            label_field="name",
            additive_fields=("amount",),
            weighted_fields={"days": ("days", "amount")},
            sort_key=lambda row: row["name"],
            limit=1,
        )

        self.assertIsNone(result["display_rows"][-1]["days"])


if __name__ == "__main__":
    unittest.main()
