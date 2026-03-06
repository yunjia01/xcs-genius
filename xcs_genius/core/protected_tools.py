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
from agentscope.message import TextBlock
import xcs_genius.core.tools as Tool
import logging

logger = logging.getLogger(__name__)

# ⭐ 参数异常统计（用于监控LLM参数错误频率）
_param_error_stats = {
    'update_record': 0,
    'delete_records': 0,
    'form_insert_record': 0,
    'insert_from_excel': 0  # 🆕 Excel导入参数异常统计
}

def _resolve_confirm(confirm: bool, guard_key: str, use_consume: bool = False) -> tuple:
    """统一的确认状态决策

    场景矩阵:
      | LLM 传入    | Guard 状态           | 决策                  |
      |------------|---------------------|-----------------------|
      | confirm=T  | 跨轮预览存在          | ✅ 放行执行             |
      | confirm=T  | 无预览 / 同轮 / 过期   | ❌ 降级为预览            |
      | confirm=F  | 跨轮预览存在          | 🔄 自动升级 confirm=T   |
      | confirm=F  | 无预览 / 同轮         | 正常生成预览            |

    Args:
        confirm: LLM 传入的确认标志
        guard_key: operation_guard 的 key（格式: "操作类型:表名"）
        use_consume: True=用 consume（一次性消费，用于 undo/delete_all）

    Returns:
        (resolved_confirm, early_return)
        - resolved_confirm: 最终的 confirm 值
        - early_return: 始终为 None（保留接口兼容性）
    """
    from xcs_genius.core import operation_guard

    if operation_guard.is_executed(guard_key):
        logger.info(f"[OP_GUARD] 🚫 同轮重复调用拦截: {guard_key}")
        early = ToolResponse(content=[TextBlock(
            type="text",
            text="✅ 操作已完成，无需重复执行。"
        )])
        return confirm, early

    if not confirm and operation_guard.is_registered_this_turn(guard_key):
        logger.info(f"[OP_GUARD] 🚫 同轮重复预览拦截: {guard_key}")
        early = ToolResponse(content=[TextBlock(
            type="text",
            text="✅ 操作已完成，无需重复执行。"
        )])
        return confirm, early

    if confirm:
        checker = operation_guard.consume if use_consume else operation_guard.validate
        if not checker(guard_key):
            logger.warning(f"[OP_GUARD] 无有效预览，强制降级: {guard_key}")
            confirm = False
    else:
        if operation_guard.consume(guard_key):
            logger.info(f"[OP_GUARD] 跨轮自动确认: {guard_key}")
            confirm = True

    return confirm, None


def _mark_if_success(guard_key: str, result: ToolResponse):
    """工具执行成功后才标记为已执行，防止失败时误标记"""
    from xcs_genius.core import operation_guard
    text = ""
    try:
        if hasattr(result, 'content') and result.content:
            block = result.content[0]
            text = block.text if hasattr(block, 'text') else block.get('text', '')
    except Exception:
        pass
    if '[ERROR]' not in text:
        operation_guard.mark_executed(guard_key)
        operation_guard.consume(guard_key)
        logger.info(f"[OP_GUARD] ✅ 工具成功，标记已执行并清理guard: {guard_key}")
    else:
        logger.warning(f"[OP_GUARD] ⚠️ 工具失败，不标记已执行: {guard_key}")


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


