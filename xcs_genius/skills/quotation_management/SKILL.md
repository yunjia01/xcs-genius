---
name: quotation-management
description: |
  化学分子报价管理系统操作指南。提供SMILES查询、Excel批量导入、CDXML文件处理、
  文件浏览等常见工作流程的分步指导。当用户需要文件操作、批量数据处理或不确定
  如何表达需求时使用本技能。
allowed-tools: list_files, read_file, search_files, query_records, query_from_cdxml, insert_from_excel, insert_record, update_record, delete_records
version: 1.0
---

# 报价管理系统操作指南

## 📋 快速参考

本技能指导你完成以下任务：
- 🔍 浏览和查找文件（当提供context_link时）
- 📊 从Excel批量导入报价数据
- 🧪 从CDXML/MOL文件查询分子报价
- 🔎 SMILES精确查询和相似度检索
- ✏️ 更新和删除报价记录

## 🎯 核心工作流程

### 工作流1：浏览文件（需context_link）

**场景**：用户说"列出当前目录的文件"或"看看有哪些Excel文件"

**步骤**：
```python
# Step 1: 列出所有文件
list_files(context_path=<context_path>, pattern="*")

# Step 2: 过滤特定类型
list_files(context_path=<context_path>, pattern="*.xlsx")  # Excel文件
list_files(context_path=<context_path>, pattern="*.cdxml")  # 化学结构文件
list_files(context_path=<context_path>, pattern="*.csv")   # CSV文件
```

**提示给用户**：
```
📁 找到以下文件：
1. quotations.xlsx (25.3 KB)
2. molecules.cdxml (12.1 KB)
3. data.csv (8.5 KB)

💡 您可以：
- 导入Excel: "从quotations.xlsx导入数据"
- 查询CDXML: "查询molecules.cdxml中的分子"
- 预览文件: "读取data.csv的前10行"
```

### 工作流2：Excel批量导入

**场景**：用户说"从xxx.xlsx导入数据"或"批量导入Excel"

**步骤**：
```python
# Step 1: （可选）预览Excel内容
read_file(context_path=<context_path>, filename="quotations.xlsx", max_lines=5)

# Step 2: 执行导入（首次调用会检测重复）
insert_from_excel(
    table="quotation_records",
    file_path="quotations.xlsx",  # 如果有context_path，使用相对路径即可
    handle_duplicates=None  # 首次不指定，系统会返回预览
)

# Step 3: 根据系统反馈，用户确认后再次调用
# 如果有重复且用户选择跳过：
insert_from_excel(
    table="quotation_records",
    file_path="quotations.xlsx",
    handle_duplicates="skip"  # 跳过重复行
)

# 如果用户允许重复（同一分子的不同报价）：
insert_from_excel(
    table="quotation_records",
    file_path="quotations.xlsx",
    handle_duplicates="allow"  # 允许重复
)
```

**Excel格式要求**：
| 必填字段 | 别名（可用任一） | 示例 |
|---------|----------------|------|
| smiles | SMILES, 分子结构, 结构式 | CCO |
| requester | 需求方, 客户 | 客户A |
| applicant | 申请报价人, 申请人 | 张三 |
| quoter | 报价人 | 李四 |
| quotation_amount | 报价金额, 金额, 价格 | 5000 |
| is_deal | 是否成单, 成单, 成交 | 0（未成单）或1（已成单） |

**重要提示**：
- ⚠️ Excel第一行必须是字段名（支持中英文别名）
- ⚠️ SMILES字段会自动验证合法性
- ⚠️ 系统会自动检测重复SMILES（基于标准化后的结构）

### 工作流3：CDXML文件查询

**场景**：用户说"查询xxx.cdxml文件"或"这个MOL文件里的分子有报价吗"

**步骤**：
```python
# Step 1: （可选）确认文件存在
list_files(context_path=<context_path>, pattern="*.cdxml")

# Step 2: 直接查询（支持多种格式）
query_from_cdxml(
    cdxml_path="aspirin.cdxml",  # 相对路径（有context_path时）
    table="quotation_records",
    mode="exact",  # 或 "similarity" 进行相似度搜索
    limit=100  # 每个分子最多返回100条
)

# 支持的文件格式：
# - .cdxml (ChemDraw XML)
# - .cdx (ChemDraw Binary)
# - .mol (MDL Molfile) ⭐ 推荐
# - .sdf (Structure Data File) ⭐ 推荐
```

**工作原理**：
1. 系统自动从文件提取SMILES
2. 对每个SMILES执行相似度检索（默认阈值0.2）
3. 返回XCurve可视化结果（包含分子结构图）

**相对路径 vs 绝对路径**：
```python
# 有context_path时，推荐相对路径
query_from_cdxml("aspirin.cdxml")
# → 自动拼接为 <context_path>/aspirin.cdxml

# 也支持绝对路径
query_from_cdxml("/opt/data/molecules/aspirin.cdxml")
```

