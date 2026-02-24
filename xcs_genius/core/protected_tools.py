# -*- coding: utf-8 -*-
"""保护层工具函数 - Token还原和双通道输出

这个文件是tools.py的保护层包装，负责：
1. 调用工具前：Token → 真实SMILES
2. 调用工具后：分流输出
   - 用户通道：完整数据（包含SMILES）→ 前端
   - LLM通道：脱敏数据（移除SMILES字段）→ Agent推理

架构：
LLM → protected_tools (Token还原) → tools.py (完整数据) → 
      → ResultInterceptor (分流) → [用户队列 + LLM memory]
"""
from typing import Dict, Any, Optional
from agentscope.tool import ToolResponse
import xcs_genius.core.tools as Tool
import logging

logger = logging.getLogger(__name__)

# 全局保护器和拦截器实例
_protector = None
_interceptor = None
_agent = None  # ⭐ 新增：全局Agent引用


def set_protector(protector):
    """设置全局保护器实例
    
    Args:
        protector: SMILESProtector实例
    """
    global _protector
    _protector = protector


def set_interceptor(interceptor):
    """设置全局拦截器实例
    
    Args:
        interceptor: ResultInterceptor实例
    """
    global _interceptor
    _interceptor = interceptor


def set_agent(agent):
    """设置全局Agent实例（用于访问用户通道队列）
    
    Args:
        agent: QuotationAgent实例
    """
    global _agent
    _agent = agent


def _process_result(result: ToolResponse, tool_name: str) -> ToolResponse:
    """处理工具结果 - 双通道输出（完整版）
    
    双通道架构：
    - 用户通道：完整数据（包含XCurve组件和真实SMILES）→ 前端显示
    - LLM通道：脱敏摘要（只有操作结果，无敏感数据）→ Agent推理
    
    数据流：
    1. Tool返回完整结果（包含XCurve）
    2. ResultInterceptor分流：user_content + llm_result
    3. user_content → 存入 agent._user_channel_queue → stream_handler → 前端
    4. llm_result → 返回给Agent → 存入memory → LLM推理
    
    Args:
        result: 工具返回的完整结果（包含XCurve组件）
        tool_name: 工具名称
        
    Returns:
        ToolResponse: 脱敏后的结果（供LLM使用）
    """
    if _interceptor:
        # 拦截并分流
        user_content, llm_result = _interceptor.intercept(result, tool_name)
        
        # ⭐ 双通道关键：将用户版本存入Agent队列
        if _agent and hasattr(_agent, '_user_channel_queue'):
            _agent._user_channel_queue.append(user_content)
            logger.info(f"[DUAL_CHANNEL] 用户数据已加入队列，长度: {len(user_content)}")
        else:
            logger.warning(f"[DUAL_CHANNEL] Agent队列不可用，用户数据将丢失")
        
        # 直接返回脱敏结果给LLM
        try:
            # 尝试安全地获取长度信息用于日志
            if hasattr(llm_result.content[0], 'text'):
                content_len = len(llm_result.content[0].text)
            elif isinstance(llm_result.content[0], dict):
                content_len = len(llm_result.content[0].get('text', ''))
            else:
                content_len = len(str(llm_result.content[0]))
            logger.info(f"[DUAL_CHANNEL] LLM接收脱敏摘要，长度: {content_len}")
        except Exception as e:
            logger.warning(f"[DUAL_CHANNEL] 日志记录异常: {e}")
        
        return llm_result
    
    # 如果没有拦截器，直接返回原结果
    return result


