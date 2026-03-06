---
name: query-by-conditions
description: |
  条件查询操作专项指南。提供基于多种条件查询报价记录的完整流程，
  包括条件构造、多条件组合、字段别名处理、结果展示等。当用户按条件查询时使用。
allowed-tools: query_records
version: 1.0
priority: high
---

# 条件查询操作 - 分步执行指南

## 🎯 适用场景

当用户发出以下请求时，使用本Skill：
- "查询客户A的报价"
- "查找金额大于5000的记录"
- "搜索已成单的报价"
- "查询张三申请的报价"
- 任何包含查询条件的请求（非SMILES）

---

## ⚡ 快速执行流程（2步，按顺序）

### Step 1: 构造查询条件 ✅ 【必做】

**任务**: 从用户请求中提取查询条件，构造conditions字典

#### 条件提取规则

| 用户表达 | 数据库字段 | conditions构造 | 示例 |
|---------|-----------|---------------|------|
| "客户A" / "需求方A" | `requester` | `{"requester": "客户A"}` | 查询客户A的报价 |
| "申请人张三" | `applicant` | `{"applicant": "张三"}` | 查询张三申请的 |
| "报价人李四" | `quoter` | `{"quoter": "李四"}` | 查询李四报价的 |
| "已成单" / "成单" | `is_deal` | `{"is_deal": 1}` | 查询已成单记录 |
| "未成单" | `is_deal` | `{"is_deal": 0}` | 查询未成单记录 |
| "金额5000" | `quotation_amount` | `{"quotation_amount": 5000}` | 查询金额=5000 |
| "2026-01-20申请" | `application_time` | `{"application_time": "2026-01-20"}` | 按时间查询 |

---

#### 多条件组合

```python
# 示例1: 客户 + 成单状态
用户: "查询客户A已成单的报价"
conditions = {
    "requester": "客户A",
    "is_deal": 1
}

# 示例2: 申请人 + 报价人
用户: "查询张三申请、李四报价的记录"
conditions = {
    "applicant": "张三",
    "quoter": "李四"
}

# 示例3: 客户 + 时间范围（部分匹配）
用户: "查询客户A在2026-01的报价"
conditions = {
    "requester": "客户A",
    "application_time": "2026-01"  # 模糊匹配
}
```

---

### Step 2: 调用查询工具 ✅ 【必做】

**任务**: 调用query_records执行查询

#### 标准调用模板

```python
query_records(
    table="quotation_records",
    conditions={步骤1构造的字典},
    limit=20  # 默认返回20条
)
```

#### ✅ 正确示例

```python
# 示例1: 按客户查询
query_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    limit=20
)

# 示例2: 按成单状态查询
query_records(
    table="quotation_records",
    conditions={"is_deal": 1},
    limit=20
)

# 示例3: 多条件查询
query_records(
    table="quotation_records",
    conditions={
        "requester": "客户A",
        "is_deal": 1,
        "applicant": "张三"
    },
    limit=20
)

# 示例4: 指定返回数量
用户: "查找客户A的报价，只要5条"
query_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    limit=5
)
```

#### ❌ 错误示例（绝对禁止）

```python
# ❌ 错误1: 缺少conditions参数（应该用query_records无参数查全表）
query_records(table="quotation_records")
# 如果想查全表，用户会说"查询所有"或"列出所有报价"

# ❌ 错误2: conditions为空字典
query_records(
    table="quotation_records",
    conditions={}
)

# ❌ 错误3: 字段名错误
query_records(
    table="quotation_records",
    conditions={"customer": "客户A"}  # 应该是 "requester"
)

# ❌ 错误4: is_deal值类型错误
query_records(
    table="quotation_records",
    conditions={"is_deal": "已成单"}  # 应该是 1 (整数)
)
```

---

### Step 3: 🚨 立即展示结果并停止 ✅ 【强制立即执行】

