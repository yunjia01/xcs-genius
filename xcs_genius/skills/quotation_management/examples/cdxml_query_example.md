# CDXML文件查询示例

本示例展示如何从化学结构文件查询报价数据。

## 支持的文件格式

| 格式 | 扩展名 | 推荐度 | 说明 |
|------|--------|--------|------|
| MDL Molfile | .mol | ⭐⭐⭐ | 最推荐，兼容性最好 |
| Structure Data File | .sdf | ⭐⭐⭐ | 最推荐，支持多分子 |
| ChemDraw XML | .cdxml | ⭐⭐ | 部分支持 |
| ChemDraw Binary | .cdx | ⭐⭐ | 部分支持 |

## 使用场景

### 场景1：单分子查询

用户有一个分子的结构文件，想查询报价：

```python
# 查询aspirin.mol文件中的分子
query_from_cdxml(
    cdxml_path="aspirin.mol",
    table="quotation_records",
    limit=100
)
```

**结果**：
- 系统提取SMILES
- 自动进行相似度搜索（阈值0.2）
- 返回匹配的报价记录
- XCurve可视化分子结构

### 场景2：多分子批量查询

用户有一个包含多个分子的SDF文件：

```python
# 查询molecules.sdf中的所有分子
query_from_cdxml(
    cdxml_path="molecules.sdf",
    table="quotation_records",
    limit=50  # 每个分子返回最多50条
)
```

**注意**：
- 最多支持20个分子
- 每个分子独立查询
- 结果按分子分组显示

### 场景3：相对路径查询

当提供了context_link时，使用相对路径：

```python
# 假设context_link="/opt/data/"
# 文件实际路径：/opt/data/molecules/aspirin.mol

query_from_cdxml(
    cdxml_path="molecules/aspirin.mol",  # 相对路径
    table="quotation_records"
)
# → 自动拼接为完整路径
```

## 查询流程

```
Step 1: 文件验证
   ↓
Step 2: 提取SMILES（自动标准化）
   ↓
Step 3: 对每个SMILES执行相似度搜索
   ↓
Step 4: 返回XCurve可视化结果
```

## 输出示例

```
🧪 分子1 - aspirin

### 查询分子
[Large分子结构图]

### 匹配记录 (2条)
| Row | smiles | Similarity | requester | quotation_amount |
|-----|--------|-----------|-----------|-----------------|
| 1⭐ | [图]   | 1.000     | 客户A     | ¥8,450.0       |
| 2   | [图]   | 0.85      | 客户B     | ¥9,200.0       |

---

🧪 分子2 - ibuprofen

### 查询分子
[Large分子结构图]

### 匹配记录 (0条)
*未找到匹配记录*
```

## 错误处理

### 文件不存在
```
❌ 文件不存在: aspirin.cdxml

💡 建议：
1. 检查文件路径是否正确
2. 使用 list_files("*.cdxml") 查看可用文件
3. 确认context_link是否正确设置
```

### 文件格式不支持
```
❌ 无法解析CDXML文件

💡 建议：
1. 使用ChemDraw另存为.mol或.sdf格式
2. 或直接提供SMILES字符串查询
```

### SMILES提取失败
```
❌ 文件中未找到有效分子结构

💡 建议：
1. 检查文件是否包含有效分子
2. 确认文件未损坏
3. 尝试其他格式
```

## 命令参考

```python
# 基础查询
query_from_cdxml("molecule.mol")

# 指定表和限制
query_from_cdxml(
    cdxml_path="molecule.mol",
    table="quotation_records",
    limit=100
)

# 相对路径
query_from_cdxml("data/molecules.sdf")

# 绝对路径
query_from_cdxml("/opt/data/molecules/aspirin.mol")
```

## 技术细节

### SMILES提取
- 使用Open Babel库
- 自动标准化（Canonical SMILES）
- 去除重复结构

### 相似度搜索
- 算法：Morgan Fingerprint + Tanimoto相似度
- 默认阈值：0.2（经过优化）
- 排序：按相似度降序

### 性能
- 单分子查询：< 1秒
- 多分子查询：< 5秒（10个分子）
- 大文件（>20分子）：自动限制

---

**提示**：如果需要更精确的控制，可以先提取SMILES，然后使用`query_records`进行查询。
