# 配置式报表 v2

适用于按任意业务字段分组的金额表、到期矩阵、小计、加权平均、比率和固定坐标模板。命令与原版相同。保留 version 未填或 1 的旧配置，新增配置指定整数 2。每个 spec 输出一个工作簿，可以组合多个来源。输入是本地 JSON，实际查询仍由宿主完成。

## 从样例开始

复制 [spec.json](../assets/v2/spec.json) 和 [balances.json](../assets/v2/balances.json) 到独立工作目录。运行以下命令时以技能目录为起点，替换路径。不要把模拟值用于正式报表。

```bash
python scripts/build_report.py work/spec.json
python scripts/verify.py work/spec.json
```

样例中甲行 10 万美元按演示汇率 7 折为 70 万人民币，合计人民币 400 万元。到期季度合计为 270、130 万元。两季度分别有 3 份合同，跨列去重后共 4 份。加权利率原值为 0.03175。样例利率字段 3 代表 3%。控制总额必须换为独立取得的对照数，无对照数时移除 controls，禁止用生成结果反填。

## 必填配置与输入

- version、report_name、report_date、scope、output、sources、dimensions、measures 必填。路径相对 spec 所在目录。金额计算用十进制，原始行不经二进制浮点中转。输入、模板和配置在生成与核验之间须保持原样，改动后重新生成。
- 查询文件沿用 [取数与校验契约](validation.md) 的 scope、report_date、fetched_at、total、size、pages、page_data。先核对全量组织、时点、分页、row_key，再做本地过滤。不允许先丢掉越界行或筛选后再伪造 total。
- 每个 source 必须有唯一 id 和 file。按需指定 org_field、time_basis、period、total_kind、parent_key、filtered_parents、row_key。currency_field 默认 currencyCode，必须与该来源所用金额、权重同币种。合同币、提款币、折算币列不同应拆为不同 source，可引用同一文件。禁止将已折算列再次折算。
- 不同源字段名不一致时用 aliases 映射为共同字段，例如 `{"机构":"financeBankName"}`，键为新名，值为原字段。事先把机构、产品等映射到统一主数据，避免同名异码被合成一行。需要区分时把编码也列为维度。每个指标指定一个来源，按维度对齐，不做多源笛卡尔联接。
- filters 可置于 source（原始字段）、顶层（别名映射后）、measure（只影响该指标），层内和层间均为 AND。例如 `[{"field":"loanType","op":"in","value":["1","2"]},{"field":"availableAmount","op":"gt","type":"number","value":"0"}]`。eq、ne、in、not_in 支持 text（默认）、number、date。gt、ge、lt、le 仅支持数字和 ISO 日期。字段不存在、条件名错误、整体结果为空均停止。

## 维度和指标

dimensions 为有序数组，空数组只出各币种总计。每个维度有 name、field，transform 默认为 text，可取 year、quarter、month、date（源值 YYYY-MM-DD），或 map 搭配 values 对象把业务键映射为名称。示例 `{"name":"期限","field":"term","transform":"map","values":{"1":"短期","2":"中长期"}}`。pivot 可选一个同结构列维度。按维度字符串升序排版，按每个实际出现的列值展开所有指标，追加跨列合计。subtotals 使用非末级行维度名称数组，按维度前缀小计。

measures 数组各项包含唯一 name、source 和 aggregation。每个明细、小计和总计都直接基于原始事实重算。

| aggregation | 附加字段 | 口径 |
|---|---|---|
| sum | field | 同币种金额合计 |
| distinct_sum | field、key 字段数组 | 同键金额只算一次，键相同但原币、金额、行列维度冲突时停止。先选择合同级可归属的维度 |
| count | 无 | 匹配明细条数 |
| distinct_count | key 字段数组 | 在当前分组内算唯一键数量，合计重新去重，可跨季度重复出现 |
| weighted_avg | field、weight、rate_unit | Σ(利率×折算后本金) ÷ Σ折算后本金。percent 表示 3 为 3%，fraction 表示 0.03 为 3%。权重不能为负 |
| ratio | field、denominator | 分子金额之和 ÷ 分母金额之和，两项都按行折算。如利用率用占用额与授信额，先确保来源为协议粒度 |

金额按 layout.unit_divisor 取 1、10000 或 100000000。计数不缩放。比率用小数值保存到 12 位，按百分比展示。零分母、交叉格无对应记录时留空批注，缺字段或空金额停止。可用 layout.sheet_name 指定新表名称。

## 汇率与额外校验

currency 默认 `{"mode":"original"}`，按原币分块，不做跨币种总计。折算示例 `{"mode":"convert","target":"CNY","rate_date":"2026-12-15","rates":{"USD":"7.00"},"reference":"模拟汇率"}`。仅可用经确认的汇率，方向为每 1 原币兑换多少目标币。每行先折算再聚合，目标币本身汇率为 1。无来源说明、未来汇率日、缺率或非正数时停止。核实 reference 和币种代码，脚本不会联网寻找汇率。

validation 可设 no_gaps（不允许任何空缺）、min_groups（最低明细分组数，不计各小计行和列展开）、controls 数组。每项指定 currency、measure、expected 和可选非负 tolerance，检验该币种总计，金额按未除单位的元，比率按小数，默认容差 0。规则只会追加检查，不能关闭逐格核验。

## 固定单元格模板

加入下列顶层字段并移除 subtotals。所有输出通过 cell_mapping 指定，支持同一工作簿多个 sheet。示例片段沿用模拟数据。

```json
{
  "template_file": "客户模板.xlsx",
  "cell_mapping": [
    {"sheet":"概览","cell":"B5","currency":"CNY","measure":"融资余额"},
    {"sheet":"概览","cell":"D5","currency":"CNY","measure":"加权利率","dimensions":{"组织":"华东公司"}},
    {"sheet":"到期","cell":"C8","currency":"CNY","measure":"合同数","dimensions":{"机构":"甲行"},"pivot":"2027Q1"}
  ]
}
```

dimensions 可选择任意行维度子集，值用转换后的字符串，未指定的维度合并重算。pivot 不填时跨全部列计算。每格写 A1 格式的大写地址和报表币种，确认模板原有日期、单位、币种、标签和可写区域。允许空格、旧数值、合并区左上角，禁止覆盖文字、公式、超链接和重复目标。原有百分比格式须与指标一致。模板保留非映射内容，请先确保没有应该更新而未列入配置的旧数值。公式保留并由 Excel 打开时重算。脚本核对原有非映射值与公式文本，不评估任意 Excel 公式的结果。

## 验证边界

程序在相同的已校验事实和地址规则上，分别用 Decimal 聚合和分数独立重算，然后回读逐格比对。此过程无法确认字段映射、查询语义或汇率来源本身正确，须在取数前核对。临时输出校验通过后才替换目标。若需要多个动态列维度、跨源算式、复杂插行等能力，走复杂模板流程并独立核对。
