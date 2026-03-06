---
name: smiles-operations
description: |
  SMILES分子结构数据的专项操作指南。包括查询策略、重复检测、相似度搜索、
  可视化输出等SMILES相关的所有操作规范。当涉及分子结构查询或插入时使用。
allowed-tools: query_records, query_from_cdxml, insert_record
version: 1.0
---

# SMILES操作规范

## 🧪 SMILES查询策略

### 自动优化流程

系统在查询SMILES时会自动执行以下步骤：

```
用户输入SMILES
    ↓
1. 标准化处理（去除立体化学、手性等差异）
    ↓
2. 精确匹配查询（相似度 = 1.0）
    ↓
3. 找到结果？
   ├─ 是 → 返回精确匹配结果（⭐标记）
   └─ 否 → 执行相似度搜索（阈值 0.2）
         ↓
         返回按相似度降序排列的结果
```

### 查询工具选择

| 场景 | 推荐工具 | 说明 |
|------|---------|------|
| 用户直接给出SMILES字符串 | `query_records()` 传入smiles参数 | 自动相似度搜索 |
| 从CDXML/MOL文件查询 | `query_from_cdxml()` | 自动提取SMILES |
| 按其他字段查询（如客户名） | `query_records()` | 通用查询 |

### 示例

```python
# 场景1：用户提供SMILES字符串
query_records(
    table="quotation_records",
    smiles="CCO",  # 用户输入的SMILES
    limit=10
)
# 结果：
# - 精确匹配（相似度1.0）在前，带⭐标记
# - 相似匹配（相似度0.2-0.99）在后
# - 按相似度降序排列

# 场景2：从文件查询
query_from_cdxml(
    cdxml_path="aspirin.cdxml",
    table="quotation_records",
    mode="similarity",  # 或 "exact"
    limit=100
)
# 结果：自动提取SMILES并查询
```

## 🔍 相似度说明

### 相似度计算

- **算法**：Tanimoto系数（基于Morgan指纹）
- **阈值**：0.2（经过优化的默认值）
- **范围**：0.0（完全不同）~ 1.0（完全相同）

### 相似度解读

| 相似度 | 含义 | 说明 |
|--------|------|------|
| 1.000 | 精确匹配 | 完全相同的分子（⭐标记） |
| 0.8-0.99 | 高度相似 | 结构非常接近 |
| 0.5-0.79 | 中度相似 | 有一定结构相似性 |
| 0.2-0.49 | 低度相似 | 部分子结构相同 |
| < 0.2 | 不相似 | 不返回（低于阈值） |

### 精确匹配的特殊标记

```
查询结果中：
- Row列带⭐：表示精确匹配（相似度=1.0）
- 无⭐：相似度匹配（<1.0）

示例：
| Row | id | smiles | Similarity | ... |
|-----|-----|--------|-----------|-----|
| 1⭐ | 202601260002 | [结构图] | 1.000 | ... |  ← 精确
| 2   | 202601270003 | [结构图] | 0.556 | ... |  ← 相似
```

## 🔁 重复检测机制

### 检测原理

- **基于**：标准化后的SMILES（canonical_smiles）
- **触发**：插入新记录时自动检测
- **目的**：避免同一分子的重复录入

### 重复检测流程

```
insert_record(data={"smiles": "CCO", ...})
    ↓
系统标准化SMILES
    ↓
查询数据库：是否存在相同的canonical_smiles？
    ↓
├─ 否：直接插入
└─ 是：返回重复提示
        ↓
        用户确认？
        ├─ 是：insert_record(..., confirm_duplicate=True)
        └─ 否：取消插入
```

### 重复与相似的区别

| 概念 | 判断依据 | 阈值 | 用途 |
|------|---------|------|------|
| **重复** | 标准化SMILES完全相同 | 精确相等 | 防止重复录入 |
| **相似** | Tanimoto系数 | ≥ 0.2 | 查询相关分子 |

**示例**：
```python
# SMILES1: "CCO" (乙醇)
# SMILES2: "OCC" (乙醇，不同写法)
# → canonical_smiles相同 → 判定为重复

# SMILES1: "CCO" (乙醇)
# SMILES2: "CCCO" (丙醇)
# → canonical_smiles不同 → 不是重复
# → Tanimoto = 0.75 → 相似度匹配
```

### 确认重复插入

```python
# 首次尝试
insert_record(
    table="quotation_records",
    data={"smiles": "CCO", ...}
)
# 结果：⚠️ 检测到重复SMILES...

# 用户确认后
insert_record(
    table="quotation_records",
    data={"smiles": "CCO", ...},
    confirm_duplicate=True  # ← 确认插入重复
)
# 结果：✅ 插入成功（允许同一分子的不同报价）
```