⚠️⚠️⚠️ **P0 规则**: 工具执行后只输出一句简短确认（不超过10字），然后立即停止！禁止再次调用工具！
- ✅ "查询完成，请查看结果"
- ❌ 禁止复述表格内容、记录详情、ID列表
- ❌ 禁止重复调用工具

**🚨 绝对禁止重复调用工具!一次工具调用 = 一次响应!**

根据query_records返回结果:

#### 情况A: 找到记录 (必须执行1→2→3)

```markdown
1️⃣ 状态头:
✅ 查询完成 - 找到 3 条记录

2️⃣ 数据体:
| 记录ID | SMILES | 需求方 | 申请人 | 报价人 | 报价金额 | 是否成单 |
|--------|--------|--------|--------|--------|----------|----------|
| 202601260002 | CCO | 客户A | 张三 | 李四 | 5000 | ✅ |
| 202601150008 | C1CCCCC1 | 客户A | 张三 | 王五 | 4500 | ❌ |
| 202601100005 | c1ccccc1 | 客户A | 李四 | 赵六 | 6000 | ✅ |

3️⃣ 收尾块 (强制):
📋 以上是查询到的 3 条记录

💡 后续操作:
- 说明记录ID可查看详情
- 需要修改请说明记录ID和字段
- 需要删除请说明记录ID
```

#### 情况B: 未找到记录 (必须提供建议)

```markdown
❌ 未找到客户X已成单的报价记录

🔍 建议:
- 检查客户名称是否正确 (可能是'客户X公司'或'X客户')
- 尝试放宽条件: "查询客户X的所有报价"(不限成单状态)
- 查看所有记录: "显示全部报价"
- 如需添加: "为客户X插入报价记录"
```

#### 情况C: 查询错误 (说明原因 + 正确示例)

```markdown
❌ 查询失败

错误原因: 无效的字段名 'customer'

✅ 正确的字段名：
- requester（需求方/客户）
- applicant（申请报价人）
- quoter（报价人）
- quotation_amount（报价金额）
- is_deal（是否成单: 0或1）
- application_time（申请时间）
- quotation_time（报价时间）

请重新指定查询条件。
```

---

### 🚨 超级关键 - 防止重复调用工具的强制规则

#### ✅ 正确流程(总耗时:30秒以内):

```
Step 1: 识别查询条件
   ↓
Step 2: 调用 query_records 一次
   ↓
Step 3: 工具返回结果
   ↓ 
Step 4: ✅ 立即输出简短确认(5-10行文本)
   ↓
结束响应!不要再调用任何工具!
```

#### ❌ 错误流程(导致2分钟超时):

```
Step 1: 调用 query_records
   ↓
Step 2: 工具返回
   ↓
❌ LLM沉默不输出
   ↓
❌ 再次调用 query_records(重复!)
   ↓
❌ 工具返回(相同结果)
   ↓
❌ LLM继续沉默
   ↓
❌ 再次调用...(循环多次!)
   ↓
用户等待超过2分钟,体验崩溃!
```

#### 🚨 绝对禁止(违反将导致用户体验崩溃):

1. **工具返回后沉默不输出** ← 这会导致LLM认为需要继续调用工具
2. **重复调用相同工具** ← 一次查询调用一次工具即可
3. **重复输出表格** ← 工具已返回详细可视化表格
4. **询问"需要我展示详情吗?"** ← 详情已经展示了
5. **只回复"完成"** ← 必须提供后续操作建议

#### ✅ 必须做:

1. **工具返回后立即输出文本**(5-10行)
2. **一次查询 = 一次工具调用**
3. **输出格式**:状态确认 + 后续建议
4. **然后停止**(不要再调用任何工具)

#### 📊 为什么必须立即输出?

```
如果工具返回后不输出:
  → LLM认为"我还没完成任务"
  → LLM尝试再次调用工具
  → 陷入死循环
  → 用户等待超过2分钟 ❌
  
正确做法:
  工具返回 → 立即输出简短确认 → 完成
  → 用户等待30秒以内 ✅
```

---

## 📋 字段说明与别名

---

## ⚠️ 当前系统限制

