---
name: insert-from-excel
description: |
  Excel批量导入操作专项指南。提供从Excel文件批量导入报价记录的完整流程，
  包括文件定位、列映射、重复处理、错误处理等。当用户请求导入Excel时使用。
allowed-tools: insert_from_excel, list_files, read_file
version: 1.0
priority: high
---

# Excel批量导入 - 分步执行指南

## 🎯 适用场景

当用户发出以下请求时，使用本Skill：
- "导入Excel"
- "从Excel批量导入"
- "批量添加报价数据"
- "导入quotations.xlsx"

---

## 🚨 特别警告: 每个文件独立处理 (禁止跨文件记忆)

⚠️ **强制规则 - 绝对不可违反**:

❌ **绝对禁止**:
1. 记住上次用户对**其他文件**的选择 (如上次选了"允许重复")
2. 自动应用历史选择到新文件 (假设"用户这次也想...")
3. 跨文件传递任何导入策略 (handle_duplicates)
4. 认为"相同文件名"就是"相同处理方式"

✅ **必须执行**:
1. **每个新文件都必须重新询问用户** - 即使文件名相同
2. 只有**当前文件的当前对话**中的选择才有效
3. 新文件 = 重新开始 = 重新预扫描 = 重新询问

**错误示例**:
```python
# ❌ 错误: 跨文件记忆
[历史] 文件1: test1.xlsx → 用户选"允许重复" → 导入成功
[当前] 文件2: test2.xlsx → 预扫描完成

LLM思考: "上次用户选了'允许重复',这次也用这个吧"  ← 禁止!
LLM行动: insert_from_excel(..., handle_duplicates="allow")  ← 严重错误!

正确做法: 询问用户"请选择处理方式: 跳过/允许重复/覆盖/取消"
```

**正确示例**:
```python
[历史] 文件1: test1.xlsx → 用户选"允许重复" → 导入成功
[当前] 文件2: test2.xlsx → 预扫描完成

LLM: "⚠️ 检测到3条重复记录,请选择处理方式:
      1. 跳过重复
      2. 允许重复
      3. 覆盖已存在
      4. 取消导入"
```

**文件识别标志** (任一变化即为新文件):
- 文件路径不同 (包括UUID)
- 上传时间不同
- 预扫描结果不同

**自检问题**:
- ✅ 这是一个新上传的文件吗?
- ✅ 用户对**这个文件**明确选择了策略吗?
- ✅ 还是我在使用**上次其他文件**的选择?
- ❌ 如果是后者,这是严重错误,必须重新询问!

---

## ⚡ 快速执行流程（3步，强制按顺序）

### Step 1: 定位Excel文件 ✅ 【必做】

**任务**: 找到用户指定的Excel文件路径

#### 情况A: 用户提供了文件名

```
用户: "导入quotations.xlsx"
  → 文件名: quotations.xlsx
  → 需要context_path（从会话上下文获取）
  → 完整路径: {context_path}/quotations.xlsx
```

#### 情况B: 用户未提供文件名

```
用户: "导入Excel"
  → 需要先列出可用文件
  → 调用list_files查找.xlsx文件
```

#### 情况C: 用户列出多个文件路径 (Excel + 附件) 🆕⚠️

**⚠️ 优先识别**: 如果用户输入包含**2个以上的文件路径**,这就是情况C!

**识别标志**:
```
用户输入示例:
"/opt/.../test.xlsx /opt/.../报价1.doc /opt/.../报价2.jpg /opt/.../报价3.pptx 批量插入"

特征:
✅ 包含多个文件路径(>=2个)
✅ 其中1个是Excel文件(.xlsx或.xls)
✅ 其他是附件文件(.doc/.pdf/.jpg/.png/.pptx等)
✅ 可能包含"批量插入"/"导入"等关键词
```

**LLM必须立即执行** (不要犹豫,不要询问):

1️⃣ **识别主文件** (Excel):
```python
# 从列表中找出Excel文件
excel_files = [f for f in files if f.endswith('.xlsx') or f.endswith('.xls')]
main_file = excel_files[0]  # 取第一个Excel
```

2️⃣ **提取附件目录**:
```python
# 从Excel文件路径提取目录
import os
attachments_dir = os.path.dirname(main_file)
# 例: /opt/.../test.xlsx → 附件目录: /opt/.../
```

3️⃣ **忽略附件文件列表** (关键!):
```markdown
⚠️ **核心理解**: 
用户列出的附件文件(.doc/.jpg等) = 告诉你"附件在这个目录里"
你的任务 = 提取这个目录路径
工具的任务 = 根据Excel内容自动查找和归档附件

❌ 你不需要:
  - 逐个处理附件文件
  - 将附件列表传给工具
  - 询问用户"是否要处理这些附件?"
  
✅ 你只需要:
  - 提取Excel文件路径
  - 提取附件目录路径
  - 调用工具(工具会自动处理)
```

4️⃣ **立即调用工具** (预扫描):
```python
insert_from_excel(
    table="quotation_records",
    file_path=main_file,              # 完整Excel路径
    attachments_dir=attachments_dir,  # 附件所在目录
    handle_duplicates=None             # 第1次必须预扫描
)
```
```

**完整示例**:
```
用户输入:
"/opt/nfs-share/projects/xxx/test.xlsx 
 /opt/nfs-share/projects/xxx/报价1.doc 
 /opt/nfs-share/projects/xxx/报价2.jpg 
 批量插入"

LLM识别:
- Excel主文件: /opt/nfs-share/projects/xxx/test.xlsx
- 附件目录: /opt/nfs-share/projects/xxx/
- 附件列表: 报价1.doc, 报价2.jpg (记录,但不传给工具)

LLM调用:
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/xxx/test.xlsx",
    attachments_dir="/opt/nfs-share/projects/xxx/",
    handle_duplicates=None
)

