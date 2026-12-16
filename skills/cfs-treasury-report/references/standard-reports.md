# 标准一览表口径

公司标准融资报表菜单共 7 张一览表，是**所有客户融资类报表的基线逻辑**：客户表大部分只是样式和汇总方式不同，取数字段与口径应复用标准表。

## 客户模板 → 标准逻辑的套用方法

1. **按业务含义对应，不按表头措辞对应**。客户列"贷款余额/未偿本金/融资存量"都对应余额表的 availableAmount；"到期应付款/还款计划"对应待还表。先判断每个区块属于哪张标准表（可多张组合），再选字段。
2. **复用标准口径**：去重键、币种归属、期限算法、总额=本金+利息、利差适用行等一律照搬，不因客户表样式不同而另造算法。
3. **差异只在样式和汇总方式**，从原子明细行重算：
   - 分组维度变化（按组织/机构/品种/币种/期限档/月份汇总）→ 用标准表的原子行 + 分组键 group-by；分组键口径沿用标准表（如期限档用 financingTermShort/Long 或日历期限，机构名按 institutionType 翻译）。
   - 小计/总计层级变化 → 每层都从原子行算，逐级校验小计之和=总计；含下级组织的结果不再按组织树二次累加。
   - 列取舍/改名/排序 → 只影响展示层，不影响取数。
   - 单位/币种变化 → 按 data-rules.md 在展示层除算/折算。
4. **超出标准逻辑的部分**（如账户余额、历史时点数、内部拆借借出方明细）才记数据缺口。

| 报表 | 处理器 CODE | MCP 工具 |
|---|---|---|
| 融资余额一览表 | FINANCING_BALANCE_DETAIL_V2 | query_financing_balances |
| 融资待还一览表 | FINANCING_REPAYMENT_DETAIL_V2 | query_financing_repayments |
| 综合融资成本一览表 | FINANCING_COST_DETAIL_V2 | query_financing_costs |
| 授信一览表 | CREDIT_DETAIL_PROCESSOR | query_credit_details |
| 担保一览表 | GUARANTEE_CONTRACT_DETAIL_PROCESSOR | query_guarantee_contracts |
| 保函一览表 | LETTER_OF_GUARANTEE_DETAIL_PROCESSOR | query_guarantee_letters |
| 内部拆借一览表 | INTERNAL_BORROW_DETAIL_PROCESSOR | **无专用工具**，见下 |

## 融资余额一览表

- 期限(月) = (到期日−起始日)天数 ÷ 起始日**当月天数**；期限(年) = 天数 ÷ 起始日**当年天数**（日历口径，8 位小数 HALF_UP）。不是 ÷30 / ÷365。融资用 valueDate/endDate，票证用 loanStartDate/loanEndDate。
- 合同级合计由**完整父合同**在同权限/筛选范围下补数计算，不得只用当前页提款行求和；合同额按 loanUniqueId 去重。
- 金额字段的币种按前缀归属：`convertCurrency*`→convertCurrencyCode（折目标币）、`contract*`→contractCurrencyCode（合同币种）、`convertLoan*`→convertLoanCurrencyCode（折借款币）、其余→currencyCode（提款原币）。合计前先按此分组。
- 利率调整周期/重定价规则字典：`new_rate_adjustment_way`、`rate_adjustment_date_way`。
- 不支持子行直接合计（single）；不支持历史时点余额。

## 融资待还一览表

- 按提款/票证主体分页；parentKey = `detailSource:id`，parentNumber 为全局序号；固定排序，不支持自定义排序。
- 4 个总额列 = **同币种本金 + 利息**（空值按 0），折算后计算：
  - repayPlanAmountInterest = repayPlanAmount + repayPlanInterest
  - repayPlanRealityAmountTotal = repayPlanRealityAmount + repayPlanRealityInterest
  - convert 前缀两列同理用折算列相加。
- 折算汇率日默认当天；跨页汇总必须读全主体页（日期筛选可产生空页）。

## 综合融资成本一览表

- 基准利差三列（benchmarkRateSpread/benchmarkInterest/benchmarkInterestDifference）只对**借款类型 ∈ {1,2,8,19} 且计息方式非"不计息"**的提款行计算；其余行保持空值，不要填 0。
- 利差统计日 = 请求 endDate，缺省当天。
- benchmarkInterestDifference = 该提款行**原币利息 interest** − benchmarkInterest；合同汇总金额与折算金额不参与。
- 汇总模式按 4 个币种字段分组：currencyCode、contractCurrencyCode、convertLoanCurrencyCode、convertCurrencyCode。
- 导出按合同分组时后端用 exportContractKey（来源:父合同键）；MCP 侧用 detailSource + loanUniqueId/fiContractId 等价处理。

## 授信一览表

- 机构名称按 institutionType 翻译：0 银行→bank 字典；1 交易对手→交易对手名称；2 内部组织→组织名称。financeBankCode 在后两类存的是对手/组织 ID。
- 增信方式字典 `credit_enhancement_way`、授信产品字典 `finance_loan_product`；两者可为逗号分隔多值，逐个翻译后逗号拼接。
- 协议金额去重、可用=总额−已用−受限等见 field-mapping.md / data-rules.md。

## 担保一览表

- **担保方式字典是 `guarantee_ways`**（与授信/保函的 credit_enhancement_way 不同），多值逗号拼接翻译。
- 担保期限名为空时补 `guaranteeTime + "天"`。
- 折算时币种列改写为目标币种；角色展开去重见 data-rules.md。

## 保函一览表

- convertibleAmount / convertibleMarginAmount = 原币金额 × 汇率折算到**租户本位币**（缺省 CNY），不是任意报告币种。
- **汇率陷阱**：正向汇率取不到时取反向倒数；仍取不到时按 1 处理（等于未折算）。使用 convert 列前抽查外币行是否真实折算，未折算的行不得与本位币混加，记缺口或向用户要汇率。
- isPledgeable：1→"是"，其余→"否"。
- 固定排序 gl.id + fee.id（费用展开行）；保函金额/保证金汇总按保函 id 去重。
- 增信方式 `credit_enhancement_way`、品种 `finance_loan_product`，多值逗号拼接。

## 内部拆借一览表

- **MCP 无专用工具**。后端有借出方视角字段（rsInstitutionType/rsLendFinanceBankCode/rsRecOrgId 等）和交易对手名称解析，MCP 拿不全。
- 近似覆盖：query_financing_balances / query_financing_repayments 用 `fiContractType=4`（往来）+ `recOrgId`（借出组织）筛选，可取借入方、金额、利率、日期等主体字段。
- 借出机构展示规则：institutionType 0 银行保留网点；1 交易对手、2 内部组织显示对手/组织名称并**清空机构网点**。MCP 结果中交易对手名称缺失时记缺口。
- 客户模板就是内部拆借一览表时，先向用户说明覆盖差异，能填的填，缺的留空批注。