## 🎨 可视化输出（XCurve协议）

### 分子结构图尺寸

| 位置 | 尺寸 | 用途 |
|------|------|------|
| 查询分子展示区 | Large (300x300px) | 清晰展示查询的分子 |
| 表格内的smiles列 | Small (100x100px) | 紧凑显示匹配结果 |

### 输出格式示例

```markdown
### 🧪 查询分子

**SMILES**: CCO  
**中文名**: 乙醇

[Large分子结构图：300x300px]

---

### 📊 匹配记录 (2条)

| Row | id | smiles | Similarity | requester | quotation_amount | ... |
|-----|-----|--------|-----------|-----------|-----------------|-----|
| 1⭐ | 202601260002 | [Small结构图] | 1.000 | 客户A | ¥8,450.0 | ... |
| 2   | 202601270003 | [Small结构图] | 0.556 | 客户B | ¥8,720.0 | ... |

**说明**：
- ⭐ 表示精确匹配（相似度=1.0）
- Similarity列：与查询分子的相似度（0.0-1.0）
```

## 📁 CDXML/MOL文件处理

### 支持的文件格式

| 格式 | 扩展名 | 推荐度 | 说明 |
|------|--------|--------|------|
| MDL Molfile | .mol | ⭐⭐⭐⭐⭐ | 最推荐，兼容性好 |
| Structure Data File | .sdf | ⭐⭐⭐⭐⭐ | 支持多分子 |
| ChemDraw XML | .cdxml | ⭐⭐⭐ | 部分支持 |
| ChemDraw Binary | .cdx | ⭐⭐ | 部分支持 |

### 文件路径处理

```python
# 相对路径（有context_link时推荐）
query_from_cdxml("molecules/aspirin.mol")
# → 自动拼接：<context_link>/molecules/aspirin.mol

# 绝对路径
query_from_cdxml("/opt/data/molecules/aspirin.mol")
# → 直接使用

# 文件不存在时的处理
1. 尝试list_files(pattern="*.mol")
2. 列出可用文件
3. 提示用户选择或上传
```

### 多分子文件处理

```python
# SDF文件可能包含多个分子
query_from_cdxml(
    cdxml_path="compounds.sdf",
    table="quotation_records",
    limit=100  # 每个分子最多返回100条
)
# 结果：
# - 逐个提取SMILES
# - 对每个SMILES执行相似度查询
# - 合并返回所有结果
```

## ⚠️ SMILES验证规则

### 合法性检查

插入或查询时，系统会验证SMILES：

```python
✅ 合法SMILES：
- "CCO" (乙醇)
- "c1ccccc1" (苯)
- "CC(C)O" (异丙醇)

❌ 非法SMILES：
- "ABC123" (无意义字符)
- "C(C" (括号不匹配)
- "" (空字符串)
```

### 长度限制

- **最大长度**：2000字符
- **原因**：防止恶意超长输入
- **处理**：超长SMILES会被拒绝

### 标准化处理

系统会自动标准化SMILES：

```python
输入："OCC" (原始SMILES)
    ↓
标准化："CCO" (canonical SMILES)
    ↓
存储：
- smiles: "OCC" (保留原始)
- canonical_smiles: "CCO" (用于重复检测和查询)
```

## 💡 最佳实践

### 1. 查询时优先使用SMILES

```python
# ✅ 推荐：用SMILES查询
query_records(table="quotation_records", smiles="CCO")

# ⚠️ 不推荐：用中文名查询（可能不准确）
query_records(table="quotation_records", conditions={"项目名称": "乙醇"})
```

### 2. 文件格式选择

```python
# ✅ 最佳：使用.mol或.sdf
query_from_cdxml("aspirin.mol")

# ⚠️ 备选：.cdxml可能解析失败
query_from_cdxml("aspirin.cdxml")
# → 失败时提示用户转换为.mol格式
```

### 3. 重复处理策略

```python
# 场景：同一分子的不同供应商报价
# → 允许重复插入（confirm_duplicate=True）

# 场景：误重复录入
# → 拒绝插入，提示用户检查
```

## 🎯 关键要点

1. **自动相似度搜索**：查询SMILES时系统自动处理，无需手动指定
2. **重复检测基于标准化SMILES**：不同写法的相同分子会被识别为重复
3. **相似度≠重复**：相似度是查询功能，重复是插入保护
4. **文件格式推荐.mol/.sdf**：兼容性和准确性最好
5. **可视化自动生成**：Large用于展示，Small用于表格

---

**版本**: 1.0  
**更新日期**: 2026-02-24  
**适用场景**: 所有涉及SMILES的查询、插入、验证操作
