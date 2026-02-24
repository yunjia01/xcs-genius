# 文件归档失败修复报告

## 📋 问题描述

**症状**：
- 数据库更新成功，显示文件已添加
- 但文件归档失败，错误信息：`Non-relative patterns are unsupported`
- 文件未保存到永久目录 `/opt/nfs-share/attachments/{record_id}/`

**影响范围**：
- 所有文件类型（.doc, .jpg, .pptx, .pdf等）
- 导致数据库与文件系统不一致
- 切换会话后文件链接失效

## 🔍 根本原因

**代码位置**：`xcs_genius/core/tools.py` 第163-174行

**错误逻辑**：
```python
# 原代码（有bug）
if file_path.is_absolute() and file_path.exists():
    # 情况1：路径存在
    source_path = file_path
    original_filename = file_path.name
else:
    # 情况2：假设是纯文件名，但实际可能是"不存在的完整路径"
    original_filename = str(file_input)  # ← BUG: 这里会是完整路径字符串
    source_path = _find_file_in_nfs(original_filename, record_id)
```

**问题场景**：
```
输入：file_input = "/opt/nfs-share/projects/607b.../报价1_xxx.doc"

执行流程：
1. file_path.is_absolute() → True ✅
2. file_path.exists() → False ❌ (文件可能被移动/删除)
3. 进入 else 分支
4. original_filename = "/opt/nfs-share/projects/.../报价1.doc"  # ← 完整路径！
5. _find_file_in_nfs("/opt/nfs-share/.../报价1.doc", record_id)
6. _find_file_in_nfs 误认为是文件名，构造绝对路径 glob pattern
7. Path.glob() → NotImplementedError: Non-relative patterns are unsupported
```

## ✅ 修复方案

**修复代码**：
```python
# 修复后代码
if file_path.is_absolute():
    # 路径是绝对路径
    if file_path.exists():
        # 情况1：完整路径且文件存在 ✅
        source_path = file_path
        original_filename = file_path.name
    else:
        # 情况2：完整路径但文件不存在 ⚠️
        # 🔧 关键修复：提取纯文件名，然后在NFS中查找
        original_filename = file_path.name  # ← 修复点
        logger.debug(f"[ARCHIVE] 路径不存在，尝试通过文件名查找: {original_filename}")
        source_path = _find_file_in_nfs(original_filename, record_id)
        if not source_path:
            logger.warning(f"[ARCHIVE] ⚠️ 源文件未找到: {original_filename}")
            continue
        source_path = Path(source_path)
else:
    # 情况3：纯文件名（不是绝对路径）✅
    original_filename = str(file_input)
    source_path = _find_file_in_nfs(original_filename, record_id)
    if not source_path:
        logger.warning(f"[ARCHIVE] ⚠️ 源文件未找到: {original_filename}")
        continue
    source_path = Path(source_path)
```

**修复逻辑**：
```
输入：file_input = "/opt/nfs-share/projects/607b.../报价1_xxx.doc"

修复后流程：
1. file_path.is_absolute() → True ✅
2. file_path.exists() → False ❌
3. 提取文件名：original_filename = file_path.name → "报价1_xxx.doc" ✅
4. _find_file_in_nfs("报价1_xxx.doc", record_id)
5. _find_file_in_nfs 构造相对路径 glob pattern: "报价1_xxx*.doc"
6. 在全局/临时目录中查找
7. ✅ 找到文件并成功归档
```

## 📊 修复验证

### 验证点：

1. ✅ **语法检查**：`python -m py_compile` 通过
2. ✅ **Linter检查**：无错误
3. ✅ **逻辑完整性**：
   - 情况1（路径存在）：保持原逻辑 ✅
   - 情况2（路径不存在）：正确提取文件名 ✅
   - 情况3（纯文件名）：保持原逻辑 ✅

### 测试场景：

**场景A：文件存在（正常流程）**
```
输入：/opt/nfs-share/projects/xxx/报价1.doc
预期：直接使用该路径，归档成功
```

**场景B：文件不存在（边界情况）**
```
输入：/opt/nfs-share/projects/xxx/报价1.doc（文件已移动）
预期：提取"报价1.doc"，在NFS中查找，归档成功
```

**场景C：纯文件名**
```
输入：报价1.doc
预期：在NFS中查找，归档成功
```

**场景D：多文件混合**
```
输入：4个不同类型的文件（.doc/.jpg/.pptx/.pdf）
预期：全部成功归档到 /opt/nfs-share/attachments/{record_id}/
```

## 🎯 修复影响

**优点**：
- ✅ 修复关键数据丢失bug
- ✅ 不影响正常流程
- ✅ 不涉及LLM或复杂交互
- ✅ 向后兼容
- ✅ 实施风险低

**无副作用**：
- ✅ 不修改System Prompt
- ✅ 不影响LLM稳健性
- ✅ 不破坏现有文件查找机制
- ✅ 纯后端逻辑修复

## 📅 修复时间

- **修复日期**：2026-02-14
- **修复版本**：XCS_Genius v1.0.1
- **优先级**：P0（必须修复）

## 🔍 后续监控

**监控指标**：
1. 文件归档成功率（应为100%）
2. `[ARCHIVE] ❌` 错误日志（应为0）
3. `/opt/nfs-share/attachments/` 目录文件数量
4. 用户报告的"文件找不到"问题

**回归测试**：
- 定期测试多文件更新场景
- 测试不同文件类型（doc/jpg/pptx/pdf/excel等）
- 测试边界情况（文件路径不存在）

---

**修复人员**：AI Assistant  
**审核状态**：待用户测试验证
