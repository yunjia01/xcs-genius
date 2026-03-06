---
name: data-validation
description: |
  数据验证规则和字段规范。包括必填字段检查、类型转换、字段别名映射、
  长度限制等所有数据验证相关规则。当插入或更新数据时使用本技能。
allowed-tools: insert_record, update_record, insert_from_excel
version: 1.0
---

# 数据验证规则

## 📋 quotation_records表字段规范

### 必填字段

| 字段名 | 类型 | 限制 | 说明 |
|--------|------|------|------|
| `smiles` | 字符串 | 1-2000字符 | 分子结构SMILES，会自动验证合法性 |
| `requester` | 字符串 | 1-200字符 | 需求方/客户名称 |
| `applicant` | 字符串 | 1-100字符 | 申请报价人姓名 |
| `quoter` | 字符串 | 1-100字符 | 报价人姓名 |
| `quotation_amount` | 浮点数 | > 0 | 报价金额（元），必须大于0 |
| `is_deal` | 整数 | 0或1 | 是否成单（0=未成单，1=已成单） |

### 可选字段

| 字段名 | 类型 | 限制 | 说明 |
|--------|------|------|------|
| `application_time` | 字符串 | 日期时间格式 | 申请报价时间 |
| `quotation_time` | 字符串 | 日期时间格式 | 报价时间 |
| `quotation_files` | 字符串 | 文件路径 | 报价文件附件 |
| `qc_files` | 字符串 | 文件路径 | QC数据文件 |
| `final_report_files` | 字符串 | 文件路径 | Final Report文件 |
| `other_files` | 字符串 | 文件路径 | 其他附件 |

### 自动字段（无需用户提供）

| 字段名 | 类型 | 生成规则 | 说明 |
|--------|------|---------|------|
| `id` | 字符串 | YYYYMMDD0001 | 流水号，系统自动生成 |
| `canonical_smiles` | 字符串 | 自动标准化 | 标准化SMILES，用于重复检测 |

## 🔄 字段别名映射

用户可以使用多种表达方式，系统会自动映射到标准字段名：

### 核心字段别名

```python
# smiles（分子结构）
别名: "SMILES", "smiles", "分子结构", "结构式", "化学式"
→ 映射到: smiles

# requester（需求方）
别名: "需求方", "客户", "客户名称", "委托方", "requester"
→ 映射到: requester

# applicant（申请报价人）
别名: "申请报价人", "申请人", "申请者", "applicant"
→ 映射到: applicant

# quoter（报价人）
别名: "报价人", "报价者", "quoter"
→ 映射到: quoter

# quotation_amount（报价金额）
别名: "报价金额", "金额", "价格", "报价", "quotation_amount", "amount"
→ 映射到: quotation_amount

# is_deal（是否成单）
别名: "是否成单", "成单", "成交", "是否成交", "is_deal"
→ 映射到: is_deal
```

### 别名使用示例

```python
# 用户输入（使用别名）
data = {
    "分子结构": "CCO",
    "客户": "张三公司",
    "申请人": "李四",
    "报价人": "王五",
    "价格": 5000,
    "成单": 0
}

# 系统自动映射为
data_mapped = {
    "smiles": "CCO",
    "requester": "张三公司",
    "applicant": "李四",
    "quoter": "王五",
    "quotation_amount": 5000,
    "is_deal": 0
}
```

## ✅ 数据类型转换

### 1. quotation_amount（报价金额）

**接受的输入**：
```python
# 整数
5000 → 5000.0

# 浮点数
5000.5 → 5000.5

# 字符串数字
"5000" → 5000.0
"5000.5" → 5000.5
```

**验证规则**：
```python
✅ 合法：
- 5000
- 5000.5
- "5000"

❌ 非法：
- 0 (必须>0)
- -100 (不能为负)
- "abc" (非数字)
- None (必填)
```

### 2. is_deal（是否成单）

**接受的输入**：
```python
# 整数
0 → 0 (未成单)
1 → 1 (已成单)

# 字符串
"0" → 0
"1" → 1
```

**验证规则**：
```python
✅ 合法：
- 0, "0"  (未成单)
- 1, "1"  (已成单)

❌ 非法：
- 2, "2"  (只能是0或1)
- "是", "否" (不支持中文)
- True, False (不支持布尔值)
- "yes", "no" (不支持英文)
```

### 3. 文本字段（requester, applicant, quoter）

**自动处理**：
```python
# 去除首尾空白
" 张三 " → "张三"

# 空字符串检查
"" → Error: 不能为空
"   " → Error: 不能为空（只有空格）
```

**长度限制**：
```python
requester: 1-200字符
applicant: 1-100字符
quoter: 1-100字符

# 超长拒绝
"A" * 201 → Error: 长度超过限制
```

### 4. SMILES字段