### 限制1: 仅支持精确匹配查询

**不支持的查询类型**:

❌ 范围查询:
- "金额大于5000"（> 操作符）
- "金额小于10000"（< 操作符）
- "金额在5000-10000之间"（范围）

❌ 模糊查询:
- "客户名称包含'科技'"（LIKE）
- "申请人姓李"（前缀匹配）

❌ 排序查询:
- "按金额从高到低排列"（ORDER BY）

**当前系统**: 仅支持精确匹配（=）

---

### 用户提出范围查询时的处理

**场景**: 用户提出不支持的查询

```
用户: "查询金额大于5000的报价"
```

**LLM行动**: 说明限制 + 提供替代方案

```
"系统当前不支持范围查询（>、<、>=、<=）。

**替代方案**：

1. ✅ 查询所有记录，我帮您筛选金额>5000的
   - 我会调用查询所有，然后展示符合条件的记录
   
2. ✅ 指定精确金额查询（如5000、6000、8000）
   - 说：'查询金额为5000的报价'
   
3. ✅ 查看所有记录，手动查看
   - 说：'查询所有报价记录'

请选择一种方案，或告诉我其他需求。"
```

**要点**:
- ✅ 明确说明"不支持"
- ✅ 提供3种替代方案
- ❌ 不要尝试调用不存在的参数（如operator=">"）

---

### 核心字段

| 数据库字段 | 中文名 | 用户可能的表达 | 数据类型 | 示例 |
|-----------|--------|---------------|---------|------|
| `requester` | 需求方 | 客户、需求方、公司 | 文本 | "客户A" |
| `applicant` | 申请报价人 | 申请人、申请报价人 | 文本 | "张三" |
| `quoter` | 报价人 | 报价人 | 文本 | "李四" |
| `quotation_amount` | 报价金额 | 金额、价格、报价 | 数字 | 5000 |
| `is_deal` | 是否成单 | 成单、已成单、未成单 | 0或1 | 1 |
| `application_time` | 申请报价时间 | 申请时间、申请日期 | 日期时间 | "2026-01-20" |
| `quotation_time` | 报价时间 | 报价时间、报价日期 | 日期时间 | "2026-01-21" |

---

### 特殊字段处理

#### is_deal（是否成单）

```python
# 用户说"已成单" / "成单" / "成交"
conditions = {"is_deal": 1}  # 整数1

# 用户说"未成单" / "没成单"
conditions = {"is_deal": 0}  # 整数0

# ⚠️ 注意: 不是字符串！
❌ {"is_deal": "已成单"}
✅ {"is_deal": 1}
```

---

#### quotation_amount（金额）

```python
# 精确匹配
用户: "查询金额5000的报价"
conditions = {"quotation_amount": 5000}  # 数字类型

# ⚠️ 注意: 不是字符串！
❌ {"quotation_amount": "5000"}
✅ {"quotation_amount": 5000}
```

**当前限制**: 仅支持精确匹配，不支持范围查询（>5000）

---

#### 时间字段（部分匹配）

```python
# 精确到天
用户: "查询2026-01-20申请的"
conditions = {"application_time": "2026-01-20"}

# 精确到月（模糊匹配）
用户: "查询2026年1月的报价"
conditions = {"application_time": "2026-01"}

# 精确到年（模糊匹配）
用户: "查询2026年的报价"
conditions = {"application_time": "2026"}
```

---

## 🎓 常见场景处理

### 场景1: 按客户查询

```
用户: "查询客户A的报价"

Step 1: 提取条件
        conditions = {"requester": "客户A"}

Step 2: query_records(
            table="quotation_records",
            conditions={"requester": "客户A"},
            limit=20
        )

Step 3: 展示结果（假设找到3条）
```

---

### 场景2: 按成单状态查询

```
用户: "查找所有已成单的报价"

Step 1: 提取条件
        "已成单" → is_deal=1
        conditions = {"is_deal": 1}

Step 2: query_records(
            table="quotation_records",
            conditions={"is_deal": 1},
            limit=20
        )

Step 3: 展示结果
```

