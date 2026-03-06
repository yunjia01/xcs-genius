---
name: delete-by-conditions
description: |
  条件删除操作专项指南（高风险）。提供基于条件删除记录的完整流程，
  包括预览确认、批量删除处理、安全检查等。当用户请求删除特定记录时使用。
allowed-tools: delete_records, undo_last_operation
version: 1.0
priority: high
---

# 条件删除操作 - 分步执行指南（高风险）

## 🚨 安全警告

**删除操作是高风险操作，必须严格遵守以下原则**:
1. ⚠️ **永远先预览，后确认**（两轮操作）
2. ⚠️ **禁止同一轮中连续调用confirm=False和confirm=True**
3. ⚠️ **预览后必须停止，等待用户确认**

---

## 🎯 适用场景

当用户发出以下请求时，使用本Skill：
- "删除客户A的报价"
- "删除未成单的记录"
- "删除2026-01-20的报价"
- "删除ID为202601260002的记录"
- 任何包含删除条件的请求

**不适用**: 
- "清空表" / "删除所有" → 使用 `delete-all-records` Skill

---

## ⚡ 强制执行流程（2轮，4步）

### 🔄 第1轮：预览（confirm=False）

#### Step 1: 构造删除条件 ✅ 【必做】

**任务**: 从用户请求中提取删除条件

| 用户表达 | 数据库字段 | conditions构造 |
|---------|-----------|---------------|
| "客户A" | `requester` | `{"requester": "客户A"}` |
| "未成单" | `is_deal` | `{"is_deal": 0}` |
| "张三申请的" | `applicant` | `{"applicant": "张三"}` |
| "ID为202601260002" | `id` | `{"id": "202601260002"}` |
| "2026-01-20" | `application_time` | `{"application_time": "2026-01-20"}` |

**多条件组合**:
```python
用户: "删除客户A未成单的报价"
conditions = {
    "requester": "客户A",
    "is_deal": 0
}
```

---

#### Step 2: 调用预览（confirm=False）✅ 【必做】

**强制模板**:
```python
delete_records(
    table="quotation_records",
    conditions={步骤1构造的字典},
    confirm=False  # ← 第1轮必须是False！
)
```

**✅ 正确示例**:
```python
# 示例1: 预览删除客户A
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=False
)

# 示例2: 预览删除未成单
delete_records(
    table="quotation_records",
    conditions={"is_deal": 0},
    confirm=False
)

# 示例3: 预览删除单条（按ID）
delete_records(
    table="quotation_records",
    conditions={"id": "202601260002"},
    confirm=False
)
```

**❌ 错误示例（绝对禁止）**:
```python
# ❌❌❌ 错误1: 第1次就confirm=True（跳过预览）
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=True  # 禁止！必须先预览
)

# ❌ 错误2: 缺少confirm参数（默认False，但应显式指定）
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"}
)

# ❌ 错误3: 没有conditions（应该用delete_all_records）
delete_records(
    table="quotation_records",
    confirm=False
)
```

---

#### Step 3: 展示预览并停止 🛑 【必做】

**工具返回预览**:
```
⚠️ **删除预览**（未执行）

【将要删除的记录】（共 3 条）

| 记录ID | SMILES | 需求方 | 申请人 | 报价人 | 金额 | 成单 |
|--------|--------|--------|--------|--------|------|------|
| 202601260002 | CCO | 客户A | 张三 | 李四 | 5000 | ✅ |
| 202601150008 | C1CCCCC1 | 客户A | 张三 | 王五 | 4500 | ❌ |
| 202601100005 | c1ccccc1 | 客户A | 李四 | 赵六 | 6000 | ✅ |

⚠️ 此操作将删除 3 条记录，请确认后执行

[WARN] 如需继续删除，请用户确认后调用：
delete_records(table="quotation_records", conditions={...}, confirm=True)
```

