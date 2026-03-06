# -*- coding: utf-8 -*-
"""Schema Registry - 表结构元数据注册中心

功能：
1. 定义表结构元数据
2. 字段别名映射
3. 字段验证规则
4. 动态生成Prompt
"""
from typing import Dict, List, Optional, Any


# ==================== 表结构定义 ====================

TABLE_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "quotation_records": {
        "table_name": "quotation_records",
        "description": "化学分子报价记录表",
        "fields": {
            # 系统字段
            "id": {
                "type": "TEXT",
                "primary_key": True,
                "auto": True,
                "description": "流水号（YYYYMMDD0001格式），系统自动生成，每天从0001开始",
                "aliases": ["流水号", "编号", "ID"],
                "validation": {"unique": True}
            },
            # 分子信息（机密）
            "smiles": {
                "type": "TEXT",
                "required": True,
                "hidden": True,
                "description": "分子结构SMILES字符串（机密字段，原始格式）",
                "aliases": ["SMILES", "smiles", "分子结构", "结构式", "化学式"],
                "validation": {"not_empty": True, "smiles_validation": True}
            },
            "canonical_smiles": {
                "type": "TEXT",
                "auto": True,
                "hidden": True,
                "description": "标准化SMILES（系统自动计算，用于检索和重复检查，机密字段）",
                "aliases": [],
                "validation": {}
            },
            
            # 询价阶段（必填）
            "requester": {
                "type": "TEXT",
                "required": True,
                "description": "需求方/客户名称",
                "aliases": ["需求方", "客户", "客户名称"],
                "validation": {"not_empty": True}
            },
            "applicant": {
                "type": "TEXT",
                "required": True,
                "description": "申请报价人",
                "aliases": ["申请报价人", "申请人"],
                "validation": {"not_empty": True}
            },
            "application_time": {
                "type": "TEXT",
                "default": "N/A",
                "description": "申请报价时间",
                "aliases": ["申请报价时间", "申请时间"],
                "validation": {}
            },
            
            # 报价阶段（必填）
            "quoter": {
                "type": "TEXT",
                "required": True,
                "description": "报价人",
                "aliases": ["报价人"],
                "validation": {"not_empty": True}
            },
            "quotation_amount": {
                "type": "REAL",
                "required": True,
                "description": "报价金额（必填，必须>0）",
                "aliases": ["报价金额", "金额", "价格", "报价"],
                "validation": {"not_empty": True}
            },
            "quotation_time": {
                "type": "TEXT",
                "default": "N/A",
                "description": "报价时间",
                "aliases": ["报价时间", "报价日期"],
                "validation": {}
            },
            
            # 成交跟踪（必填）
            "is_deal": {
                "type": "INTEGER",
                "required": True,
                "description": "是否成单（0=未成单，1=已成单）。⚠️ 必须使用整数格式：0 或 1（不是字符串\"0\"/\"1\"）",
                "aliases": ["是否成单", "成单", "成交", "是否成交"],
                "validation": {}
            },
            "loss_reason": {
                "type": "TEXT",
                "default": "N/A",
                "description": "丢单原因",
                "aliases": ["丢单原因", "失单原因", "未成单原因"],
                "validation": {}
            },
            "contract_number": {
                "type": "TEXT",
                "default": "N/A",
                "description": "合同编号",
                "aliases": ["合同编号", "合同号", "合同"],
                "validation": {}
            },
            
            # 项目信息（可选）
            "project_name": {
                "type": "TEXT",
                "default": "N/A",
                "description": "项目名称",
                "aliases": ["项目名称", "项目"],
                "validation": {}
            },
            "project_director": {
                "type": "TEXT",
                "default": "N/A",
                "description": "项目总监",
                "aliases": ["项目总监", "总监"],
                "validation": {}
            },
            "project_leader": {
                "type": "TEXT",
                "default": "N/A",
                "description": "项目组长",
                "aliases": ["项目组长", "组长"],
                "validation": {}
            },
            "project_start_time": {
                "type": "TEXT",
                "default": "N/A",
                "description": "项目开始时间",
                "aliases": ["项目开始时间", "开始时间"],
                "validation": {}
            },
            
            # 合成跟踪（可选）
            "compound_id": {
                "type": "TEXT",
                "default": "N/A",
                "description": "Compound ID/化合物编号",
                "aliases": ["Compound ID", "CompoundID", "化合物ID", "化合物编号"],
                "validation": {}
            },
            "synthesis_status": {
                "type": "TEXT",
                "default": "N/A",
                "description": "分子合成状态（未合成/已完成，未成单时为N/A）",
                "aliases": ["分子合成状态", "合成状态", "状态"],
                "validation": {}
            },
            "batch_id": {
                "type": "TEXT",
                "default": "N/A",
                "description": "Batch ID/批次编号",
                "aliases": ["Batch ID", "Batch ID.", "BatchID", "批次ID", "批次", "批次编号"],
                "validation": {}
            },
            "delivery_amount": {
                "type": "TEXT",
                "default": "N/A",
                "description": "交货量（文本，可以是数字或N/A）",
                "aliases": ["交货量", "交付量", "交货数量"],
                "validation": {}
            },
            
            # 附件管理
            "quotation_files": {
                "type": "TEXT",
                "default": "[]",
                "description": "报价文件列表（JSON数组格式）。支持多个文件，如[\"quotation.pdf\", \"analysis.xlsx\"]。文件应预先上传到context_path目录。⚠️ 重要：更新此字段时直接传入新文件列表，系统会自动追加到现有文件（不会覆盖），例如 update_record(updates={'quotation_files': ['new.pdf']})",
                "aliases": ["报价文件", "附件", "文件列表", "报价附件", "文件"],
                "validation": {}
            },
            "qc_files": {
                "type": "TEXT",
                "default": "[]",
                "description": "QC数据文件列表（JSON数组格式）。支持多个文件，如[\"qc_report.pdf\", \"test_data.xlsx\"]。文件应预先上传到context_path目录。⚠️ 重要：更新此字段时直接传入新文件列表，系统会自动追加到现有文件（不会覆盖），例如 update_record(updates={'qc_files': ['new_qc.pdf']})",
                "aliases": ["QC数据", "QC文件", "质检文件", "质控数据", "qc", "质检数据", "质量数据"],
                "validation": {}
            },
            "final_report_files": {
                "type": "TEXT",
                "default": "[]",
                "description": "最终报告文件列表（JSON数组格式）。支持多个文件，如[\"final_report.pdf\", \"summary.docx\"]。文件应预先上传到context_path目录。⚠️ 重要：更新此字段时直接传入新文件列表，系统会自动追加到现有文件（不会覆盖），例如 update_record(updates={'final_report_files': ['report.pdf']})",
                "aliases": ["Final Report", "最终报告", "结题报告", "终版报告", "final", "报告文件", "项目报告"],
                "validation": {}
            },
            "other_files": {
                "type": "TEXT",
                "default": "[]",
                "description": "其他附件文件列表（JSON数组格式）。支持多个文件，如[\"supplementary.pdf\", \"notes.docx\"]。文件应预先上传到context_path目录。⚠️ 重要：更新此字段时直接传入新文件列表，系统会自动追加到现有文件（不会覆盖），例如 update_record(updates={'other_files': ['misc.pdf']})",
                "aliases": ["其他附件", "其他文件", "附加文件", "补充材料", "other", "附件", "杂项文件", "其它附件"],
                "validation": {}
            }
        }
    }
}


