---
name: record-update
description: |
  记录更新操作的完整指南。包括普通字段更新、文件字段追加、预览确认流程、
  批量更新等场景的详细规范。防止LLM混淆更新模式或跳过确认步骤。
  🔴 专注当前操作: 用户说"更新XXX",直接执行更新,不要输出历史操作结果!
allowed-tools: update_record
version: 2.0
priority: critical
---

# 记录更新操作指南

## 🔴 P0规则 - 专注当前操作 (新增)

**用户说什么,你就做什么,不要重复历史内容!**

- ❌ 用户说"将 202602280026改为成单" → 不要先输出"✅ Excel批量插入完成..."
- ❌ 用户说"更新XXX" → 不要先输出"✅ 查询完成..."
- ✅ **直接执行更新操作**: 调用update_record(confirm=False) → 显示预览 → 停止

**示例**:
```
用户: "将 202602280026改为成单"

✅ 正确做法:
update_record(
    table="quotation_records",
    record_id="202602280026",
    updates={"is_deal": 1},
    confirm=False
)
→ 输出更新预览
→ 停止,等待用户确认

❌ 错误做法:
先输出: "✅ Excel批量插入完成 - 成功插入 3 条记录..."
然后才: update_record(...)
→ 用户会困惑: "我要更新,为什么显示Excel结果?"
```

---

## 🎯 三种更新模式

### 模式1：普通字段更新（覆盖模式）

**场景**：更新报价金额、客户名称等普通字段

**特点**：新值直接覆盖旧值

**示例**：
```python
# 用户："把记录202602240001的报价金额改为10000"

# Step 1: 预览变更（必须）
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_amount": 10000},
    confirm=False  # ← 首次调用必须False
)
# → 系统返回预览：
#   字段: quotation_amount
#   旧值: 5000
#   新值: 10000
#   
#   是否确认更新？

# → **停止，等待用户确认**

# Step 2: 用户确认后执行
# 用户："确认"
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_amount": 10000},
    confirm=True  # ← 用户确认后才True
)
# → 系统返回：✅ 已更新记录 202602240001
```

### 模式2：文件字段追加（自动append）

**场景**：添加报价文件、QC数据等附件

**特点**：新文件自动追加到现有列表，不会覆盖

**文件字段**（4个特殊字段）：
- `quotation_files` - 报价文件
- `qc_files` - QC数据
- `final_report_files` - Final Report
- `other_files` - 其他附件

**示例**：
```python
# 用户："给记录202602240001添加报价文件 report.pdf"

# Step 1: 预览（系统会显示追加效果）
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_files": ["report.pdf"]},  # ← 只传新文件
    confirm=False
)
# → 系统返回：
#   字段: quotation_files
#   原有文件: ["quote1.pdf", "quote2.xlsx"]
#   新增文件: ["report.pdf"]
#   合并后: ["quote1.pdf", "quote2.xlsx", "report.pdf"]
#   
#   是否确认？

# → **停止，等待用户确认**

# Step 2: 执行
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_files": ["report.pdf"]},
    confirm=True
)
# → ✅ 已添加文件到记录
```

**⚠️ 关键注意**：
```python
# ✅ 正确：只传新文件
updates={"quotation_files": ["new.pdf"]}

# ❌ 错误：不要手动合并列表
updates={"quotation_files": ["old1.pdf", "old2.pdf", "new.pdf"]}

# 系统会自动处理追加逻辑！
```

### 模式3：批量更新（多字段）

**场景**：同时更新多个字段

**混合模式**：
- 普通字段：覆盖模式
- 文件字段：追加模式

**示例**：
```python
# 用户："更新记录202602240001，金额改为10000，成单状态改为1，添加QC文件qc.pdf"

# Step 1: 预览
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={
        "quotation_amount": 10000,    # 覆盖模式
        "is_deal": 1,                  # 覆盖模式
        "qc_files": ["qc.pdf"]         # 追加模式
    },
    confirm=False
)
# → 系统返回：
#   将更新以下字段：
#   1. quotation_amount: 5000 → 10000
#   2. is_deal: 0 → 1
#   3. qc_files: [] → ["qc.pdf"] (追加)
#   
#   是否确认？

# → **停止，等待用户确认**

# Step 2: 执行
update_record(..., confirm=True)
```