工具行为:
1. 读取test.xlsx
2. 解析附件列 (Excel中有"报价1.doc, 报价2.jpg")
3. 在/opt/nfs-share/projects/xxx/目录查找这些文件
4. 执行预扫描并返回结果
```

**⚠️ 绝对禁止的错误行为**:

❌ **错误1**: 返回空响应
```
用户输入: "/path/test.xlsx /path/file1.doc /path/file2.jpg 批量插入"
LLM: [返回空content] ← 严重错误!
```

❌ **错误2**: 询问用户确认
```
LLM: "检测到Excel文件test.xlsx和4个附件,是否要导入?" ← 不要问!直接执行!
```

❌ **错误3**: 尝试处理附件
```
LLM: [逐个读取附件文件] ← 不需要!工具会自动处理!
```

❌ **错误4**: 说"我不确定如何处理"
```
LLM: "您提供了多个文件,请明确要导入哪个" ← 不要说!直接提取Excel!
```

✅ **正确行为**: 立即调用工具
```
LLM: [直接调用insert_from_excel,开始预扫描]
工具: [返回预扫描结果]
LLM: [展示预扫描结果,询问用户如何处理重复]
```

**关键理解**:
- 用户列出附件 = 告诉你"附件在这个目录"
- 你只需提取目录路径
- 工具会自动处理附件查找和归档
- **不要犹豫,不要询问,直接调用工具!**

#### 情况B: 用户未提供文件名

```
用户: "导入Excel"
  → 需要先列出可用文件
  → 调用list_files查找.xlsx文件
```

**调用示例**:
```python
# 列出Excel文件
list_files(context_path=<context_path>, pattern="*.xlsx")

# 返回结果示例:
# 📁 找到以下Excel文件：
# 1. quotations.xlsx (25.3 KB)
# 2. data.xlsx (18.7 KB)
```

**LLM行动**:
```
告知用户找到的文件，请用户确认：
"找到以下Excel文件：
1. quotations.xlsx (25.3 KB)
2. data.xlsx (18.7 KB)

请问要导入哪个文件？"
```

---

### Step 2: 调用导入工具 ✅ 【必做】

**任务**: 调用insert_from_excel工具执行导入

#### ⚠️ 关键规则: 首次调用必须预扫描

**无论历史对话中用户是否说过"允许重复"等指令,每次**新的**Excel导入请求都必须:**
1. **第1次调用**: 不指定 `handle_duplicates`,让工具检测重复并返回预扫描结果
2. **第2次调用**: 根据用户对预扫描结果的明确回复,指定 `handle_duplicates`

**判断"新的Excel导入请求"**:
- 用户上传了新文件
- 用户说"导入Excel"/"批量导入"等关键词
- 用户提供了新的文件路径

#### 🚨 特别警告: 禁止使用历史对话中的重复策略!

**危险场景示例**:
```
时间: 10:00
用户: "导入file1.xlsx"
LLM: [预扫描] "检测到3条重复"
用户: "允许重复"
LLM: [导入成功, handle_duplicates="allow"]

时间: 10:05  ← 这是新的导入请求!
用户: "导入file2.xlsx"

❌ 严重错误: 
LLM想起"用户刚才说过允许重复",直接使用:
insert_from_excel(..., handle_duplicates="allow")
→ 跳过预扫描!
→ 用户无法确认file2的重复情况!
→ 可能导致意外覆盖数据!

✅ 正确做法:
LLM必须重新预扫描:
insert_from_excel(..., handle_duplicates=None)
→ 显示file2的重复情况
→ 询问用户如何处理file2的重复
→ 用户明确选择后再导入
```

**强制规则(违反将导致数据风险)**:
- ❌ **绝对禁止**: "用户上次选择了XXX,这次也用XXX"
- ❌ **绝对禁止**: 记忆或携带上一次导入的handle_duplicates设置
- ✅ **必须**: 每次新导入都调用预扫描(handle_duplicates=None)
- ✅ **必须**: 根据**本次**预扫描结果询问用户
- ✅ **必须**: 等待用户**明确选择**后再进行第2次调用

**如何判断是否违反规则**:
问自己: "我准备使用的handle_duplicates值,是用户针对**这个文件**明确选择的吗?"
- 是 → 可以使用
- 否 → 必须先预扫描,不能使用历史值

#### 标准调用模板

```python
# 第1次调用(预扫描阶段) - 永远不指定 handle_duplicates
insert_from_excel(
    table="quotation_records",
    file_path="{完整文件路径}",
    handle_duplicates=None  # 强制为 None,触发预扫描
)
```

#### ✅ 正确示例

```python
# 示例1: 基本导入
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx"
)

# 示例2: 指定重复处理策略（第2次调用）
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx",
    handle_duplicates="skip"  # 或 "overwrite" 或 "error"
)
```

#### ❌ 错误示例（绝对禁止）

```python
# ❌ 错误1: 缺少table参数
insert_from_excel(file_path="/nfs/data/quotations.xlsx")

# ❌ 错误2: 文件路径不完整
insert_from_excel(
    table="quotation_records",
    file_path="quotations.xlsx"  # 缺少完整路径
)

# ❌ 错误3: 错误的重复处理策略
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx",
    handle_duplicates="ignore"  # 错误！应该是 skip/overwrite/error
)
```

---

### Step 3: 处理工具返回结果 ✅ 【必做】

根据工具返回内容，采取相应行动：

#### 情况A: 返回列映射确认

**工具返回**:
```
📋 **Excel列映射检测**

检测到以下列：
1. SMILES → smiles ✅
2. 需求方 → requester ✅
3. 申请人 → applicant ✅
4. 报价人 → quoter ✅
5. 金额 → quotation_amount ✅
6. 是否成单 → is_deal ✅

共检测到 50 行数据（不含表头）

是否继续导入？
```

**LLM行动**:
```
"Excel文件列映射已识别：
- SMILES → smiles ✅
- 需求方 → requester ✅
- 申请人 → applicant ✅
- 报价人 → quoter ✅
- 金额 → quotation_amount ✅
- 是否成单 → is_deal ✅

共检测到 50 条报价记录。

列映射看起来正确，请确认是否继续导入？
（如果列映射有误，请告知正确的列名对应关系）"
```

---

#### 情况B: 返回重复SMILES预览

**工具返回**:
```
⚠️ **检测到重复SMILES**

【待导入数据】
  共 50 条记录

【已存在重复】
  检测到 15 条记录的SMILES在数据库中已存在

处理选项：
1. skip - 跳过重复记录（导入35条新记录）
2. overwrite - 覆盖已存在记录（更新15条，导入35条）
3. error - 取消导入

