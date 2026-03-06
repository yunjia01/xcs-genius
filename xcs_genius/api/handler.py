# -*- coding: utf-8 -*-
"""消息处理工具"""
from typing import List, Dict, Optional
from agentscope.message import Msg
import logging
import re

logger = logging.getLogger(__name__)


def extract_latest_user_message(messages: List[Dict[str, str]]) -> Optional[str]:
    """提取最新的用户消息
    
    Args:
        messages: 消息列表 [{"role": "user", "content": "..."}, ...]
    
    Returns:
        最新用户消息内容，如果没有则返回None
    """
    for msg in reversed(messages):
        if msg.get("role") == "user":
            return msg.get("content", "")
    return None


def _clean_duplicate_prescans(messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """清理历史消息中的重复预扫描结果 + 错误消息
    
    清理策略：
    1. 检测模式: 预扫描 → 用户选择 → 预扫描 (重复)
    2. 保留第1次预扫描 + 用户选择
    3. 删除后续的重复预扫描
    4. 🆕 删除连续的错误消息和导致错误的重复用户请求
    
    为什么需要清理：
    - LLM看到"预扫描 → 允许重复 → 又预扫描"会困惑
    - 导致LLM不知道该做什么，返回空响应
    - 🆕 重复的错误消息会让LLM认为请求无法完成
    - 清理后，历史干净，LLM按正常流程处理
    
    Args:
        messages: 原始消息列表
        
    Returns:
        清理后的消息列表
    """
    if len(messages) < 3:
        return messages
    
    # 🆕 Step 1: 清理重复的错误消息
    # 如果agent连续返回相同错误，只保留第1次
    temp_cleaned = []
    last_error_content = None
    consecutive_errors = 0
    
    for i, msg in enumerate(messages):
        role = msg.get('role', '')
        content = msg.get('content', '')
        
        # 检测错误消息
        is_error = role == 'agent' and '[ERROR]' in content
        
        if is_error:
            # 提取错误关键特征（前200字符）
            error_signature = content[:200] if len(content) > 200 else content
            
            # 检查是否与上一个错误相同
            if error_signature == last_error_content:
                consecutive_errors += 1
                if consecutive_errors >= 1:  # 第2次及以后的相同错误，跳过
                    logger.info(f"[HISTORY_CLEAN] 🗑️ 跳过重复错误消息 #{consecutive_errors+1}")
                    continue
            else:
                # 新的错误或第1次出现
                last_error_content = error_signature
                consecutive_errors = 0
        else:
            # 非错误消息，重置
            last_error_content = None
            consecutive_errors = 0
        
        temp_cleaned.append(msg)
    
    # 🆕 Step 2: 清理导致错误的重复用户请求
    # 检测模式：用户请求 → 错误 → 用户相同请求 → 错误 → ...
    # 只保留最后一次用户请求
    cleaned = []
    user_error_pattern = {}  # {用户请求特征: [索引列表]}
    
    for i, msg in enumerate(temp_cleaned):
        role = msg.get('role', '')
        content = msg.get('content', '')
        
        if role == 'user':
            # 检查下一条是否是错误
            if i + 1 < len(temp_cleaned):
                next_msg = temp_cleaned[i + 1]
                if next_msg.get('role') == 'agent' and '[ERROR]' in next_msg.get('content', ''):
                    # 这是一个导致错误的用户请求
                    request_key = content[:100]  # 使用前100字符作为特征
                    if request_key not in user_error_pattern:
                        user_error_pattern[request_key] = []
                    user_error_pattern[request_key].append(i)
    
    # 标记要删除的用户请求索引（每个pattern只保留最后1次）
    indices_to_remove = set()
    for request_key, indices in user_error_pattern.items():
        if len(indices) > 1:
            # 保留最后一次，删除前面的
            for idx in indices[:-1]:
                indices_to_remove.add(idx)
                # 同时删除紧跟的错误消息
                if idx + 1 < len(temp_cleaned):
                    indices_to_remove.add(idx + 1)
            logger.info(f"[HISTORY_CLEAN] 🧹 清理了{len(indices)-1}次重复的失败请求")
    
    # 应用删除
    for i, msg in enumerate(temp_cleaned):
        if i not in indices_to_remove:
            cleaned.append(msg)
    
    # Step 3: 原有的预扫描清理逻辑
    final_cleaned = []
    prescan_files = {}  # {file_path: index} 记录每个文件的第一次预扫描
    
    for i, msg in enumerate(cleaned):
        role = msg.get('role', '')
        content = msg.get('content', '')
        
        # 检测预扫描结果
        is_prescan = (
            role == 'agent' and 
            ('📊 Excel数据预扫描结果' in content or '预扫描结果' in content)
        )
        
        if is_prescan:
            # 提取文件路径
            file_match = re.search(r'文件:\s*([^\n]+)', content)
            if file_match:
                # 简化文件路径（去掉UUID）以识别同一文件
                file_path = file_match.group(1).strip()
                simple_name = re.sub(r'_[0-9a-f-]{36}', '', file_path)  # 去除UUID
                
                # 检查是否是重复预扫描
                if simple_name in prescan_files:
                    # 这是重复的预扫描
                    # 检查前一条消息是否是用户选择
                    if i > 0:
                        prev_msg = cleaned[i-1]
                        if prev_msg.get('role') == 'user':
                            prev_content = prev_msg.get('content', '').lower()
                            # 如果用户已经选择过（允许/跳过/覆盖），则这是异常的重复预扫描
                            if any(kw in prev_content for kw in ['允许', '跳过', '覆盖', 'allow', 'skip']):
                                logger.info(f"[HISTORY_CLEAN] 🔄 跳过重复预扫描: 文件={simple_name}")
                                continue  # 跳过这条重复的预扫描
                
                # 记录第一次预扫描
                if simple_name not in prescan_files:
                    prescan_files[simple_name] = i
        
        # 保留此消息
        final_cleaned.append(msg)
    
    return final_cleaned


async def load_conversation_history(
    messages: List[Dict[str, str]],
    agent,
    max_history_messages: int = 20
) -> None:
    """加载对话历史到Agent记忆（自动脱敏SMILES + 清理异常消息）
    
    安全机制：
    - 对agent角色的历史消息进行SMILES脱敏
    - 移除XCurve SMILES组件
    - 替换Markdown表格中的SMILES为Token
    - 防止LLM从历史对话中获取真实SMILES
    
    清理机制：
    - 自动检测并移除异常的重复预扫描结果
    - 保持历史消息干净，避免LLM困惑
    
    Args:
        messages: 消息列表（不包括最后一条）
        agent: Agent实例
        max_history_messages: 最大历史消息数
    """
    if len(messages) <= 1:
        return
    
    # 🆕 步骤1: 清理历史消息（移除异常的重复预扫描）
    raw_messages = messages[:-1]  # 排除最后一条（当前消息）
    cleaned_messages = _clean_duplicate_prescans(raw_messages)
    
    if len(cleaned_messages) < len(raw_messages):
        removed_count = len(raw_messages) - len(cleaned_messages)
        logger.info(f"[HISTORY_CLEAN] ✅ 已清理{removed_count}条异常消息（错误+预扫描）")
    
    # 获取保护器实例
    protector = getattr(agent, 'protector', None)
    
    # 转换为AgentScope Msg格式
    history_messages = []
    masked_count = 0
    
    for msg in cleaned_messages:  # 使用清理后的消息
        role = msg.get("role", "user")
        content = msg.get("content", "")
        
        # ⭐ 关键安全措施：对所有角色的消息进行SMILES脱敏
        if protector and content:
            # 对user角色：使用mask_input()提取并脱敏SMILES
            if role == "user":
                original_content = content
                
                # 🆕 P0修复: 清理user消息中可能包含的agent历史输出
                # 前端可能误把agent输出合并到user消息中,导致LLM混淆
                content = _clean_tool_results_from_history(content)
                
                # 然后再做SMILES脱敏
                masked_content, detected = protector.mask_input(content)
                content = masked_content
                
                if detected or original_content != content:
                    masked_count += 1
                    logger.debug(f"[HISTORY_MASK] user消息已清理并脱敏，检测到{len(detected) if detected else 0}个SMILES")
            
            # 对agent角色：1. 清理tool_result块, 2. SMILES脱敏
            elif role == "agent":
                original_content = content
                
                # 🆕 步骤1: 移除历史tool_result块(避免重复显示)
                content = _clean_tool_results_from_history(content)
                
                # 步骤2: 对保留的文本内容进行SMILES脱敏
                if isinstance(content, str):
                    content = _mask_smiles_in_content(content, protector)
                elif isinstance(content, list):
                    # 如果是blocks列表,对每个text块脱敏
                    for block in content:
                        if isinstance(block, dict) and block.get('type') == 'text':
                            block['text'] = _mask_smiles_in_content(block.get('text', ''), protector)
                
                if original_content != content:
                    masked_count += 1
                    logger.debug(f"[HISTORY_MASK] agent消息已清理并脱敏")
        
        agentscope_role = "user" if role == "user" else "assistant"
        name = "用户" if role == "user" else "智能数仓"
        
        history_messages.append(
            Msg(name=name, content=content, role=agentscope_role)
        )
    
    # 限制历史消息数量
    if max_history_messages and len(history_messages) > max_history_messages:
        history_messages = history_messages[-max_history_messages:]
        logger.info(f"[HISTORY] 历史消息已截断至最近{max_history_messages}条")
    
    # 日志记录脱敏统计
    if masked_count > 0:
        logger.info(f"[HISTORY_MASK] ✅ 已脱敏{masked_count}条历史消息（保护SMILES隐私）")
    
    # 加载到Agent记忆
    for msg in history_messages:
        await agent.memory.add(msg)
    
    logger.info(f"[HISTORY] 已加载{len(history_messages)}条历史消息到Agent内存")


def _mask_smiles_in_content(content: str, protector) -> str:
    """对内容中的SMILES进行脱敏（用于历史消息清洗）
    
    脱敏策略：
    1. 移除XCurve SMILES组件（整个```data块）
    2. 替换Markdown表格中的SMILES列为Token
    3. 保留其他文本内容（摘要、说明等）
    
    为什么需要脱敏历史消息：
    - 前端发送的历史消息包含之前工具返回的完整数据（含真实SMILES）
    - 如果不脱敏，LLM可以从历史对话中看到真实SMILES
    - 违背了双通道架构的设计初衷（LLM只应看到脱敏摘要）
    
    Args:
        content: 原始消息内容（可能包含SMILES）
        protector: SMILESProtector实例
    
    Returns:
        脱敏后的内容
    
    Example:
        原始内容：
        ```
        查询结果：
        ```data {"data_type": "smiles", "content": {"value": "CCO", ...}}```
        | Row | smiles | Similarity |
        | 1⭐ | CCO | 1.0 |
        ```
        
        脱敏后：
        ```
        查询结果：
        [已脱敏：分子结构可视化]
        | Row | smiles | Similarity |
        | 1⭐ | SMILES_a3f8e91c | 1.0 |
        ```
    """
    if not content or not protector:
        return content
    
    masked = content
    mask_operations = []
    
    # ==================== 策略1：移除XCurve SMILES组件 ====================
    # 格式：```data {"data_type": "smiles", "content": {"value": "真实SMILES", ...}}```


def _clean_tool_results_from_history(content) -> str:
    """从历史agent响应中移除tool_result块,只保留最终文本
    
    为什么需要清理:
    - 历史tool_result会在新请求时被前端重复显示
    - 造成用户困惑("删除操作为什么显示更新结果?")
    - LLM不需要看到历史的工具输出详情,只需要知道操作结果
    
    清理策略:
    1. 如果content是字符串: 提取LLM的最终回复文本(通常在最后)
    2. 如果content是列表: 移除tool_use和tool_result blocks
    
    Args:
        content: agent消息的原始内容(可能是str或list of content blocks)
        
    Returns:
        清理后的内容(只包含LLM最终回复的文本)
    """
    if not content:
        return content
    
    # 如果content是字符串 - 前端发送的历史消息格式
    if isinstance(content, str):
        # 策略: 提取LLM的最终回复(通常在工具输出之后)
        # 寻找关键模式,如 "已..." 开头的总结性文本
        
        lines = content.strip().split('\n')
        
        # 查找LLM的总结性回复(通常包含"已"、"需要"、"请"等关键词)
        summary_patterns = [
            '已更新完成',
            '已将记录',
            '已删除',
            '需要继续',
            '请回复',
            '已生成',
            '已完成'
        ]
        
        # 🆕 P0修复: 完全清理大型工具输出(Excel导入、查询结果等)
        # 这些操作的输出包含大量表格和XCurve组件,不应保留到历史
        large_output_indicators = [
            '✅ Excel批量插入完成',
            '✅ 查询完成',
            '📊 新增记录详情',
            '📊 查询结果',
            '| Row | id | smiles |',  # 表格标题
            '```data {"data_type": "smiles"',  # XCurve组件
        ]
        
        # 如果content包含大型输出特征,清理但保留关键标志
        if any(indicator in content for indicator in large_output_indicators):
            logger.info(f"[HISTORY_CLEAN] 🗑️ 检测到大型工具输出,清理中... (长度: {len(content)})")
            
            # ⭐ 提取并保留关键的"待确认"标志（确保LLM能看到上下文）
            preserved_lines = []
            for line in content.split('\n'):
                # 保留所有包含"待确认"或确认提示的行
                if any(marker in line for marker in [
                    # === Phase 1: Update/Delete/Undo 确认操作 ===
                    '🔔 待确认操作',
                    '⚠️ 待确认操作',
                    '💡 如需执行更新，请回复：**确认**',
                    '💡 如需执行删除，请回复：**确认**',
                    '💡 如需执行撤销，请回复：**确认**',
                    '⚠️ **更新预览**',
                    '⚠️ **删除预览**',
                    '⚠️ 更新预览',
                    '⚠️ 删除预览',
                    '即将更新的字段',
                    '待删除记录',
                    
                    # === Phase 9.1: 保留操作上下文（表名、ID、字段） ===
                    '表: quotation_records',
                    '表：quotation_records',
                    '更新预览 - 记录',
                    '删除预览 - 记录',
                    '记录 ID:',
                    '记录ID：',
                    '当前值:',
                    '当前值：',
                    '即将修改为:',
                    '即将修改为：',
                    
                    # === Phase 10: 删除/插入重复检测上下文 ===
                    '删除条件:',
                    '删除条件：',
                    '匹配记录数:',
                    '匹配记录数：',
                    
                    # === Phase 12: 撤销操作完整上下文保护 ===
                    '⚠️ 即将撤销以下操作',
                    '操作类型:',
                    '操作类型：',
                    '操作时间:',
                    '操作时间：',
                    '操作表:',
                    '操作表：',
                    '删除记录数:',
                    '删除记录数：',
                    '删除ID:',
                    '删除ID：',
                    '插入记录ID:',
                    '插入记录ID：',
                    '更新记录ID:',
                    '更新记录ID：',
                    '更新字段:',
                    '更新字段：',
                    '导入文件:',
                    '导入文件：',
                    '✅ 撤销成功',
                    '已撤销操作:',
                    '已撤销操作：',
                    '数据库已恢复',
                    '🏁 **操作已完成**',
                    
                    # === Phase 6: Excel导入二次确认 ===
                    '📊 Excel预扫描完成',
                    '📊 Excel数据预扫描结果',
                    '请回复 **跳过重复** 或 **允许重复**',
                    
                    # === Phase 6: 插入重复检测二次确认 ===
                    '如需继续插入，请回复 **确认**',
                    '⚠️ 检测到',
                    '条相同化学结构',
                ]):
                    preserved_lines.append(line.strip())
            
            if preserved_lines:
                preserved_content = '\n'.join(preserved_lines)
                logger.info(f"[HISTORY_CLEAN] ✅ 保留待确认标志 ({len(preserved_lines)}行): {preserved_content[:80]}...")
                return preserved_content
            else:
                logger.info(f"[HISTORY_CLEAN] 🗑️ 无关键标志，完全清理")
                return ""
        
        # 🆕 排除预览操作(这些是中间状态,不应作为历史)
        preview_exclusions = [
            '⚠️ **更新预览**',
            '⚠️ **删除预览**',
            '⚠️ 删除预览',
            '⚠️ 更新预览',
            '确认删除请回复',
            '💡 如需执行更新，请回复',
            '💡 **下一步操作**'
        ]
        
        # 从后往前查找LLM的回复
        llm_response_start = -1
        for i in range(len(lines) - 1, -1, -1):
            line = lines[i].strip()
            
            # 🆕 跳过预览操作(这些是中间状态,不应作为历史)
            if any(exclusion in line for exclusion in preview_exclusions):
                logger.debug(f"[HISTORY_CLEAN] 🗑️ 跳过预览内容: {line[:50]}...")
                continue
            
            if any(pattern in line for pattern in summary_patterns):
                llm_response_start = i
                break
        
        # 🆕 如果找到的是预览操作,直接返回空字符串
        if llm_response_start >= 0:
            cleaned_content = '\n'.join(lines[llm_response_start:]).strip()
            
            # 再次检查清理后的内容是否包含预览特征
            if any(exclusion in cleaned_content for exclusion in preview_exclusions):
                logger.debug(f"[HISTORY_CLEAN] 🗑️ 清理后仍包含预览特征,返回空字符串")
                return ""  # 返回空,不保留预览操作到历史
            
            if cleaned_content:
                logger.debug(f"[HISTORY_CLEAN] 🗑️ 提取LLM回复: {cleaned_content[:50]}...")
                return cleaned_content
        
        # 如果没找到特定模式,检查是否有明显的工具输出特征
        # 如果有大量表格/XCurve组件,说明主要是工具输出,返回空字符串
        has_large_table = '| Row |' in content or '📋 数据详情' in content
        has_xcurve = '```data' in content or 'SMILES structure' in content
        
        if has_large_table or has_xcurve:
            # 内容主要是工具输出,尝试提取简短的状态消息
            status_lines = []
            for line in lines[:10]:  # 只看前10行
                line = line.strip()
                if line and (line.startswith('✅') or line.startswith('⚠️') or line.startswith('❌')):
                    status_lines.append(line)
            
            if status_lines:
                cleaned = '\n'.join(status_lines)
                logger.debug(f"[HISTORY_CLEAN] 🗑️ 提取状态消息: {cleaned[:50]}...")
                return cleaned
        
        # 默认: 返回原内容(但记录警告)
        logger.debug(f"[HISTORY_CLEAN] ⚠️ 无法清理,保留原内容 (长度: {len(content)})")
        return content
    
    # 如果content是列表(content blocks) - AgentScope内部格式
    if isinstance(content, list):
        cleaned_blocks = []
        text_content = ""
        
        for block in content:
            if isinstance(block, dict):
                block_type = block.get('type', '')
                
                # 只保留text块
                if block_type == 'text':
                    text_content += block.get('text', '')
                    cleaned_blocks.append(block)
                # 跳过tool_use和tool_result块
                elif block_type in ['tool_use', 'tool_result']:
                    logger.debug(f"[HISTORY_CLEAN] 🗑️ 移除历史{block_type}块")
                    continue
                else:
                    # 其他类型块保留
                    cleaned_blocks.append(block)
            else:
                # 非字典类型的块保留
                cleaned_blocks.append(block)
        
        # 如果清理后只有文本,返回纯文本字符串(更简洁)
        if len(cleaned_blocks) == 1 and cleaned_blocks[0].get('type') == 'text':
            return text_content
        
        # 否则返回清理后的blocks列表
        return cleaned_blocks if cleaned_blocks else content
    
    # 其他类型直接返回
    return content


def _mask_smiles_in_content(content: str, protector) -> str:
    """对内容中的SMILES进行脱敏（用于历史消息清洗）
    
    脱敏策略：
    1. 移除XCurve SMILES组件（整个```data块）
    2. 替换Markdown表格中的SMILES列为Token
    3. 保留其他文本内容（摘要、说明等）
    
    为什么需要脱敏历史消息：
    - 前端发送的历史消息包含之前工具返回的完整数据（含真实SMILES）
    - 如果不脱敏，LLM可以从历史对话中看到真实SMILES
    - 违背了双通道架构的设计初衷（LLM只应看到脱敏摘要）
    
    Args:
        content: 原始消息内容（可能包含SMILES）
        protector: SMILESProtector实例
    
    Returns:
        脱敏后的内容
    
    Example:
        原始内容：
        ```
        查询结果：
        ```data {"data_type": "smiles", "content": {"value": "CCO", ...}}```
        | Row | smiles | Similarity |
        | 1⭐ | CCO | 1.0 |
        ```
        
        脱敏后：
        ```
        查询结果：
        [已脱敏：分子结构可视化]
        | Row | smiles | Similarity |
        | 1⭐ | SMILES_a3f8e91c | 1.0 |
        ```
    """
    if not content or not protector:
        return content
    
    masked = content
    mask_operations = []
    
    # ==================== 策略1：移除XCurve SMILES组件 ====================
    # 格式：```data {"data_type": "smiles", "content": {"value": "真实SMILES", ...}}```
    pattern_xcurve = r'```data\s+\{[^}]*"data_type"\s*:\s*"smiles"[^`]*```'
    xcurve_matches = re.findall(pattern_xcurve, masked, flags=re.DOTALL)
    
    if xcurve_matches:
        masked = re.sub(pattern_xcurve, '[已脱敏：分子结构可视化]', masked, flags=re.DOTALL)
        mask_operations.append(f"移除{len(xcurve_matches)}个XCurve SMILES组件")
    
    # ==================== 策略2：脱敏Markdown表格中的SMILES ====================
    # 识别包含SMILES列的表格
    # 假设表格格式：| Row | id | smiles | Similarity | ... |
    
    # 2.1 查找表头，定位smiles列的位置
    smiles_col_index = None
    table_lines = masked.split('\n')
    
    for i, line in enumerate(table_lines):
        if '|' in line and 'smiles' in line.lower():
            # 找到表头行
            cells = [cell.strip() for cell in line.split('|') if cell.strip()]
            try:
                smiles_col_index = cells.index('smiles')
                logger.debug(f"[HISTORY_MASK] 检测到smiles列在第{smiles_col_index}列")
                break
            except ValueError:
                continue
    
    # 2.2 如果找到smiles列，替换数据行中的SMILES
    if smiles_col_index is not None:
        masked_lines = []
        table_smiles_count = 0
        
        for line in table_lines:
            if '|' not in line:
                masked_lines.append(line)
                continue
            
            cells = line.split('|')
            
            # 跳过表头和分隔符行
            if len(cells) <= smiles_col_index + 1:
                masked_lines.append(line)
                continue
            
            cell_content = cells[smiles_col_index + 1].strip()  # +1因为第一个|前是空
            
            # 判断是否是SMILES数据行（不是表头、不是分隔符）
            is_header = 'smiles' in cell_content.lower() or 'row' in cell_content.lower()
            is_separator = cell_content.startswith('-')
            is_empty = not cell_content or cell_content == '[图]'
            
            if not is_header and not is_separator and not is_empty and cell_content:
                # 尝试生成Token替换
                try:
                    # 移除反引号和空格
                    clean_smiles = cell_content.strip('`').strip()
                    
                    # 检查是否已经是Token（避免重复脱敏）
                    if not clean_smiles.startswith('SMILES_'):
                        # 标准化SMILES
                        from xcs_genius.core.smiles_utils import canonicalize_smiles
                        canonical, error = canonicalize_smiles(clean_smiles)
                        
                        if canonical:
                            token = protector._generate_token(clean_smiles, canonical)
                            cells[smiles_col_index + 1] = f' {token} '
                            table_smiles_count += 1
                            logger.debug(f"[HISTORY_MASK] 表格SMILES已脱敏: {clean_smiles[:10]}... → {token}")
                except Exception as e:
                    logger.debug(f"[HISTORY_MASK] Token生成失败（可能非SMILES）: {e}")
            
            masked_lines.append('|'.join(cells))
        
        masked = '\n'.join(masked_lines)
        
        if table_smiles_count > 0:
            mask_operations.append(f"替换表格中{table_smiles_count}个SMILES为Token")
    
    # ==================== 日志记录 ====================
    if mask_operations:
        logger.info(f"[HISTORY_MASK] 脱敏操作: {', '.join(mask_operations)}")
    
    return masked