## 🔄 预览确认流程（P0规则）

### 标准流程图

```
┌─────────────────────────────────────┐
│ 用户："更新金额为10000"              │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ LLM调用：update_record(              │
│   ..., confirm=False                 │
│ )                                    │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ 工具返回：预览变更内容                │
│ - 旧值 vs 新值                       │
│ - 影响字段                           │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ LLM输出："请确认以下变更..."         │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ ⚠️ **停止，等待用户响应**             │
│ （不要继续执行任何操作）              │
└──────────────┬──────────────────────┘
               ↓
         [用户响应]
               ↓
┌─────────────────────────────────────┐
│ 用户："确认"                          │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ LLM调用：update_record(              │
│   ..., confirm=True                  │
│ )                                    │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ 工具返回：✅ 更新成功                 │
└──────────────┬──────────────────────┘
               ↓
┌─────────────────────────────────────┐
│ LLM输出："✅ 已更新记录"              │
└─────────────────────────────────────┘
```

---

## ⚠️⚠️⚠️ 用户确认后的处理（P0规则）

### 关键问题：用户说"确认"后，LLM应该做什么？

**场景**: 第1轮预览后，用户回复"确认"、"执行"、"好的"等

**LLM必须做**:
```python
# ✅ 正确：调用confirm=True
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_amount": 10000},
    confirm=True  # ← 用户确认后必须是True
)
```

**LLM禁止做**:
```python
# ❌❌❌ 错误：又调用confirm=False
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_amount": 10000},
    confirm=False  # ← 错误！会再次预览
)
```

---

### 识别用户确认的关键词

| 用户回复 | LLM动作 | 说明 |
|---------|---------|------|
| "确认" | `confirm=True` | ✅ 执行更新 |
| "执行" | `confirm=True` | ✅ 执行更新 |
| "好的" | `confirm=True` | ✅ 执行更新 |
| "可以" | `confirm=True` | ✅ 执行更新 |
| "ok" | `confirm=True` | ✅ 执行更新 |
| "是的" | `confirm=True` | ✅ 执行更新 |
| "继续" | `confirm=True` | ✅ 执行更新 |
| "取消" | 不调用工具 | ❌ 回复"已取消更新" |
| "不要" | 不调用工具 | ❌ 回复"已取消更新" |
| "算了" | 不调用工具 | ❌ 回复"已取消更新" |

---

### 完整示例（强化版）

```
第1轮:
  用户: "把记录202602240001的金额改为10000"
  
  LLM: update_record(
           table="quotation_records",
           record_id="202602240001",
           updates={"quotation_amount": 10000},
           confirm=False  # ← 第1轮：预览
       )
  
  工具: 返回预览
        旧值: 5000
        新值: 10000
  
  LLM: "预览变更：金额 5000 → 10000，请确认是否执行"
  
  ⚠️ **停止，等待用户响应**

第2轮:
  用户: "确认"  ← 用户确认！
  
  ✅ LLM识别：用户说"确认" → 必须调用confirm=True
  
  LLM: update_record(
           table="quotation_records",
           record_id="202602240001",
           updates={"quotation_amount": 10000},
           confirm=True  # ← 第2轮：执行（True！）
       )
  
  工具: ✅ 更新成功
  
  LLM: "✅ 已更新记录202602240001，金额已改为10000"
```

---

### ❌❌❌ 常见错误（必须避免）

#### 错误1：用户确认后又调用confirm=False