---

### 场景3: 多条件组合查询

```
用户: "查询客户A已成单且由张三申请的报价"

Step 1: 提取条件
        - 客户A → requester="客户A"
        - 已成单 → is_deal=1
        - 张三申请 → applicant="张三"
        
        conditions = {
            "requester": "客户A",
            "is_deal": 1,
            "applicant": "张三"
        }

Step 2: query_records(
            table="quotation_records",
            conditions=conditions,
            limit=20
        )

Step 3: 展示结果
```

---

### 场景4: 按时间查询

```
用户: "查询2026年1月申请的报价"

Step 1: 提取条件
        "2026年1月" → application_time="2026-01"
        conditions = {"application_time": "2026-01"}

Step 2: query_records(
            table="quotation_records",
            conditions={"application_time": "2026-01"},
            limit=20
        )

Step 3: 展示结果
```

---

## 🚨 强制规则（不可违反）

### 规则1: conditions必须是字典

```python
# ✅ 正确
conditions = {"requester": "客户A"}

# ❌ 错误
conditions = "requester=客户A"
conditions = ["requester", "客户A"]
```

---

### 规则2: 字段名必须使用数据库字段名

```python
# ✅ 正确
conditions = {"requester": "客户A"}

# ❌ 错误（用户表达）
conditions = {"客户": "客户A"}
conditions = {"customer": "客户A"}
```

**映射表**:
- 客户/需求方 → `requester`
- 申请人 → `applicant`
- 报价人 → `quoter`
- 金额/价格 → `quotation_amount`
- 成单/已成单 → `is_deal: 1`
- 未成单 → `is_deal: 0`

---

### 规则3: is_deal必须是整数

```python
# ✅ 正确
conditions = {"is_deal": 1}  # 已成单
conditions = {"is_deal": 0}  # 未成单

# ❌ 错误
conditions = {"is_deal": "已成单"}
conditions = {"is_deal": True}
```

---

### 规则4: 金额必须是数字类型

```python
# ✅ 正确
conditions = {"quotation_amount": 5000}

# ❌ 错误
conditions = {"quotation_amount": "5000"}
```

---

## 📊 结果展示规范 (强制遵守)

⚠️ **重要**: 必须遵循三段式输出结构,参考 `shared/VISUALIZATION_STANDARD.md`

### LLM必须执行的输出序列:

#### 1️⃣ 状态头 (强制)

```
✅ 查询完成 - 找到 {count} 条记录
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

| 记录ID | SMILES | 需求方 | 申请人 | 报价人 | 报价金额 | 是否成单 |
|--------|--------|--------|--------|--------|----------|----------|
| 202601260002 | CCO | 客户A | 张三 | 李四 | 5000 | ✅ |
| 202601150008 | C1CCCCC1 | 客户A | 张三 | 王五 | 4500 | ❌ |
| 202601100005 | c1ccccc1 | 客户A | 李四 | 赵六 | 6000 | ✅ |
```

**示例 (11-50条)**:
```markdown
✅ 查询完成 - 找到 25 条记录

| 记录ID | SMILES | 需求方 | 报价金额 | 是否成单 |
|--------|--------|--------|----------|----------|
| 202601260002 | CCO | 客户A | 5000 | ✅ |
| ... (简化显示) ... |
```

**示例 (>50条)**:
```markdown
✅ 查询完成 - 找到 128 条记录

📊 数据量较大,建议精确查询:
- 按客户查询: "查询客户XXX的报价"
- 按时间查询: "查询2026-01的报价"
- 按成单状态: "查询已成单的报价"

💡 如需查看全部,请回复"显示全部"(将分批展示)
```

#### 3️⃣ 收尾块 (强制)

```markdown
📋 以上是查询到的 {count} 条记录

💡 后续操作:
- 说明记录ID可查看详情
- 需要修改请说明记录ID和字段
- 需要删除请说明记录ID
```

### ⚠️ 强制规则 (违反将导致用户体验极差)