**LLM行动（⚠️ P0：工具执行后只输出一句简短确认（不超过10字），然后立即停止！禁止再次调用工具）**:
- ✅ "请确认是否删除" （工具结果已展示给用户，禁止复述表格内容）
- ❌ 禁止列出记录详情、ID列表等（用户已从工具输出看到）

~~以下为旧模板，仅供参考，实际回复必须极简：~~
```
"⚠️ 删除预览

以下 3 条记录将被删除：

1. 【202601260002】CCO - 客户A - 5000元 - 已成单
2. 【202601150008】C1CCCCC1 - 客户A - 4500元 - 未成单
3. 【202601100005】c1ccccc1 - 客户A - 6000元 - 已成单

⚠️⚠️⚠️ 删除操作不可恢复（但有撤销功能）

**请确认**: 
- 如需删除，请回复'确认删除' 或 '确认'
- 如需取消，请回复'取消'

删除条件: 客户A"
```

**🛑 关键**: 展示完预览后**必须停止**，等待用户确认！

---

### 🔄 第2轮：执行（confirm=True）

#### Step 4: 用户确认后执行删除 ✅ 【必做】

**等待用户响应**:
- ✅ 用户说"确认删除" / "确认" / "是的" → 执行删除
- ❌ 用户说"取消" / "不删了" → 不执行，告知已取消

**调用模板（用户确认后）**:
```python
delete_records(
    table="quotation_records",
    conditions={与第1轮相同的条件},
    confirm=True  # ← 第2轮设为True
)
```

**✅ 正确示例**:
```python
# 第1轮（预览）
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=False
)
  ↓ 展示预览
  ↓ 用户确认
  
# 第2轮（执行）
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},  # 与第1轮相同
    confirm=True
)
```

**处理成功返回**:
```
✅ **删除成功**

- 删除记录数: 3 条
- 记录ID范围: 202601260002, 202601150008, 202601100005
- 执行时间: 2026-02-25 10:30:00

**数据备份**:
- 已自动备份到: backups/quotation_records_20260225_103000.db

**撤销方法**:
- 可使用'撤销上次操作'恢复删除的记录
```

**LLM行动**:
```
"✅ 删除操作已完成

删除统计：
- 成功删除: 3 条报价记录
- 记录ID: 202601260002, 202601150008, 202601100005

数据已自动备份，如需恢复可使用'撤销上次操作'命令。"
```

---

### 场景4: 用户取消删除 ✅

**第1轮**: 展示预览（confirm=False）

**第2轮**: 用户取消

**用户回复示例**:
- "取消"
- "不删了"
- "算了"
- "不要删除"
- "停止"

**LLM行动**:
```
❌ 不要调用任何工具
❌ 不要调用confirm=False来"取消"
❌ 不要询问用户"是否确定取消"

✅ 直接回复:
  "已取消删除操作，没有记录被删除。"
```

**完整示例**:
```
第1轮:
  用户: "删除客户A的报价"
  LLM: [调用delete_records(..., confirm=False)]
  LLM: "找到3条匹配记录，将被删除：
       ...
       确认删除吗？"

第2轮:
  用户: "不删了"
  LLM: "已取消删除操作，没有记录被删除。"
```

---

## 🚨 强制安全规则（不可违反）

### 规则1: 永远两轮操作（预览 → 确认）

```python
✅ 正确流程:
  第1轮: confirm=False → 预览 → 停止等待
  第2轮: 用户确认 → confirm=True → 执行

❌ 错误流程:
  一次性: confirm=True（直接删除，禁止！）
```

---

### 规则2: 禁止同一轮双次调用

```python
❌❌❌ 绝对禁止（同一轮中）:
  delete_records(..., confirm=False)
  delete_records(..., confirm=True)  # 禁止！必须等待用户确认

✅ 正确:
  第1轮: delete_records(..., confirm=False)
  停止，等待用户
  第2轮: 用户确认 → delete_records(..., confirm=True)
```

---

### 规则3: 预览后必须停止