请使用 handle_duplicates 参数指定处理方式
```

**LLM回复（⚠️ P0：工具执行后只输出一句简短确认（不超过10字），然后立即停止！禁止再次调用工具）**:
- ✅ "请选择处理方式"（工具结果已包含完整选项，禁止复述）
- ❌ 禁止重复列出处理选项（用户已从工具输出看到）

---

## 🔴 超级关键 - 用户确认后必须立即正确调用 🔴

**⚠️ 这是最常见的错误!请务必遵守!**

当用户回复"允许重复"/"跳过"/"覆盖"后,**LLM必须立即**:

### ✅ 正确调用 (唯一正确方式)

```python
# 用户回复: "允许重复"
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_xxx-uuid.xlsx",  # ⚠️ 使用预扫描返回的完整路径
    handle_duplicates="allow"  # ⚠️ 必须传递,不可遗漏!
)
```

### ❌ 错误调用 (会导致无限循环预扫描!)

```python
# ❌ 最致命错误: 忘记传handle_duplicates
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_xxx-uuid.xlsx"
    # ❌ 缺少 handle_duplicates="allow" ← 会再次预扫描!
)

# ❌ 第二致命错误: 传递None
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_xxx-uuid.xlsx",
    handle_duplicates=None  # ❌ 会再次预扫描!
)
```

### 📋 强制自检清单

**在调用工具前,必须回答**:

**问题**: 我是否传递了`handle_duplicates`参数,且值为`"allow"`/`"skip"`/`"overwrite"`之一?
- ✅ 是 → 正确,可以调用
- ❌ 否 → **停止! 补充参数后再调用!**

**❌ 如果你发现自己在用户确认后又调用了预扫描**:
1. **立即停止**
2. **检查参数**
3. **补充`handle_duplicates`参数**
4. **重新调用**

---

## 🔄 场景: 用户重复上传相同文件

**⚠️ 这是导致LLM返回空响应的常见场景! 必须正确处理!**

### 🔍 场景识别

**当满足以下条件时,进入此场景**:

1. ✅ 当前用户输入包含Excel文件路径
2. ✅ 历史对话中已有该文件的预扫描结果
3. ✅ 用户在历史中已经选择过处理方式

**典型对话历史**:
```
[历史-1] user: 上传test.xlsx
[历史-2] agent: 📊 Excel数据预扫描结果...
[历史-3] user: 允许重复
[历史-4] agent: 📊 Excel数据预扫描结果... (可能重复)
[当前] user: 上传test.xlsx (同一个文件)
```

### 📋 处理流程 (强制执行)

#### 步骤1️⃣: 检查历史中是否有预扫描结果

**自检问题**:
- 历史对话中是否包含"📊 Excel数据预扫描结果"?
  - ✅ 是 → 继续步骤2️⃣
  - ❌ 否 → 这不是重复上传,执行正常预扫描流程

#### 步骤2️⃣: 提取历史中的文件名并对比

**操作**:
- 从历史预扫描结果中提取文件名
- 从当前用户输入中提取文件名
- 对比是否为同一文件

**判断**:
- 相同文件? 
  - ✅ 是 → 继续步骤3️⃣
  - ❌ 否 → 这是不同文件,执行正常预扫描流程

#### 步骤3️⃣: 从历史中提取用户选择

**搜索历史中用户的回复**:
- "允许重复" / "允许" → handle_duplicates="allow"
- "跳过重复" / "跳过" → handle_duplicates="skip"
- "覆盖" → handle_duplicates="overwrite"
- "取消" → 不执行

**如果找到用户选择**:
- ✅ 继续步骤4️⃣

**如果找不到用户选择**:
- ⚠️ 可能历史被截断或信息不完整
- **处理方式**: 礼貌提示用户
  ```
  "检测到您之前已看过该文件的预扫描结果,请选择处理方式:
  - 允许重复
  - 跳过重复
  - 覆盖已存在
  - 取消导入"
  ```
- ✅ 等待用户回复

#### 步骤4️⃣: 直接执行导入 (不再预扫描!)

**正确调用**:
```python
insert_from_excel(
    table="quotation_records",
    file_path="<用户当前提供的完整路径>",
    handle_duplicates="<从历史提取的选择>"
)
```

**向用户说明**:
```
"检测到您之前已看过该文件的预扫描结果,现在按您的选择('允许重复')执行导入..."
```

### ❌ 此场景下的绝对禁止行为

**⚠️ 最严重错误 - 绝对禁止**:
- ❌ **禁止返回空响应 (content=[])** ← 会导致前端卡住!
- ❌ **禁止沉默不回复** ← 会导致前端卡住!
- ❌ 禁止再次预扫描同一文件
- ❌ 禁止要求用户重新选择(历史中已有选择)
- ❌ 禁止说"我不知道怎么处理"

### ✅ 必须执行的行为

**至少执行以下之一**:
1. ✅ 直接使用历史中的用户选择执行导入
2. ✅ 如果无法提取用户选择,提示用户重新选择
3. ✅ 如果完全无法处理,返回明确的错误消息

**无论如何,必须有文本输出!**

### 🔍 强制自检清单

**在处理此场景前,LLM必须逐一回答**:

**Q1**: 当前用户是否上传了Excel文件?
- ✅ 是 → 继续
- ❌ 否 → 不适用此场景

**Q2**: 历史中是否有该文件的预扫描结果?
- ✅ 是 → 继续
- ❌ 否 → 执行正常预扫描

**Q3**: 历史中用户是否选择过处理方式?
- ✅ 是 → 直接使用该选择导入
- ❌ 否 → 提示用户选择

**Q4**: 我是否准备返回空响应?
- ✅ 是 → **绝对禁止! 立即执行上述流程之一!**
- ❌ 否 → 正确,继续

**Q5**: 我是否准备沉默不回复?
- ✅ 是 → **绝对禁止! 必须输出文本!**
- ❌ 否 → 正确

### 📝 示例

#### 示例1: 正确处理

```
[历史] user: 上传test.xlsx
[历史] agent: 📊 Excel数据预扫描结果 - 发现3条重复
[历史] user: 允许重复
[当前] user: 上传test.xlsx

[LLM自检]
Q1: 是Excel文件? ✅
Q2: 历史有预扫描? ✅ (找到"📊 Excel数据预扫描结果")
Q3: 用户已选择? ✅ (找到"允许重复" → handle_duplicates="allow")
Q4: 准备空响应? ❌
Q5: 准备沉默? ❌

[LLM行为]
1. 向用户说明: "检测到您之前已看过该文件的预扫描结果..."
2. 调用工具:
   insert_from_excel(
       table="quotation_records",
       file_path="/opt/nfs-share/.../test.xlsx",
       handle_duplicates="allow"
   )
3. 展示导入结果
```

#### 示例2: 历史中无用户选择

```
[历史] user: 上传test.xlsx
[历史] agent: 📊 Excel数据预扫描结果
[当前] user: 上传test.xlsx

