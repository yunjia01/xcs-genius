---
name: insert-single-record
description: |
  插入单条报价记录的专项操作指南。使用smart_insert_record工具一站式完成
  字段提取、映射和插入。当用户请求插入、添加、录入报价记录时使用。
  🔴 专注当前操作: 用户说"插入XXX",直接执行插入,不要输出历史操作结果!
allowed-tools: smart_insert_record
version: 3.0
priority: high
---

# 📘 Skill: Insert Single Record

## 🔴 P0规则 - 专注当前操作 (新增)

**用户说什么,你就做什么,不要重复历史内容!**

- ❌ 用户说"插入XXX" → 不要先输出"✅ 查询完成..."
- ❌ 用户说"添加XXX" → 不要先输出"✅ 之前删除了XXX"
- ✅ **直接执行插入操作**: 调用smart_insert_record() → 显示插入结果

---

## 🎯 使用场景

当用户请求插入、添加、录入单条报价记录时,使用本Skill。

**触发关键词**: 插入、添加、录入、新增、创建、保存

---

## ⚡ 快速执行流程

### Step 1: 调用 smart_insert_record 工具 ✅ 【唯一步骤】

**⚠️⚠️⚠️ 这是唯一需要的步骤 - 一次调用完成所有工作！**

#### 核心原理
`smart_insert_record` 工具会自动完成:
1. ✅ 从用户输入中提取所有字段
2. ✅ 使用确定性规则进行字段映射
3. ✅ 自动识别"已成单"/"未成单"等自然语言
4. ✅ 验证SMILES格式
5. ✅ 检测重复记录
6. ✅ 调用数据库插入

你只需要做一件事: **传递用户的完整原始输入**

#### 标准调用模板
```python
smart_insert_record(
    user_input="<用户的完整原始消息>"  # ← 用户说的原话,一字不改
)
```

#### ✅ 正确示例

```python
# 示例1: 最简单的情况
用户: "插入CCO"
→ smart_insert_record(user_input="插入CCO")

# 示例2: 包含"已成单"
用户: "插入CCO，已成单"
→ smart_insert_record(user_input="插入CCO，已成单")

# 示例3: 完整信息
用户: "插入以下信息：smiles: C1CC1(CCO)C(F)(F)F，需求方：甲，申请报价人：乙，报价人：丙，报价金额：5000，已成单"
→ smart_insert_record(user_input="插入以下信息：smiles: C1CC1(CCO)C(F)(F)F，需求方：甲，申请报价人：乙，报价人：丙，报价金额：5000，已成单")

# 示例4: 使用"未成单"
用户: "新增分子CCO，客户张三公司，未成单"
→ smart_insert_record(user_input="新增分子CCO，客户张三公司，未成单")

# 示例5: 明确指定 is_deal 值
用户: "插入CCO，是否成单：1"
→ smart_insert_record(user_input="插入CCO，是否成单：1")
```

#### ⚠️ 关键原则

1. **传递完整的用户输入** - 不要修改、不要提取、不要转换
2. **包含用户的所有描述** - 即使有些字段你认为"不重要"
3. **保持原始表达** - 用户说"已成单"就传"已成单",工具会自动转换为`is_deal:1`
4. **不要手动构造data** - 工具内部会处理所有字段映射

---

### Step 2: 处理工具返回结果 ✅ 【必做】

⚠️⚠️⚠️ **P0 规则**: 工具执行后只输出一句简短确认（不超过10字），然后立即停止！
- ✅ 插入成功 → "插入完成"
- ✅ 表单弹出 → "请填写表单"
- ✅ 重复检测 → "请确认是否继续插入"
- ❌ 禁止再次调用工具（一次操作 = 一次工具调用）
- ❌ 禁止复述工具返回的表格、重复记录详情

根据工具返回内容，采取相应行动：

#### 情况A: 返回表单（缺少必填字段）

**工具返回**:
```
📝 检测到缺少 N 个必填字段
<表单JSON>
```

**LLM行动**:
```
"已为您打开补全表单，请填写缺失信息。
已提供的信息已自动填充，您只需补充缺失字段后提交。"
```

**⚠️ 重要**: 
- ✅ 等待用户填写表单
- ❌ 不要再次调用任何工具
- ✅ 表单提交后，系统会自动处理

---

#### 情况B: 返回重复SMILES警告

**工具返回**:
```
⚠️ 检测到重复SMILES！
[显示已存在记录和待插入数据]
如需继续插入,请回复"确认"
```

**LLM行动**:
```
"检测到该分子结构在系统中已有记录。
是否仍要插入这条重复的记录？请回复'确认'或'取消'。"
```

**下一步**: 
- 用户确认 → `smart_insert_record(user_input="原始输入", confirm_duplicate=True)`
- 用户取消 → 告知已取消

⚠️ **关键**: 第二次调用时,必须传递 `confirm_duplicate=True` 参数

---

#### 情况C: 返回错误

**工具返回**:
```
[ERROR] SMILES格式无效: ...
```

**LLM行动**:
```
"抱歉，提供的分子结构格式无效。请提供正确的SMILES格式。"
```

---

#### 情况D: 返回成功

**工具返回**:
```
✅ 成功插入报价记录
```

**LLM行动**:
```
"✅ 已成功添加报价记录！"
```

---

## 🚨 强制规则（不可违反）