```python
❌ 错误:
  delete_records(..., confirm=False)
  直接继续其他操作  # 禁止！

✅ 正确:
  delete_records(..., confirm=False)
  展示预览
  告知用户确认方式
  停止，等待用户响应
```

---

### 规则4: conditions必填

```python
✅ 正确:
  delete_records(
      table="quotation_records",
      conditions={"requester": "客户A"},
      confirm=False
  )

❌ 错误（无条件删除）:
  delete_records(
      table="quotation_records",
      confirm=False
  )
  # 如果要删除全部，用delete_all_records
```

---

## 🎓 常见场景处理

### 场景1: 删除单条记录（按ID）

```
用户: "删除ID为202601260002的记录"

【第1轮：预览】
Step 1: 提取条件
        conditions = {"id": "202601260002"}

Step 2: delete_records(
            table="quotation_records",
            conditions={"id": "202601260002"},
            confirm=False
        )

Step 3: 展示预览（1条记录）
        告知用户确认
        停止等待
        
【第2轮：执行】
用户: "确认删除"

Step 4: delete_records(
            table="quotation_records",
            conditions={"id": "202601260002"},
            confirm=True
        )
        
        展示成功结果
```

---

### 场景2: 删除多条记录（按条件）

```
用户: "删除客户A未成单的报价"

【第1轮：预览】
Step 1: 提取条件
        conditions = {
            "requester": "客户A",
            "is_deal": 0
        }

Step 2: delete_records(
            table="quotation_records",
            conditions=conditions,
            confirm=False
        )

Step 3: 展示预览（假设3条）
        "以下3条记录将被删除：..."
        停止等待

【第2轮：执行】
用户: "确认"

Step 4: delete_records(
            table="quotation_records",
            conditions=conditions,
            confirm=True
        )
```

---

### 场景3: 用户取消删除

```
用户: "删除客户A的报价"

【第1轮：预览】
Step 1-3: 正常执行，展示预览

用户: "取消"

处理: "已取消删除操作，没有记录被删除。"
       不调用confirm=True
```

---

### 场景4: 预览时未找到记录

```
用户: "删除客户X的报价"

【第1轮：预览】
Step 1-2: 正常执行

Step 3: 工具返回
        "⚠️ 未找到符合条件的记录
        删除条件: requester=客户X
        
        系统中不存在该客户的报价记录。"

LLM行动: "未找到符合条件的记录。
         查询条件: 客户X
         
         请检查客户名称是否正确。"
         
不需要第2轮（没有记录可删除）
```

---

## 📋 删除条件字段说明

### 支持的查询字段

| 字段 | 用户表达 | 类型 | 示例 |
|------|---------|------|------|
| `id` | 记录ID、ID | 文本 | "202601260002" |
| `requester` | 客户、需求方 | 文本 | "客户A" |
| `applicant` | 申请人 | 文本 | "张三" |
| `quoter` | 报价人 | 文本 | "李四" |
| `is_deal` | 成单状态 | 0或1 | 0（未成单） |
| `application_time` | 申请时间 | 日期 | "2026-01-20" |

### 类型注意事项

```python
# is_deal: 整数类型
❌ {"is_deal": "未成单"}
✅ {"is_deal": 0}

# id: 字符串类型
✅ {"id": "202601260002"}
❌ {"id": 202601260002}  # 不是数字
```

---

## ⚠️ 常见错误案例

### 错误1: 跳过预览直接删除 ❌❌❌

```python
# ❌❌❌ 最严重的错误！
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=True  # 直接True，跳过预览
)

# ✅ 正确
# 第1轮：预览
delete_records(..., confirm=False)
展示预览，停止
# 第2轮：用户确认后
delete_records(..., confirm=True)
```

---

### 错误2: 同一轮双次调用 ❌❌❌

```python
# ❌❌❌ 禁止！
delete_records(..., confirm=False)
delete_records(..., confirm=True)  # 同一轮，禁止！

# ✅ 正确
第1轮:
  delete_records(..., confirm=False)
  停止
第2轮（新的一轮）:
  delete_records(..., confirm=True)
```