def insert_record(table: str, data: Dict[str, Any], confirm_duplicate: bool = False) -> ToolResponse:
    """插入记录（保护版本）
    
    Args:
        table: 表名
        data: 字段-值字典（可能包含Token）
        confirm_duplicate: 是否确认插入重复SMILES
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # ⭐ 调试日志：查看接收到的原始参数
    logger.info(f"[INSERT_DEBUG] 接收到的参数: table={table}, data={data}, confirm_duplicate={confirm_duplicate}")
    logger.info(f"[INSERT_DEBUG] is_deal类型: {type(data.get('is_deal'))}, 值: {repr(data.get('is_deal'))}")
    
    # Token还原
    if _protector:
        data = _protector.unmask_for_tools(data)
    
    # 调用原始工具（返回完整数据）
    result = Tool.insert_record(table, data, confirm_duplicate)
    
    # 双通道处理
    return _process_result(result, "插入记录")


def query_records(
    table: str,
    conditions: Optional[Dict[str, Any]] = None,
    limit: int = 10,
    offset: int = 0
) -> ToolResponse:
    """查询记录（保护版本）
    
    Args:
        table: 表名
        conditions: 查询条件（可能包含Token）
        limit: 返回数量限制
        offset: 偏移量
        
    Returns:
        ToolResponse: 查询结果（用户看完整，LLM看脱敏）
    """
    # Token还原
    if _protector and conditions:
        conditions = _protector.unmask_for_tools(conditions)
    
    # 调用原始工具（返回完整数据）
    result = Tool.query_records(table, conditions, limit, offset)
    
    # 双通道处理
    return _process_result(result, "查询记录")


def query_from_cdxml(
    cdxml_path: str,
    table: str = "quotation_records",
    mode: str = "exact",
    limit: int = 100
) -> ToolResponse:
    """从CDXML文件查询报价记录（保护版本）- 支持相对路径
    
    从CDXML文件中提取分子结构并查询数据库。
    支持相对路径（基于context_path）和绝对路径。
    
    Args:
        cdxml_path: CDXML文件路径（支持相对路径或绝对路径）
                   - 相对路径：如 "data.cdxml" 或 "molecules/aspirin.cdxml"
                   - 绝对路径：如 "/opt/data/molecule.cdxml"
        table: 数据表名（默认: quotation_records）
        mode: 查询模式 - "exact"(精确匹配) 或 "similarity"(相似度搜索)
        limit: 每个分子返回的最大记录数（默认: 100）
        
    Returns:
        ToolResponse: 查询结果（用户看完整数据，LLM看脱敏数据）
    
    特性:
        - 自动从CDXML提取所有分子的SMILES
        - 支持单分子和多分子CDXML文件
        - 支持相对路径（自动拼接context_path）
        - 完全复用现有查询逻辑
        - 自动SMILES脱敏保护
    
    示例:
        # 相对路径（需要设置context_link）
        query_from_cdxml("aspirin.cdxml")
        query_from_cdxml("data/molecules.cdxml", mode="similarity")
        
        # 绝对路径
        query_from_cdxml("/opt/data/aspirin.cdxml")
    """
    import os
    from pathlib import Path
    
    # ⭐ 路径处理：支持相对路径
    if not os.path.isabs(cdxml_path):
        # 相对路径：尝试从context_path拼接
        if _agent and hasattr(_agent, 'context_path') and _agent.context_path:
            full_path = str(Path(_agent.context_path) / cdxml_path)
            logger.info(f"[CDXML_QUERY] 相对路径 '{cdxml_path}' → 完整路径 '{full_path}'")
            cdxml_path = full_path
        else:
            logger.warning(f"[CDXML_QUERY] 使用相对路径但未设置context_path: {cdxml_path}")
    
    # 直接调用Tool.query_from_cdxml
    # CDXML文件路径不需要Token还原
    result = Tool.query_from_cdxml(cdxml_path, table, mode, limit)
    
    # 双通道处理（用户看完整数据，LLM看脱敏数据）
    return _process_result(result, "CDXML查询")


def update_record(
    table: str,
    updates: Optional[Dict[str, Any]] = None,
    confirm: bool = False,
    record_id: Optional[str] = None,
    conditions: Optional[Dict[str, Any]] = None
) -> ToolResponse:
    """更新记录（保护版本）- 支持流水号或条件查询
    
    Args:
        table: 表名
        updates: 更新内容（可能包含Token，可选，支持缓存恢复）
        confirm: 是否确认（默认False）
        record_id: 流水号（可选）
        conditions: 查询条件（可能包含Token，可选）
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # 🛡️ 第3层防护：防止快速连续调用（跳过用户确认）
    if confirm and (record_id or conditions):
        try:
            from xcs_genius.server import generate_cache_key, session_preview_cache
            import time
            
            # 生成缓存键
            identifier = record_id if record_id else str(conditions)
            cache_key = generate_cache_key(
                context_path="",
                table=table,
                identifier=identifier,
                operation="update"
            )
            
            # 检查缓存中的预览时间
            if cache_key in session_preview_cache:
                preview_timestamp = session_preview_cache[cache_key].get('timestamp')
                if preview_timestamp:
                    elapsed = time.time() - preview_timestamp
                    
                    # 如果距离预览时间小于2秒，疑似未等待用户确认
                    if elapsed < 2.0:
                        logger.warning(
                            f"[PROTECTED] ⚠️ 检测到快速连续调用 "
                            f"(间隔{elapsed:.2f}秒 < 2秒), 疑似未等待用户确认"
                        )
                        return {
                            "error": (
                                "⚠️ **系统保护机制触发**\n\n"
                                "检测到预览后立即执行更新（未等待用户确认）。\n\n"
                                f"提示：距离上次预览仅 {elapsed:.2f} 秒，系统要求至少 2 秒间隔。\n\n"
                                "💡 **正确流程**：\n"
                                "1. 调用 `update_record(..., confirm=False)` 生成预览\n"
                                "2. 等待用户查看预览并回复「确认」\n"
                                "3. 收到用户确认后，调用 `update_record(..., confirm=True)`\n\n"
                                "🚨 请等待用户明确回复「确认」后再执行。"
                            )
                        }
        except Exception as e:
            logger.warning(f"[PROTECTED] 时间间隔检查失败: {e}")
    
    # 🆕 智能确认检测：如果检测到重复预览且用户有确认意图，自动转换为confirm=True
    if not confirm and (record_id or conditions):
        try:
            from xcs_genius.server import generate_cache_key, session_preview_cache
            
            # 生成缓存键
            identifier = record_id if record_id else str(conditions)
            cache_key = generate_cache_key(
                context_path="",
                table=table,
                identifier=identifier,
                operation="update"
            )
            
            # 检查是否存在预览缓存
            if cache_key in session_preview_cache:
                # 🔧 智能确认功能暂时禁用（避免异步问题）
                # 用户需要明确回复"确认"，LLM会自动调用confirm=True
                pass
        except Exception as e:
            logger.warning(f"[SMART_CONFIRM] 智能确认检测失败: {e}")
    
    # Token还原
    if _protector:
        if updates:
            updates = _protector.unmask_for_tools(updates)
        if conditions:
            conditions = _protector.unmask_for_tools(conditions)
    
    # 调用原始工具（返回完整数据）
    result = Tool.update_record(table, updates, confirm, record_id, conditions)
    
    # 双通道处理
    return _process_result(result, "更新记录")