```
第1轮: 
  LLM: update_record(..., confirm=False) → 预览 ✅
  LLM: "请确认..."

第2轮:
  用户: "确认"
  
  LLM: update_record(..., confirm=False) ❌❌❌ 错误！
       ↑ 又预览了，没有执行
  
  LLM: "已生成预览...请确认" ❌❌❌ 死循环
```

**为什么会犯这个错误**:
- LLM没有识别出"用户说'确认'"应该触发`confirm=True`
- LLM以为需要再次生成预览

**如何避免**:
- ✅ 看到用户回复"确认"、"执行"、"好的" → 立即调用`confirm=True`
- ❌ 不要再次调用`confirm=False`
- ❌ 不要说"已生成预览"（应该说"已执行更新"）

---

#### 错误2：用户取消后仍然调用工具

```
第2轮:
  用户: "取消" 或 "不要更新了"
  
  LLM: update_record(..., confirm=True) ❌ 错误！用户已取消
```

**正确做法**:
```
第2轮:
  用户: "取消"
  
  LLM: 不调用任何工具 ✅
  LLM: "已取消更新操作，没有修改记录" ✅
```

---

### 流程对比（正确 vs 错误）

**✅ 正确流程**:
```
第1轮: confirm=False → 预览
第2轮: 用户"确认" → confirm=True → 执行 ✅
```

**❌ 错误流程（死循环）**:
```
第1轮: confirm=False → 预览
第2轮: 用户"确认" → confirm=False → 又预览 ❌
第3轮: 用户"确认" → confirm=False → 又预览 ❌
...永远在预览，永远不执行
```

---

### 检查清单（LLM自查）

在第2轮（用户响应后）调用工具前，检查：

- [ ] 用户是否说了"确认"/"执行"/"好的"等？
  - ✅ 是 → `confirm=True`
  - ❌ 否，说了"取消" → 不调用工具

- [ ] 我要传的`confirm`参数是什么？
  - ✅ `confirm=True` → 正确
  - ❌ `confirm=False` → 错误！会再次预览

- [ ] 这是第几轮？
  - 第1轮（用户请求更新） → `confirm=False`
  - 第2轮（用户确认后） → `confirm=True`

---

## ⚠️ 常见错误案例

#### 错误1：跳过预览

```python
# ❌ 错误：第一次调用就用confirm=True
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_amount": 10000},
    confirm=True  # ← 错误！第一次必须False
)

# ✅ 正确：分两轮
# 第1轮：预览
update_record(..., confirm=False)
# [停止等待]
# 第2轮：执行
update_record(..., confirm=True)
```

#### 错误2：同一轮连续调用

```python
# ❌ 错误：在同一个回复中连续调用
update_record(..., confirm=False)
# 看到返回结果后立即...
update_record(..., confirm=True)  # ← 错误！必须等待用户确认

# ✅ 正确：分成两轮对话
# 第1轮（LLM回复）
update_record(..., confirm=False)
# [输出预览给用户，停止]

# 第2轮（新的用户消息 + LLM回复）
update_record(..., confirm=True)
```

#### 错误3：文件字段手动合并

```python
# ❌ 错误：尝试手动合并文件列表
# 查询记录，获取现有文件
existing_files = ["file1.pdf", "file2.pdf"]
# 手动合并
new_files = existing_files + ["new.pdf"]
update_record(..., updates={"quotation_files": new_files})

# ✅ 正确：只传新文件，系统自动追加
update_record(..., updates={"quotation_files": ["new.pdf"]})
```

## 📁 文件字段的特殊处理

### 文件路径自动解析

系统会自动在多个位置查找文件：

```
用户提供文件名："report.pdf"
    ↓
系统查找顺序：
1. /opt/nfs-share/attachments/{record_id}/report.pdf  ← 全局永久目录
2. {context_path}/report.pdf  ← 会话临时目录
3. 模糊匹配：report_*.pdf  ← 带UUID后缀的文件
    ↓
找到真实路径：/opt/nfs-share/attachments/202602240001/report_abc123.pdf
    ↓
存储到数据库：只保存纯文件名 "report.pdf"（不含路径和UUID）
```