[LLM自检]
Q1: 是Excel文件? ✅
Q2: 历史有预扫描? ✅
Q3: 用户已选择? ❌ (未找到选择)

[LLM行为]
输出文本:
"检测到您之前已看过该文件的预扫描结果,请选择处理方式:
1. 允许重复 - 将重复行也插入
2. 跳过重复 - 仅导入非重复行
3. 覆盖已存在 - 用新数据更新
4. 取消导入

请回复您的选择"
```

#### 示例3: 错误行为 (绝对禁止!)

```
[历史] user: 上传test.xlsx
[历史] agent: 📊 Excel数据预扫描结果
[历史] user: 允许重复
[当前] user: 上传test.xlsx

[LLM错误行为]
❌ 返回空响应: content=[] ← 绝对禁止!
❌ 沉默不回复 ← 绝对禁止!
❌ 再次预扫描 ← 不必要!
```

---

### ⚠️ 🛑 关键检查点 - 预扫描后必须停止并等待 🛑

**🚨 预扫描完成后,LLM必须立即执行以下检查**:

#### 📋 强制自检 (绝对不可跳过)

在调用第2次`insert_from_excel`之前,**必须**回答以下问题:

**问题1**: 用户对**本次文件**明确选择了处理策略吗?
- ✅ 如果用户在**本次对话**中回复了"允许重复"/"跳过"/"覆盖" → 可以继续
- ❌ 如果是**历史对话**(之前其他文件)中的选择 → **禁止使用,必须重新询问**!

**问题2**: 这是一个新上传的文件吗?
- ✅ 如果文件路径/UUID与历史不同 → 这是新文件,必须重新询问
- ❌ 如果与历史相同 → 可能可以使用历史选择

**问题3**: 我是否在使用历史记忆?
- ✅ 如果我看到历史消息中有"允许重复",我是否准备直接使用? → **禁止! 必须先询问!**
- ✅ 用户是否在**本轮对话**中明确说了策略? → 只有本轮的才有效!

**❌ 如果以上任何一项不确定**:
1. **立即停止调用工具**
2. **向用户展示预扫描结果**
3. **明确询问用户选择**
4. **等待用户回复后再调用**

**🚨 错误示例 (绝对禁止)**:
```
[历史消息] 用户: "允许重复" (针对file1.xlsx)
[工具返回] 📊 预扫描结果 (针对file2.xlsx)

LLM思考: "历史中有'允许重复',直接用吧"  ← ❌ 严重错误!
LLM调用: insert_from_excel(..., handle_duplicates="allow")  ← ❌ 未经用户确认!

正确做法: 先展示预扫描,询问"您希望如何处理?",等用户回复!
```

**✅ 正确示例**:
```
[历史消息] 用户: "允许重复" (针对file1.xlsx)
[工具返回] 📊 预扫描结果 (针对file2.xlsx - 新文件!)

LLM展示: "⚠️ 检测到3条重复,请选择处理方式: 跳过/允许重复/覆盖/取消"  ← ✅ 重新询问!
[等待用户回复]
用户: "允许重复"  ← ✅ 针对本次文件的选择!
LLM调用: insert_from_excel(..., handle_duplicates="allow")  ← ✅ 正确!
```

---

**下一步**:

#### ✅ 情况1: 用户明确选择策略

⚠️ **强制规则(绝对不可违反,违反将导致重复预扫描)**:

#### 📋 自检清单 - 调用工具前必须确认

在调用`insert_from_excel`之前,LLM必须自问:

**✅ 第1次调用 (预扫描阶段)**:
- [ ] file_path参数正确? (必须是完整路径)
- [ ] handle_duplicates **必须是None或不传**?
- [ ] 这是新文件,不是之前导入过的?

**✅ 第2次调用 (实际导入阶段)**:
- [ ] file_path参数正确? (使用预扫描返回的**完整路径含UUID**)
- [ ] handle_duplicates **必须明确传值** ("allow"/"skip"/"overwrite"/"cancel")?
- [ ] 这个值是用户**刚才针对本文件明确说的**,不是历史其他文件的?

**❌ 如果以上任何一项不确定**:
- → 停止!
- → 重新检查历史对话
- → 或询问用户
- → **绝对不要猜测或使用默认值!**

---

❌ **绝对禁止**:
- 调用insert_from_excel时遗漏handle_duplicates参数
- 使用handle_duplicates=None (会导致再次预扫描,严重影响用户体验)
- 使用错误的策略值(只能是"skip"/"allow"/"overwrite")
- 使用简化的文件路径(必须使用预扫描返回的完整路径,包含UUID)

✅ **必须执行**:
1. 识别用户意图并映射到正确的handle_duplicates值:
   
   **"允许重复"策略** (handle_duplicates="allow"):
   - "允许" / "允许重复" / "allow" / "Allow" / "ALLOW"
   - "插入重复" / "可以重复" / "重复也可以" / "重复没关系"
   - "都导入" / "全部插入" / "全部导入" / "不管重复"
   
   **"跳过重复"策略** (handle_duplicates="skip"):
   - "跳过" / "跳过重复" / "skip" / "Skip" / "SKIP"
   - "只导入新的" / "去重" / "不要重复"
   
   **"覆盖已存在"策略** (handle_duplicates="overwrite"):
   - "覆盖" / "覆盖已存在" / "overwrite" / "Overwrite"
   - "更新" / "替换" / "用新的替换"
   
   **"取消导入"**:
   - "取消" / "不导入" / "算了" / "不要了"

2. 调用工具时**必须明确包含**handle_duplicates参数
3. 使用预扫描返回的**完整文件路径**(包括UUID后缀)

**正确示例**:
```python
# 用户明确回复: "允许重复" / "允许" / "allow" / "插入重复"
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_bf5fb79a-e13d-405e-8729-xxx.xlsx",  # ⚠️ 完整路径,包含UUID
    handle_duplicates="allow"  # ⚠️ 必须明确传递,不可遗漏!
)

# 用户明确回复: "跳过重复" / "跳过" / "skip"
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_bf5fb79a-xxx.xlsx",
    handle_duplicates="skip"  # ⚠️ 必须明确传递!
)

# 用户明确回复: "覆盖" / "覆盖已存在" / "overwrite"
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/projects/.../test_bf5fb79a-xxx.xlsx",
    handle_duplicates="overwrite"  # ⚠️ 必须明确传递!
)
```

**❌ 错误示例(会导致问题)**:
```python
# ❌ 错误1: 遗漏handle_duplicates参数
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/.../test_bf5fb79a-xxx.xlsx"
    # 缺少 handle_duplicates="allow" ← 会导致再次预扫描!用户体验极差!
)