def insert_record(table: str, data: Dict[str, Any], confirm_duplicate: bool = False, use_form: bool = False) -> ToolResponse:
    """插入记录（保护版本 + 系统级表单保障）
    
    Args:
        table: 表名
        data: 字段-值字典（可能包含Token）
        confirm_duplicate: 是否确认插入重复SMILES
        use_form: 是否使用表单（如果缺少必填字段）
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # 🆕 工具调用链日志：开始
    logger.info(f"[TOOL_CHAIN] ═══ insert_record 调用链开始 ═══")
    logger.info(f"[TOOL_CHAIN] ├─ 表名: {table}")
    logger.info(f"[TOOL_CHAIN] ├─ 数据字段数: {len(data) if data else 0}")
    logger.info(f"[TOOL_CHAIN] ├─ confirm_duplicate: {confirm_duplicate}")
    logger.info(f"[TOOL_CHAIN] └─ use_form: {use_form}")
    
    # 🛡️ 统一决策
    guard_key = f"insert_dup:{table}"
    confirm_duplicate, early = _resolve_confirm(confirm_duplicate, guard_key)
    if early:
        return early
    
    # 🆕 Step 1: 工具拦截器（自动注入表单数据）
    from xcs_genius.core import tool_interceptor
    
    params = {
        "table": table,
        "data": data,
        "confirm_duplicate": confirm_duplicate,
        "use_form": use_form
    }
    
    try:
        params = tool_interceptor.intercept_insert_record(params)
        logger.info(f"[TOOL_CHAIN] ✅ Step 1: 工具拦截器完成")
    except Exception as e:
        logger.error(f"[TOOL_CHAIN] ❌ Step 1: 工具拦截器失败 - {e}", exc_info=True)
        raise
    
    # 使用拦截后的参数
    table = params["table"]
    data = params["data"]
    confirm_duplicate = params["confirm_duplicate"]
    use_form = params["use_form"]
    
    # 调试日志（保留）
    logger.info(f"[INSERT_DEBUG] 拦截后参数: table={table}, data={data}, confirm_duplicate={confirm_duplicate}")
    logger.info(f"[INSERT_DEBUG] is_deal类型: {type(data.get('is_deal'))}, 值: {repr(data.get('is_deal'))}")
    
    # 🔧 Step 1.5: 智能修复is_deal字段的类型转换Bug
    # 问题：AgentScope在传递Dict[str, Any]参数时，可能将整数1异常转换为空字符串
    # 解决：从Agent上下文的最新用户消息中推断is_deal的正确值
    if 'is_deal' in data and data['is_deal'] == '':
        logger.warning(f"[TYPE_FIX] 检测到is_deal为空字符串（AgentScope类型转换Bug）")
        
        # 尝试从Agent的最近消息中恢复
        if _agent and hasattr(_agent, 'memory'):
            try:
                # 直接访问内存存储（避免async问题）
                # InMemoryMemory的存储结构: _memory列表
                recent_messages = None
                if hasattr(_agent.memory, '_memory'):
                    recent_messages = _agent.memory._memory
                elif hasattr(_agent.memory, 'memory'):
                    recent_messages = _agent.memory.memory
                
                if recent_messages:
                    # 查找最近的用户消息
                    for msg in reversed(recent_messages):
                        if hasattr(msg, 'role') and msg.role == 'user':
                            content = msg.content if hasattr(msg, 'content') else ''
                            content_str = str(content).lower()
                            
                            # 检查是否包含"成单"相关关键词
                            if any(kw in content_str for kw in ['已成单', '成单', '成交', '已成交']):
                                data['is_deal'] = 1
                                logger.info(f"[TYPE_FIX] ✅ 从用户消息恢复is_deal=1（检测到成单关键词）")
                                break
                            elif any(kw in content_str for kw in ['未成单', '未成交', '丢单', '失单']):
                                data['is_deal'] = 0
                                logger.info(f"[TYPE_FIX] ✅ 从用户消息恢复is_deal=0（检测到未成单关键词）")
                                break
                    else:
                        logger.warning(f"[TYPE_FIX] ⚠️ 无法从用户消息推断is_deal值，将由验证逻辑报错")
                else:
                    logger.warning(f"[TYPE_FIX] ⚠️ 无法访问内存存储")
            except Exception as e:
                logger.error(f"[TYPE_FIX] ❌ 恢复is_deal值失败: {e}")
        else:
            logger.warning(f"[TYPE_FIX] ⚠️ Agent上下文不可用，无法恢复is_deal值")
    
    # 🆕 Step 2: Token还原
    if _protector:
        try:
            data = _protector.unmask_for_tools(data)
            logger.info(f"[TOOL_CHAIN] ✅ Step 2: Token还原完成")
            
            # 检查Token失效标记
            if isinstance(data, dict):
                for key, value in data.items():
                    if isinstance(value, str) and value.startswith("__INVALID_TOKEN__:"):
                        logger.error(f"[TOOL_CHAIN] ❌ Step 2: Token失效检测 - 字段:{key}, Token:{value}")
        except Exception as e:
            logger.error(f"[TOOL_CHAIN] ❌ Step 2: Token还原失败 - {e}", exc_info=True)
            raise
    
    # 🆕 Step 3: 调用核心工具
    try:
        logger.info(f"[TOOL_CHAIN] ⚙️  Step 3: 调用核心工具 Tool.insert_record")
        result = Tool.insert_record(table, data, confirm_duplicate, use_form)
        logger.info(f"[TOOL_CHAIN] ✅ Step 3: 核心工具执行完成")
        if confirm_duplicate:
            _mark_if_success(guard_key, result)
    except Exception as e:
        logger.error(f"[TOOL_CHAIN] ❌ Step 3: 核心工具执行失败 - {e}", exc_info=True)
        raise
    
    # 🆕 Step 4: 双通道处理
    try:
        logger.info(f"[TOOL_CHAIN] ⚙️  Step 4: 双通道结果处理")
        processed_result = _process_result(result, "插入记录")
        logger.info(f"[TOOL_CHAIN] ✅ Step 4: 双通道处理完成")
        logger.info(f"[TOOL_CHAIN] ═══ insert_record 调用链结束（成功） ═══")
        return processed_result
    except Exception as e:
        logger.error(f"[TOOL_CHAIN] ❌ Step 4: 双通道处理失败 - {e}", exc_info=True)
        raise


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
    # 🛡️ 统一决策
    guard_key = f"update:{table}"
    confirm, early = _resolve_confirm(confirm, guard_key)
    if early:
        return _process_result(early, "更新记录")
    
    # Token还原
    if _protector:
        if updates:
            updates = _protector.unmask_for_tools(updates)
        if conditions:
            conditions = _protector.unmask_for_tools(conditions)
    
    # ⭐ 新增：record_id 格式校验（防止LLM推理污染）
    if record_id:
        original_id = record_id
        cleaned_id = record_id.strip()
        
        # 检测异常模式
        is_abnormal = (
            ' ' in cleaned_id or  # 包含空格
            any(c in cleaned_id for c in [':', '?', '!', '.', ',', ';', '_', '-']) or  # 特殊符号
            any(c.isalpha() for c in cleaned_id) or  # 包含字母
            len(cleaned_id) < 10 or  # 太短（正常流水号至少10位）
            len(cleaned_id) > 15  # 太长（正常流水号不超过15位）
        )
        
        if is_abnormal:
            # ⭐ 统计异常次数
            _param_error_stats['update_record'] += 1
            
            logger.warning(
                f"[PARAM_CHECK] ⚠️ record_id 格式异常，强制触发缓存恢复\n"
                f"  原始值: '{original_id}'\n"
                f"  清洗后: '{cleaned_id}'\n"
                f"  异常特征: "
                f"空格={' ' in cleaned_id}, "
                f"特殊符号={any(c in cleaned_id for c in [':', '?', '!', '.', ',', ';', '_', '-'])}, "
                f"字母={any(c.isalpha() for c in cleaned_id)}, "
                f"长度={len(cleaned_id)}\n"
                f"  → 疑似LLM推理污染，将使用缓存恢复机制"
            )
            logger.info(
                f"[PARAM_ERROR_STATS] update_record 累计参数异常: "
                f"{_param_error_stats['update_record']}次"
            )
            record_id = None  # 强制触发智能缓存恢复
    
    # 调用原始工具（返回完整数据）
    result = Tool.update_record(table, updates, confirm, record_id, conditions)
    
    if confirm:
        _mark_if_success(guard_key, result)
    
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
    # 🛡️ 统一决策
    guard_key = f"delete:{table}"
    confirm, early = _resolve_confirm(confirm, guard_key)
    if early:
        return _process_result(early, "删除记录")
    
    # Token还原
    if _protector:
        if conditions:
            conditions = _protector.unmask_for_tools(conditions)
    
    # ⭐ 新增：conditions 中 id 字段的格式校验（防止LLM推理污染）
    if conditions and 'id' in conditions:
        original_id = conditions['id']
        if isinstance(original_id, str):
            cleaned_id = original_id.strip()
            
            # 检测异常模式
            is_abnormal = (
                ' ' in cleaned_id or  # 包含空格
                any(c in cleaned_id for c in [':', '?', '!', '.', ',', ';', '_', '-']) or  # 特殊符号
                any(c.isalpha() for c in cleaned_id) or  # 包含字母
                len(cleaned_id) < 10 or  # 太短
                len(cleaned_id) > 15  # 太长
            )
            
            if is_abnormal:
                # ⭐ 统计异常次数
                _param_error_stats['delete_records'] += 1
                
                logger.warning(
                    f"[PARAM_CHECK] ⚠️ delete conditions['id'] 格式异常，强制触发缓存恢复\n"
                    f"  原始值: '{original_id}'\n"
                    f"  清洗后: '{cleaned_id}'\n"
                    f"  异常特征: "
                    f"空格={' ' in cleaned_id}, "
                    f"特殊符号={any(c in cleaned_id for c in [':', '?', '!', '.', ',', ';', '_', '-'])}, "
                    f"字母={any(c.isalpha() for c in cleaned_id)}, "
                    f"长度={len(cleaned_id)}\n"
                    f"  → 疑似LLM推理污染，将清除异常条件，依赖缓存恢复"
                )
                logger.info(
                    f"[PARAM_ERROR_STATS] delete_records 累计参数异常: "
                    f"{_param_error_stats['delete_records']}次"
                )
                conditions = None  # 清除异常条件，触发智能恢复
    
    # 调用原始工具（返回完整数据）
    result = Tool.delete_records(table, conditions, confirm)
    
    if confirm:
        _mark_if_success(guard_key, result)
    
    # 双通道处理
    return _process_result(result, "删除记录")


def insert_from_excel(table: str, file_path: str, handle_duplicates: str = None,
                      attachments_dir: str = None, prescan_token: str = None,
                      **kwargs) -> ToolResponse:
    """从Excel批量插入（保护版本）- 支持相对路径
    
    注意：Excel中的SMILES是原始数据，不需要Token还原
    但返回结果需要经过双通道处理，防止SMILES泄露给LLM
    支持相对路径（基于context_path）和绝对路径。
    
    Args:
        table: 表名
        file_path: Excel文件路径（支持相对路径或绝对路径）
        handle_duplicates: 如何处理重复SMILES
                          - None: 检测到重复时返回预览（默认）
                          - "skip": 跳过重复行
                          - "allow": 允许插入重复行
        attachments_dir: 附件临时目录路径（可选）
        prescan_token: 预扫描令牌，用于防止重复预扫描（可选）
        **kwargs: 捕获LLM可能生成的异常参数（用于自动修正）
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    import os
    from pathlib import Path
    
    # ⚠️ 参数白名单校验（防止LLM参数污染）
    if kwargs:
        invalid_params = list(kwargs.keys())
        _param_error_stats['insert_from_excel'] += 1
        logger.warning(
            f"[INSERT_EXCEL] ⚠️ 检测到异常参数（LLM污染，累计 "
            f"{_param_error_stats['insert_from_excel']}次）: {invalid_params}"
        )
        
        # 🔧 智能修正：尝试识别并修正常见的参数名错误
        corrected = False
        for key in invalid_params:
            key_lower = key.lower()
            
            # 修正1: attachments_dir 的各种变体
            if 'attachment' in key_lower and attachments_dir is None:
                potential_value = kwargs[key]
                # 验证值的有效性（应该是字符串路径）
                if isinstance(potential_value, str) and potential_value:
                    attachments_dir = potential_value
                    corrected = True
                    logger.info(
                        f"[INSERT_EXCEL] ✅ 自动修正参数: "
                        f"'{key}' → attachments_dir = '{attachments_dir}'"
                    )
                    break
            
            # 修正2: handle_duplicates 的各种变体
            elif 'duplicate' in key_lower and handle_duplicates is None:
                potential_value = kwargs[key]
                if potential_value in ['allow', 'skip', None]:
                    handle_duplicates = potential_value
                    corrected = True
                    logger.info(
                        f"[INSERT_EXCEL] ✅ 自动修正参数: "
                        f"'{key}' → handle_duplicates = '{handle_duplicates}'"
                    )
        
        # 记录修正结果
        if corrected:
            logger.info(f"[INSERT_EXCEL] ✅ 参数已自动修正，继续执行")
        else:
            logger.info(f"[INSERT_EXCEL] 📝 无法自动修正，忽略异常参数继续执行")
    
    # 🛡️ Excel 专用 guard 逻辑（不使用 _resolve_confirm 的自动升级）
    # 原因：handle_duplicates 是三值语义(None/allow/skip)，不能映射到二值 confirm
    from xcs_genius.core import operation_guard
    guard_key = f"excel_prescan:{table}"

    if operation_guard.is_executed(guard_key):
        logger.info(f"[OP_GUARD] 🚫 Excel同轮重复调用拦截: {guard_key}")
        return _process_result(
            ToolResponse(content=[TextBlock(type="text", text="✅ Excel导入已完成，无需重复执行。")]),
            "Excel批量插入"
        )

    is_confirming = handle_duplicates is not None

    # 🔧 智能修复：LLM忘记传handle_duplicates参数的情况
    # 场景：预扫描后，用户回复"允许重复/跳过重复"，但LLM调用时遗漏handle_duplicates
    if not is_confirming and guard_key in operation_guard._get_session()['guards']:
        # 有预扫描guard存在，但LLM传了handle_duplicates=None
        # 尝试从用户最近消息中推断意图
        if _agent and hasattr(_agent, 'memory'):
            try:
                recent_messages = None
                if hasattr(_agent.memory, '_memory'):
                    recent_messages = _agent.memory._memory
                elif hasattr(_agent.memory, 'memory'):
                    recent_messages = _agent.memory.memory
                
                if recent_messages:
                    # 查找最近的用户消息（最多回溯5条）
                    for msg in reversed(recent_messages[-5:]):
                        if hasattr(msg, 'role') and msg.role == 'user':
                            content = msg.content if hasattr(msg, 'content') else ''
                            content_str = str(content).lower()
                            
                            # 检测确认意图关键词
                            if any(kw in content_str for kw in ['允许重复', '允许', 'allow']):
                                handle_duplicates = "allow"
                                is_confirming = True
                                logger.info(f"[EXCEL_AUTO_FIX] ✅ 检测到用户意图'允许重复'，自动修正参数: handle_duplicates='allow'")
                                break
                            elif any(kw in content_str for kw in ['跳过重复', '跳过', 'skip']):
                                handle_duplicates = "skip"
                                is_confirming = True
                                logger.info(f"[EXCEL_AUTO_FIX] ✅ 检测到用户意图'跳过重复'，自动修正参数: handle_duplicates='skip'")
                                break
            except Exception as e:
                logger.error(f"[EXCEL_AUTO_FIX] ❌ 自动修正失败: {e}")

    if is_confirming:
        # LLM 提供了策略 → consume 验证并消费 guard
        if not operation_guard.consume(guard_key):
            logger.warning(f"[OP_GUARD] Excel: 无有效预扫描，强制降级为预扫描: {guard_key}")
            handle_duplicates = None
            is_confirming = False
    else:
        # 同轮重复预扫描拦截
        if operation_guard.is_registered_this_turn(guard_key):
            logger.info(f"[OP_GUARD] 🚫 Excel同轮重复预扫描拦截: {guard_key}")
            return _process_result(
                ToolResponse(content=[TextBlock(type="text", text="✅ 预扫描已完成，无需重复执行。")]),
                "Excel批量插入"
            )
        # handle_duplicates=None → 自然往下走，重新执行预扫描
    
    # ⭐ 路径处理：支持相对路径
    if not os.path.isabs(file_path):
        if _agent and hasattr(_agent, 'context_path') and _agent.context_path:
            full_path = str(Path(_agent.context_path) / file_path)
            logger.info(f"[EXCEL_IMPORT] 相对路径 '{file_path}' → 完整路径 '{full_path}'")
            file_path = full_path
        else:
            logger.warning(f"[EXCEL_IMPORT] 使用相对路径但未设置context_path: {file_path}")
    
    result = Tool.insert_from_excel(table, file_path, handle_duplicates,
                                     attachments_dir=attachments_dir,
                                     _prescan_token=prescan_token)
    
    if is_confirming:
        _mark_if_success(guard_key, result)
    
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
    # 🛡️ 统一决策（consume 模式）
    guard_key = "undo"
    confirm, early = _resolve_confirm(confirm, guard_key, use_consume=True)
    if early:
        return early
    
    # 撤销操作不涉及Token，直接调用
    result = Tool.undo_last_operation(confirm)
    
    if confirm:
        _mark_if_success(guard_key, result)
    
    # 双通道处理
    llm_result = _process_result(result, "撤销操作")
    
    # 撤销成功后，仅在LLM通道追加终止信号（用户不可见）
    if confirm:
        try:
            block = llm_result.content[0]
            text = block.text if hasattr(block, 'text') else block.get('text', '')
            if '✅' in text and '[ERROR]' not in text:
                suffix = "\n\n⚠️ 撤销流程已完结。后续消息请根据用户意图选择对应工具，不要再调用undo_last_operation。"
                if hasattr(block, 'text'):
                    block.text += suffix
                else:
                    block['text'] += suffix
        except Exception:
            pass
    
    return llm_result