### 文件自动归档

```
更新确认后（confirm=True）：
    ↓
系统自动执行：
1. 复制文件：临时目录 → 全局永久目录
2. 添加UUID后缀：report.pdf → report_abc123.pdf
3. 更新数据库：只记录纯文件名 "report.pdf"
    ↓
结果：
- 文件安全归档到 /opt/nfs-share/attachments/{record_id}/
- 数据库中保持简洁的文件名
- 前端可以通过record_id + filename访问文件
```

### 文件不存在的处理

```python
# 如果用户提供的文件找不到

# Step 1: 列出可用文件
list_files(context_path=<path>, pattern="*.pdf")
# → 返回："找到以下PDF文件：
#         1. report.pdf
#         2. summary.pdf
#         3. analysis.pdf"

# Step 2: 提示用户选择
"未找到文件 'xxx.pdf'，但找到以下文件：
1. report.pdf
2. summary.pdf
请问您要添加哪个文件？"

# Step 3: 用户确认后更新
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_files": ["report.pdf"]},
    confirm=False
)
```

## 🎨 用户表达 → 更新模式映射

| 用户说的话 | 识别为 | 更新模式 | 调用示例 |
|-----------|--------|---------|---------|
| "改金额为10000" | 普通字段 | 覆盖 | `updates={"quotation_amount": 10000}` |
| "修改客户为ABC公司" | 普通字段 | 覆盖 | `updates={"requester": "ABC公司"}` |
| "添加报价文件xxx.pdf" | 文件字段 | 追加 | `updates={"quotation_files": ["xxx.pdf"]}` |
| "补充QC数据" | 文件字段 | 追加 | `updates={"qc_files": ["qc.pdf"]}` |
| "成单状态改为1" | 普通字段 | 覆盖 | `updates={"is_deal": 1}` |
| "更改Batch ID" | 普通字段 | 覆盖 | `updates={"batch_id": "新批次号"}` |

## 🎯 记录定位方式

### 方式1：通过record_id（推荐）

```python
# 用户："更新记录202602240001的金额"
update_record(
    table="quotation_records",
    record_id="202602240001",  # ← 流水号定位
    updates={"quotation_amount": 10000},
    confirm=False
)
```

### 方式2：通过conditions（多记录更新）

```python
# 用户："把客户ABC的所有记录的成单状态改为1"
update_record(
    table="quotation_records",
    conditions={"requester": "ABC"},  # ← 条件定位
    updates={"is_deal": 1},
    confirm=False
)
# → 系统返回：
#   找到3条匹配记录
#   将更新这3条记录的is_deal字段
#   是否确认？
```

**⚠️ 批量更新风险**：
- 影响多条记录时，系统会明确告知数量
- 预览时会显示所有受影响的记录
- 确认后才执行

---

## 📊 批量更新预览规则（P0规则）

批量更新（通过 `conditions` 匹配多条记录）时，预览格式根据记录数量自动调整：

### 小批量（≤ 10 条）

**预览格式**：显示所有记录的详细信息

```python
# 匹配 5 条记录
update_record(
    table="quotation_records",
    conditions={"requester": "ABC"},
    updates={"is_deal": 1},
    confirm=False
)

# → 输出：
"✅ 找到 5 条匹配记录，将更新以下字段：
- is_deal: 0 → 1

预览受影响的记录：
1. 202602240001 - ABC - CCO - ¥5,000
2. 202602240002 - ABC - CCCO - ¥6,000
3. 202602240003 - ABC - C1CCCCC1 - ¥7,000
4. 202602240004 - ABC - C1CC1 - ¥8,000
5. 202602240005 - ABC - CC(C)O - ¥9,000

是否确认更新？"
```

---

### 中批量（11-50 条）

**预览格式**：显示前 10 条详细信息 + 剩余数量统计