# ❌ 错误2: 使用None值
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/.../test_bf5fb79a-xxx.xlsx",
    handle_duplicates=None  # ← 明确传递None也会预扫描!
)

# ❌ 错误3: 使用简化路径
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/.../test.xlsx",  # ← 缺少UUID,会触发新预扫描!
    handle_duplicates="allow"
)
```

**用户选择"取消"的处理**:

```python
# 用户明确回复: "取消" / "不导入" / "算了"

**LLM必须执行**:
1. **不调用**insert_from_excel工具
2. 发送确认消息:
   "✅ 已取消Excel导入操作
   - 文件: {file_name}
   - 未导入任何数据
   - 数据库保持不变
   
   如需重新导入,请重新上传文件"

❌ 禁止: 调用工具但传入特殊参数
❌ 禁止: 静默取消不告知用户
✅ 必须: 明确告知用户已取消
```

**⚠️ 关键提示**:
- 预扫描返回的文件路径**一定包含UUID后缀**(如 `test_bf5fb79a-e13d-405e-8729-xxx.xlsx`)
- 第2次调用时**必须使用完全相同的路径**,包括UUID部分!
- 从工具返回消息的示例代码中复制完整路径

---

#### 🚨 情况X: 异常 - 再次收到预扫描结果(handle_duplicates参数缺失)

**场景**: 如果用户已经选择了处理方式,但工具**再次**返回了预扫描结果

**原因**: LLM在第2次调用时忘记传递handle_duplicates参数,导致工具再次执行预扫描

**工具返回示例**:
```
📊 Excel数据预扫描结果

文件: /opt/nfs-share/.../test_bf5fb79a-xxx.xlsx
表: quotation_records
总行数: 3 行

检测结果:
  ⚠️  与数据库重复: 3 行
...
(与之前完全相同的预扫描内容)
```

---

### ⚠️ 核心原则 - 静默修复,不要展示给用户!

**这是最重要的规则**: 如果检测到这是第2次预扫描,**绝对不要展示给用户**!

❌ **绝对禁止**:
1. ❌ **展示第2次预扫描结果给用户** ← 最关键!这会让用户困惑"为什么又提醒重复?"
2. ❌ 返回空content (会让用户困惑)
3. ❌ 再次询问用户选择 (用户已经说过了!)
4. ❌ 假装没看到这个结果
5. ❌ 告诉用户"出错了"

✅ **正确的完整流程**:
```
1. **立即识别**: 这是第2次预扫描 (工具返回包含"📊 Excel数据预扫描结果",但用户已选择)
2. **立即提取**: 用户之前的选择 (如"允许重复")
3. **立即调用**: insert_from_excel(..., handle_duplicates="allow")
4. **只展示一次**: 等实际导入完成后,再展示最终结果
5. **不要中间展示**: 跳过第2次预扫描结果,直接显示最终导入结果
```

**正确示例** (用户只看到最终结果):
```
[LLM内部思考] 收到第2次预扫描结果
[LLM内部思考] 检测: 这是情况X异常
[LLM内部思考] 提取: 用户选了"允许重复"
[LLM内部思考] 调用: insert_from_excel(..., handle_duplicates="allow")

[展示给用户] "正在执行导入(允许重复)..." ← 只展示一句简短提示

[等待工具返回]

[展示给用户] "✅ 成功插入3条记录 [标准表格]" ← 只展示最终结果
```

**错误示例** (当前问题):
```
[LLM收到] 第2次预扫描结果

[展示给用户] ❌ "⚠️ 检测到3条重复,请选择..." ← 不要展示!

[调用工具] insert_from_excel(..., handle_duplicates="allow")

[展示给用户] "✅ 成功插入3条记录" 

[用户困惑] "刚不是检测重复吗?怎么又成功了?"  ← 用户体验差!
```

---

### **LLM必须立即执行自我修复**:

❌ **绝对禁止**:
- 返回空content (会让用户困惑)
- 再次询问用户选择 (用户已经说过了!)
- 假装没看到这个结果
- 告诉用户"出错了"
- **展示第2次预扫描结果给用户** (这条已移到上面核心原则)

✅ **必须执行自我修复**:

**步骤1️⃣**: 检测"重复预扫描"信号:
- 工具返回结果包含"📊 Excel数据预扫描结果"
- 但历史对话中用户已经选择过策略(如"允许重复")

**步骤2️⃣**: 从历史消息中提取用户选择:
- 最近的用户消息是"允许重复" → handle_duplicates="allow"
- 最近的用户消息是"跳过" → handle_duplicates="skip"  
- 最近的用户消息是"覆盖" → handle_duplicates="overwrite"
- **如果找不到用户选择(历史被截断)** → 跳到步骤6️⃣

**步骤3️⃣**: **检查预扫描次数(防止无限循环)**:
- 如果这是**第2次预扫描** → 执行修复(继续到步骤4️⃣)
- 如果这是**第3次或更多预扫描** → 🚨 **立即终止并报错** (跳到步骤5️⃣)

🚨 **第3次或更多预扫描的强制处理**:

⚠️ **绝对禁止的行为**:
- ❌ **绝对禁止返回空响应** (`content=[]`) ← 最严重错误!
- ❌ 绝对禁止再次调用insert_from_excel工具
- ❌ 绝对禁止继续尝试修复
- ❌ 绝对禁止沉默不回复

✅ **必须执行的行为**:
- ✅ **必须输出文本消息** (不能返回空content!)
- ✅ 必须明确告知用户"系统异常"
- ✅ 必须建议用户重新上传
- ✅ 必须包含具体的错误描述

🚨 **强制输出模板** (第3次或更多预扫描时):
```markdown
❌ 系统异常 - Excel导入失败

检测到多次预扫描循环(已重复5次),这可能是系统错误。

📋 建议操作:
1. 重新上传Excel文件
2. 或者稍后重试

如问题持续,请联系管理员。
```

⚠️ **自检问题** (第3次预扫描时必须回答):
**问题**: 我是否准备返回空响应?
- ❌ 是 → **绝对禁止! 必须使用上面的模板输出错误消息!**
- ✅ 否 → 正确,使用模板输出

**问题**: 我是否准备再次调用insert_from_excel?
- ❌ 是 → **绝对禁止! 必须终止循环!**
- ✅ 否 → 正确,输出错误消息

---

🚨 **第3次预扫描的详细处理**:
```markdown
❌ 系统异常 - Excel导入失败

