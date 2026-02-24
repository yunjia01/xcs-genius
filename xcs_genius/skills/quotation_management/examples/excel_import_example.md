# Excel导入示例数据

本示例展示了报价数据Excel的标准格式。

## 示例1：基本格式

| smiles | 需求方 | 申请报价人 | 报价人 | 报价金额 | 是否成单 |
|--------|-------|----------|-------|---------|---------|
| CCO | 客户A | 张三 | 李四 | 5000 | 0 |
| CC(C)O | 客户B | 王五 | 赵六 | 8000 | 1 |
| c1ccccc1 | 客户C | 刘七 | 陈八 | 12000 | 0 |

## 示例2：完整字段

包含所有可选字段：

| SMILES | 客户 | 申请人 | 报价人 | 金额 | 成单 | 丢单原因 | 合同号 | 项目名称 |
|--------|------|-------|-------|------|------|---------|--------|---------|
| CCO | 客户QJ-53 | 刘畅 | 赵磊 | 8450 | 0 | 价格偏高 | N/A | N/A |
| CCCO | 客户JT-45 | 林晨 | 周婷 | 8720 | 1 | N/A | HT2024001 | XXX项目 |

## 字段说明

### 必填字段
- **smiles**: 分子SMILES结构（支持别名：SMILES, 分子结构, 结构式）
- **requester**: 需求方（支持别名：需求方, 客户, 客户名称）
- **applicant**: 申请报价人（支持别名：申请报价人, 申请人）
- **quoter**: 报价人
- **quotation_amount**: 报价金额（支持别名：报价金额, 金额, 价格，数值类型）
- **is_deal**: 是否成单（支持别名：是否成单, 成单, 成交，0或1）

### 可选字段
- **loss_reason**: 丢单原因
- **contract_number**: 合同编号
- **project_name**: 项目名称
- **project_director**: 项目总监
- **project_leader**: 项目组长
- 等等...

## 导入命令

```python
# 基础导入（自动检测重复）
insert_from_excel(table="quotation_records", file_path="example.xlsx")

# 跳过重复行
insert_from_excel(
    table="quotation_records", 
    file_path="example.xlsx",
    handle_duplicates="skip"
)

# 允许重复（同一分子的不同报价）
insert_from_excel(
    table="quotation_records", 
    file_path="example.xlsx",
    handle_duplicates="allow"
)
```

## 注意事项

1. ✅ Excel第一行必须是字段名（中英文均可）
2. ✅ SMILES会自动验证合法性
3. ✅ 系统自动检测SMILES重复（基于标准化结构）
4. ✅ 流水号（id）自动生成，无需提供
5. ⚠️ 必填字段不能为空
6. ⚠️ 报价金额必须为数值
7. ⚠️ 是否成单必须为0或1
