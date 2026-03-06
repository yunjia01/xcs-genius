---
name: query-operations
description: |
  通用数据查询操作的完整指南。包括精确查询、模糊查询、范围查询、多条件组合、
  分页机制、查询结果处理等。与SMILES查询互补，覆盖所有非SMILES字段的查询场景。
allowed-tools: query_records
version: 1.0
---

# 数据查询操作指南

## 🎯 查询类型概览

### 查询工具选择

| 场景 | 推荐工具 | 说明 |
|------|---------|------|
| **SMILES分子结构查询** | `query_records_by_smiles` | 自动相似度搜索，参考 `smiles-operations` |
| **CDXML/MOL文件查询** | `query_from_cdxml` | 自动提取SMILES，参考 `quotation-management` |
| **其他字段查询** | `query_records` | 本 Skill 详细说明 ⭐ |

**⚠️ 重要区分**：
- SMILES 查询 → 使用 `query_records_by_smiles`（智能相似度搜索）
- 客户、金额、日期等字段 → 使用 `query_records`（本 Skill）

**⚡ 效率要求**（重要）：
- ✅ 查询完成后立即返回结果，不要继续推理
- ✅ 看到"查询完成"/"共X条记录"立即停止当前循环
- ❌ 不要思考"用户是否需要导出Excel"等后续操作
- ❌ 不要询问"是否需要查看更多信息"
- 💡 原则：让用户主动提出后续需求

---

## 📋 查询类型详解

### 类型1：精确匹配（最常用）

**场景**：查找完全匹配的记录

**语法**：`conditions={"field": "value"}`

**示例**：

```python
# 场景1：查询特定客户的记录
query_records(
    table="quotation_records",
    conditions={"requester": "ABC公司"},
    limit=10
)
# → 返回：requester = 'ABC公司' 的所有记录

# 场景2：查询特定流水号
query_records(
    table="quotation_records",
    conditions={"id": "202602240001"},
    limit=1
)
# → 返回：单条记录（流水号唯一）

# 场景3：查询已成单的记录
query_records(
    table="quotation_records",
    conditions={"is_deal": 1},
    limit=50
)
# → 返回：is_deal = 1 的记录
```

**字段别名支持**：

用户可以使用中文或英文任意表达：

```python
# 以下表达等价：
conditions={"requester": "ABC"}
conditions={"客户": "ABC"}
conditions={"需求方": "ABC"}

# 系统自动映射到标准字段名
```

---

### 类型2：模糊匹配（搜索）

**场景**：部分匹配、包含查询

**语法**：`conditions={"field__like": "%keyword%"}`

**通配符**：
- `%`：匹配任意长度的字符
- `_`：匹配单个字符

**示例**：

```python
# 场景1：搜索客户名称包含"科技"的记录
query_records(
    table="quotation_records",
    conditions={"requester__like": "%科技%"},
    limit=20
)
# → 返回："ABC科技"、"科技公司"、"北京科技有限公司" 等

# 场景2：搜索项目名称以"合成"开头
query_records(
    table="quotation_records",
    conditions={"project_name__like": "合成%"},
    limit=20
)
# → 返回："合成项目A"、"合成实验B" 等

# 场景3：搜索Compound ID包含特定模式
query_records(
    table="quotation_records",
    conditions={"compound_id__like": "XC%2024%"},
    limit=20
)
# → 返回："XC-2024-001"、"XC-2024-002" 等
```

**⚠️ 常见错误**：

```python
# ❌ 错误：忘记通配符 %
conditions={"requester__like": "科技"}
# → 只匹配完全等于"科技"的记录

# ✅ 正确：添加通配符
conditions={"requester__like": "%科技%"}
# → 匹配包含"科技"的所有记录
```

---

### 类型3：范围查询（数值/日期）

**场景**：金额范围、日期范围等

**操作符**：
- `__lt`：小于（less than）
- `__lte`：小于等于（less than or equal）
- `__gt`：大于（greater than）
- `__gte`：大于等于（greater than or equal）

**示例**：

```python
# 场景1：查询金额大于10000的记录
query_records(
    table="quotation_records",
    conditions={"quotation_amount__gt": 10000},
    limit=20
)
# → 返回：quotation_amount > 10000 的记录

# 场景2：查询金额在5000-10000之间
query_records(
    table="quotation_records",
    conditions={
        "quotation_amount__gte": 5000,
        "quotation_amount__lte": 10000
    },
    limit=30
)
# → 返回：5000 <= quotation_amount <= 10000

# 场景3：查询特定日期范围
query_records(
    table="quotation_records",
    conditions={
        "quotation_time__gte": "2024-01-01",
        "quotation_time__lt": "2024-02-01"
    },
    limit=50
)
# → 返回：2024年1月的记录
```