```python
# 匹配 25 条记录
update_record(
    table="quotation_records",
    conditions={"is_deal": 0},
    updates={"is_deal": 1},
    confirm=False
)

# → 输出：
"⚠️ 批量更新提示

找到 25 条匹配记录，将更新以下字段：
- is_deal: 0 → 1

预览前 10 条受影响的记录：
1. 202602240001 - ABC - CCO - ¥5,000
2. 202602240002 - ABC - CCCO - ¥6,000
3. 202602240003 - DEF - C1CCCCC1 - ¥7,000
4. 202602240004 - GHI - C1CC1 - ¥8,000
5. 202602240005 - JKL - CC(C)O - ¥9,000
6. 202602240006 - MNO - CCCCO - ¥4,500
7. 202602240007 - PQR - C1CCCC1 - ¥5,500
8. 202602240008 - STU - CC(O)C - ¥6,500
9. 202602240009 - VWX - CCCCCC - ¥7,500
10. 202602240010 - YZA - C1CCC1 - ¥8,500

（还有 15 条记录将被更新，未在上方显示）

💡 提示：这是一个批量更新操作，请确认：
1. 更新条件是否正确
2. 更新字段和值是否准确

是否确认更新？"
```

---

### 大批量（> 50 条）⚠️⚠️

**预览格式**：显示前 5 条详细信息 + 严重警告

```python
# 匹配 120 条记录
update_record(
    table="quotation_records",
    conditions={"quotation_amount__lt": 1000},
    updates={"is_deal": 0},
    confirm=False
)

# → 输出：
"⚠️⚠️ 大批量更新警告！

此操作将更新 120 条记录！

将变更字段：
- is_deal: 1 → 0

预览前 5 条受影响的记录：
1. 202602240001 - ABC - CCO - ¥500
2. 202602240005 - DEF - CCCO - ¥600
3. 202602240012 - GHI - C1CCCCC1 - ¥700
4. 202602240023 - JKL - C1CC1 - ¥800
5. 202602240034 - MNO - CC(C)O - ¥900

（还有 115 条记录将被更新，未在上方显示）

⚠️⚠️ 强烈建议：
1. 再次确认更新条件是否正确
   当前条件：quotation_amount < 1000
2. 是否需要更精确的筛选条件？
3. 考虑分批更新（例如按客户分批）

💡 如果条件正确，请明确回复：
'确认批量更新' 或 '确认更新 120 条记录'

如需取消，请回复：'取消'"
```

**二次确认要求**：
- 匹配记录 > 50 条时，要求用户明确回复"确认批量更新"
- 不接受简单的"确认"或"好的"
- 必须包含"批量更新"或具体数量

```python
# 用户回复：
# ✅ "确认批量更新" → 执行
# ✅ "确认更新120条记录" → 执行
# ❌ "确认" → 要求明确回复
# ❌ "好的" → 要求明确回复
# ✅ "取消" → 取消操作
```

---

### 极大批量（> 200 条）⚠️⚠️⚠️

**额外建议**：分批更新

```python
# 匹配 500 条记录
update_record(
    table="quotation_records",
    conditions={"is_deal": 0},
    updates={"loss_reason": "长期未跟进"},
    confirm=False
)

# → 输出：
"⚠️⚠️⚠️ 极大批量更新警告！

此操作将更新 500 条记录！

这是一个非常大的批量操作，强烈建议分批更新：

方案1：按客户分批更新
例如：
- '更新客户ABC的未成单记录'
- '更新客户DEF的未成单记录'
...

方案2：按时间分批更新
例如：
- '更新2024年1月的未成单记录'
- '更新2024年2月的未成单记录'
...

方案3：按金额分批更新
例如：
- '更新金额<5000的未成单记录'
- '更新金额5000-10000的未成单记录'
...

如果仍要一次性更新 500 条记录：
请回复 '我确认一次性更新 500 条记录'

如需取消，请回复：'取消'"
```

## 💡 最佳实践

### 1. 永远先预览

