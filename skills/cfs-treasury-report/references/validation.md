# 快路径取数与校验契约

v1 与 v2 共用本页的来源文件、范围、时点和分页规则。v2 的分组、指标、去重与固定模板配置见 [v2 配置引擎](engine-v2.md)。保留原始响应及请求参数，取数时记录实际值，不能从预期报表反填。下面是 SKILL.md 示例中单个授信源 work/data/credit.json 的结构。各源使用相同外层结构，records 保留本源字段。旧版裸数组或平铺 records 缺少校验证据，须从原始查询记录重新组装。

```json
{
  "scope": {"org_ids": ["ORG1"], "contain": false},
  "report_date": "2026-12-15",
  "fetched_at": "2026-12-15T15:30:00+08:00",
  "total": 1,
  "size": 100,
  "pages": 1,
  "page_data": [
    {"current": 1, "records": [
      {"orgId": "ORG1", "id": "C1", "financeBankCode": "ABC", "financeBankName": "甲行",
       "institutionType": 0, "currencyCode": "CNY", "amount": "1000000.00",
       "occupiedAmount": "600000.00", "availableAmount": "350000.00"}
    ]}
  ]
}
```

## 范围和时点

- spec.scope 是用户确认范围，各源 scope 是实际查询范围。org_ids 使用非空字符串 ID 列表，仅在用户明确要求全租户时用 ["*"]。contain 必填布尔值。限定组织时，每行须返回 orgId，其他角色字段可在 source.org_field 指定。含下级时把主数据核实的全部允许 ID（含所选根组织）写入 spec.resolved_org_ids。
- report_date 用 YYYY-MM-DD，各源须与请求一致。fetched_at 是真实读取时间，带时区。source.time_basis 默认 current，按北京时间核对取数日与报告日。当天取数只能称为取数时点余额。历史余额仅能用真实快照，设置 time_basis 为 snapshot，并在源文件提供 snapshot_date 和非空 snapshot_ref（可回溯快照凭证）。当前 MCP 余额不能自行改标为快照。
- 期间型应还、费用等用 time_basis 为 period，同时在 source 和数据文件写 period 数组，例如 ["2026-12-01","2026-12-31"]，分别来自确认参数和实际查询。禁止用于替代余额快照。核实时间字段含义、过滤条件和时区。脚本只核对提供的元数据和行，无法证明上游凭证真实有效。

## 分页和粒度

- 只取同一查询、同一 size 的完整页，按 current 从 1 连续编排，保留各页返回的 total、size、pages（若有）。调整 size 后从头取。缺页、重复页码、数量不符、全空均停止。空结果需核查权限和筛选条件，不能用全零表替代。
- source.total_kind 默认 rows，逐页核对明细数。待还使用 parents，每条明细携带 parentKey（可按 source.parent_key 指定字段）。同页可有一个主体的多笔计划，禁止主体跨页重复。确有主体筛选后展开为空时设置 source.filtered_parents 为 true，保留空页，按页数和主体容量上限校验。此时无法从返回行反证被过滤的主体数，交付时披露。
- source.row_key 是明细唯一键字段数组，如 ["detailSource","id"]，有可靠主键时配置，用于发现跨页重复。v1 的 source.dedup_key 是单字段业务去重键，同键重复只能在机构、币种和对应金额一致时去重。一个源只能表达一种粒度。每个输出指标仅映射一次。保留原始金额字符串或 JSON 十进制数，禁止浮点预处理。
- 缺失字段、空金额、未知币种、无机构标识均阻断。多源中某组完全没有该指标来源行时，单元格留空加批注并输出 GAP，汇总仅覆盖有来源的记录。若缺口使总计没有业务意义，停止交付。真实 0 仍写数值。分币种对账覆盖全部行和指标。金额用 Decimal 计算，按 layout.unit_divisor 为 1、10000 或 100000000 换算后存入工作簿，精度往返有损即停止。

## v1 单币种模板

- 指定 template_file、sheet_name（默认首表）、data_start_row、first_col（默认第 2 列）。机构、币种和指标列必须连续且顺序一致。先核对标题区日期、范围、单位与表头，快路径不修改标题区。需要替换占位符时先处理模板副本。
- 总计币种列非空时须与选定币种代码一致，未填写时写入目标币种。总计以首列“总计”或 layout.totals_row 的原始行号定位。无总计行且有落款或其他区块时必须填 layout.data_end_row（含末行），只清理指定明细区。标准 SUM 公式保留并随插行更新，其他公式、合并区冲突或复杂引用改走复杂模板流程。插行前另查图表、条件格式、打印区和合并标签。工作表必须保持可见。
- 快路径命令见 SKILL.md。成品自定义属性 CFSQueryContext 记录查询上下文摘要，防止误拿其他批次报表。该摘要不验证上游真实性。保留 spec 和源文件不变以便复核，任何非零退出都禁止交付。用 python -m unittest discover -s tests -v 在技能目录运行离线回归。