---

### 类型4：多条件组合（AND逻辑）

**场景**：同时满足多个条件

**语法**：多个键值对自动使用 AND 连接

**示例**：

```python
# 场景1：查询特定客户的已成单记录
query_records(
    table="quotation_records",
    conditions={
        "requester": "ABC公司",
        "is_deal": 1
    },
    limit=20
)
# → 返回：requester = 'ABC公司' AND is_deal = 1

# 场景2：查询特定日期范围内特定客户的记录
query_records(
    table="quotation_records",
    conditions={
        "requester": "ABC公司",
        "quotation_time__gte": "2024-01-01",
        "quotation_time__lt": "2024-02-01"
    },
    limit=30
)
# → 返回：ABC公司在2024年1月的记录

# 场景3：复杂组合查询
query_records(
    table="quotation_records",
    conditions={
        "requester__like": "%科技%",
        "quotation_amount__gte": 5000,
        "is_deal": 0
    },
    limit=20
)
# → 返回：客户名包含"科技"、金额≥5000、未成单的记录
```

---

### 类型5：不等于查询

**场景**：排除特定值

**语法**：`conditions={"field__ne": "value"}`

**示例**：

```python
# 场景1：查询非特定客户的记录
query_records(
    table="quotation_records",
    conditions={"requester__ne": "ABC公司"},
    limit=20
)
# → 返回：requester != 'ABC公司' 的记录

# 场景2：查询未成单的记录
query_records(
    table="quotation_records",
    conditions={"is_deal__ne": 1},
    limit=30
)
# → 返回：is_deal != 1（即 is_deal = 0 或其他值）
```

---

### 类型6：IN查询（多值匹配）

**场景**：匹配多个可能的值

**语法**：`conditions={"field__in": [value1, value2, ...]}`

**示例**：

```python
# 场景1：查询多个客户的记录
query_records(
    table="quotation_records",
    conditions={
        "requester__in": ["ABC公司", "DEF科技", "GHI集团"]
    },
    limit=50
)
# → 返回：requester IN ('ABC公司', 'DEF科技', 'GHI集团')

# 场景2：查询特定批次
query_records(
    table="quotation_records",
    conditions={
        "batch_id__in": ["Batch-001", "Batch-002", "Batch-003"]
    },
    limit=30
)
```

---

### 类型7：空值查询

**场景**：查找空值或非空值

**语法**：
- `conditions={"field__is_null": True}` - 查找空值
- `conditions={"field__is_not_null": True}` - 查找非空值

**示例**：

```python
# 场景1：查询没有填写项目名称的记录
query_records(
    table="quotation_records",
    conditions={"project_name__is_null": True},
    limit=20
)
# → 返回：project_name IS NULL 或 = 'N/A'

# 场景2：查询已填写合同编号的记录
query_records(
    table="quotation_records",
    conditions={"contract_number__is_not_null": True},
    limit=30
)
# → 返回：contract_number IS NOT NULL 且 != 'N/A'
```

---

## 📄 分页机制

### limit 参数说明

| limit 值 | 使用场景 | 说明 |
|---------|---------|------|
| `limit=10` | 默认值 | 快速预览、单个记录查询 |
| `limit=20-50` | 常规查询 | 一般数据浏览 |
| `limit=100` | 大批量查询 | 数据统计、批量操作 |
| `limit=None` | ⚠️ 谨慎使用 | 返回所有记录（可能很慢） |

### 分页策略

```python
# ✅ 推荐：默认使用 limit=10
query_records(
    table="quotation_records",
    conditions={"requester": "ABC公司"},
    limit=10  # 先返回前10条
)

# 如果用户需要更多：
# 用户："显示更多"
query_records(
    table="quotation_records",
    conditions={"requester": "ABC公司"},
    limit=50  # 增加到50条
)

# 如果记录很多（>100条）：
# 提示用户："找到 250 条记录，已显示前 100 条。
# 如需查看更多，请使用更精确的查询条件。"
```

### 结果数量提示模板