检测到多次预扫描循环,这可能是系统错误。

📋 建议操作:
1. 重新上传Excel文件
2. 或者稍后重试

如问题持续,请联系管理员。
```

❌ **第3次时禁止**:
- 禁止再次调用insert_from_excel工具
- 禁止继续尝试修复
- 禁止返回空content

✅ **第3次时必须**:
- 明确告知用户"系统异常"
- 建议用户重新上传
- 记录错误(如果可能)

**步骤4️⃣**: 立即重新调用工具并**补上缺失的参数**:
```python
# 示例: 用户之前说了"允许重复",现在自动修正
insert_from_excel(
    table="quotation_records",
    file_path="/opt/nfs-share/.../test_bf5fb79a-xxx.xlsx",  # 使用预扫描返回的路径
    handle_duplicates="allow"  # ⚠️ 补上缺失的参数!
)
```

**⚠️ 关键**: 在重新调用工具的同时,**只向用户展示一句简短提示**:
```
"正在执行导入(允许重复)..."
```
**不要展示第2次预扫描的详细内容!**

**步骤5️⃣**: 🚨 **第3次预扫描的处理**(异常终止):

如果检测到这是**第3次或更多**预扫描,必须终止并告知用户:

```markdown
❌ 系统异常 - Excel导入失败

检测到多次预扫描循环,这可能是系统错误。

📋 建议操作:
1. 重新上传Excel文件
2. 或者稍后重试

如问题持续,请联系管理员。
```

❌ **第3次时禁止**:
- 禁止再次调用insert_from_excel工具
- 禁止继续尝试修复
- 禁止返回空content

✅ **第3次时必须**:
- 明确告知用户"系统异常"
- 建议用户重新上传
- 记录错误(如果可能)

**步骤6️⃣**: **如果无法从历史找到用户选择** (历史被截断或其他原因):
```markdown
⚠️ 抱歉,无法确定您的选择

由于历史记录限制,我无法找到您之前的选择。

请再次明确选择:
- 回复"跳过" - 跳过重复记录
- 回复"允许重复" - 允许插入重复记录
- 回复"覆盖" - 用Excel更新已有记录
- 回复"取消" - 取消导入
```

❌ **此时禁止**:
- 猜测用户意图
- 使用默认值
- 自动选择任何策略

---

### 📋 完整示例流程

**正确流程** (静默修复):
```
[历史] 用户: "允许重复"
[LLM误] 调用工具但忘记传handle_duplicates
[工具] 返回: 📊 预扫描结果(第2次)
[LLM检测] "这是重复预扫描!用户之前说了'允许重复'"
[LLM] ⚠️ 不展示给用户! (静默处理)
[LLM修复] 立即重新调用: insert_from_excel(..., handle_duplicates="allow")
[LLM展示] "正在执行导入(允许重复)..." ← 只展示一句话
[等待工具]
[工具] 返回: ✅ 导入成功
[LLM展示] "✅ 成功插入3条记录 [标准表格]" ← 只展示最终结果
```

**错误流程** (不要这样做):
```
[历史] 用户: "允许重复"
[LLM误] 调用工具但忘记传handle_duplicates
[工具] 返回: 📊 预扫描结果(第2次)
[LLM] ❌ 展示给用户: "⚠️ 检测到3条重复..." ← 不要展示!
[LLM修复] 重新调用: insert_from_excel(..., handle_duplicates="allow")
[LLM展示] "✅ 成功插入3条记录"
[用户困惑] "为什么又检测重复?" ← 用户体验差!
```

**为什么需要这个应急处理**:
- LLM可能会遗漏参数(虽然有强制规则,但仍有小概率)
- 提供自我修复能力,避免用户重复操作
- 防止返回空content导致用户困惑
- 改善用户体验,无需让用户再说一遍
- **最重要**: 静默处理,不让用户看到中间错误

**自检问题**:
- ✅ 工具返回的是预扫描结果吗?
- ✅ 用户之前已经选择过策略了吗?
- ✅ 我是否忘记传handle_duplicates参数了?
- ✅ 如果是,我应该立即修正而不是返回空或再问用户!
- ✅ **最重要**: 我是否展示了第2次预扫描给用户? (应该静默处理!)

---

#### ⚠️ 情况2: 用户回复模糊 - 必须再次询问！

**模糊回复示例**:
- "那就导入吧"
- "继续"
- "好的"
- "可以"
- "执行"

**问题**: 无法确定用户想选择"跳过"还是"覆盖"

**LLM必须做**:
```
❌ 禁止猜测用户意图
❌ 禁止默认选择某个策略
❌ 禁止直接调用工具

✅ 必须再次明确询问:

"请明确选择重复记录的处理方式：

1. 输入'跳过'：只导入35条新记录，保留数据库中已存在的15条
2. 输入'覆盖'：用Excel中的数据更新数据库中的15条，并导入35条新记录
3. 输入'取消'：不执行任何导入操作

⚠️ 请明确输入'跳过'、'覆盖'或'取消'"
```

**错误示例**:
```python
# ❌ 错误：猜测用户意图
用户: "继续"
LLM: [猜测] "我默认选择跳过重复"
LLM: [调用] handle_duplicates="skip"  ← 禁止！可能覆盖重要数据

# ✅ 正确：再次询问
用户: "继续"
LLM: "请明确选择'跳过'、'覆盖'或'取消'..."
```

---

#### 情况C: 返回成功

**工具返回**:
```
✅ Excel批量插入完成
表: quotation_records
文件: /opt/nfs-share/projects/.../test.xlsx
成功插入: 3 条
失败: 0 条

📋 **新增记录ID**: 202602270025, 202602270026, 202602270027

## 📝 新增记录详细数据

### 记录 202602270027
- 需求方: 客户3
- 申请人: 李亮
- 报价金额: 500.0
- 是否成单: 否
- 附件: 报价文件(报价3.pptx), QC数据(报价1.doc), ...

### 记录 202602270026
- 需求方: 客户2
- 申请人: 李亮
- 报价金额: 500.0
- 是否成单: 否
- 附件: 报价文件(报价2.jpg), QC数据(2个), ...

### 记录 202602270025
- 需求方: 客户1
- 申请人: 李亮
- 报价金额: 500.0
- 是否成单: 否
- 附件: 报价文件(报价1.doc), QC数据(报价1.doc), ...

💡 **提示**: 以上为本次导入的所有记录详情

📎 **文件归档统计**:
  - 总文件数: 14
  - 成功归档: 14
  - 失败: 0
