# 字段映射与口径参考（司库 CFS MCP 工具指南）

服务器名：`CFS 业务工具`。通过宿主 MCP 目录调用（tool_get 取 schema → tool_call 执行）。6 个明细查询 + 4 个主数据检索。

## 通用约定

- 分页：`current`（从 1 起）+ `size`；返回 `total/pages`。**必须读全所有页**再汇总，行数与 total 核对。
- 筛选：`filters: [{code, condition, value}]`，value 一律字符串。**各工具操作符集不同**，以工具 schema 为准：
  - 授信/保函/担保：`equ/in/like/geq/leq/gtr/lss`
  - 还款：`ge/le/eq/in`
  - 成本：`eq/ne/in/notin/ge/gt/le/lt/like`
  - 余额：`in/notin/ge/le`
- `contain=true` 与 orgId 筛选搭配，表示包含下级组织。
- 金额均为**原币、元（基本单位）**；`convert*` 列为系统预折算列（折目标币/折借款币/折本币），用前确认目标币种。
- 日期格式 `yyyy-MM-dd`。
- 组织、机构、品种必须先用主数据检索核实 ID/编码；有歧义先问用户，查不到说明原因，不得省略条件重查。

## 主数据检索（4 个）

| 工具 | 用途 | 要点 |
|---|---|---|
| search_organizations | 组织名称/编码/标签/分类 → 组织 ID | name 与 code 同传按 OR；返回 id/parentId/category（0 虚拟组织或事业部、1 公司、2 部门、3 门店网点）。报表主体一般取 category=1 |
| search_financial_institutions | 金融机构名称/编码 | 返回 code/name/abbrName/status（0 已注销、1 正常、2 疑似注销）。**简称须核对与业务记录存储名称一致**再用于筛选 |
| search_system_dict | 系统字典 | categoryName 如 `bank`（银行）、`currency`（币种）、`org_structure`；dictKey/dictValue 同传按 OR |
| search_business_dict | 租户业务字典 | categoryName 如 `finance_loan_product`（融资品种）、`credit_enhancement_way`（增信方式）、`guarantee_ways`（担保方式）、`ticket_type_code_report`（票据报表品种） |

## 明细查询（6 个）

### query_credit_details 授信协议及额度

- 粒度：协议 × 产品 × 币种。**协议金额可能随产品/机构重复，amount 不能逐行累加**；协议级汇总先按协议（contractCode/id）去重。
- 协议级字段：amount/occupiedAmount/availableAmount（可用=总额−已用−受限）、openAmount/availableOpenAmount（敞口）、restrictedAmount（受限）。
- 产品级字段：product* 系列，按 productCurrencyCode 自身币种，勿与协议级混加。
- 关键筛选：orgId（被授信人）+contain、creditType（NBSX 内部/ZHSX 综合/ZXSX 专项）、creditProtocolType（FRAME 框架/SUB 子协议/SINGLE 单体）、bizType（1 授信/2 批文）、currencyCode、effectiveDate/endDate（geq/leq）、financeBankCode（bank 字典）、creditProductCode（finance_loan_product 字典）。

### query_guarantee_letters 保函及保证金

- 粒度：保函 × 费用。**费用可使一份保函展开多行**（feeType/feeAmount/feeCurrencyCode）；汇总保函金额/保证金按保函 id 去重。
- letterType（开立/收到）仅是返回列，不能作筛选条件。
- 关键列：amount、marginAmount/marginRate（保证金）、occupyCreditAmount（占用授信敞口）、convertibleAmount（折本币，汇率陷阱见 standard-reports.md）、startDate/endDate/signDate。
- 关键筛选：orgId（申请人/委托人）+contain、guaranteeLetterType（finance_loan_product 字典键）、currencyCode、amount（equ/geq/leq/gtr/lss）、startStartDate/startEndDate（geq/leq）、creditEnhancementWays（like DY 抵押 / like ZY 质押）。

### query_guarantee_contracts 担保合同

- 粒度：**按担保角色展开**（担保人/被担保人视角），同一合同可能多行；汇总合同金额先去重。
- 关键列：amount（合同金额）、debtBalance（担保债务余额）、guaranteeAmount（担保总额度）、guaranteeRatio/equityGuaranteeRatio（比例）、counterGuarantee（反担保 1/0）。
- 关键筛选：guaranteeOrgId（担保人组织）/guaranteeDebtorId（被担保人组织）——**先确认角色属于组织**；guaranteeDebtorId1 是被担保人标签；guaranteePeopleName（债权人）收名称文本；startDate/endDate（geq/leq）。

### query_financing_repayments 融资待还及实还