```python
# 查询结果处理逻辑

if 结果数 == 0:
    "❌ 未找到符合条件的记录
    
    条件：<显示查询条件>
    
    💡 建议：
    1. 检查条件是否正确
    2. 尝试使用模糊查询（__like）
    3. 放宽查询范围"

elif 结果数 <= limit:
    "✅ 找到 X 条记录：
    <显示结果表格>"

else:  # 结果数 > limit
    "✅ 找到 X 条记录，已显示前 {limit} 条
    
    <显示结果表格>
    
    💡 如需查看更多记录：
    - 说明'显示更多'可增加显示数量
    - 或使用更精确的查询条件"
```

---

## 🎨 用户表达 → 查询条件映射

| 用户说的话 | 识别为 | 查询条件 |
|-----------|--------|---------|
| "查询ABC公司的记录" | 精确匹配 | `{"requester": "ABC公司"}` |
| "搜索客户名包含'科技'的" | 模糊匹配 | `{"requester__like": "%科技%"}` |
| "查金额大于10000的" | 范围查询 | `{"quotation_amount__gt": 10000}` |
| "查5000到10000之间的报价" | 范围组合 | `{"quotation_amount__gte": 5000, "quotation_amount__lte": 10000}` |
| "查ABC公司已成单的记录" | 多条件 | `{"requester": "ABC公司", "is_deal": 1}` |
| "查未成单的记录" | 精确匹配 | `{"is_deal": 0}` |
| "查流水号202602240001" | 精确匹配 | `{"id": "202602240001"}` |
| "查项目名为空的记录" | 空值查询 | `{"project_name__is_null": True}` |
| "查ABC或DEF的记录" | IN查询 | `{"requester__in": ["ABC", "DEF"]}` |

---

## 💡 最佳实践

### 1. 精确查询优先

```python
# ✅ 推荐：先尝试精确匹配
query_records(
    table="quotation_records",
    conditions={"requester": "ABC公司"},
    limit=10
)

# ⚠️ 如果结果为空，再尝试模糊匹配
query_records(
    table="quotation_records",
    conditions={"requester__like": "%ABC%"},
    limit=10
)
```

### 2. 合理使用 limit

```python
# ✅ 单个记录：limit=1
query_records(
    table="quotation_records",
    conditions={"id": "202602240001"},
    limit=1
)

# ✅ 浏览数据：limit=10-20
query_records(
    table="quotation_records",
    conditions={"requester": "ABC公司"},
    limit=10
)

# ✅ 批量统计：limit=100
query_records(
    table="quotation_records",
    conditions={"is_deal": 1},
    limit=100
)
```

### 3. 字段别名友好

```python
# ✅ 支持用户使用中文或英文
# 用户："查询客户为ABC的记录"
conditions={"客户": "ABC"}  # 自动映射到 requester

# 用户："查询金额大于5000的"
conditions={"金额__gt": 5000}  # 自动映射到 quotation_amount
```

### 4. 查询条件验证

```python
# 如果查询条件看起来可能有问题，先确认：

# 用户："查询金额大于100000的"
# → 金额很大，可能是输入错误

# ✅ 先确认：
"您要查询金额大于 100,000 的记录吗？
这个金额较大，请确认。

确认后我将执行查询。"

# 用户确认后再执行
```

---

## ⚠️ 常见问题处理

### Q1: 查询结果为空

参考"📊 结果展示规范"中的"空结果处理":

```markdown
❌ 未找到符合条件的记录

查询条件:
- 客户名称: 不存在的客户

🔍 建议:
- 检查客户名称拼写是否正确
- 尝试模糊查询: "客户名包含XXX"
- 查看所有客户列表: "列出所有客户"
- 或查看全部记录: "显示全部报价"（⚡ 查询后立即停止）
```

---

### Q2: 查询条件不明确

```python
# 用户："查询记录"
# → 条件不完整

# ✅ 引导用户：
"请提供查询条件，例如：
- 查询特定客户：'查询ABC公司的记录'
- 查询金额范围：'查询金额大于5000的记录'
- 查询成单情况：'查询已成单的记录'
- 查询特定流水号：'查询流水号202602240001'

或者说'列出所有记录'查看最近的数据。"
```

---

### Q3: 查询结果过多