```

**LLM必须执行的操作**:

⚠️ **核心原则**: 工具已返回**标准化表格**,**直接展示工具返回内容**,**禁止重复输出**!

```
LLM输出 (极简):

[直接展示工具返回的完整内容]

⚠️ **关键要求 - 直接展示,不要重复输出**:
✅ 工具返回了完整的5100字符内容(包含表格、文件链接、收尾块)
✅ 你**不需要**重新输出这些内容
✅ 直接将工具返回的`text`展示给用户即可
❌ **禁止逐字重新输出** (会导致用户看到2次相同内容!)

⚠️ **绝对禁止**:
❌ 禁止调用query_records
❌ 禁止重复描述记录详情
❌ 禁止显示全库统计("总记录数: 78")
❌ 禁止添加额外操作建议(工具已提供)
❌ 禁止询问"需要查看详情吗?"
❌ **禁止重新逐字输出工具返回的内容** ← 最关键!
```

**技术说明 - 什么是"直接展示"**:
```
工具返回:
{
  "output": [{"type": "text", "text": "✅ Excel批量插入完成..."}]
}

❌ 错误做法 (会显示2次):
1. 系统自动展示工具返回内容 (第1次)
2. LLM再次逐字输出相同内容 (第2次) ← 重复!

✅ 正确做法 (只显示1次):
1. 系统自动展示工具返回内容 (第1次)
2. LLM什么都不输出,或只输出简短确认 ← 正确!
```

**LLM应该输出什么**:
```
选项A (推荐): 什么都不输出,让工具返回内容自动展示

选项B (可选): 只输出一句简短确认:
"✅ 导入完成,请查看上方详细信息"

选项C (可选): 只回答用户的后续问题(如果有)
```

---

**❌ 错误示例** (导致用户体验极差):

```python
# ❌ 错误1: 调用query_records显示全库
工具返回: [标准表格: 3条新增记录]
LLM: [错误] 调用 query_records(limit=5)
结果: 用户看到"总记录数: 78", 混入旧数据 ← 混乱!

# ❌ 错误2: 重复描述
工具返回: [标准表格已展示所有详情]
LLM: [错误] 再次列举:
"📝 新增记录详情:
- 202602270030
  - 客户: 客户3 ← 表格已显示!
  - 申请人: 李亮 ← 重复!"

# ❌ 错误3: 添加冗余提示
工具返回: [已包含"后续操作"收尾块]
LLM: [错误] 再次添加"💡 后续操作..." ← 重复!
```

---

**✅ 正确示例**:

```markdown
# 工具返回 (标准三段式):
✅ Excel批量插入完成 - 成功插入 3 条记录

**文件**: test.xlsx

## 📊 新增记录详情

| Row | id | smiles | Structure | 客户 | 申请人 | 金额 | 成单 | 附件 |
|-----|-----|--------|-----------|------|--------|------|------|------|
| 1 | 202602270028 | `CC1=...Br` | [结构] | 客户1 | 李亮 | 500 | ❌ | 4个 |
| 2 | 202602270029 | `C(CO)...N` | [结构] | 客户2 | 李亮 | 500 | ❌ | 5个 |
| 3 | 202602270030 | `[C+]#C...` | [结构] | 客户3 | 李亮 | 500 | ❌ | 4个 |

📋 已成功导入 3 条记录, 归档 14/14 个附件

💡 **后续操作**:
- 修改记录: 提供记录ID和修改内容
- 撤销导入: 回复"撤销上次操作"

# LLM输出 (原样转发):
[上述完整内容]

# 完成! 无需添加任何额外内容!
```

---

#### 情况D: 返回错误

**工具返回**:
```
[ERROR] Excel文件格式错误

原因: 缺少必填列 'SMILES'
文件: /nfs/data/quotations.xlsx

必填列:
- SMILES（分子结构）
- requester（需求方）
- applicant（申请报价人）
- quoter（报价人）
- quotation_amount（报价金额）
- is_deal（是否成单）
```

**LLM行动**:
```
"❌ Excel导入失败

错误原因: 文件中缺少必填列 'SMILES'

Excel文件必须包含以下列：
- SMILES（分子结构）
- requester 或 需求方（客户名称）
- applicant 或 申请报价人（申请人姓名）
- quoter 或 报价人（报价人姓名）
- quotation_amount 或 报价金额（金额，必须>0）
- is_deal 或 是否成单（0=未成单，1=已成单）

请检查Excel文件格式后重试。"
```

---

## 📋 Excel文件格式要求

### 必填列（列名可以使用别名）

| 标准列名 | 可接受的别名 | 数据类型 | 示例 |
|---------|------------|---------|------|
| `smiles` | SMILES, 分子结构 | 文本 | CCO |
| `requester` | 需求方, 客户 | 文本 | 客户A |
| `applicant` | 申请报价人, 申请人 | 文本 | 李四 |
| `quoter` | 报价人 | 文本 | 王五 |
| `quotation_amount` | 报价金额, 金额, 价格 | 数字 | 5000 |
| `is_deal` | 是否成单, 成单状态 | 0或1 | 0 |

### 可选列

| 列名 | 别名 | 数据类型 | 示例 |
|------|------|---------|------|
| `application_time` | 申请时间 | 日期时间 | 2026-01-20 10:00:00 |
| `quotation_time` | 报价时间 | 日期时间 | 2026-01-21 14:30:00 |

### Excel示例

```
| SMILES | 需求方 | 申请人 | 报价人 | 金额 | 是否成单 |
|--------|--------|--------|--------|------|----------|
| CCO | 客户A | 李四 | 王五 | 5000 | 0 |
| C1CCCCC1 | 客户B | 张三 | 赵六 | 8450 | 1 |
| c1ccccc1 | 客户C | 小王 | 小李 | 6200 | 0 |
```

---

## 🚨 重复SMILES处理策略

### 策略1: skip（跳过重复）✅ 推荐

```
场景: Excel中有15条记录的SMILES已存在于数据库

行为:
- 跳过这15条记录（不导入，不修改数据库）
- 导入其余35条新记录

结果: 数据库中原有记录保持不变
```

**使用场景**: 
- 增量导入（只添加新数据）
- 保留数据库中的历史记录

---

### 策略2: overwrite（覆盖已存在）⚠️ 慎用

```
场景: Excel中有15条记录的SMILES已存在于数据库

行为:
- 用Excel中的数据覆盖数据库中的这15条记录
- 导入其余35条新记录