- 粒度：**按主体（提款/票证）分页，total 是主体数不是明细行数**；一个主体展开多条还款计划。按应还日期筛选后**可出现空页，跨页汇总必须读完全部主体页**。
- 关键列：repayPlanDate/repayPlanAmount/repayPlanInterest/repayPlanAmountInterest（应还）、repayPlanRealityDate/Amount/Interest/AmountTotal（实还）、availableAmount（未还本金）、availableInterest（未还利息）、overduePrincipal/overdueInterest（逾期）、convert*（折借款币）。总额列=本金+利息，见 standard-reports.md。
- fiContractType 筛选值：1 直融、2 间融合同、3 保理、4 往来、8 授信提款、19 反向保理、10000 票据、30000 信用证；**返回列票据为 60、信用证为 61**。
- 关键筛选：orgId（借入）+contain、recOrgId（借出，传此条件仅查融资来源）、planStartDate/planEndDate（ge/le）、repayStatus（eq 1 含已完成计划，省略只查未还/进行中）、businessStatus（DRAWN/SETTLED/TERMINATED）。

### query_financing_balances 融资余额

- 粒度：提款/票据/信用证明细行，按 `detailSource`（FINANCE/BILL/LC）+ `id` 唯一识别。
- **availableAmount 是当前未还本金；历史时点余额需快照，不能用当前数据倒推**——模板要历史时点数时记缺口。
- **合同金额按 loanUniqueId 去重、按币种统计**（contract* 列在同一合同的多笔提款上重复）。
- 关键列：amount/availableAmount/repaymentAmount（提款级）、contractAmount/contractAvailableAmount（合同级）、convertCurrency*（折目标币）、convertLoan*（折借款币）、loanContractRate（执行利率%）、borrowDurationType（1 短期≤1年/2 中长期）、valueDate/endDate（票证看 loanStartDate/loanEndDate）。
- 关键筛选：fiContractType（in/notin）、creditProductCode（融资用 finance_loan_product；票据用 ticket_type_code_report；信用证 myrz_gnxyzkl 国内开证/myrz_gjxyzkl 国际开证/myrz_ckdy 出口押汇/myrz_jkdy 进口押汇，且限定 fiContractType=30000）、businessStatus（须限定融资类型）、valueDateFrom/To、endDateFrom/To（ge/le）、financingTermShort（0 <1年/1 1-3年/3 ≥3年）、financingTermLong（0/2/5 按 5 年分档）。
- 顶层 startDate/endDate 为业务存续期，成对填写。

### query_financing_costs 融资成本

- 粒度：明细行，区分提款利息、提款费用、合同级费用（detailSource）。
- 顶层 startDate/endDate 为存续区间；**endDate 同时是利差统计日**。
- 关键列：interest/repaymentInterest/availableInterest（利息）、contractFee（合同费用）、convertWithdrawFee（提款费用）、loanContractRate/baseRate、benchmarkRateSpread/benchmarkInterest/benchmarkInterestDifference（较基准利率利差/测算利息/利息差，适用行限制见 standard-reports.md）。
- 关键筛选：fiContractType、creditProductCode（贴现 pjtx、出口押汇 myrz_ckdy、进口押汇 myrz_jkdy）、valueDate/endDate（ge/le 闭区间）、loanContractRate（比较前**先核实存储单位是百分数还是小数**）、institutionCode/institutionName（名称完整 eq、包含 like）、businessStatus。
- 支持 sortBy/direction（ASC/DESC）。

## 机构名称翻译

- 授信：institutionType 0 银行→bank 字典；1 交易对手→对手名称；2 内部组织→组织名称。financeBankCode 在后两类存对手/组织 ID。
- 余额：institutionName 直接返回；票证行可能缺 institutionType，按银行编码白名单（spec 的 `bank_codes`）归为银行(0)。
- 字典：bank/currency 走 search_system_dict；finance_loan_product/credit_enhancement_way/guarantee_ways 走 search_business_dict。多值逗号分隔逐个翻译。

## 数据域 → 模板常见栏目速查

| 模板栏目 | 工具 | 注意 |
|---|---|---|
| 授信总额/已用/可用/敞口 | query_credit_details | 协议去重；可用=总额−已用−受限 |
| 保函余额/保证金/占用授信 | query_guarantee_letters | 按 id 去重费用行 |
| 对外担保余额/担保比例 | query_guarantee_contracts | 角色展开去重 |
| 融资余额/未还本金/期限结构 | query_financing_balances | 合同额 loanUniqueId 去重 |
| 应还/实还/逾期计划 | query_financing_repayments | 读全主体页 |
| 利息/费用/加权成本/利差 | query_financing_costs | 加权重算，见 data-rules.md |
| 内部拆借 | balances/repayments fiContractType=4 + recOrgId 近似 | 无专用工具，借出方字段不全，见 standard-reports.md |
| 账户余额/流水/票据台账/预算 | **MCP 无对应工具** | 记入数据缺口清单 |

客户融资类报表一律以公司 7 张标准一览表（融资余额/待还/成本/授信/担保/保函/内部拆借）的逻辑为基线：先按业务含义把模板区块对应到标准表，复用其口径，差异只当作样式/汇总变化处理。见 [standard-reports.md](standard-reports.md)。合计、比率、异常量级处理见 [data-rules.md](data-rules.md)。