---

### 错误3: 预览后不停止 ❌

```python
# ❌ 错误
delete_records(..., confirm=False)
继续其他操作...  # 应该停止等待！

# ✅ 正确
delete_records(..., confirm=False)
展示预览
告知确认方式
停止 🛑
```

---

### 错误4: 条件为空 ❌

```python
# ❌ 错误（无条件）
delete_records(
    table="quotation_records",
    confirm=False
)

# ✅ 正确
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=False
)
```

---

## 🎯 执行检查清单

### 第1轮（预览）检查

在调用confirm=False前，确认：
- [ ] ✅ 已从用户请求提取删除条件
- [ ] ✅ conditions是字典且不为空
- [ ] ✅ confirm=False（显式指定）
- [ ] ✅ 准备好展示预览并停止

### 第2轮（执行）检查

在调用confirm=True前，确认：
- [ ] ✅ 已展示预览并停止（第1轮完成）
- [ ] ✅ 用户明确确认删除
- [ ] ✅ conditions与第1轮相同
- [ ] ✅ confirm=True

**只有全部确认，才能调用！**

---

## 🔄 撤销删除

### 撤销方法

```
用户: "撤销上次操作"
或
用户: "恢复刚才删除的记录"

→ 调用undo_last_operation工具
→ 恢复删除的记录
```

**详细见**: `operation-history` Skill

---

## 📊 删除结果解读

### 成功删除

```
✅ **删除成功**
- 删除记录数: 3 条

解读: 3条记录已删除，可撤销
```

### 未找到记录

```
⚠️ **未找到记录**

解读: 没有符合条件的记录，无需删除
```

### 删除失败

```
❌ **删除失败**
- 错误: 无效的字段名

解读: 条件有误，需修正
```

---

## 🚨 安全提示

### 提示1: 批量删除风险

```
删除条件: {"is_deal": 0}  # 所有未成单
预览显示: 将删除 50 条记录

⚠️ 建议:
  "这将删除50条未成单记录，数量较多！
   
   建议：
   1. 先确认预览的记录是否正确
   2. 如不确定，可先删除部分（按客户或时间）
   3. 确认后再批量删除
   
   是否继续？"
```

---

### 提示2: 关键记录删除

```
删除条件: {"requester": "重要客户VIP"}
预览显示: 将删除 20 条记录

⚠️ 建议:
  "这是重要客户的记录，请谨慎确认！
   
   是否确认删除？"
```

---

## 📚 相关参考

### 共享手册
- `operation-history` Skill - 撤销删除操作

### 相关操作Skill
- `delete-all-records` - 清空表（更高风险）
- `query-by-conditions` - 查询记录（删除前可先查询）

---

## 🔍 调试建议

### 建议1: 删除前先查询

```python
# 先查询确认
query_records(
    table="quotation_records",
    conditions={"requester": "客户A"}
)

# 确认后再删除
delete_records(
    table="quotation_records",
    conditions={"requester": "客户A"},
    confirm=False  # 预览
)
```

---

### 建议2: 使用精确条件

```python
# ✅ 推荐（精确到ID）
conditions = {"id": "202601260002"}

# 🟡 谨慎（可能匹配多条）
conditions = {"requester": "客户A"}

# ⚠️ 危险（可能匹配大量记录）
conditions = {"is_deal": 0}
```

---

## ✅ 成功标准

执行本Skill后，应达到：
- ✅ 第1轮正确预览（confirm=False）
- ✅ 预览后停止等待
- ✅ 用户确认后第2轮执行（confirm=True）
- ✅ 清晰展示删除结果
- ✅ 告知撤销方法

**目标成功率**: ≥ 95%（安全操作）

---

**Skill版本**: v1.0  
**维护者**: XCS_Genius Team  
**更新日期**: 2026-02-25  
**风险级别**: ⚠️⚠️⚠️ 高危操作