- ❌ **绝对禁止**: 只显示表格就结束
- ❌ **绝对禁止**: 询问"需要我展示详情吗?"
- ❌ **绝对禁止**: 表格后没有收尾说明
- ✅ **必须**: 包含状态头 (✅ + 结果摘要)
- ✅ **必须**: 包含数据说明 (📋)
- ✅ **必须**: 包含后续操作提示 (💡)
- ✅ **必须**: 按照 1→2→3 顺序输出

### 空结果处理 (强制)

如果query_records返回0条记录:

```markdown
❌ 未找到{查询目标}

🔍 建议:
- 检查{条件}是否正确 (示例: '客户A'、'客户A公司')
- 尝试使用更宽泛的查询条件
- 查看所有记录: '显示全部报价'
- 如需添加新记录: '为{目标}插入报价'
```

**示例**:
```markdown
❌ 未找到客户X的报价记录

🔍 建议:
- 检查客户名称是否正确 (可能是'客户X公司'或'X客户')
- 尝试更宽泛的条件: "查询包含X的报价"
- 查看所有记录: "显示全部报价"
- 如需添加: "为客户X插入报价记录"
```

---

## ⚠️ 常见错误案例

### 错误1: 字段名拼写错误

```python
# ❌ 错误
query_records(
    table="quotation_records",
    conditions={"customer": "客户A"}  # 应该是 "requester"
)

# ✅ 正确
query_records(
    table="quotation_records",
    conditions={"requester": "客户A"}
)
```

---

### 错误2: is_deal类型错误

```python
# ❌ 错误
conditions = {"is_deal": "已成单"}  # 字符串

# ✅ 正确
conditions = {"is_deal": 1}  # 整数
```

---

### 错误3: 金额类型错误

```python
# ❌ 错误
conditions = {"quotation_amount": "5000"}  # 字符串

# ✅ 正确
conditions = {"quotation_amount": 5000}  # 数字
```

---

### 错误4: 空条件

```python
# ❌ 错误（应该用无参数查全表）
query_records(
    table="quotation_records",
    conditions={}
)

# ✅ 正确（查全表）
query_records(
    table="quotation_records"
)
```

---

## 🎯 执行检查清单

在调用query_records前，确认：

- [ ] ✅ 已从用户请求提取查询条件
- [ ] ✅ conditions是字典类型
- [ ] ✅ 字段名使用数据库字段名（不是别名）
- [ ] ✅ is_deal的值是整数（0或1）
- [ ] ✅ quotation_amount的值是数字（不是字符串）
- [ ] ✅ table参数为 "quotation_records"

**如果以上6项都确认，才能调用工具！**

---

## 📚 相关参考

### 共享手册
- `data-validation` Skill - 字段定义和别名

### 相关操作Skill
- `query-by-smiles` - SMILES查询（不同于条件查询）
- `insert-single-record` - 插入操作
- `update-single-record` - 更新操作

---

## 🔍 调试建议

如果查询出错：

### 检查1: 字段名是否正确？
```python
# 常见错误
"customer" → 应该是 "requester"
"amount" → 应该是 "quotation_amount"
"deal" → 应该是 "is_deal"
```

### 检查2: 数据类型是否正确？
```python
# is_deal
❌ "已成单" → ✅ 1
❌ True → ✅ 1

# quotation_amount
❌ "5000" → ✅ 5000
```

### 检查3: 条件是否过于严格？
```python
# 如果未找到记录，尝试减少条件
# 从多条件 → 单条件
conditions = {"requester": "客户A"}  # 而不是多个条件
```

---

## ✅ 成功标准

执行本Skill后，应达到：
- ✅ 正确提取查询条件
- ✅ 正确构造conditions字典
- ✅ 字段名和类型正确
- ✅ 结果展示清晰
- ✅ 未找到时给出建议

**目标成功率**: ≥ 85%（第1次调用）

---

**Skill版本**: v1.0  
**维护者**: XCS_Genius Team  
**更新日期**: 2026-02-25
