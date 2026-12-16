"""Behavioral checks for the v2 report engine. Uses synthetic bundled data only."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_report import build
from verify import verify


class Engine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "spec.json"
        self.out = self.root / "test.xlsx"
        self.template = self.root / "template.xlsx"
        base = ROOT / "assets/v2"
        self.s = json.loads((base / "spec.json").read_text(encoding="utf-8"))
        self.s["output"] = self.out.name
        self.data = json.loads((base / "balances.json").read_text(encoding="utf-8"))
        self.rows = [r for p in self.data["page_data"] for r in p["records"]]
        redirect = contextlib.redirect_stdout(io.StringIO())
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def save(self):
        self.path.write_text(json.dumps(self.s), encoding="utf-8")
        (self.root / "balances.json").write_text(json.dumps(self.data), encoding="utf-8")

    def generate(self):
        self.save()
        build(self.path)
        verify(self.path)
        return load_workbook(self.out)

    def reject(self, error):
        self.save()
        with self.assertRaisesRegex(ValueError, error):
            build(self.path)
        self.assertFalse(self.out.exists())

    def corrupt(self, wb, error):
        wb.save(self.out)
        with self.assertRaisesRegex(ValueError, error):
            verify(self.path)

    def simple(self, *measures):
        self.s.update(validation={}, dimensions=[], subtotals=[])
        self.s.pop("pivot", None)
        if measures:
            self.s["measures"] = [dict(m, source="balances") for m in measures]

    def fixed(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "概览"
        ws["A1"] = "报表"
        ws["B5"] = 987
        ws["B6"] = "=B5*2"
        ws["D5"].number_format = "0.000%"
        ws.merge_cells("D5:E5")
        wb.create_sheet("到期")["B8"] = "甲行合同数"
        wb.save(self.template)
        snippet = (ROOT / "references/engine-v2.md").read_text(encoding="utf-8").split("```json")[1].split("```")[0]
        self.s.update(json.loads(snippet), template_file=self.template.name, subtotals=[])

    def test_documented_example(self):
        ws = self.generate().active
        self.assertEqual(tuple(c.value for c in ws[13][5:]), (270, 3, 0.027962962963, 130, 3, 0.039615384615, 400, 4, 0.03175))
        self.assertEqual(ws["L9"].value, 200)
        self.assertEqual(ws["N9"].value, 0.0385)
        self.assertEqual(ws["N7"].value, 0.038235294118)
        self.assertEqual(ws["N7"].number_format, "0.00%")

    def test_recompute_subtotal(self):
        wb = self.generate()
        wb.active["N9"] = 0.039
        self.corrupt(wb, "N9")

    def test_reject_pivot_header_change(self):
        wb = self.generate()
        wb.active["F3"] = "2027Q2"
        self.corrupt(wb, "表头")

    def test_reject_extra_row(self):
        wb = self.generate()
        wb.active.append(["CNY", "假数据"])
        self.corrupt(wb, "行列数量")

    def test_verify_independent_of_aggregation(self):
        import report_v2
        calculate = report_v2.calculate
        def faulty(*args):
            values = calculate(*args)
            for key in values:
                if key.measure == "融资余额" and key.pivot and key.dims[1] == "甲行":
                    values[key] += 1
            return values
        with patch.object(report_v2, "calculate", faulty):
            self.reject("重算")

    def test_original_currency(self):
        self.simple()
        self.s.pop("currency")
        ws = self.generate().active
        self.assertEqual([(ws.cell(i, 1).value, ws.cell(i, 3).value) for i in (5, 6)], [("CNY", 330), ("USD", 10)])

    def test_missing_fx(self):
        self.s["currency"]["rates"] = {}
        self.reject("缺少 USD")

    def test_invalid_fx(self):
        self.s["currency"]["rates"]["USD"] = 0
        self.reject("汇率")

    def test_future_fx(self):
        self.s["currency"]["rate_date"] = "2026-12-16"
        self.reject("汇率日")

    def test_negative_weight(self):
        self.rows[0]["availableAmount"] = "-10"
        self.reject("权重")

    def test_fraction_unit(self):
        self.simple(dict(name="利率", aggregation="weighted_avg", field="loanContractRate",
                         weight="availableAmount", rate_unit="fraction"))
        for r in self.rows:
            r["loanContractRate"] = "0.035"
        self.assertEqual(self.generate().active["C5"].value, 0.035)

    def test_ratio_after_conversion(self):
        self.simple(dict(name="占比", aggregation="ratio", field="availableAmount", denominator="quota"))
        for r in self.rows:
            r["quota"] = "1000000"
        self.assertEqual(self.generate().active["C5"].value, 0.333333333333)

    def test_zero_denominator_gap(self):
        self.simple(dict(name="笔数", aggregation="count"),
                    dict(name="占比", aggregation="ratio", field="availableAmount", denominator="quota"))
        for r in self.rows:
            r["quota"] = 0
        wb = self.generate()
        self.assertEqual(wb.active["C5"].value, 6)
        self.assertIsNone(wb.active["D5"].value)
        self.assertIn("数据缺口", wb.active["D5"].comment.text)
        wb.active["D5"] = 0
        self.corrupt(wb, "缺口")

    def test_distinct_sum(self):
        self.simple(dict(name="合同金额", aggregation="distinct_sum", field="quota", key=["loanUniqueId"]))
        for r in self.rows:
            r["quota"] = 10000
        self.assertEqual(self.generate().active["C5"].value, 10)

    def test_distinct_conflict(self):
        self.simple(dict(name="合同金额", aggregation="distinct_sum", field="availableAmount", key=["loanUniqueId"]))
        self.reject("冲突")

    def test_source_alias_and_measure_filters(self):
        self.simple(dict(name="笔数", aggregation="count", filters=[
            dict(field="本金", op="gt", type="number", value="100000")]))
        self.s["sources"][0].update(aliases={"本金": "availableAmount"}, filters=[
            dict(field="id", op="not_in", value=["1","5"])])
        self.assertEqual(self.generate().active["C5"].value, 2)

    def test_multi_source(self):
        self.simple()
        self.s["sources"].append(dict(id="other", file="balances.json", aliases={"贷款银行": "institutionName"}))
        self.s["measures"].append(dict(name="其他笔数", aggregation="count", source="other",
                                       filters=[dict(field="贷款银行",op="in",value=["甲行"])]))
        self.assertEqual(self.generate().active["F5"].value, 2)

    def test_filter_cannot_hide_scope_violation(self):
        self.rows[-1]["orgId"] = "Z"
        self.reject("组织越界")

    def test_map_and_month(self):
        self.s["validation"] = {}
        self.s["dimensions"][2].update(transform="map", values={"流贷":"经营","项目贷":"建设"})
        self.s["pivot"]["transform"] = "month"
        ws = self.generate().active
        self.assertEqual(ws["D5"].value, "经营")
        self.assertIn("2027-03", ws["F3"].value)

    def test_bad_filter(self):
        self.s["filters"][0]["op"] = "sql"
        self.reject("操作符")

    def test_control_failure(self):
        self.s["validation"]["controls"][0]["expected"] = 400
        self.reject("控制总额")

    def test_min_groups(self):
        self.s["validation"]["min_groups"] = 4
        self.reject("min_groups")

    def test_gap_policy(self):
        self.s["validation"]["controls"] = []
        self.rows[0]["endDate"] = "2027-06-30"
        self.reject("no_gaps")

    def test_fixed_template(self):
        self.fixed()
        wb = self.generate()
        self.assertEqual(wb["概览"]["B5"].value, 400)
        self.assertEqual(wb["概览"]["D5"].value, 0.0385)
        self.assertEqual(wb["概览"]["D5"].number_format, "0.000%")
        self.assertEqual(wb["概览"]["B6"].value, "=B5*2")
        self.assertEqual(wb["到期"]["C8"].value, 1)
        self.assertEqual(load_workbook(self.template)["概览"]["B5"].value, 987)
        wb["概览"]["B6"] = 800
        self.corrupt(wb, "非映射区")

    def test_duplicate_cell(self):
        self.fixed()
        self.s["cell_mapping"].append(self.s["cell_mapping"][0])
        self.reject("映射重复")

    def test_formula_guard(self):
        self.fixed()
        self.s["cell_mapping"][0]["cell"] = "B6"
        self.reject("公式")

    def test_merged_guard(self):
        self.fixed()
        self.s["cell_mapping"][0]["cell"] = "E5"
        self.reject("左上角")

    def test_wrong_currency(self):
        self.fixed()
        self.s["cell_mapping"][0]["currency"] = "USD"
        self.reject("币种")

    def test_extra_field_guard(self):
        self.s["subtotl"] = True
        self.reject("未知属性")

    def test_missing_version_guard(self):
        del self.s["version"]
        self.reject("version=2")

    def test_hidden_column_in_template(self):
        self.fixed()
        wb = load_workbook(self.template)
        wb.active.column_dimensions.group("B", "D", hidden=True)
        wb.save(self.template)
        self.reject("隐藏列")

    def test_hidden_row_tampering(self):
        wb = self.generate()
        wb.active.row_dimensions[9].hidden = True
        self.corrupt(wb, "隐藏行")

    def test_format_conflict(self):
        self.fixed()
        self.s["cell_mapping"][1]["measure"] = "融资余额"
        self.reject("百分比")

    def test_tampered_percentage(self):
        wb = self.generate()
        wb.active["N13"].number_format = "0.00"
        self.corrupt(wb, "数字格式")

    def test_changed_input_digest(self):
        self.generate()
        self.rows[-1]["id"] = "1000"
        self.save()
        with self.assertRaisesRegex(ValueError, "本次查询"):
            verify(self.path)


if __name__ == "__main__":
    unittest.main()