### 工作流4：SMILES精确查询

**场景**：用户提供具体SMILES字符串

**步骤**：
```python
# 精确匹配（相似度1.0）
query_records(
    table="quotation_records",
    conditions={"smiles": "CCO"},
    limit=10
)

# 相似度搜索（阈值0.2，系统自动处理）
# 提示：如果精确匹配找不到，系统会自动尝试相似度搜索
```

**SMILES查询自动优化**：
系统在查询SMILES时会自动：
1. 标准化SMILES（去除立体化学等差异）
2. 首先尝试精确匹配（相似度=1.0）
3. 如未找到，自动执行相似度搜索（阈值0.2）
4. 返回按相似度降序排列的结果

**查询结果说明**：
- ⭐ 表示精确匹配（相似度1.0）
- 相似度列显示与查询分子的相似程度（0.0-1.0）
- SMILES可视化图：Small尺寸（表内），Large尺寸（查询分子）

### 工作流5：文件内容预览

**场景**：用户说"看看这个文件内容"或"读取前几行"

**步骤**：
```python
# CSV/TXT文件
read_file(
    context_path=<context_path>,
    filename="data.csv",
    max_lines=10  # 限制行数，避免输出过长
)

# Excel文件（自动格式化为表格）
read_file(
    context_path=<context_path>,
    filename="quotations.xlsx",
    max_lines=5
)

# 化学结构文件（显示基本信息和提示）
read_file(
    context_path=<context_path>,
    filename="aspirin.cdxml"
)
# → 系统会显示文件信息，并提示使用query_from_cdxml查询
```

### 工作流6：搜索文件内容

**场景**：用户说"哪些文件包含xxx"或"搜索关键词"

**步骤**：
```python
search_files(
    context_path=<context_path>,
    search_term="catalyst",  # 搜索关键词（不区分大小写）
    file_pattern="*.txt"  # 可选：限制文件类型
)
```

## 🎨 用户表达 → 工具映射

### 常见问法识别

| 用户说 | 意图 | 调用工具 |
|--------|------|---------|
| "有哪些文件" | 浏览目录 | `list_files(pattern="*")` |
| "导入Excel" | 批量导入 | `insert_from_excel(...)` |
| "查询这个cdxml" | 结构文件查询 | `query_from_cdxml(...)` |
| "读取前10行" | 预览内容 | `read_file(max_lines=10)` |
| "搜索catalyst" | 全文搜索 | `search_files(search_term="catalyst")` |
| "查询CCO" | SMILES查询 | `query_records(conditions={"smiles": "CCO"})` |

### 字段别名映射

用户可能使用各种表达方式，系统会自动映射：

| 用户说 | 标准字段名 | 备注 |
|--------|-----------|------|
| 客户、需求方 | `requester` | 必填 |
| 申请人、申请报价人 | `applicant` | 必填 |
| 报价人 | `quoter` | 必填 |
| 金额、价格、报价 | `quotation_amount` | 必填，数值 |
| 成单、成交 | `is_deal` | 必填，0或1 |
| 流水号、编号 | `id` | 系统自动生成 |
| 分子结构、SMILES | `smiles` | 必填，会验证 |

## 💡 最佳实践

### 1. 使用相对路径（推荐）

当用户提供了`context_link`时：
```python
# ✅ 推荐：相对路径
query_from_cdxml("data/molecules.cdxml")
insert_from_excel(table="quotation_records", file_path="imports/batch1.xlsx")

# ❌ 不推荐：绝对路径（除非必要）
query_from_cdxml("/opt/nfs-share/project1/data/molecules.cdxml")
```

### 2. Excel导入的两阶段流程

**阶段1：预检（自动）**
```python
# 首次调用不指定handle_duplicates
insert_from_excel(table="quotation_records", file_path="data.xlsx")
# → 系统返回：检测到3条重复，是否继续？
```

**阶段2：确认执行**
```python
# 根据用户选择，再次调用并指定处理方式
insert_from_excel(
    table="quotation_records", 
    file_path="data.xlsx",
    handle_duplicates="skip"  # 或 "allow"
)
```

### 3. 文件查找策略

```python
# 先列出文件，再操作
list_files(pattern="*.xlsx")
# → 找到: quotations.xlsx, backup.xlsx

# 让用户确认后操作
insert_from_excel(table="quotation_records", file_path="quotations.xlsx")
```

### 4. SMILES查询优化

**系统自动优化**：
- 标准化输入SMILES
- 先精确匹配，后相似度搜索
- 相似度阈值固定为0.2（经过优化的默认值）

**用户不需要关心**：
- SMILES标准化过程
- 相似度算法细节
- 重复检测机制

