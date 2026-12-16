---
name: cfs-treasury-report
description: Financing-domain report skill. Generate treasury report files from user-uploaded templates (Excel or screenshot) by querying CFS treasury MCP data (credit, balances, repayments, costs, guarantees, letters of guarantee), including bill discounting and LC financing; bill ledgers and wire-transfer/settlement flows belong to other domain skills. Maps customer templates onto the company's 7 standard report baselines, then aggregates, renders and independently verifies via spec-driven scripts. Use when the user uploads a report template or screenshot and asks to fill it with treasury data, 按表样生成报表, 融资机构余额分布, 授信/余额/待还一览表, or 司库报表填数. Can be orchestrated with other domain skills, outputting intermediate JSON only.
metadata:
  name_en: CFS Treasury Report Builder
  name_zh: 司库报表生成器
  description_en: Financing-domain report skill. Generate treasury report files from user-uploaded templates (Excel or screenshot) by querying CFS treasury MCP data (credit, balances, repayments, costs, guarantees, letters of guarantee), including bill discounting and LC financing; bill ledgers and wire-transfer/settlement flows belong to other domain skills. Maps customer templates onto the company's 7 standard report baselines, then aggregates, renders and independently verifies via spec-driven scripts. Can be orchestrated with other domain skills, outputting intermediate JSON only.
  description_zh: 融资域报表技能：用户上传表样（Excel 或截图）后，通过司库 CFS MCP 取数（授信/余额/待还/成本/担保/保函，含票据贴现与信用证融资），以公司 7 张标准一览表为口径基线，spec 驱动脚本聚合、渲染并独立校验，生成同表样报表文件。票据台账、电汇/结算流水属其他域技能。用于按表样生成报表、融资机构余额分布、授信/余额/待还一览表、司库报表填数等请求；可被编排 agent 混合调用，仅输出取数中间产物。
  argument-hint: Upload a report template (.xlsx) or screenshot, and specify report date / org scope
  argument-hint-en: Upload a report template (.xlsx) or screenshot, and specify report date / org scope
  argument-hint-zh: 上传表样（.xlsx）或截图，并说明报告日/组织范围
  user-invocable: true
---

# 司库报表生成器

用户上传表样 → 解析结构 → 对标标准报表映射字段 → MCP 取数 → 聚合 → 渲染同表样文件 → 独立校验交付。

## 边界

- 本技能是**融资域**取数与报表技能：授信、保函、担保、融资余额/待还/成本、内部拆借，含票据贴现与信用证**融资**（balances 的 BILL/LC 来源）。票据出票/背书/到期**台账**、电汇/结算流水属于其他域技能，不在本技能范围。
- 本技能产出**报表文件**（按表样填数/重建）。融资经营**分析报告**（成文分析、建议）用 `finance-analysis-report` 技能。
- 单项数据查询、明细筛选由 AI 直接用司库 MCP 处理，不必进入本流程。

## 混合调用模式

客户模板跨多个数据域时，由编排 agent 按区块分发到各域技能。本技能被编排调用（上下文含其他域技能结果、或调用方明确要求"只取数"）时：

- 只执行步骤 1–4（参数/解析/映射/取数）＋口径自检，**不运行 build_report.py 渲染、不交付**。
- 按 [references/orchestration-contract.md](references/orchestration-contract.md) 输出统一中间产物 `financing_block.json`：原子明细 rows + 区块汇总 aggregates + 映射 mapping + 缺口 gaps + 自检 checks，落盘到会话工作目录供编排 agent 合并渲染。
- 渲染、跨域合计校验和最终交付由编排 agent 负责；本技能仍对自己区块内的口径与数值正确性负责。

独立调用（用户直接要一份报表文件）时走完整 6 步流程。

## 流程清单

```
- [ ] 1 确认参数：报告日、组织范围（是否含下级）、币种、金额单位、交付格式
- [ ] 2 解析表样：xlsx 用 scripts/parse_template.py；截图用视觉识别，产出结构描述
- [ ] 3 对标标准报表写映射清单与 spec.json（schema 见下），歧义先向用户确认
- [ ] 4 MCP 取数：读全分页，每页立即落盘 work/data/
- [ ] 5 运行 scripts/build_report.py 生成文件
- [ ] 6 运行 scripts/verify.py 独立校验，通过后交付
```

## 步骤 2：解析表样

```bash
python scripts/parse_template.py 模板.xlsx > work/template_structure.json
```