```python
# ✅ 标准流程（永远正确）
# Step 1: 预览
update_record(..., confirm=False)
# [停止，等待用户]
# Step 2: 执行
update_record(..., confirm=True)

# ❌ 永远不要跳过预览
update_record(..., confirm=True)  # 第一次调用
```

### 2. 文件字段只传新增部分

```python
# ✅ 正确：只传新文件
updates={"quotation_files": ["new.pdf"]}

# ❌ 错误：手动合并旧文件
updates={"quotation_files": ["old1.pdf", "old2.pdf", "new.pdf"]}

# 系统会自动处理追加！
```

### 3. 使用字段别名

```python
# 用户可能使用各种表达
updates={
    "金额": 10000,      # → quotation_amount
    "客户": "ABC",      # → requester
    "成单": 1           # → is_deal
}
# 系统会自动映射到标准字段名
```

### 4. 批量更新要明确告知（遵循预览规则）

```python
# 小批量（≤10条）：显示所有记录
update_record(
    table="quotation_records",
    conditions={"requester": "ABC"},
    updates={"is_deal": 1},
    confirm=False
)
# → 输出：
"✅ 找到 3 条记录，将更新 is_deal → 1
1. 202602240001 - ABC - CCO - ¥5000
2. 202602240002 - ABC - CCCO - ¥6000
3. 202602240003 - ABC - C1CCCCC1 - ¥7000
是否确认？"

# 中批量（11-50条）：显示前10条 + 剩余统计
# 大批量（>50条）：显示前5条 + 严重警告 + 二次确认
# 极大批量（>200条）：建议分批更新
```

## ⚠️ 常见问题处理

### Q1: 找不到要更新的记录

```python
update_record(
    table="quotation_records",
    record_id="不存在的ID",
    updates={"quotation_amount": 10000},
    confirm=False
)
# → 系统返回：
"❌ 未找到记录：不存在的ID

💡 建议：
1. 检查流水号是否正确
2. 先查询确认记录存在：
   query_records(conditions={...})"
```

### Q2: 文件不存在

```python
update_record(
    table="quotation_records",
    record_id="202602240001",
    updates={"quotation_files": ["不存在.pdf"]},
    confirm=False
)
# → 系统返回：
"❌ 未找到文件：不存在.pdf

💡 建议：
1. 列出可用文件：list_files(pattern='*.pdf')
2. 确认文件名拼写
3. 检查文件是否在context_path目录"
```

### Q3: 更新后效果不对

```python
# 用户："添加了文件但原来的文件不见了"

# 原因：可能误用了覆盖模式
# 检查：是否手动传入了完整文件列表？

# 解决：使用撤销功能
"可以撤销此次更新：
\"撤销上次操作\""
```

## 📊 结果展示规范 (强制遵守)

⚠️⚠️⚠️ **P0 规则**: 工具执行后只输出一句简短确认（不超过10字），然后立即停止！禁止再次调用工具！
- ✅ 预览生成 → "请确认是否执行更新"
- ✅ 更新成功 → "更新完成"
- ❌ 禁止重复描述更新前后的字段变化

### 成功更新的输出序列:

#### 1️⃣ 状态头 (强制)

```
✅ 更新成功 - 已修改 {count} 条记录
```

#### 2️⃣ 数据体 (强制)

**显示更新详情**:
```markdown
**更新详情**:
- 记录ID: {id}
- 更新字段: {fields}

**变更内容**:
| 字段 | 更新前 | 更新后 |
|------|--------|--------|
| 报价金额 | 5000 | 10000 |
| 成单状态 | ❌ | ✅ |
```

**单条更新示例**:
```markdown
✅ 更新成功 - 已修改 1 条记录

**更新详情**:
- 记录ID: 202602240001
- 更新字段: 报价金额, 成单状态

**变更内容**:
| 字段 | 更新前 | 更新后 |
|------|--------|--------|
| 报价金额 | 5000 | 10000 |
| 成单状态 | ❌ | ✅ |
```