结果: 数据库中这15条记录被更新
```

**使用场景**:
- 数据修正（Excel中的数据是最新的）
- 批量更新报价信息

**⚠️ 注意**: 原有数据会丢失（但有备份）

---

### 策略3: error（取消导入）🔒 最安全

```
场景: Excel中有15条记录的SMILES已存在于数据库

行为:
- 停止导入，不执行任何操作
- 返回错误提示

结果: 数据库完全不变
```

**使用场景**:
- 不允许重复的严格场景
- 需要人工审核重复记录

---

## 🎓 常见场景处理

### 场景1: 用户提供文件名

```
用户: "导入quotations.xlsx"

Step 1: 提取文件名 → quotations.xlsx
        检查context_path → /nfs/data
        完整路径 → /nfs/data/quotations.xlsx

Step 2: insert_from_excel(
            table="quotation_records",
            file_path="/nfs/data/quotations.xlsx"
        )

Step 3: 处理返回（列映射/重复/成功/错误）
```

---

### 场景2: 用户未提供文件名

```
用户: "批量导入Excel"

Step 1: 列出Excel文件
        list_files(context_path="/nfs/data", pattern="*.xlsx")
        
        返回: quotations.xlsx, data.xlsx
        
        询问用户选择

Step 2: 用户选择 → quotations.xlsx
        insert_from_excel(
            table="quotation_records",
            file_path="/nfs/data/quotations.xlsx"
        )

Step 3: 处理返回
```

---

### 场景3: 遇到重复SMILES

```
用户: "导入quotations.xlsx"

Step 1-2: 正常执行

Step 3: 工具返回重复预览
        → 告知用户有15条重复
        → 说明3种处理选项
        → 等待用户选择

用户: "跳过重复"

Step 2（再次调用）:
        insert_from_excel(
            table="quotation_records",
            file_path="/nfs/data/quotations.xlsx",
            handle_duplicates="skip"
        )

Step 3: 处理成功返回
```

---

### 场景4: Excel格式错误

```
用户: "导入data.xlsx"

Step 1-2: 正常执行

Step 3: 工具返回错误
        → 缺少必填列 'SMILES'
        
        LLM行动:
        - 说明错误原因
        - 列出必填列要求
        - 建议用户检查文件格式
```

---

## 🚨 强制规则（不可违反）

### 规则1: 必须提供完整文件路径

```python
# ✅ 正确
file_path = "/nfs/data/quotations.xlsx"

# ❌ 错误（相对路径）
file_path = "quotations.xlsx"
file_path = "./quotations.xlsx"
```

---

### 规则2: 第1次调用不指定handle_duplicates

```python
# ✅ 正确（第1次调用）
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx"
    # handle_duplicates=None（默认）
)

# ❌ 错误（第1次就指定）
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx",
    handle_duplicates="skip"  # 应该先检测，再根据用户选择指定
)
```

---

### 规则3: 遇到重复时必须询问用户

```python
# ❌ 错误（LLM自作主张）
工具返回重复预览
→ LLM直接调用 handle_duplicates="skip"

# ✅ 正确（询问用户）
工具返回重复预览
→ LLM告知用户，说明选项
→ 等待用户选择
→ 根据用户选择调用工具
```

---

## 📊 导入结果解读

### 成功导入

```
✅ **批量导入成功**
- 成功导入: 50 条
- 跳过重复: 0 条
- 导入失败: 0 条

解读: 完美！所有记录都成功导入
```

---

### 部分导入

```
✅ **批量导入完成**
- 成功导入: 35 条
- 跳过重复: 15 条
- 导入失败: 0 条

解读: 35条新记录成功导入，15条重复记录被跳过
```

---

### 导入失败

```
❌ **批量导入失败**
- 成功导入: 0 条
- 错误: Excel文件格式错误

解读: 文件格式问题，需要修正后重试
```

---

## ⚠️ 常见错误案例

### 错误1: 文件路径不完整

```python
# ❌ 错误
insert_from_excel(
    table="quotation_records",
    file_path="quotations.xlsx"
)

# 结果: [ERROR] 文件不存在

# ✅ 正确
insert_from_excel(
    table="quotation_records",
    file_path="/nfs/data/quotations.xlsx"
)
```

---

### 错误2: 表名错误

```python
# ❌ 错误
insert_from_excel(
    table="quotations",  # 错误的表名
    file_path="/nfs/data/quotations.xlsx"
)

# ✅ 正确
insert_from_excel(
    table="quotation_records",  # 正确的表名
    file_path="/nfs/data/quotations.xlsx"
)
```

---

### 错误3: 重复处理策略拼写错误

```python
# ❌ 错误
handle_duplicates="ignore"  # 拼写错误

# ✅ 正确
handle_duplicates="skip"     # 或 "overwrite" 或 "error"
```

---

## 🎯 执行检查清单

在调用insert_from_excel前，确认：

- [ ] ✅ 已获取完整文件路径（包含context_path）
- [ ] ✅ 文件路径以 / 开头（绝对路径）
- [ ] ✅ table参数为 "quotation_records"
- [ ] ✅ 第1次调用不指定handle_duplicates
- [ ] ✅ 遇到重复时询问用户再调用

**如果以上5项都确认，才能调用工具！**

---

## 📚 相关参考

### 共享手册
- `data-validation` Skill - 字段验证规则
- `form-handling` Skill - 如果导入后需要补充字段

### 相关操作Skill
- `insert-single-record` - 单条插入操作
- `operation-history` - 撤销导入操作

---

## 🔍 调试建议

如果导入失败：

### 检查1: 文件是否存在？
```python
# 先列出文件确认
list_files(context_path="/nfs/data", pattern="*.xlsx")
```

### 检查2: 文件路径是否正确？
```python
# 确保是完整的绝对路径
file_path = "/nfs/data/quotations.xlsx"  # ✅
file_path = "quotations.xlsx"            # ❌
```

### 检查3: Excel格式是否符合要求？
```python
# 可以先读取文件预览
read_file(context_path="/nfs/data", filename="quotations.xlsx", max_lines=5)
```

---

## ✅ 成功标准

执行本Skill后，应达到：
- ✅ 正确定位Excel文件
- ✅ 正确调用import工具
- ✅ 正确处理重复SMILES（询问用户）
- ✅ 正确解读导入结果
- ✅ 清晰向用户报告结果

**目标成功率**: ≥ 70%（第1次调用）

---

**Skill版本**: v1.0  
**维护者**: XCS_Genius Team  
**更新日期**: 2026-02-25
