"""Offline regression tests, including the 13 initial review scenarios."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_report import build
from verify import verify


def row(name="甲行", value=100, code="A", currency="CNY", **extra):
    return dict(name=name, amount=value, code=code, currency=currency,
                orgId="ORG1", type=0, id=code, **extra)


def envelope(rows):
    return dict(total=len(rows), pages=1, size=100, scope=dict(org_ids=["ORG1"], contain=False),
                report_date="2026-12-15", fetched_at="2026-12-15T15:30:00+08:00",
                page_data=[dict(current=1, records=rows)])


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "spec.json"
        self.out = self.root / "out.xlsx"
        self.src = dict(id="test", file="data.json", metrics={"金额": "amount"},
                        group=dict(name="name", currency="currency", type="type", code="code"))
        self.spec = dict(report_date="2026-12-15", scope=dict(org_ids=["ORG1"], contain=False),
                         report_name="分布表", columns=["机构", "币种", "金额"], layout={},
                         output="out.xlsx", data_start_row=2, sources=[self.src])
        self.rows = [row(), row("乙行", 200, "B")]
        self.data = envelope(self.rows)
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def template(self, size=2, total=True, footer=False):
        self.spec["template_file"] = "template.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append([None, "机构", "币种", "金额"])
        for _ in range(size):
            ws.append([None, "旧值", "CNY", 88])
        if total:
            ws.append([None, "总计", None, f"=SUM(D2:D{size + 1})"])
        if footer:
            ws.append([None, "签字"])
        wb.save(self.root / "template.xlsx")

    def write(self):
        self.path.write_text(json.dumps(self.spec), encoding="utf-8")
        (self.root / "data.json").write_text(json.dumps(self.data), encoding="utf-8")

    def generate(self):
        self.write()
        build(self.path)
        verify(self.path)
        return load_workbook(self.out).active

    def reject(self, message):
        self.write()
        with self.assertRaisesRegex(ValueError, message):
            build(self.path)
        self.assertFalse(self.out.exists())

    def invalid(self, ws, message):
        ws.parent.save(self.out)
        with self.assertRaisesRegex(ValueError, message):
            verify(self.path)

    def test_01_credit_dedup(self):
        self.src["dedup_key"] = "id"
        self.data = envelope(self.rows + [row(), row("外行", 15, "U", "USD")])
        ws = self.generate()
        self.assertEqual((ws["D4"].value, ws["D6"].value), (300, 15))

    def test_02_missing_field(self):
        del self.rows[0]["amount"]
        self.reject("金额缺失")

    def test_03_swap(self):
        self.template()
        ws = self.generate()
        ws["D2"], ws["D3"] = ws["D3"].value, ws["D2"].value
        self.invalid(ws, "原币金额")

    def test_04_drop_row(self):
        ws = self.generate()
        ws.delete_rows(2)
        self.invalid(ws, "缺少明细")

    def test_05_mixed_currency(self):
        self.template()
        self.rows[1]["currency"] = "USD"
        self.reject("币种")
        self.spec["layout"]["currency_filter"] = "CNY"
        self.assertEqual(self.generate()["D2"].value, 100)

    def test_06_empty_names(self):
        self.template()
        for record in self.rows:
            record["name"] = ""
        ws = self.generate()
        self.assertIn("原始编码", ws["B2"].comment.text)
        self.assertEqual({ws["B2"].value, ws["B3"].value}, {"A", "B"})

    def test_07_insert_and_formula(self):
        self.template(size=1)
        self.spec["layout"]["totals_row"] = 3
        ws = self.generate()
        self.assertEqual(ws["D4"].value, "=SUM(D2:D3)")
        self.assertEqual(load_workbook(self.root / "template.xlsx").active["D3"].value, "=SUM(D2:D2)")
        ws["D4"] = 300
        self.invalid(ws, "公式")

    def test_08_no_total(self):
        self.template(total=False)
        self.data = envelope([row()])
        ws = self.generate()
        self.assertIsNone(ws["D3"].value)
        self.assertIsNone(ws["B3"].value)

    def test_09_parent_total(self):
        self.data = envelope([row(parentKey="F:1"), row(value=200, parentKey="F:1")])
        self.data["total"] = 1
        self.src["total_kind"] = "parents"
        self.assertEqual(self.generate()["D2"].value, 300)

    def test_10_rounding(self):
        self.template(size=4)
        self.data = envelope([row(n, 40, n) for n in "甲乙丙丁"])
        self.spec["layout"]["unit_divisor"] = 10000
        ws = self.generate()
        self.assertEqual(ws["D2"].value, 0.004)
        self.assertEqual(ws["D6"].value, "=SUM(D2:D5)")

    def test_11_empty(self):
        self.data = envelope([])
        self.reject("空结果")

    def test_12_no_subtotals(self):
        self.spec["layout"]["totals_per_currency"] = False
        self.assertEqual(self.generate().max_row, 3)

    def test_13_example_and_gap(self):
        self.spec = json.loads((ROOT / "SKILL.md").read_text(encoding="utf-8").split("```json")[1].split("```")[0])
        source = json.loads((ROOT / "references/validation.md").read_text(encoding="utf-8").split("```json")[1].split("```")[0])
        credit = source["page_data"][0]["records"][0]
        base = dict(id="b1", orgId="ORG1", institutionCode="ABC", institutionName="甲行",
                    currencyCode="CNY", detailSource="BILL", availableAmount=200000)
        folder = self.root / "work/data"
        folder.mkdir(parents=True)
        for name, records in [("credit", [credit, credit]),
                              ("balances", [base, dict(base, id="b2", detailSource="FINANCE", institutionType=0,
                                                      availableAmount=80000),
                                            dict(base, id="b3", currencyCode="USD", availableAmount=30000)])]:
            (folder / (name + ".json")).write_text(json.dumps(envelope(records)), encoding="utf-8")
        self.out = self.root / self.spec["output"]
        ws = self.generate()
        self.assertEqual([c.value for c in ws[2][3:]], [100, 60, 35, 28])
        self.assertEqual(ws["G4"].value, 3)
        self.assertIsNone(ws["D4"].value)
        self.assertIn("数据缺口", ws["D4"].comment.text)
        ws["D4"] = 0
        self.invalid(ws, "缺口")

    def test_bad_amount(self):
        for raw in [None, "NaN", "", "Infinity", "abc", True]:
            with self.subTest(raw=raw):
                self.rows[0]["amount"] = raw
                self.reject("金额")

    def test_zero_and_decimal(self):
        self.data = envelope([row(value="0.10"), row(value="0.20"), self.rows[1]])
        self.rows[1]["amount"] = 0
        ws = self.generate()
        self.assertEqual(ws["D2"].value, 0.3)
        self.assertEqual(ws["D3"].value, 0)
        ws["D3"] = None
        self.invalid(ws, "应为数值")

    def test_homonyms(self):
        self.rows[1]["name"] = "甲行"
        ws = self.generate()
        self.assertNotEqual(ws["B2"].value, ws["B3"].value)
        ws["B3"] = ws["B2"].value
        self.invalid(ws, "重复")

    def test_wrong_total_currency(self):
        self.rows[1]["currency"] = "USD"
        ws = self.generate()
        ws["C3"] = "USD"
        self.invalid(ws, "总计")

    def test_out_of_scope(self):
        self.rows[1]["orgId"] = "ORG2"
        self.reject("组织越界")
        self.spec["scope"]["contain"] = True
        self.reject("下级设置")
        self.data["scope"]["contain"] = True
        self.reject("resolved_org_ids")
        self.spec["resolved_org_ids"] = ["ORG1", "ORG2"]
        self.generate()

    def test_time_and_snapshot(self):
        self.data["report_date"] = "2026-12-14"
        self.reject("报告日")
        self.spec["report_date"] = "2026-12-14"
        self.reject("时点")
        self.src["time_basis"] = "snapshot"
        self.reject("快照")
        self.data.update(snapshot_date="2026-12-14", snapshot_ref="offline-snapshot")
        self.generate()

    def test_period(self):
        self.src.update(time_basis="period", period=["2026-11-01","2026-11-30"])
        self.reject("期间")
        self.data["period"] = self.src["period"]
        self.generate()

    def test_no_legacy_evidence(self):
        self.data = {"total": 2, "records": self.rows}
        self.reject("scope")

    def test_page_integrity(self):
        self.data.update(size=1, pages=2)
        self.reject("缺页")
        self.data["page_data"] = [dict(current=1, records=[r]) for r in self.rows]
        self.reject("分页序号")
        self.data["page_data"][1]["current"] = 2
        self.generate()

    def test_filtered_parent_pages(self):
        self.src.update(total_kind="parents", filtered_parents=True)
        self.data.update(total=3, size=1, pages=3, page_data=[
            dict(current=1, records=[row(parentKey="p")]), dict(current=2, records=[]),
            dict(current=3, records=[row(parentKey="p")])])
        self.reject("主体键")
        self.data["page_data"][2]["records"][0]["parentKey"] = "q"
        self.assertEqual(self.generate()["D2"].value, 200)

    def test_duplicate_rows(self):
        self.src["row_key"] = ["type", "id"]
        self.rows[1]["id"] = "A"
        self.reject("明细键")
        del self.src["row_key"]
        self.src["dedup_key"] = "id"
        self.reject("冲突")

    def test_unexpected_footer(self):
        self.template(total=False, footer=True)
        self.reject("数据边界")
        self.spec["layout"]["data_end_row"] = 3
        self.assertEqual(self.generate()["B4"].value, "签字")

    def test_no_overwrite_on_error(self):
        self.template()
        self.generate()
        before = self.out.read_bytes()
        self.rows[0]["amount"] = "99999999999999999.99"
        self.write()
        with self.assertRaisesRegex(ValueError, "金额"):
            build(self.path)
        self.assertEqual(before, self.out.read_bytes())

    def test_total_currency_guard(self):
        self.template()
        original = self.root / "template.xlsx"
        wb = load_workbook(original)
        wb.active["C4"] = "USD"
        wb.save(original)
        self.reject("总计币种")
        self.template()
        ws = self.generate()
        self.assertEqual(ws["D4"].number_format, "#,##0.00")
        ws["C4"] = "USD"
        self.invalid(ws, "总计币种")

    def test_header_change(self):
        self.template()
        ws = self.generate()
        ws["D1"] = "其他金额"
        self.invalid(ws, "表头")

    def test_query_context_change(self):
        self.generate()
        self.data["fetched_at"] = "2026-12-15T16:30:00+08:00"
        self.write()
        with self.assertRaisesRegex(ValueError, "时点"):
            verify(self.path)

    def test_missing_currency(self):
        self.rows[0]["currency"] = ""
        self.reject("币种缺失")

    def test_plain_numeric_total(self):
        self.template()
        original = self.root / "template.xlsx"
        wb = load_workbook(original)
        wb.active["D4"] = 99
        wb.save(original)
        ws = self.generate()
        self.assertEqual(ws["D4"].value, 300)
        ws["D4"] = 200
        self.invalid(ws, "总计")

    def test_equal_subtotals_swapped(self):
        self.rows[1].update(currency="USD", amount=100)
        ws = self.generate()
        ws["C3"], ws["C5"] = ws["C5"].value, ws["C3"].value
        self.invalid(ws, "总计")

    def test_no_overwriting_formula(self):
        self.template()
        f = self.root / "template.xlsx"
        wb = load_workbook(f)
        wb.active["D2"] = "=1+2"
        wb.save(f)
        self.reject("禁止覆盖")

    def test_month_end_beijing(self):
        self.data["fetched_at"] = "2026-12-14T16:01:00Z"
        self.generate()

    def test_source_changed_after_build(self):
        self.generate()
        self.rows[0]["amount"] = 101
        self.write()
        with self.assertRaisesRegex(ValueError, "原币金额"):
            verify(self.path)


if __name__ == "__main__":
    unittest.main()
