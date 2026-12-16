# Excel 模板解析、映射与填数

机构×币种连续明细用 v1。到期季度×机构、多层小计、加权指标、固定单元格用 [v2 配置引擎](engine-v2.md)。先按本页核对字段及模板边界。仅在两种配置均无法表达时另写聚合、渲染和独立校验代码，仍遵循 data-rules.md 与 standard-reports.md。

文件操作用 openpyxl（.xlsx/.xlsm）。复杂排版需求可结合宿主 xlsx 技能。

## 1 解析模板

```python
from openpyxl import load_workbook
wb = load_workbook(path)  # 不用 data_only，保留公式
for ws in wb.worksheets:
    print(ws.title, ws.dimensions, ws.merged_cells.ranges)
    for row in ws.iter_rows():
        for c in row:
            if c.value is not None:
                print(c.coordinate, repr(c.value), c.number_format)
```

识别并记录：
- **标题区**：报表名、报告日/期间占位、"单位：万元/元"标注、币种标注。
- **表头行**：可能多行表头/斜线表头；逐列记录字段名与所在列。
- **数据区类型**：
  - 明细型：一行一条记录，需动态插行；
  - 指标型：固定单元格填汇总值（如"授信总额 B5"）。
- **合计行/列**、**公式单元格**（value 以 `=` 开头）、**合并单元格**、签字/落款区。
- `.xls` 旧格式：先用 LibreOffice headless 转 `.xlsx`（`soffice --headless --convert-to xlsx`），转换可能损失格式，转换后向用户确认；无 LibreOffice 时说明限制。

## 2 字段映射清单

取数前产出并向用户展示（口径有歧义的项必须先确认）：

| 模板位置 | 模板字段 | 数据域/工具 | MCP 字段 | 加工方式 | 备注 |
|---|---|---|---|---|---|
| Sheet1!B5 | 授信总额 | query_credit_details | amount | 协议去重后求和÷10000 | 万元 |
| Sheet1!D 列 | 到期日 | query_financing_balances | endDate | 直取 | 票证用 loanEndDate |
| Sheet2!C8 | 账户余额 | — | — | **缺口** | MCP 无账户数据 |

加工方式只允许：直取、筛选、去重汇总、重算（比率/加权）、折算。映射不上的记缺口，不臆造来源。

## 3 填数

- **在模板副本上操作**，原件不动。输出文件名：`<报表名>_<报告日>.xlsx`。
- 写值类型：金额以 Decimal 计算并写为数值，日期写 `datetime.date`，文本写 str；不要把数字写成字符串。
- 保留单元格原有 number_format/字体/边框/对齐；只改 value。
- **不覆盖公式单元格**。公式引用本次填数区时，openpyxl 不重算，Excel 打开会自动重算——交付说明中提示；用户要求"固化数值"时手动计算写值并去掉公式（先确认）。
- 明细型插行：
  1. 以模板数据行为样式样板，`ws.insert_rows(idx, n)` 插入所需行数；
  2. **openpyxl 插行不会自动平移公式引用、合并单元格和行高**——插行后手动检查并修正合计行公式范围、下方合并区坐标，逐列复制样板行样式（copy(cell._style)）；
  3. 行数多时优先建议用户接受"数据区重建"：保留标题/表头/合计样式，数据区按记录数重写。
- 报告日、期间、单位标注按确认参数填入标题区占位。

## 4 数据缺口标注

- 缺口单元格**留空**，加批注：

```python
from openpyxl.comments import Comment
ws["C8"].comment = Comment("数据缺口：MCP 无账户余额数据，需账户系统导出补充", "treasury-report")
```

- 交付时附缺口清单（回复中列出或单独 md）：缺哪些字段、建议的数据来源。不得用 0、"-" 或估算值冒充缺失数据。

## 5 校验

填完后重新 load 成品，逐项执行 data-rules.md 的强制校验：

```python
wb2 = load_workbook(out_path)
# 1) 合计=明细之和（用原始值重算，允许显示层舍入误差）
# 2) 明细行数 vs MCP total（还款工具 total=主体数）
# 3) 全部分组和指标 vs 原始记录
# 4) 比率单元格分子/分母重算
# 5) 缺口单元格为空且有批注
```

校验不过先修数再交付；校验过程不写入报表正文。

## 6 交付

- 成品保存到会话输出目录（outputs/），调用文件展示工具。
- 回复中简述：报表范围（组织/期间/币种/单位）、各数据域行数、缺口清单、需要用户注意的口径假设。
- Word 模板：数据口径与校验相同，文件操作走宿主 docx 技能（模板占位符替换/表格填充）。