**验证流程**：
```python
输入SMILES
    ↓
1. 检查是否为字符串
    ↓
2. 去除首尾空白
    ↓
3. 检查是否为空
    ↓
4. 检查长度（≤2000字符）
    ↓
5. RDKit验证SMILES合法性
    ↓
6. 生成canonical_smiles（标准化）
    ↓
7. 通过验证
```

## 🚨 常见验证错误和处理

### 错误1：缺少必填字段

**错误信息**：
```
❌ 缺少必填信息！
必填字段: smiles, requester, applicant, quoter, quotation_amount, is_deal
当前缺少: applicant, quoter, quotation_amount
```

**解决方案**：
使用交互式表单让用户补全信息（详见 `form-handling` Skill）。
系统会自动检测缺失字段并生成表单。

### 错误2：字段类型错误

**错误信息**：
```
❌ 字段类型错误！
- quotation_amount: 必须是数字，收到: "abc"
- is_deal: 必须是0或1，收到: 2
```

**解决方案**：
```python
# 确保类型正确
data = {
    "quotation_amount": 5000,  # 数字，不是字符串"五千"
    "is_deal": 0  # 0或1，不是2或"是"
}
```

### 错误3：SMILES非法

**错误信息**：
```
❌ SMILES格式错误！
SMILES: "ABC123"
原因: 无法解析的化学结构
```

**解决方案**：
```
1. 检查SMILES拼写
2. 使用ChemDraw等工具生成标准SMILES
3. 或上传CDXML/MOL文件让系统提取
```

### 错误4：字段过长

**错误信息**：
```
❌ 字段长度超过限制！
- requester: 长度201字符，限制200字符
- smiles: 长度2100字符，限制2000字符
```

**解决方案**：
```python
# 缩短字段内容
data = {
    "requester": "张三公司（北京分公司）"  # ← 控制在200字符内
}
```

## 📊 Excel导入的额外验证

### Excel列名映射

系统会自动识别Excel中的列名（支持中英文别名）：

```
Excel列名 → 数据库字段名

SMILES / 分子结构 / 结构式 → smiles
需求方 / 客户 → requester
申请报价人 / 申请人 → applicant
报价人 → quoter
报价金额 / 金额 / 价格 → quotation_amount
是否成单 / 成单 / 成交 → is_deal
```

### Excel数据验证

```python
# Excel导入时会逐行验证
insert_from_excel(
    table="quotation_records",
    file_path="data.xlsx"
)

# 验证流程：
1. 检查列名是否可识别
2. 逐行验证必填字段
3. 逐行验证数据类型
4. 检测重复SMILES
5. 返回验证报告
```

### 重复处理

```python
# 首次导入（预检）
insert_from_excel(table="quotation_records", file_path="data.xlsx")
# → 返回："检测到3条重复SMILES，是否继续？"

# 用户选择跳过重复
insert_from_excel(
    table="quotation_records",
    file_path="data.xlsx",
    handle_duplicates="skip"  # 跳过重复行
)

# 用户允许重复（同一分子的不同报价）
insert_from_excel(
    table="quotation_records",
    file_path="data.xlsx",
    handle_duplicates="allow"  # 允许插入重复
)
```

## 💡 最佳实践

### 1. 数据预处理

在调用工具前，先处理数据：

```python
# ❌ 不推荐：直接使用原始数据
data = {
    "smiles": " CCO ",  # 有空格
    "quotation_amount": "5000元",  # 带单位
    "is_deal": "是"  # 中文
}

# ✅ 推荐：预处理数据
data = {
    "smiles": "CCO",  # 去除空格
    "quotation_amount": 5000,  # 转换为数字
    "is_deal": 1  # 转换为0/1
}
```

### 2. 错误处理

```python
# 捕获验证错误并友好提示
try:
    insert_record(table="quotation_records", data=data)
except ValidationError as e:
    # 提取错误信息
    errors = []
    for error in e.errors():
        field = error['loc'][0]
        message = error['msg']
        errors.append(f"- {field}: {message}")
    
    # 友好提示用户
    return f"❌ 数据验证失败：\n" + "\n".join(errors)
```

## 💡 最佳实践

### 1. 字段验证前置

### 2. 使用字段别名

### 3. 优先使用表单

当信息不完整时，优先使用交互式表单（详见 `form-handling` Skill），
而不是手动逐个验证字段。

## 🎯 关键要点

1. **必填字段**: smiles, requester, applicant, quoter, quotation_amount, is_deal
2. **类型转换**: quotation_amount自动转float，is_deal必须0/1
3. **别名支持**: 用户可用中英文任意别名，系统自动映射
4. **长度限制**: requester(200), applicant(100), quoter(100), smiles(2000)
5. **自动生成**: id（流水号）和canonical_smiles由系统生成
6. **表单功能**: 详见 `form-handling` Skill（本Skill不涉及表单逻辑）

---

**版本**: 1.1  
**更新日期**: 2026-02-25  
**适用场景**: 所有插入、更新、Excel导入操作的数据验证  
**职责范围**: 仅数据格式验证，表单逻辑请参考 `form-handling` Skill