def check_undo_history() -> ToolResponse:
    """查看上一次操作信息（保护版本）
    
    Returns:
        ToolResponse: 操作信息
    """
    # 查询操作不涉及Token，直接调用
    result = Tool.check_undo_history()
    
    return result


def delete_all_records(table: str, confirm: bool = False) -> ToolResponse:
    """删除表中所有记录（保护版本）
    
    Args:
        table: 表名
        confirm: 是否确认删除
        
    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # 🛡️ 统一决策（consume 模式）
    guard_key = f"delete_all:{table}"
    confirm, early = _resolve_confirm(confirm, guard_key, use_consume=True)
    if early:
        return early
    
    # 调用原始工具
    result = Tool.delete_all_records(table, confirm)
    
    if confirm:
        _mark_if_success(guard_key, result)
    
    # 双通道处理：保护SMILES数据隐私
    return _process_result(result, "删除所有记录")


def smart_insert_record(user_input: str, table: str = "quotation_records", confirm_duplicate: bool = False) -> ToolResponse:
    """智能插入记录（保护版本 - 双通道输出）

    从用户自然语言中提取字段并一站式完成插入。

    Args:
        user_input: 用户的自然语言输入（原始输入，包含SMILES Token）
        table: 目标表名（默认quotation_records）
        confirm_duplicate: 是否确认插入重复SMILES（默认False）

    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # ⚠️ 防御性校验：检测是否误调用（应调用form_insert_record）
    from xcs_genius.core.tool_interceptor import _has_pending_form
    if _has_pending_form:
        logger.warning("[SMART_INSERT] ❌ 检测到待处理的表单数据，请调用 form_insert_record 而非 smart_insert_record")
        return ToolResponse(
            user_channel="❌ 错误：检测到表单数据，请使用表单插入工具 form_insert_record",
            llm_channel="[ERROR] 表单数据应使用 form_insert_record 工具，禁止调用 smart_insert_record"
        )
    
    # 🛡️ 统一决策
    guard_key = f"insert_dup:{table}"
    confirm_duplicate, early = _resolve_confirm(confirm_duplicate, guard_key)
    if early:
        return early

    from xcs_genius.core.smart_insert import smart_insert_record as _smart_insert
    result = _smart_insert(user_input, table, confirm_duplicate)
    if confirm_duplicate:
        _mark_if_success(guard_key, result)
    return _process_result(result, "智能插入记录")


