---
name: finance-analysis-report
description: 基于司库 MCP 查询结果分析融资经营情况并生成报告，涵盖融资资源、债务结构、融资成本、偿债能力、或有负债及后续行动。用户要求出具融资经营分析报告时使用，支持 Word .docx 模板。
---

# 融资经营分析报告

用户要求出具融资经营分析报告时，使用司库 MCP 查询结果进行分析和成稿。单项查询、明细筛选或简要数据解读由外部 AI 直接使用司库 MCP 处理。

## 参考文件

- `references/data-integrity.md` 说明 MCP 结果交接、数据校验和缺口处理。
- `references/metrics-and-formulas.md` 说明指标输入、公式和历史对比口径。
- `references/risk-and-actions.md` 说明风险阈值、流动性覆盖和行动证据要求。
- `references/report-schema.md` 定义管理决策摘要、专题分析、KPI 表、图表和 Top 10 展示。
- 用户提供 Word 模板或要求定制模板时，读取 `references/word-template-adaptation.md`。

## 执行步骤

1. 从用户需求和 MCP 查询上下文确定报告日、期间、主体范围、报告币种、单位和交付形式。核对这些要求与现有查询结果的范围及数据时点。用户提供 Word 模板时，先检查并映射模板。
2. 复用符合范围的 MCP 结果。根据报告指标识别缺少的输入，按 `references/data-integrity.md` 处理。需要补查时，由外部 AI 通过已授权的司库 MCP 查询，报告流程接收补查结果。
3. 校验数据并计算指标。按 `references/report-schema.md` 的文字分析要求，在各模块的分析说明中按 1.、2.、3. 编号组织分析主题，每项按“现状 → 分析 → 建议”展开。用交叉分析定位主要贡献项，按证据判断经营影响，并将建议对应到具体发现。报告保留理解结论所需的口径，省去校验过程、无数据指标和空章节。
4. 先按模板列出章节和关键分析项，逐项匹配已有数据、可推导结果及证据。保留所有适用且有数据支持的结构，再从正文省去无数据的指标、对比列和整节无数据的模块。生成标准 Markdown 报告时，从本技能目录运行 `python3 scripts/validate_report_structure.py /absolute/path/report.md --available-data --pretty`。
5. 交付前用模板和数据逐项复核章节与分析维度的覆盖，补齐已有数据能支持的遗漏项。核对图表、表格、文字及随附工作簿中的数值，检查现状、分析和建议能否逐项对应。有重大经营事项时，按报告规范复核管理决策摘要是否串联了相关债务、可用资金、方案成本与执行条件。