输出 sheet 名、表头猜测、合并区、前 20 行 × 30 列预览、前 50 个公式及数字格式样例。回看原表确认数据起始行和边界。截图表样由 agent 直接识别列名、分组维度、合计行位置。依照 [模板工作流](references/template-workflow.md) 划清可写区域。固定单元格按下方 v2 路径处理。

## 步骤 3：映射与 spec.json

**映射以公司 7 张标准报表逻辑为基线**（[references/standard-reports.md](references/standard-reports.md)）：先把表样每个区块/字段按**业务含义**对应到最接近的标准一览表，直接复用其取数工具、字段口径和加工规则；客户表差异通常只在**样式和汇总方式**（分组维度、小计层级、列取舍、单位），从原子明细行按标准口径重算，不要因表头措辞不同另造口径。对应不上任何标准报表逻辑的字段才记入**数据缺口清单**，不臆造数据来源。映射清单先向用户展示确认歧义项，再取数。

**按表样选择配置**，两版共用 build_report.py 和 verify.py。

- 按机构和币种连续填表、动态插行、保留标准 SUM 公式，使用下方 v1。已有配置不必迁移。
- 按组织、机构、品种、期限分组，计算加权利率、比率、计数，生成季度交叉表、多层小计、带汇率折算的报表或向多张工作表的固定坐标填数，优先用 [v2 配置引擎](references/engine-v2.md)。指定整数 `version: 2`，参照 [完整示例](assets/v2/spec.json)。确认来源粒度、利率存储单位、汇率方向和日期。模拟数据和控制总额只用于试跑。
- 多动态列维度、复杂插行或跨源算式等无法表达时，按 [复杂模板流程](references/template-workflow.md) 单独处理。遵守相同业务口径，采用独立实现重算比对。

### v1 机构分布表

先阅读 [取数与校验契约](references/validation.md)。以下为机构分布表 spec.json 示例，报告日、组织、字段及机构编码须替换为实际请求和主数据。

```json
{
  "report_name": "融资机构余额分布",
  "report_date": "2026-12-15",
  "scope": {"org_ids": ["ORG1"], "contain": false},
  "output": "outputs/融资机构余额分布_20261215.xlsx",
  "template_file": null,
  "data_start_row": 7,
  "sources": [
    {
      "id": "credit",
      "file": "work/data/credit.json",
      "dedup_key": "id",
      "metrics": {"融资额度": "amount", "已用融资额度": "occupiedAmount", "可用融资额度": "availableAmount"},
      "group": {"type": "institutionType", "name": "financeBankName", "code": "financeBankCode", "currency": "currencyCode"}
    },
    {
      "id": "balances",
      "row_key": ["detailSource", "id"],
      "file": "work/data/balances.json",
      "metrics": {"借款余额": "availableAmount"},
      "group": {"type": "institutionType", "name": "institutionName", "code": "institutionCode", "currency": "currencyCode"},
      "bank_codes": ["ABC", "BOC", "ICBC", "BCM", "SPDB", "NBCB", "CZB", "JSCB", "CCABC", "ABBANK", "BOH", "AHXABK", "ADBC", "EXIMBC", "AIBANK", "CITIBANK"]
    }
  ],
  "columns": ["融资机构", "币种", "融资额度", "已用融资额度", "可用融资额度", "借款余额"],
  "layout": {
    "label": "融资机构余额分布",
    "currency_order": ["CNY", "USD", "CNH", "HKD", "JPY", "SEK", "GBP"],
    "name_order": [],
    "totals_per_currency": true,
    "unit_divisor": 10000
  },
  "notes": [["数据时点", "..."], ["口径", "..."]]
}
```

规则：
- `columns` 前两列固定为机构、币种；其余列名必须出现在某个 source 的 `metrics` 键中。
- `dedup_key`：授信按协议主键去重（产品展开行重复）；余额/待还逐行累加，不填 dedup_key。其余去重键见 data-rules.md。
- 分组按机构类型、名称、编码、币种。先统一主数据编码与全称。名称空时显示编码，同名时增加类型与编码。银行白名单仅用于补齐已核实的类型。
- 重建按币种分块，支持 name_order、currency_order 与 totals_per_currency。模板只允许一个目标币种，多币种输入必须设置 layout.currency_filter。
- v1 只处理可加金额，先按 [取数与校验契约](references/validation.md) 准备组织、时点、分页证据及模板边界。需要其他聚合方式时转 v2。禁止跳过范围、时点、分页或对账检查。

