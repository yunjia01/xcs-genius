---
name: form-insert
description: |
  表单插入流程。用户提供SMILES后，通过全字段表单收集完整信息再插入。
  使用 form_insert_record 工具，流程：SMILES→重复检测→全字段表单→插入。
  🔴 当用户说"插入XXX"且只提供了SMILES（无其他字段），优先使用本Skill。
allowed-tools: form_insert_record
version: 1.0
priority: high
---

# 📘 Skill: Form Insert（表单插入）

## 🔴 P0规则 - 何时使用本Skill

**当用户说"插入XXX"且只提供了SMILES（没有需求方、报价金额等其他信息）时，使用本Skill。**

| 用户输入 | 使用的Skill |
|---------|------------|
| "插入CCO" | ✅ **本Skill**（只有SMILES） |
| "插入CCO，需要新报价" | ✅ **本Skill** |
| "新增报价 C1CC1" | ✅ **本Skill** |
| "插入CCO，客户张三，金额5000，已成单" | ❌ 用 insert-single-record（信息完整） |
| "插入CCO，需求方：甲，报价人：乙" | ❌ 用 insert-single-record（有多个字段） |

**核心区别**：
- **本Skill**：只有SMILES → 弹全字段表单让用户填写
- **insert-single-record**：有多个字段信息 → smart_insert_record 自动提取并插入

---

## ⚡ 执行流程

### Step 1: 调用 form_insert_record ✅ 【唯一工具】

```python
form_insert_record(smiles="<用户提供的SMILES>")
```

**参数说明**：
- `smiles`：用户输入中的SMILES字符串（原始字符串即可，工具内部自动处理Token）
- `table`：默认 "quotation_records"，无需传递
- `confirm_duplicate`：默认 False，仅在用户确认重复后传 True

---

### Step 2: 根据返回结果处理

⚠️⚠️⚠️ **P0 规则**: 工具执行后只输出一句简短确认（不超过10字），然后立即停止！
- ✅ 表单弹出 → "请填写表单"
- ✅ 重复检测 → "检测到重复，请确认"
- ✅ 插入成功 → "插入完成"
- ❌ 禁止再次调用工具（一次操作 = 一次工具调用）
- ❌ 禁止复述重复记录详情或表单字段

#### 情况A: 无重复 → 直接弹出全字段表单

**工具返回**: 表单组件（16个字段，SMILES已预填充且不可修改）

**LLM行动**:
```
"已为您打开报价记录表单，SMILES已自动填充。
请填写其他信息后提交。必填字段标有 * 号。"
```

**⚠️ 重要**:
- ✅ 等待用户填写并提交表单
- ❌ 不要再次调用任何工具
- ✅ 表单提交后，系统自动处理插入

---

#### 情况B: 检测到重复 → 等待确认

**工具返回**: 重复警告（表格展示已有记录）

**LLM行动**:
```
"检测到该分子结构已有记录。是否仍要新增一条？
请回复'确认'继续，或'取消'放弃。"
```

**用户确认后**:
```python
form_insert_record(smiles="<同一个SMILES>", confirm_duplicate=True)
```

→ 返回全字段表单

---

#### 情况C: SMILES无效

**工具返回**: 错误信息

**LLM行动**:
```
"提供的分子结构格式无效，请检查SMILES格式后重试。"
```

---

#### 情况D: 表单提交后（系统自动处理）

用户提交表单后，前端会自动发送消息。

**LLM行动**:
```python
form_insert_record(smiles="<同一个SMILES>")
```

系统 Tool Interceptor 会自动检测表单提交，注入完整数据并执行插入。

**插入成功后**:
```
"✅ 已成功插入报价记录！
流水号：XXXXXXXXXX"
```

---

## 📊 完整流程示例

### 场景1: 无重复，直接表单

```
用户: "插入CCO"

LLM调用:
form_insert_record(smiles="CCO")

工具返回: [全字段表单，SMILES=CCO已预填充]

LLM回复:
"已为您打开报价记录表单，SMILES (CCO) 已自动填充。
请填写其他信息后点击提交。"

[用户填写表单并提交]

LLM调用:
form_insert_record(smiles="CCO")
→ 系统自动注入表单数据，执行插入

LLM回复:
"✅ 已成功插入报价记录！流水号：202603020001"
```

### 场景2: 有重复，需确认

```
用户: "插入CCO"

LLM调用:
form_insert_record(smiles="CCO")

工具返回: ⚠️ 检测到 3 条重复记录 [表格]

LLM回复:
"检测到该分子结构已有 3 条记录。
是否仍要新增一条？请回复'确认'或'取消'。"

用户: "确认"

LLM调用:
form_insert_record(smiles="CCO", confirm_duplicate=True)

工具返回: [全字段表单]

LLM回复:
"好的，已为您打开报价记录表单。请填写信息后提交。"

[用户填写表单并提交]
→ 插入成功
```

---

## 🚨 强制规则

### 规则1: 只用 form_insert_record，不混用其他插入工具

```python
# ✅ 正确
form_insert_record(smiles="CCO")

# ❌ 错误 - 不要混用 insert_record
insert_record(table="quotation_records", data={"smiles": "CCO"}, use_form=True)

# ❌ 错误 - 不要混用 smart_insert_record
smart_insert_record(user_input="插入CCO")
```

### 规则2: smiles 参数直接传用户提供的SMILES

```python
# ✅ 正确 - 直接传SMILES字符串
form_insert_record(smiles="CCO")
form_insert_record(smiles="c1ccccc1")
form_insert_record(smiles="C1CC1(CCO)C(F)(F)F")

# ❌ 错误 - 不要传额外参数
form_insert_record(smiles="CCO", data={"requester": "张三"})
```

### 规则3: 确认重复时传原始SMILES + confirm_duplicate=True

```python
# 第1次调用
form_insert_record(smiles="CCO")
→ 返回: "检测到重复，请确认"

# 用户确认后
form_insert_record(smiles="CCO", confirm_duplicate=True)
```

### 规则4: 表单提交后再次调用（系统自动处理）

```python
# 用户提交表单后
form_insert_record(smiles="CCO")
→ 系统检测到表单提交，自动注入数据并插入
```

---

## 🔄 与其他Skills的关系

| Skill | 适用场景 | 工具 |
|-------|---------|------|
| **form-insert（本Skill）** | 只有SMILES，需要表单 | form_insert_record |
| insert-single-record | 用户提供了多个字段信息 | smart_insert_record |
| insert-from-excel | Excel批量导入 | insert_from_excel |
| form-handling | 通用表单处理指南（参考） | insert_record |

---

## 🎓 记忆要点

1. **一个工具**: form_insert_record 是唯一需要的工具
2. **一个参数**: smiles 是核心参数，其余有默认值
3. **三阶段**: 重复检测 → 全字段表单 → 插入
4. **不混用**: 不要和 smart_insert_record / insert_record 混用