### 规则1: 必须传递完整的user_input

```python
# ✅ 正确 - 传递用户的完整原始输入
smart_insert_record(user_input="插入CCO，客户张三，金额5000，已成单")

# ❌ 错误 - 修改或简化了用户输入
smart_insert_record(user_input="插入CCO")  # 丢失了其他信息

# ❌ 错误 - 手动构造了data参数（不需要！）
smart_insert_record(user_input="插入CCO", data={"smiles": "CCO"})
```

**记忆口诀**: **"用户说什么,我就传什么"**

---

### 规则2: 不要手动提取或转换字段

```python
# 用户: "插入CCO，已成单"

# ❌ 错误做法 - 尝试手动映射
data = {"smiles": "CCO", "is_deal": 1}
smart_insert_record(user_input="...", data=data)

# ✅ 正确做法 - 让工具自动处理
smart_insert_record(user_input="插入CCO，已成单")
```

**原则**: 工具内部有确定性规则,比LLM的"猜测"更可靠

---

### 规则3: 重复确认时传递confirm_duplicate=True

```python
# 第1次调用
smart_insert_record(user_input="插入CCO，客户张三")
→ 返回: "检测到重复,请确认"

# 用户确认后
smart_insert_record(
    user_input="插入CCO，客户张三",  # 相同的输入
    confirm_duplicate=True             # 增加确认标志
)
```

---

### 规则4: 不要混用smart_insert_record和insert_record

```python
# ❌ 错误 - 第1次用smart_insert_record,第2次用insert_record
第1次: smart_insert_record(user_input="...")
第2次: insert_record(table="...", data={...}, confirm_duplicate=True)  # 错误!

# ✅ 正确 - 始终使用smart_insert_record
第1次: smart_insert_record(user_input="...")
第2次: smart_insert_record(user_input="...", confirm_duplicate=True)
```

---

## ❌ 反例：常见错误模式

### 错误1: 尝试分两步执行 
```python
# ❌ 错误 - 不要先提取再插入
第1步: extract_data_values(...)  # 不需要!
第2步: insert_record(...)         # 不需要!

# ✅ 正确 - 一步到位
smart_insert_record(user_input="...")
```

---

### 错误2: 手动构造data字典
```python
# 用户: "插入CCO，已成单"

# ❌ 错误 - 自己判断is_deal=1
data = {"smiles": "CCO", "is_deal": 1}
smart_insert_record(data=data)

# ✅ 正确 - 传原话,让工具识别
smart_insert_record(user_input="插入CCO，已成单")
```

---

### 错误3: 修改用户输入
```python
# 用户: "插入CCO，已成单，客户张三"

# ❌ 错误 - 提取关键词
smart_insert_record(user_input="CCO 已成单")

# ✅ 正确 - 原封不动传递
smart_insert_record(user_input="插入CCO，已成单，客户张三")
```

---

### 错误4: 重复确认时调用错误的工具
```python
# ❌ 错误 - 切换到insert_record
insert_record(table="...", data={...}, confirm_duplicate=True)

# ✅ 正确 - 继续使用smart_insert_record
smart_insert_record(user_input="...", confirm_duplicate=True)
```

---

## 📊 完整流程示例

### 场景1: 信息完整,直接成功

```
用户: "插入CCO，客户张三，申请人李四，报价人王五，金额5000，已成单"

LLM调用:
smart_insert_record(user_input="插入CCO，客户张三，申请人李四，报价人王五，金额5000，已成单")

工具返回: ✅ 成功插入报价记录

LLM回复:
"✅ 已成功添加报价记录！"
```

---

### 场景2: 信息不完整,生成表单

```
用户: "插入CCO"

LLM调用:
smart_insert_record(user_input="插入CCO")

工具返回: 📝 检测到缺少 4 个必填字段 [表单JSON]

LLM回复:
"已为您打开补全表单，请填写缺失信息。"

[等待用户填写并提交表单...]
```

---

### 场景3: 重复SMILES,需要确认

```
用户: "插入CCO，客户张三"

LLM调用:
smart_insert_record(user_input="插入CCO，客户张三")

工具返回: ⚠️ 检测到重复SMILES！

LLM回复:
"检测到该分子结构在系统中已有记录。
是否仍要插入？请回复'确认'或'取消'。"

用户: "确认"

LLM调用:
smart_insert_record(user_input="插入CCO，客户张三", confirm_duplicate=True)

工具返回: ✅ 成功插入报价记录

LLM回复:
"✅ 已确认插入重复记录！"
```

---

## 🎓 记忆要点

1. **一次调用,完成全部** - smart_insert_record是全能工具
2. **原话传递,不要转换** - user_input必须是用户的完整原始输入
3. **工具比LLM可靠** - 字段映射交给确定性代码,不要自己猜
4. **重复确认要传flag** - confirm_duplicate=True是关键

---

## 🔄 与其他Skills的配合

- 如果用户上传了Excel文件,应使用 `batch-insert-records` Skill
- 如果用户上传了CDXML文件,应先提取SMILES再使用本Skill
- 如果用户想修改已有记录,应使用 `record-update` Skill
- 如果用户想删除记录,应使用 `record-deletion` Skill

---

**最后提醒**: 本Skill的核心是"简单"—— 一次工具调用,传递完整原话,剩下的交给代码。不要过度思考,不要手动映射,不要分步执行。