## ⚠️ 常见问题处理

### Q1: "未提供context_link，无法使用文件工具"

**原因**：文件操作需要指定工作目录

**解决**：
1. 告知用户：需要在请求中提供`context_link`参数
2. 或使用绝对路径：`query_from_cdxml("/opt/data/file.cdxml")`

**回复示例**：
```
❌ 当前请求未提供context_link，无法列出文件。

💡 两种解决方案：
1. 前端配置context_link（推荐）
2. 直接提供完整文件路径，如：
   "查询/opt/data/aspirin.cdxml"
```

### Q2: "文件不存在"

**处理流程**：
```python
# Step 1: 列出可用文件
list_files(pattern="*.xlsx")

# Step 2: 提示用户
"未找到 'data.xlsx'，但找到以下文件：
1. quotations.xlsx
2. backup.xlsx
您是指其中哪个文件？"
```

### Q3: "Excel导入失败 - 字段不匹配"

**原因**：Excel列名无法识别

**解决**：
```
❌ Excel中的列名无法识别。

✅ 支持的列名：
- SMILES, smiles, 分子结构, 结构式
- 需求方, 客户
- 申请报价人, 申请人
- 报价人
- 报价金额, 金额, 价格
- 是否成单, 成单, 成交

💡 建议：
1. 检查Excel第一行是否为列名
2. 使用上述任一别名
3. 或预览文件查看实际列名：read_file("file.xlsx", max_lines=1)
```

### Q4: "CDXML文件无法解析"

**支持格式**：
- ✅ .mol (MDL Molfile) - 推荐
- ✅ .sdf (Structure Data File) - 推荐
- ⚠️ .cdxml (ChemDraw XML) - 部分支持
- ⚠️ .cdx (ChemDraw Binary) - 部分支持

**建议**：
```
💡 如果.cdxml解析失败，请：
1. 使用ChemDraw另存为.mol或.sdf格式
2. 或直接提供SMILES字符串进行查询
```

## 📊 输出格式说明

### SMILES查询结果

系统使用**XCurve可视化协议**输出：
- **查询分子**: Large尺寸的分子结构图
- **匹配记录表**: 
  - Row列：行号（⭐表示精确匹配）
  - smiles列：Small尺寸的分子结构图
  - Similarity列：相似度（0.0-1.0）
  - 其他列：报价详情

**示例输出**：
```
### 🧪 查询分子

[Large分子结构图：CCO]

### 📊 匹配记录 (2条)

| Row | id | smiles | Similarity | requester | quotation_amount | ... |
|-----|-----|--------|-----------|-----------|-----------------|-----|
| 1⭐ | 202601260002 | [Small结构图] | 1.000 | 客户A | ¥8,450.0 | ... |
| 2 | 202601270002 | [Small结构图] | 0.556 | 客户B | ¥8,720.0 | ... |
```

### 文件列表输出

```
📁 找到 3 个文件（目录: /opt/data/）:
1. experiment_data.csv (12.5 KB)
2. molecules.cdxml (8.2 KB)
3. quotations.xlsx (25.3 KB)
```

## 🚀 快速命令参考

```python
# 文件浏览
list_files(context_path=<path>, pattern="*.xlsx")

# 文件预览
read_file(context_path=<path>, filename="data.csv", max_lines=10)

# 文件搜索
search_files(context_path=<path>, search_term="关键词", file_pattern="*.txt")

# Excel导入
insert_from_excel(table="quotation_records", file_path="data.xlsx", handle_duplicates=None)

# CDXML查询
query_from_cdxml(cdxml_path="molecule.cdxml", table="quotation_records", limit=100)

# SMILES查询
query_records(table="quotation_records", conditions={"smiles": "CCO"}, limit=10)

# 更新记录
update_record(table="quotation_records", updates={字段: 值}, confirm=True, record_id="流水号")

# 删除记录
delete_records(table="quotation_records", conditions={字段: 值}, confirm=True)
```

## 📝 总结

### 核心能力
1. ✅ 文件系统操作（需context_link）
2. ✅ Excel批量导入（自动验证和去重）
3. ✅ CDXML/MOL文件查询（自动SMILES提取）
4. ✅ SMILES精确查询和相似度搜索
5. ✅ XCurve可视化输出（分子结构图）

### 使用原则
1. **相对路径优先**：有context_link时使用相对路径
2. **两阶段导入**：先预检后确认
3. **友好错误提示**：明确告知用户问题和解决方案
4. **自动化处理**：SMILES标准化、相似度搜索、重复检测

### 扩展性
- 易于添加新的文件格式支持
- 易于调整相似度阈值
- 易于扩展新的查询维度

---

**版本**: 1.0  
**更新日期**: 2026-02-06  
**维护**: React Database Team