```python
query_records(
    table="quotation_records",
    conditions={"is_deal": 0},
    limit=10
)
# → 匹配 500 条，返回前 10 条

# ✅ 提示用户：
"✅ 找到 500 条未成单记录，已显示前 10 条

<显示表格>

💡 如需查看更多或缩小范围：
- '显示更多记录'（增加显示数量）
- '查询特定客户的未成单记录'（精确条件）
- '查询最近一个月的未成单记录'（时间范围）"
```

---

### Q4: 字段名错误

```python
# 用户："查询公司为ABC的记录"
# → "公司"不是标准字段名或别名

# ✅ 智能纠正：
"💡 您可能想查询以下字段之一：
1. requester（需求方/客户）
2. requester 包含 'ABC'

我将按客户名称查询：'requester = ABC'"

# 然后执行正确的查询
query_records(
    table="quotation_records",
    conditions={"requester": "ABC"},
    limit=10
)
```

---

### Q5: 日期格式问题

```python
# 用户："查询2024年1月的记录"

# ✅ 自动转换为日期范围：
query_records(
    table="quotation_records",
    conditions={
        "quotation_time__gte": "2024-01-01",
        "quotation_time__lt": "2024-02-01"
    },
    limit=50
)

# 输出时说明：
"✅ 查询 2024年1月（2024-01-01 至 2024-01-31）的记录"
```

---

## 🔍 高级查询技巧

### 1. 组合查询优化

```python
# 场景：查询特定条件的复杂组合
# 用户："查询ABC公司在2024年1月的已成单记录，金额大于5000"

query_records(
    table="quotation_records",
    conditions={
        "requester": "ABC公司",
        "quotation_time__gte": "2024-01-01",
        "quotation_time__lt": "2024-02-01",
        "is_deal": 1,
        "quotation_amount__gt": 5000
    },
    limit=30
)

# 输出时清晰说明条件：
"✅ 查询结果（符合以下所有条件）：
- 客户：ABC公司
- 时间：2024年1月
- 状态：已成单
- 金额：> ¥5,000

找到 X 条记录："
```

### 2. 模糊查询优化

```python
# 场景：搜索多个关键词
# 用户："搜索客户名包含'科技'或'公司'的记录"

# ⚠️ 注意：单次查询只能 AND，不能 OR
# 需要分两次查询并合并结果，或提示用户：

"💡 提示：
查询条件之间是 AND 关系（同时满足）。
如需搜索'科技'或'公司'，建议：

1. 分别查询：
   - '搜索客户名包含科技的'
   - '搜索客户名包含公司的'

2. 或使用更宽泛的条件：
   - '列出所有客户'（然后筛选）"
```

### 3. 排序说明

```python
# ⚠️ 注意：query_records 工具不支持自定义排序
# 结果通常按插入时间（id）降序返回

# 如果用户需要特定排序：
# 用户："按金额从高到低排序"

"💡 提示：
当前查询结果按记录创建时间排序（最新的在前）。

如需按金额排序，建议：
1. 导出数据后使用 Excel 排序
2. 我可以帮您找到'金额最高的N条记录'（通过条件查询）"
```

---

## 🎯 关键要点

1. **精确查询优先**：先尝试精确匹配，再考虑模糊查询
2. **合理使用 limit**：默认 10，常规 20-50，批量 100
3. **支持字段别名**：用户可以用中文或英文表达
4. **AND 逻辑**：多个条件自动 AND 连接，无 OR 支持
5. **友好提示**：结果为空、过多、条件不明确时提供明确指导
6. **与 SMILES 查询区分**：SMILES 用专用工具，其他字段用本工具
7. **分页提示**：结果超过 limit 时提示用户查看更多或精确条件

---

---

## 📊 结果展示规范 (强制遵守)

⚠️⚠️⚠️ **P0 规则**: 工具执行后只输出一句简短确认（不超过10字），然后立即停止！禁止再次调用工具！
- ✅ "查询完成" / "请查看结果"
- ❌ 禁止复述表格内容、记录详情

### 🚨 超级关键 - 工具调用后立即输出并停止

**工具返回结果后,必须立即输出确认文本(不超过10行),然后停止响应!**

**🚨 绝对禁止重复调用工具!一次工具调用 = 一次响应!**

#### ✅ 正确流程(总耗时:30秒以内):

```
Step 1: 调用 query_records 一次
   ↓
Step 2: 工具返回结果
   ↓ 
Step 3: ✅ 立即输出简短确认(按三段式格式,5-10行文本)
   ↓
结束响应!不要再调用任何工具!
```

#### ❌ 错误流程(导致超时):