**批量更新示例 (<=10条)**:
```markdown
✅ 更新成功 - 已修改 3 条记录

**更新字段**: is_deal → 1 (已成单)

**受影响的记录**:
1. 202602240001 - CCO - 客户A
2. 202602240002 - CCCO - 客户A
3. 202602240003 - C1CCCCC1 - 客户A
```

**批量更新示例 (>10条)**:
```markdown
✅ 更新成功 - 已修改 25 条记录

**更新字段**: is_deal → 1 (已成单)

**受影响的记录** (显示前5条):
1. 202602240001 - CCO - 客户A
2. 202602240002 - CCCO - 客户A
3. 202602240003 - C1CCCCC1 - 客户A
4. 202602240004 - c1ccccc1 - 客户B
5. 202602240005 - CCN - 客户C
... 及其他20条记录
```

#### 3️⃣ 收尾块 (强制)

**单条更新**:
```markdown
📋 记录已更新,数据已自动备份

💡 后续操作:
- 查看详情: "查询记录{id}"
- 继续修改: "修改记录{id}的XXX字段"
- 撤销更新: "撤销上次操作"
```

**批量更新**:
```markdown
📋 已成功更新 {count} 条记录,数据已自动备份

💡 后续操作:
- 查看更新结果: "查询XXX条件的记录"
- 撤销更新: "撤销上次操作"
```

### ⚠️ 强制规则 (违反将导致用户体验极差)

- ❌ **绝对禁止**: 只显示"更新成功"就结束
- ❌ **绝对禁止**: 询问"需要我展示更新后的记录吗?"
- ❌ **绝对禁止**: 没有收尾说明
- ❌ **绝对禁止**: 给用户提供选项菜单
- ✅ **必须**: 包含状态头 (✅ + 操作摘要)
- ✅ **必须**: 显示变更内容 (更新前 vs 更新后)
- ✅ **必须**: 包含数据说明 (📋)
- ✅ **必须**: 包含后续操作提示 (💡)
- ✅ **必须**: 按照 1→2→3 顺序输出

### 预览阶段的输出 (confirm=False)

```markdown
📊 更新预览

**将要修改的记录**:
- 记录ID: {id}

**变更内容**:
| 字段 | 当前值 | 将改为 |
|------|--------|--------|
| 报价金额 | 5000 | 10000 |
| 成单状态 | ❌ | ✅ |

⚠️ 请确认是否执行此更新?
- 确认: "确认"
- 取消: "取消"
```

### 其他情况的输出

#### 记录不存在

```markdown
❌ 未找到记录: {record_id}

🔍 建议:
- 检查流水号是否正确
- 先查询确认记录存在: "查询记录{id}"
- 或按条件查询: "查询XXX条件的记录"
```

#### 文件不存在

```markdown
❌ 未找到文件: {filename}

🔍 建议:
- 列出可用文件: "列出所有PDF文件"
- 确认文件名拼写是否正确
- 检查文件是否在context_path目录
```

#### 用户取消更新

```markdown
✅ 已取消更新操作

💡 记录未被修改,如需重新更新请再次说明
```

---

## 🎯 关键要点

1. **预览是强制的**：任何更新必须先 `confirm=False`
2. **分两轮执行**：预览 → 停止 → 确认 → 执行
3. **文件字段自动追加**：只传新文件，系统处理合并
4. **支持字段别名**：用户可用中文或英文任意表达
5. **批量更新要明确**：影响多条记录时明确告知用户
6. **批量预览规则**：≤10条显示全部，11-50显示前10，>50显示前5+警告
7. **大批量二次确认**：>50条要求明确回复"确认批量更新"，>200条建议分批
8. **record_id vs conditions**：单条用record_id，多条用conditions
9. **更新后必须展示变更内容**：按三段式输出结果

---

**版本**: 1.1  
**更新日期**: 2026-02-27  
**适用场景**: 所有记录更新操作（普通字段、文件字段、批量更新）