## 步骤 4：MCP 取数（关键纪律）

数据源为宿主提供的「CFS 业务工具」MCP（tool_get 取 schema → tool_call 执行）。

1. **先探量**：size=1 看 total，再选分页大小；columns 取齐指标、维度、筛选、组织校验、权重、分母、币种、去重和分页所需字段。
2. **读全分页**：对照 total/pages，逐页按 total 语义核对。待还表 total 是主体数，按日期筛选可出现空页，必须读完全部主体页。
3. **每页立即落盘**到 work/data/<source>_p<n>.json，再按 [取数与校验契约](references/validation.md) 组装为包含 page_data 的 <source>.json。不要依赖会话临时报文文件（可能被清理）。
4. **瞬时故障重试**：连接器可能交替报 MCP_CONNECTOR_OPERATION_UNAVAILABLE / 工具调用失败，等 5–20 秒原样重试，单页连续 3 次失败暂停并报告；大分页连续失败时降级 size=100 分段取。不要因失败省略筛选条件。需要用户手动重新授权时明确指出并打开设置页。
5. 组织/机构/品种名称先经 search_organizations / search_financial_institutions / search_system_dict / search_business_dict 核实为 ID/字典键。
6. 直连 MCP HTTP 端点会 401（鉴权由宿主注入），一律走宿主 MCP 工具。

字段口径与粒度陷阱见 [references/field-mapping.md](references/field-mapping.md)。

## 步骤 5–6：生成与校验

```bash
python scripts/build_report.py spec.json
python scripts/verify.py spec.json
```

build 先写临时文件，通过回读校验后才替换目标。verify 从原始文件独立重算全部分组和分币种总计，逐项回读核对。失败时禁止交付，包括目标位置先前存在的旧版。通过时仍须查看 GAP 清单、核实查询记录、表头日期和单位。v1 校验标准 SUM 范围及明细。v2 对全部输出指标、各层小计、控制总额及映射坐标独立重算，固定模板核对非映射公式原文。模板公式由 Excel 打开后重算。复杂模板、跨域中间产物同样执行 [取数与校验契约](references/validation.md) 和 data-rules.md 中适用的检查。

交付：文件存会话输出目录，文件名含报表名与报告日；调用文件展示工具；附口径说明（去重规则、异常值处理、数据缺口清单）。Word 模板数据口径相同，文件操作走宿主 docx 技能。

## 口径红线

- 库内金额为原币、元；按目标单位除算（unit_divisor），跨币种先折算再合计（无可靠汇率时不合并）。
- 授信协议金额不可逐行累加（产品/机构展开重复）；合同级金额按 loanUniqueId 去重。
- 测试环境异常量级记录按原值列示并在说明中标注，不擅自剔除；比率用分子/分母重算。
- **零值显示 0.00、金额默认两位小数**（模板另有格式约定时从模板）；写入未舍入的换算值，用数字格式展示精度，汇总校验用原值。
- 数据缺口（货币资金、利润表、无接口覆盖的台账等）留空＋批注，不填 0 冒充；交付附缺口清单。
- 完整口径基线见 [references/data-rules.md](references/data-rules.md)（跨技能共享，其他域技能引用同一份，不得另立冲突口径）。

## 参考文件

- [references/field-mapping.md](references/field-mapping.md)：10 个 MCP 工具指南、粒度陷阱、筛选操作符、机构翻译、模板栏目速查。
- [references/data-rules.md](references/data-rules.md)：金额单位、币种折算、去重、合计与比率、零值格式、强制校验（跨技能共享口径基线）。
- [references/standard-reports.md](references/standard-reports.md)：公司 7 张标准一览表的后端确认口径与客户表套用方法，是所有融资类报表的**基线逻辑**。
- [references/orchestration-contract.md](references/orchestration-contract.md)：多域混合调用的统一中间产物契约、域边界分发表、编排职责划分。
- [references/engine-v2.md](references/engine-v2.md)：通用分组、计算、矩阵、汇率、固定模板、附加控制规则。
- [references/template-workflow.md](references/template-workflow.md)：复杂表样的解析、映射、填数、缺口批注与校验操作（spec 兜底路径）。

## 依赖

Python 3.10+，openpyxl 3.1+。缺失时 `python -m pip install "openpyxl>=3.1"`；venv 损坏（pip 丢失/PEP 668）时在工作目录重建 venv。