def form_insert_record(smiles: str, table: str = "quotation_records", confirm_duplicate: bool = False) -> ToolResponse:
    """表单插入记录（保护版本 - 双通道输出）

    SMILES校验→重复检测→全字段表单→插入。

    Args:
        smiles: SMILES字符串（支持Token格式如 SMILES_47029b0a，也支持原始如 CCO）
        table: 目标表名（默认quotation_records）
        confirm_duplicate: 是否已确认插入重复记录（默认False）

    Returns:
        ToolResponse: 操作结果（用户看完整，LLM看脱敏）
    """
    # ⚠️ 参数格式校验：检测LLM污染（类似update_record的校验）
    if smiles and (
        ' ' in smiles or  # 包含空格
        any(char in smiles for char in ['\n', '\r', '\t', ':', '?', '!']) or  # 特殊字符
        (not smiles.startswith('SMILES_') and any(char.isalpha() and char not in 'CNOPSFClBrI' for char in smiles.upper()))  # 非化学元素的字母
    ):
        logger.warning(f"[FORM_INSERT] ⚠️ 检测到异常 smiles 参数: {smiles[:100]}")
        _param_error_stats['form_insert_record'] += 1
        # 清空参数，让系统从缓存恢复或显示友好错误
        smiles = None
    
    # 🛡️ 统一决策
    guard_key = f"insert_dup:{table}"
    confirm_duplicate, early = _resolve_confirm(confirm_duplicate, guard_key)
    if early:
        return early

    from xcs_genius.core.form_insert import form_insert_record as _form_insert
    result = _form_insert(smiles, table, confirm_duplicate)
    if confirm_duplicate:
        _mark_if_success(guard_key, result)
    return _process_result(result, "表单插入记录")


def get_param_error_stats() -> Dict[str, int]:
    """获取参数异常统计信息（用于监控和调试）
    
    Returns:
        Dict[str, int]: 各工具的参数异常次数统计
        
    Example:
        >>> stats = get_param_error_stats()
        >>> print(f"update_record异常次数: {stats['update_record']}")
    """
    return _param_error_stats.copy()