```
调用工具 → 返回 → ❌沉默 → ❌再次调用 → 死循环 → 超时
```

#### 🚨 绝对禁止:

1. **工具返回后沉默不输出** ← 导致LLM认为需要继续调用
2. **重复调用相同工具** ← 一次查询一次调用即可
3. **只回复"完成"** ← 必须提供后续操作建议

---

### LLM必须执行的输出序列:

#### 1️⃣ 状态头 (强制)

```
✅ 查询完成 - 找到 {count} 条记录
```

**说明条件** (如有):
```
查询条件: {条件描述}
- 客户: ABC公司
- 时间范围: 2024-01-01 至 2024-01-31
- 成单状态: 已成单
```

#### 2️⃣ 数据体 (强制)

**表格列顺序** (固定):
```
| 记录ID | SMILES | 需求方 | 申请人 | 报价人 | 报价金额 | 是否成单 |
```

**显示阈值规则**:
- 1-10条: 完整表格 (所有列)
- 11-50条: 简化表格 (省略申请人、报价人列)
- >50条: 统计摘要 + 引导精确查询

**示例 (1-10条)**:
```markdown
✅ 查询完成 - 找到 3 条记录

查询条件: 客户=ABC公司, 成单状态=已成单

| 记录ID | SMILES | 需求方 | 申请人 | 报价人 | 报价金额 | 是否成单 |
|--------|--------|--------|--------|--------|----------|----------|
| 202601260002 | CCO | ABC公司 | 张三 | 李四 | 5000 | ✅ |
| 202601150008 | C1CCCCC1 | ABC公司 | 王五 | 赵六 | 4500 | ✅ |
| 202601100005 | c1ccccc1 | ABC公司 | 小李 | 小王 | 6000 | ✅ |
```

**示例 (>50条)**:
```markdown
✅ 查询完成 - 找到 128 条记录

查询条件: 成单状态=未成单

📊 数据量较大,建议精确查询:
- 按客户查询: "查询客户XXX的未成单记录"
- 按时间查询: "查询2026-01的未成单记录"
- 按金额查询: "查询金额大于5000的未成单记录"

💡 如需查看全部,请回复"显示全部"
⚡ 查询完成后请立即停止，等待用户进一步指令
```

#### 3️⃣ 收尾块 (强制)

```markdown
📋 以上是查询到的 {count} 条记录

💡 后续操作:
- 说明记录ID可查看详情
- 需要修改请说明记录ID和字段
- 需要删除请说明记录ID
- 如需导出数据请告知
```

### ⚠️ 强制规则 (违反将导致用户体验极差)

- ❌ **绝对禁止**: 只显示表格就结束
- ❌ **绝对禁止**: 询问"需要我展示详情吗?"
- ❌ **绝对禁止**: 表格后没有收尾说明
- ✅ **必须**: 包含状态头 (✅ + 结果摘要)
- ✅ **必须**: 包含查询条件说明 (如有多个条件)
- ✅ **必须**: 包含数据说明 (📋)
- ✅ **必须**: 包含后续操作提示 (💡)
- ✅ **必须**: 按照 1→2→3 顺序输出

### 空结果处理 (强制)

如果query_records返回0条记录:

```markdown
❌ 未找到符合条件的记录

查询条件:
- {条件1}
- {条件2}

🔍 建议:
- 检查查询条件是否正确
- 尝试使用模糊查询 (如: "客户名包含XXX")
- 放宽查询范围 (如: 去掉成单状态限制)
- 查看所有记录: '显示全部报价'
```

**示例**:
```markdown
❌ 未找到符合条件的记录

查询条件:
- 客户: 不存在的客户
- 金额: > 10000
- 成单状态: 已成单

🔍 建议:
- 检查客户名称拼写是否正确
- 尝试模糊查询: "客户名包含XXX"
- 放宽条件: 去掉金额或成单状态限制
- 查看所有记录: "显示全部报价"
```

---

## 🔗 相关 Skills

- **SMILES 查询** → 参考 `smiles-operations`
- **文件查询（CDXML）** → 参考 `quotation-management`
- **数据验证** → 参考 `data-validation`
- **查询结果导出** → 未来功能（P2）
- **可视化标准** → 参考 `shared/VISUALIZATION_STANDARD.md` ⭐

---

**版本**: 1.1  
**更新日期**: 2026-02-27  
**适用场景**: 所有非SMILES字段的查询操作（客户、金额、日期、状态等）
