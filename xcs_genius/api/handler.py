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


async def load_conversation_history(
    messages: List[Dict[str, str]],
    agent,
    max_history_messages: int = 20
) -> None:
    """加载对话历史到Agent记忆（自动脱敏SMILES）
    
    安全机制：
    - 对agent角色的历史消息进行SMILES脱敏
    - 移除XCurve SMILES组件
    - 替换Markdown表格中的SMILES为Token
    - 防止LLM从历史对话中获取真实SMILES
    
    Args:
        messages: 消息列表（不包括最后一条）
        agent: Agent实例
        max_history_messages: 最大历史消息数
    """
    if len(messages) <= 1:
        return
    
    # 获取保护器实例
    protector = getattr(agent, 'protector', None)
    
    # 转换为AgentScope Msg格式
    history_messages = []
    masked_count = 0
    
    for msg in messages[:-1]:  # 排除最后一条（当前消息）
        role = msg.get("role", "user")
        content = msg.get("content", "")
        
        # ⭐ 关键安全措施：对所有角色的消息进行SMILES脱敏
        if protector and content:
            # 对user角色：使用mask_input()提取并脱敏SMILES
            if role == "user":
                original_content = content
                masked_content, detected = protector.mask_input(content)
                content = masked_content
                
                if detected:
                    masked_count += 1
                    logger.debug(f"[HISTORY_MASK] user消息已脱敏，检测到{len(detected)}个SMILES")
            
            # 对agent角色：使用_mask_smiles_in_content()清理返回数据中的SMILES
            elif role == "agent":
                original_content = content
                content = _mask_smiles_in_content(content, protector)
                
                if original_content != content:
                    masked_count += 1
                    logger.debug(f"[HISTORY_MASK] agent消息已脱敏，原长度: {len(original_content)}, 新长度: {len(content)}")
        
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