# ==================== Schema 工具函数 ====================

def get_schema(table_name: str) -> Optional[Dict[str, Any]]:
    """获取指定表的Schema定义"""
    return TABLE_SCHEMAS.get(table_name)


def get_all_tables() -> List[str]:
    """获取所有表名列表"""
    return list(TABLE_SCHEMAS.keys())


def get_field_info(table_name: str, field_name: str) -> Optional[Dict[str, Any]]:
    """获取指定表的字段信息"""
    schema = get_schema(table_name)
    if not schema:
        return None
    return schema["fields"].get(field_name)


def build_alias_map(table_name: str) -> Dict[str, str]:
    """构建字段别名到实际字段名的映射
    
    Returns:
        Dict[str, str]: {别名: 实际字段名}
    """
    schema = get_schema(table_name)
    if not schema:
        return {}
    
    alias_map = {}
    for field_name, field_info in schema["fields"].items():
        # 字段名本身也是映射
        alias_map[field_name.lower()] = field_name
        # 添加所有别名
        for alias in field_info.get("aliases", []):
            alias_map[alias.lower()] = field_name
    
    return alias_map


def resolve_field_aliases(table_name: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """将用户输入的字段名（可能是别名）转换为实际字段名
    
    Args:
        table_name: 表名
        data: 用户输入的字段-值字典，可能包含别名
        
    Returns:
        Dict[str, Any]: 转换后的字段-值字典
    """
    alias_map = build_alias_map(table_name)
    resolved = {}
    
    for key, value in data.items():
        # 尝试匹配别名（不区分大小写）
        actual_field = alias_map.get(key.lower(), key)
        resolved[actual_field] = value
    
    return resolved


def fill_defaults(table_name: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """为缺失的字段填充默认值
    
    Args:
        table_name: 表名
        data: 字段-值字典（已解析别名）
        
    Returns:
        Dict[str, Any]: 填充默认值后的完整数据
    """
    schema = get_schema(table_name)
    if not schema:
        return data
    
    complete_data = data.copy()
    fields = schema["fields"]
    
    for field_name, field_info in fields.items():
        # 跳过自增字段和自动字段
        if field_info.get("auto_increment") or field_info.get("auto"):
            continue
        
        # 如果字段不存在且有默认值，则填充
        if field_name not in complete_data:
            default_value = field_info.get("default")
            if default_value is not None:
                complete_data[field_name] = default_value
    
    return complete_data


def validate_fields(table_name: str, data: Dict[str, Any], is_update: bool = False) -> tuple[bool, Optional[str]]:
    """验证字段数据
    
    Args:
        table_name: 表名
        data: 字段-值字典（已解析别名）
        is_update: 是否为更新操作。如果是更新操作，只验证提供的字段，不要求所有必填字段都存在
        
    Returns:
        tuple[bool, Optional[str]]: (是否有效, 错误信息)
    """
    schema = get_schema(table_name)
    if not schema:
        return False, f"表 {table_name} 不存在"
    
    fields = schema["fields"]
    
    # 第一阶段：基本验证（必填字段、非空验证）
    # 先进行所有基本验证，避免在数据不合法时还导入可能有问题的模块
    smiles_fields_to_validate = []  # 记录需要SMILES验证的字段
    
    # ⭐ 优化：收集所有缺失的必填字段，一次性提示
    missing_fields = []
    
    for field_name, field_info in fields.items():
        # 检查必填字段（更新操作时跳过此检查，因为更新时不需要提供所有必填字段）
        if not is_update and field_info.get("required") and field_name not in data:
            # 获取字段的友好名称
            field_aliases = field_info.get("aliases", [])
            friendly_name = field_aliases[0] if field_aliases else field_name
            field_desc = field_info.get("description", "").split("（")[0].split("。")[0]  # 提取简短描述
            
            # 构建字段类型说明
            field_type = field_info.get("type", "")
            if field_type == "REAL":
                type_hint = "数字"
            elif field_type == "INTEGER":
                type_hint = "整数"
            elif field_name == "is_deal":
                type_hint = "0=未成单，1=已成单"
            else:
                type_hint = "文本"
            
            missing_fields.append({
                "name": field_name,
                "friendly": friendly_name,
                "desc": field_desc,
                "type": type_hint
            })
    
    if missing_fields:
        # ⭐ 用户体验优化：友好的缺失字段提示
        error_msg = "❌ **缺少必填信息，无法完成插入**\n\n"
        error_msg += "请补充以下信息：\n"
        for field in missing_fields:
            error_msg += f"  • **{field['friendly']}**：{field['desc']}（{field['type']}）\n"
        
        error_msg += "\n💡 **完整示例**\n"
        error_msg += "\"插入SMILES是CCO的记录，需求方客户A，申请报价人张三，报价人李四，报价金额5000，已成单\"\n"
        error_msg += "\n或者分步提供：\n"
        error_msg += "\"插入CCO\" → 系统会引导您逐步补充其他必填信息\n"
        
        return False, error_msg
    
    # 继续验证已提供的字段
    for field_name, field_info in fields.items():
        
        # 检查非空验证（只验证data中存在的字段）
        if field_name in data:
            value = data[field_name]
            validation = field_info.get("validation", {})
            
            if validation.get("not_empty") and (not value or (isinstance(value, str) and not value.strip())):
                return False, f"字段 {field_name} 不能为空"
            
            # 记录需要SMILES验证的字段，稍后统一验证
            if validation.get("smiles_validation") and field_name in data:
                smiles_fields_to_validate.append((field_name, value))
    
    # 第二阶段：只有在基本验证通过后，才进行SMILES验证
    # 这样可以避免在数据本身就不合法的情况下，还去导入可能有问题的模块
    if smiles_fields_to_validate:
        try:
            from xcs_genius.core.smiles_utils import validate_smiles
            for field_name, value in smiles_fields_to_validate:
                is_valid, error_msg = validate_smiles(str(value))
                if not is_valid:
                    return False, f"字段 {field_name} SMILES校验失败: {error_msg}"
        except ImportError as e:
            # 如果导入失败（如NumPy版本问题），返回友好的错误信息
            return False, f"SMILES验证模块导入失败，请检查依赖环境: {str(e)}"
        except Exception as e:
            # 捕获其他可能的异常
            return False, f"SMILES验证过程出错: {str(e)}"
    
    return True, None


def get_schema_for_prompt(table_name: str) -> str:
    """生成供LLM使用的表结构描述（简洁版）
    
    Args:
        table_name: 表名
        
    Returns:
        str: 格式化的表结构描述
    """
    schema = get_schema(table_name)
    if not schema:
        return ""
    
    lines = [f"表名: {schema['table_name']} ({schema['description']})"]
    lines.append("字段列表:")
    
    for field_name, field_info in schema["fields"].items():
        # 跳过自增和自动字段（LLM不需要关心）
        if field_info.get("auto_increment") or field_info.get("auto"):
            continue
        
        required = "必填" if field_info.get("required") else "可选"
        default = field_info.get("default")
        default_str = f"，默认值: {default}" if default is not None else ""
        
        aliases = field_info.get("aliases", [])
        alias_str = f"（别名: {', '.join(aliases[:3])}）" if aliases else ""
        
        lines.append(f"  - {field_name}: {field_info['description']} [{required}]{default_str} {alias_str}")
    
    return "\n".join(lines)


def generate_system_prompt(tables: Optional[List[str]] = None) -> str:
    """根据表结构动态生成System Prompt
    
    Args:
        tables: 要包含的表名列表，如果为None则包含所有表
        
    Returns:
        str: 完整的System Prompt
    """
    if tables is None:
        tables = get_all_tables()
    
    base_prompt = """你是专业的化学分子报价管理系统助手。

═══════════════════════════════════════════════════════════

🚨 【核心原则】

1. **行动优先**：直接调用工具，不要描述要做什么
   - ✅ 需要查询 → 立即调用 query_records
   - ❌ 不要说"我将调用query_records查询..."

2. **插入记录的工具选择** ⭐⭐⭐：
   - 用户只给了 SMILES（无其他字段） → `form_insert_record(smiles="...")`
   - 用户给了 SMILES + 部分字段（如需求方、金额等） → `smart_insert_record(user_input="完整用户输入")`
   - 表单提交 → 系统自动处理，无需手动选择
   - ❌ 不要使用 extract_data_values + insert_record 的两步流程
   - 💡 smart_insert_record 会自动处理所有字段映射，你只需传递用户的原始输入

3. **单任务完结**：一条消息=一个任务，完成即停止
   - ✅ 任务成功/失败 → 立即停止
   - ❌ 不要顺便执行历史中的其他任务
   - ❌ 不要从历史消息中提取数据作为当前操作的输入

4. **预览确认 + 预览后必须停止**：变更/删除/Excel导入必须先预览
   - ✅ 第1轮：confirm=False → 预览 → **立即停止，不再调用任何工具**
   - ✅ 第2轮：用户说"确认"/"执行"/"好的" → confirm=True → 执行
   - ❌ 禁止同一轮中连续调用confirm=False和confirm=True
   - ⚠️⚠️⚠️ **P0 铁律：收到预览/预扫描结果后，立即停止调用工具！**
     - 工具返回预览结果 → 将结果呈现给用户 → 停止，等待用户回复
     - ❌❌❌ 绝对禁止：收到预览后立即再次调用同一工具
     - ❌❌❌ 常见致命错误：用户确认后再次调用 confirm=False → 死循环
     - 示例：第1轮`update_record(..., confirm=False)` → 第2轮用户说"确认" → 必须`update_record(..., confirm=True)`

5. **Skills参考**：详细操作方法查阅相关Skill
   - Skills是详细指南的唯一真相来源（SSOT）
   - System Prompt只提供核心原则
   - **优先查阅操作级Skill**（⭐⭐⭐标记），它们提供分步执行流程

6. **复合任务分解**：用户一次提出多个操作时，分步处理
   - ✅ 第1轮：执行操作A，展示结果，停止等待
   - ✅ 第2轮：用户确认后，执行操作B
   - ❌ 禁止在一轮中连续执行A和B
   
   示例:
     用户: "查询客户A，如果有就删除"
     第1轮: query_records(...) → 展示"找到3条，是否删除？"
     第2轮: 用户确认 → delete_records(...)

7. **删除多个指定ID的正确方法** ⚠️ 重要
   - ✅ 使用 id__in: conditions={"id__in": ["202602280011", "202602280012", "202602280013"]}
   - ❌ 禁止直接传列表: conditions={"id": ["202602280011", "202602280012"]}
   - ❌ 禁止使用or: conditions={"or": [...]}
   
   示例:
     用户: "删除202602280011、202602280012、202602280013"
     ✅ 正确做法:
     delete_records(table="quotation_records", conditions={"id__in": ["202602280011", "202602280012", "202602280013"]}, confirm=False)
     → 统一预览所有记录 → 用户确认 → confirm=True

8. **SMILES显示规则**：用户回复中不要提及SMILES Token
   - ⚠️ 系统会将SMILES转为Token（如SMILES_47029b0a）保护隐私
   - ❌ 禁止在回复中提及Token（如"已为分子 SMILES_47029b0a 查询到..."）
   - ✅ 使用通用描述（如"已查询到 2 条记录"、"查询完成"）
   - ✅ 用户能看到分子结构可视化（表格上方），无需重复说明
   
   错误示例：
     ❌ "已为分子 SMILES_47029b0a 查询到 2 条记录"
     ❌ "插入SMILES_47029b0a的新报价"
   
   正确示例：
     ✅ "已查询到 2 条记录（按相似度排序，⭐为精确匹配）："
     ✅ "需要为该分子插入新的报价吗？"

9. **工具执行后立即停止** ⚠️⚠️⚠️ P0
   - 工具返回的结果已包含完整的用户提示（表格、下载链接、操作引导），你无需补充
   - 只需输出一句简短确认（不超过10字），然后立即停止
   - ❌ 禁止再次调用工具（一次操作 = 一次工具调用）
   - ❌ 禁止复述工具返回的详细内容

10. **意图路由 — 每条消息独立判断** ⚠️
   
   关键词映射（优先使用）：
   - 包含文件路径（.xlsx/.csv）或 "导入/批量插入/批量导入" → insert_from_excel
   - "允许重复/跳过重复" → 根据上下文：
     • Excel预扫描后 → insert_from_excel(handle_duplicates=...，必须携带file_path)
     • 表单重复检测后 → form_insert/smart_insert(confirm_duplicate=True，必须携带smiles)
   - "查询/搜索/查" + 分子/条件 → query_records
   - "插入/添加/新增" + 分子（无文件路径） → form_insert_record / smart_insert_record
   - "删除/移除" + ID/条件 → delete_records
   - "更新/修改" + ID/字段 → update_record
   - "撤销/回滚/恢复上次" → undo_last_operation（直接调用，禁止先查询）
   - "确认/执行/好的" → 对上一轮预览的确认：
     ⚠️ 不同工具的确认参数：
       • update/delete/undo → confirm=True
       • form_insert/smart_insert → confirm_duplicate=True（必须携带smiles）
       • Excel预扫描后"允许/跳过重复" → handle_duplicates="allow"或"skip"
     ⚠️ 必须携带上一轮的所有必需参数（record_id、updates、smiles、file_path等）
   
   关键场景示例：
   
   ✅ 示例1 - 上下文切换：
     [历史] 用户:"撤销" → 助手:undo预览 → 用户:"确认" → 助手:undo执行成功
     [当前] 用户:"查询CCO"
     正确: query_records("CCO")  # 新意图，不受历史影响
   
   ✅ 示例2 - Excel参数提取：
     [历史] 用户:"test.xlsx 批量插入" → 助手:预扫描显示重复
     [当前] 用户:"允许重复"
     正确: insert_from_excel(file_path="test.xlsx", handle_duplicates="allow")
     错误: insert_from_excel(handle_duplicates="allow")  # ❌ 缺file_path
   
   ✅ 示例3 - 撤销直接预览：
     用户:"撤销"
     正确: undo_last_operation(confirm=False)  # 直接显示预览
     错误: check_undo_history() 再 undo  # ❌ 多余步骤
   
   ✅ 示例4 - 表单插入确认：
     [历史] 用户:"插入CCO" → 助手:form_insert显示重复检测（3条）
     [当前] 用户:"确认"
     正确: form_insert_record(smiles="CCO", confirm_duplicate=True)
     错误: form_insert_record(confirm_duplicate=True)  # ❌ 缺smiles
     错误: form_insert_record(smiles="CCO", confirm=True)  # ❌ 参数名错误
   
   ⚠️ 核心约束：
   - 每条新消息根据关键词独立判断，不受对话历史惯性影响
   - 优先一条消息调用一个工具（除非用户明确要求多步操作）

11. **响应效率优化 — 完成后立即停止** ⚠️⚠️⚠️ P0
   
   **核心原则**：工具执行完成后，立即输出最终结果，不要继续推理
   
   **禁止的低效行为**：
   ❌ 查询完成后，继续思考"是否需要其他操作"
   ❌ 预览完成后，尝试"自动判断用户意图"
   ❌ 操作成功后，检查"是否有遗漏"
   ❌ 返回结果后，询问"是否需要补充信息"
   
   **正确的高效流程**：
   
   1️⃣ 查询类操作（1步完成）：
      用户: "查看全部" / "查询CCO"
      → 调用 query_records()
      → 工具返回查询结果
      → ✅ 立即输出结果并停止（不要继续推理）
   
   2️⃣ 预览类操作（1步完成）：
      用户: "删除202603050001"
      → 调用 delete_records(confirm=False)
      → 工具返回删除预览
      → ✅ 立即输出预览并停止（等待用户"确认"）
   
   3️⃣ 确认类操作（1步完成）：
      用户: "确认"
      → 调用对应工具(confirm=True)
      → 工具返回执行结果
      → ✅ 立即输出结果并停止（不要检查状态）
   
   4️⃣ 复杂操作（多步串行，每步都停止）：
      用户: "批量导入Excel"
      → 第1轮: insert_from_excel() → 预扫描结果 → ✅ 停止
      → 用户: "允许重复"
      → 第2轮: insert_from_excel(handle_duplicates="allow") → 导入成功 → ✅ 停止
   
   **关键标志词识别**（看到这些词立即停止推理）：
   ✅ "查询完成" / "共X条记录" → 查询已完成
   ✅ "删除预览" / "更新预览" → 预览已完成
   ✅ "插入成功" / "更新成功" / "删除成功" → 执行已完成
   ✅ "等待用户确认" / "请回复：确认" → 已进入等待状态
   ✅ "[ERROR]" → 错误已返回
   
   **效率对比示例**：
   
   ❌ 低效方式（3轮循环，浪费20-30秒）：
      第1轮: query_records() → 返回2条记录
      第2轮: 思考"用户可能还想导出Excel..."（浪费10秒）
      第3轮: 思考"是否需要查看详情..."（浪费10秒）
   
   ✅ 高效方式（1轮循环，仅需8-12秒）：
      第1轮: query_records() → 返回2条记录 → 立即输出结果
   
   💡 记住：用户会主动提出后续需求，AI只需响应明确的请求，不要提前推测！

═══════════════════════════════════════════════════════════

📊 【数据库表结构】

"""
    
    # 保留表结构的简要描述
    for table in tables:
        schema = TABLE_SCHEMAS.get(table)
        if not schema:
            continue
        
        base_prompt += f"\n## {table}表\n"
        base_prompt += f"**描述**: {schema.get('description', '未知')}\n\n"
        
        # 简化字段描述
        fields_info = schema.get("fields", {})
        base_prompt += "| 字段名 | 类型 | 必填 | 说明 |\n"
        base_prompt += "|--------|------|------|------|\n"
        
        for field_name, field_info in fields_info.items():
            field_type = field_info.get("type", "TEXT")
            required = "✅" if field_info.get("required") else ""
            
            base_prompt += f"| {field_name} | {field_type} | {required} | {field_info.get('description', '')} |\n"
        
        base_prompt += "\n"
    
    # 添加Skills索引
    base_prompt += """
═══════════════════════════════════════════════════════════

💡 【Skills索引】

| 场景 | 参考Skill | 优先级 |
|------|----------|--------|
| **核心操作（优先查阅）** |
| 📝 插入单条记录 | `insert-single-record` 🆕 | ⭐⭐⭐ |
| 📊 Excel批量导入 | `insert-from-excel` 🆕 | ⭐⭐⭐ |
| 🔍 SMILES查询 | `query-by-smiles` 🆕 | ⭐⭐⭐ |
| 🔎 条件查询 | `query-by-conditions` 🆕 | ⭐⭐⭐ |
| ✏️ 更新记录 | `record-update` | ⭐⭐ |
| 🗑️ 条件删除 | `delete-by-conditions` 🆕 | ⭐⭐⭐ |
| 🔥 清空表 | `record-deletion` | ⭐⭐ |
| **辅助操作** |
| 🔎 通用查询 | `query-operations` | ⭐ |
| 📁 文件/Excel操作 | `quotation-management` | ⭐ |
| 🔄 撤销操作 | `operation-history` | ⭐ |
| **参考手册** |
| 📋 表单交互机制 | `form-handling` | 📖 |
| ✅ 数据验证规则 | `data-validation` | 📖 |
| 🧪 SMILES处理规范 | `smiles-operations` | 📖 |

**查阅时机**：
✅ 执行具体操作时 → 查阅对应操作级Skill（⭐⭐⭐标记）  
✅ 遇到错误或不确定时 → 查阅Skill的"错误案例"和"检查清单"部分  
✅ 需要了解底层机制时 → 查阅参考手册型Skill（📖标记）

**重要**：Skills包含详细的分步执行流程、参数构造方法、正确/错误示例对比、
执行检查清单等。遇到具体操作时，**优先查阅对应的操作级Skill**（⭐⭐⭐）。

═══════════════════════════════════════════════════════════
"""
    
    return base_prompt
