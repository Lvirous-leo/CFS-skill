# 跨技能编排契约（多域报表混合生成）

多个报表域技能（融资/票据/电汇结算等）被同一编排 agent 混合调用时的统一契约。新建域技能应复用本契约与 data-rules.md，不要另造格式。

## 职责划分

- **域技能**：模板区块 → 字段映射 → 本域 MCP 取数（读全分页）→ 口径处理 → 输出中间产物。对本区块口径与数值正确性负责。
- **编排 agent**：拆模板区块、按域分发、合并中间产物、一次性渲染最终文件（样式/合并单元格/公式/单位展示）、跨域合计校验、交付与缺口清单汇总。
- 一张模板只渲染一次；域技能不写最终文件，避免样式与合计互相覆盖。

## 中间产物（JSON，落盘到会话工作目录，不落 outputs）

每个域技能输出一个 `<domain>_block.json`：

```json
{
  "domain": "financing",
  "skill": "cfs-treasury-report",
  "asOf": "2026-12-10",
  "scope": {"orgIds": ["..."], "contain": true, "filters": "人读查询条件摘要"},
  "rows": [
    {"detailSource": "FINANCE", "id": "...", "orgId": "...", "orgName": "...",
     "currencyCode": "CNY", "institutionType": "0", "institutionName": "...",
     "amounts": {"availableAmount": "123.45"}, "dates": {"endDate": "2027-06-01"},
     "extra": {"fiContractType": 2, "loanUniqueId": "..."}}
  ],
  "aggregates": [
    {"block": "模板区块标识，如 Sheet1!B5 或 表2/贷款监测", "groupBy": ["currencyCode", "maturityQuarter", "institutionName"],
     "key": {"currencyCode": "CNY", "maturityQuarter": "2026年4季度", "institutionName": "中国银行"},
     "value": "1252677.00", "unit": "元", "measure": "availableAmount", "rule": "sum"}
  ],
  "mapping": [
    {"template": "模板位置/字段", "tool": "MCP 工具", "field": "MCP 字段", "process": "直取|筛选|去重汇总|重算|折算", "note": "口径说明"}
  ],
  "gaps": [
    {"template": "模板位置/字段", "reason": "缺什么、为何 MCP 覆盖不到", "suggestedSource": "建议数据来源"}
  ],
  "checks": {"rowCount": 886, "mcpTotal": 886, "pagesRead": 9, "selfVerified": true}
}
```

约定：
- **金额一律元、原币、字符串十进制**（避免浮点噪声）；折算列放 amounts 内并注明目标币种；单位换算只在编排渲染层做。
- 取数时按 [取数与校验契约](validation.md) 逐源记录范围、时点和分页，checks 中分源保留核对结果，失败不得标记 selfVerified。
- rows 是原子明细（含去重所需键），aggregates 是从 rows 重算的区块汇总；编排 agent 可用 rows 复核 aggregates。
- 去重、币种归属、比率重算等口径按 data-rules.md；各域技能不得自定义冲突口径。
- gaps 非空时编排 agent 必须在最终文件留空批注并附缺口清单。

## 域边界（分发依据）

| 模板内容 | 域技能 |
|---|---|
| 授信/保函/担保/融资余额/待还/成本/内部拆借、票据贴现与信用证**融资** | cfs-treasury-report（融资域） |
| 票据出票/背书/到期台账等**台账**类 | 票据域技能（待建） |
| 电汇/结算流水、账户余额 | 结算域技能（待建） |
| 融资经营**分析报告**（成文分析） | finance-analysis-report |

边界有歧义的区块（如"票据"既可能是融资也可能是台账），编排 agent 先向用户确认，不默认双查。