def delete_records(
    table: str,
    conditions: Optional[Dict[str, Any]] = None,
    confirm: bool = False
) -> ToolResponse:
    """删除记录（保护版本）
    
    Args:
        table: 表名
        conditions: 删除条件（可能包含Token，可选，支持缓存恢复）
        confirm: 是否确认（默认False）
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # 🛡️ 第3层防护：防止快速连续调用（跳过用户确认）
    if confirm and conditions:
        try:
            from xcs_genius.server import generate_cache_key, session_preview_cache
            import time
            
            # 生成缓存键
            cache_key = generate_cache_key(
                context_path="",
                table=table,
                identifier=str(conditions),
                operation="delete"
            )
            
            # 检查缓存中的预览时间
            if cache_key in session_preview_cache:
                preview_timestamp = session_preview_cache[cache_key].get('timestamp')
                if preview_timestamp:
                    elapsed = time.time() - preview_timestamp
                    
                    # 如果距离预览时间小于2秒，疑似未等待用户确认
                    if elapsed < 2.0:
                        logger.warning(
                            f"[PROTECTED] ⚠️ 检测到快速连续调用 "
                            f"(间隔{elapsed:.2f}秒 < 2秒), 疑似未等待用户确认"
                        )
                        return {
                            "error": (
                                "⚠️ **系统保护机制触发**\n\n"
                                "检测到预览后立即执行删除（未等待用户确认）。\n\n"
                                f"提示：距离上次预览仅 {elapsed:.2f} 秒，系统要求至少 2 秒间隔。\n\n"
                                "💡 **正确流程**：\n"
                                "1. 调用 `delete_records(..., confirm=False)` 生成预览\n"
                                "2. 等待用户查看预览并回复「确认」\n"
                                "3. 收到用户确认后，调用 `delete_records(..., confirm=True)`\n\n"
                                "🚨 请等待用户明确回复「确认」后再执行。"
                            )
                        }
        except Exception as e:
            logger.warning(f"[PROTECTED] 时间间隔检查失败: {e}")
    
    # Token还原
    if _protector:
        if conditions:
            conditions = _protector.unmask_for_tools(conditions)
    
    # 调用原始工具（返回完整数据）
    result = Tool.delete_records(table, conditions, confirm)
    
    # 双通道处理
    return _process_result(result, "删除记录")


def insert_from_excel(table: str, file_path: str, handle_duplicates: str = None) -> ToolResponse:
    """从Excel批量插入（保护版本）- 支持相对路径
    
    注意：Excel中的SMILES是原始数据，不需要Token还原
    但返回结果需要经过双通道处理，防止SMILES泄露给LLM
    支持相对路径（基于context_path）和绝对路径。
    
    Args:
        table: 表名
        file_path: Excel文件路径（支持相对路径或绝对路径）
                  - 相对路径：如 "data.xlsx" 或 "imports/quotations.xlsx"
                  - 绝对路径：如 "/opt/data/file.xlsx"
        handle_duplicates: 如何处理重复SMILES
                          - None: 检测到重复时返回预览（默认）
                          - "skip": 跳过重复行
                          - "allow": 允许插入重复行
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
        
    示例:
        # 相对路径（需要设置context_link）
        insert_from_excel(table="quotation_records", file_path="data.xlsx")
        insert_from_excel(table="quotation_records", file_path="imports/batch1.xlsx", handle_duplicates="skip")
        
        # 绝对路径
        insert_from_excel(table="quotation_records", file_path="/opt/data/quotations.xlsx")
    """
    import os
    from pathlib import Path
    
    # ⭐ 路径处理：支持相对路径
    if not os.path.isabs(file_path):
        # 相对路径：尝试从context_path拼接
        if _agent and hasattr(_agent, 'context_path') and _agent.context_path:
            full_path = str(Path(_agent.context_path) / file_path)
            logger.info(f"[EXCEL_IMPORT] 相对路径 '{file_path}' → 完整路径 '{full_path}'")
            file_path = full_path
        else:
            logger.warning(f"[EXCEL_IMPORT] 使用相对路径但未设置context_path: {file_path}")
    
    # 调用原始工具（返回完整数据，可能包含SMILES信息）
    result = Tool.insert_from_excel(table, file_path, handle_duplicates)
    
    # 双通道处理：保护SMILES数据隐私
    return _process_result(result, "Excel批量插入")


def get_table_schema(table: str) -> ToolResponse:
    """获取表结构（保护版本）
    
    Args:
        table: 表名
        
    Returns:
        ToolResponse: 表结构信息
    """
    # 表结构查询不涉及Token，直接调用
    result = Tool.get_table_schema(table)
    
    return result


def undo_last_operation(confirm: bool = False) -> ToolResponse:
    """撤销上一步操作（保护版本）
    
    Args:
        confirm: 是否确认撤销（默认False）
        
    Returns:
        ToolResponse: 撤销结果
    """
    # 撤销操作不涉及Token，直接调用
    result = Tool.undo_last_operation(confirm)
    
    # 双通道处理
    return _process_result(result, "撤销操作")


def get_last_operation() -> ToolResponse:
    """查看上一次操作信息（保护版本）
    
    Returns:
        ToolResponse: 操作信息
    """
    # 查询操作不涉及Token，直接调用
    result = Tool.get_last_operation()
    
    return result


def delete_all_records(table: str, confirm: bool = False) -> ToolResponse:
    """删除表中所有记录（保护版本）
    
    Args:
        table: 表名
        confirm: 是否确认删除
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # 调用原始工具
    result = Tool.delete_all_records(table, confirm)
    
    # 双通道处理：保护SMILES数据隐私
    return _process_result(result, "删除所有记录")
