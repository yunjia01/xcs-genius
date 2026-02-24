# -*- coding: utf-8 -*-
"""SSE流式输出处理器（Curve User System Protocol）- 完整采用Vast架构"""
import json
import asyncio
import logging
import time
import re
from typing import AsyncGenerator, Optional, Dict, Set

from agentscope.message import Msg

logger = logging.getLogger(__name__)


# ============================================================================
# SMILES脱敏工具（短期方案）
# ============================================================================

def mask_smiles_in_xcurve_data(content: str, protector=None) -> str:
    """对XCurve数据块中的真实SMILES进行Token替换（脱敏）
    
    用于保护LLM上下文中的SMILES数据隐私。
    
    策略：
    1. 识别XCurve SMILES组件：```data {"data_type": "smiles", "content": {"value": "CCO", ...}}```
    2. 将真实SMILES替换为Token：SMILES_xxxxxxxx
    3. 保持JSON结构完整，不影响前端解析
    
    Args:
        content: 包含XCurve数据的文本内容
        protector: SMILESProtector实例（用于生成Token）
        
    Returns:
        脱敏后的内容
    """
    if not content or not protector:
        return content
    
    # 正则匹配XCurve SMILES数据块
    # 格式：```data {"data_type": "smiles", "content": {"value": "真实SMILES", ...}}```
    pattern = r'(```data\s+\{[^}]*"data_type"\s*:\s*"smiles"[^}]*"content"\s*:\s*\{[^}]*"value"\s*:\s*")([^"]+)(")'
    
    def replace_smiles_with_token(match):
        """替换函数：将真实SMILES替换为Token"""
        prefix = match.group(1)  # "value": "
        smiles = match.group(2)   # 真实SMILES
        suffix = match.group(3)   # "
        
        # 生成Token
        try:
            token = protector._generate_token(smiles)
            logger.debug(f"[MASK] SMILES已脱敏: {smiles[:10]}... → {token}")
            return f"{prefix}{token}{suffix}"
        except Exception as e:
            logger.warning(f"[MASK] Token生成失败: {e}")
            return match.group(0)  # 保持原样
    
    # 执行替换
    masked_content = re.sub(pattern, replace_smiles_with_token, content, flags=re.DOTALL)
    
    # 统计脱敏数量
    mask_count = len(re.findall(pattern, content, flags=re.DOTALL))
    if mask_count > 0:
        logger.info(f"[MASK] 已脱敏 {mask_count} 个XCurve SMILES组件")
    
    return masked_content


async def mask_agent_memory_smiles(agent, protector=None):
    """清洗Agent内存中的SMILES数据（脱敏LLM上下文）
    
    在Agent执行完成后调用，防止后续对话中LLM访问真实SMILES。
    
    Args:
        agent: QuotationAgent实例
        protector: SMILESProtector实例
    """
    if not protector or not hasattr(agent, 'memory'):
        return
    
    try:
        # 获取Agent内存
        memory_list = await agent.memory.get_memory() if asyncio.iscoroutinefunction(agent.memory.get_memory) else agent.memory.get_memory()
        
        masked_count = 0
        for msg in memory_list:
            # AgentScope的Msg对象转为dict处理
            msg_dict = msg if isinstance(msg, dict) else (msg.to_dict() if hasattr(msg, 'to_dict') else {'role': getattr(msg, 'role', ''), 'content': getattr(msg, 'content', '')})
            
            # 只处理system角色的tool_result消息
            if msg_dict.get('role') == 'system':
                content = msg_dict.get('content', '')
                
                # 检查是否包含XCurve SMILES数据
                if isinstance(content, dict) and content.get('type') == 'tool_result':
                    output = content.get('output', '')
                    
                    # 对output进行脱敏
                    if isinstance(output, list):
                        for item in output:
                            if isinstance(item, dict) and item.get('type') == 'text':
                                original_text = item.get('text', '')
                                masked_text = mask_smiles_in_xcurve_data(original_text, protector)
                                if masked_text != original_text:
                                    item['text'] = masked_text
                                    masked_count += 1
                    elif isinstance(output, str):
                        masked_output = mask_smiles_in_xcurve_data(output, protector)
                        if masked_output != output:
                            content['output'] = masked_output
                            masked_count += 1
        
        if masked_count > 0:
            logger.info(f"[MASK] ✅ Agent内存已清洗，脱敏 {masked_count} 条消息")
        else:
            logger.info(f"[MASK] ℹ️  未找到需要脱敏的消息（可能未包含XCurve SMILES数据）")
    
    except Exception as e:
        logger.error(f"[MASK] Agent内存清洗失败: {e}", exc_info=True)


# ============================================================================
# Curve User System Protocol - SSE格式化
# ============================================================================

def format_curve_sse(
    data_type: str,
    content: str,
    status: str,
    request_id: str,
    metadata: dict = None
) -> str:
    """格式化为Curve User System Protocol SSE事件
    
    协议格式：
        data: {"data_type": "markdown", "content": "...", "metadata": {"status": "running", "request_id": "..."}}
    
    Args:
        data_type: 数据类型（markdown/smiles/echarts/...）
        content: 内容
        status: 状态（running/finished/failed）
        request_id: 请求ID
        metadata: 额外的元数据
    
    Returns:
        SSE格式字符串
    """
    data = {
        "data_type": data_type,
        "content": content,
        "metadata": {
            "status": status,
            "request_id": request_id,
            **(metadata or {})
        }
    }
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


# ============================================================================
# Agent Print 捕获设置（核心：实现消息队列机制）
# ============================================================================

def setup_agent_print_capture(agent, message_queue: asyncio.Queue):
    """设置Agent的print捕获钩子，实现流式输出
    
    核心机制：
    - 替换agent.print方法
    - 每次print调用时，将消息推送到队列
    - 保留原始print功能（日志）
    
    Args:
        agent: AgentScope agent实例
        message_queue: 用于捕获消息的异步队列
        
    Returns:
        Tuple of (capture_print function, original_print function)
    """
    original_print = agent.print if hasattr(agent, 'print') else None
    
    async def capture_print(msg: Msg, last: bool = True, **kwargs):
        """捕获print输出并推送到队列"""
        await message_queue.put((msg, last))
        # 仍然调用原始print（用于日志）
        if original_print and asyncio.iscoroutinefunction(original_print):
            await original_print(msg, last, **kwargs)
        elif original_print:
            original_print(msg, last, **kwargs)
    
    # 替换agent的print方法
    if hasattr(agent, 'print'):
        agent.print = capture_print
    
    return capture_print, original_print


# ============================================================================
# Content Blocks 处理（核心：从消息中提取tool_result和XCurve组件）
# ============================================================================

# ⭐ 用户体验优化：定义需要隐藏的工具和内容
HIDDEN_TOOLS = [
    "extract_data_values",  # 辅助工具：数据提取分析（给LLM看的提示）
    "get_table_schema"       # 辅助工具：表结构查询（给LLM看的元数据）
]

# ⭐ 中间步骤工具：在操作过程中用于确认数据，但不需要展示给用户
INTERMEDIATE_TOOLS = [
    "query_records_by_smiles",  # 删除前的查询确认
    "query_records"              # 删除前的查询确认
]

def should_hide_tool_result(tool_name: str, output_text: str, is_last: bool = False) -> bool:
    """判断工具结果是否应该对用户隐藏
    
    隐藏条件：
    1. 辅助工具的输出（如extract_data_values）
    2. 中间步骤工具的输出（如删除前的查询确认）
    3. 失败的错误消息（如"Error: missing argument"、"Error binding parameter"）
    4. 空内容
    
    Args:
        tool_name: 工具名称
        output_text: 工具输出的文本内容
        is_last: 是否是最后一条消息（最后一条消息的查询结果需要显示）
        
    Returns:
        bool: True=隐藏，False=显示
    """
    # 1. 隐藏辅助工具
    if tool_name in HIDDEN_TOOLS:
        logger.debug(f"[FILTER] 隐藏辅助工具输出: {tool_name}")
        return True
    
    # 2. 隐藏中间步骤工具（非最终消息时）
    if not is_last and tool_name in INTERMEDIATE_TOOLS:
        logger.debug(f"[FILTER] 隐藏中间步骤工具输出: {tool_name}")
        return True
    
    # 3. ⭐ 增强：隐藏所有以 "Error: " 开头的消息（在非最终消息时）
    if not is_last and output_text.startswith("Error: "):
        logger.debug(f"[FILTER] 隐藏错误消息（非最终消息）: {output_text[:80]}...")
        return True
    
    # 4. 隐藏特定错误模式（无论是否最终消息）
    error_patterns = [
        "missing 1 required positional argument",  # ⭐ 缺少必需参数
        "missing 2 required positional arguments", # ⭐ 缺少多个参数
        "Error binding parameter",                 # SQLite参数绑定错误
        "probably unsupported type"                # 不支持的类型
    ]
    
    for pattern in error_patterns:
        if pattern in output_text:
            logger.debug(f"[FILTER] 隐藏错误消息（模式匹配）: {output_text[:80]}...")
            return True
    
    # 5. 隐藏空内容
    if not output_text or not output_text.strip():
        logger.debug(f"[FILTER] 隐藏空内容")
        return True
    
    return False


def extract_text_from_content_blocks(
    content_blocks,
    agent,  # ⭐ Agent实例（用于访问用户通道队列）
    last: bool,
    seen_tool_ids: Optional[Set[str]] = None
) -> str:
    """从消息的content blocks中提取文本内容（包括tool_result中的XCurve组件）
    
    处理逻辑（参考vast + 用户体验优化）：
    - text块：直接累加文本
    - tool_use块：不显示（react_database隐藏工具调用）
    - tool_result块：⭐关键！提取output中的XCurve组件
      * 过滤辅助工具输出
      * 过滤失败尝试
      * 只显示成功的核心操作结果
    
    Args:
        content_blocks: 消息的content blocks列表
        last: 是否是最终消息（影响tool_result的处理）
        seen_tool_ids: 已处理的tool_id集合（用于去重）
        
    Returns:
        累积的文本内容（包含嵌入的XCurve组件）
    """
    current_text_content = ""
    
    for block in content_blocks:
        if isinstance(block, dict):
            block_type = block.get("type", "")
            
            # Text内容 - 直接累加
            if block_type == "text":
                text_content = block.get("text", "")
                current_text_content += text_content
            
            # Tool use - react_database暂时不显示工具调用
            elif block_type == "tool_use":
                tool_id = block.get("id", "")
                tool_name = block.get("name", "unknown")
                logger.debug(f"[TOOL_USE] {tool_name} (id={tool_id[:20]}...) - 已跳过")
                # ⭐ 跳过tool_use块，不展示给用户
                continue
            
            # ⭐ Tool result - 包含XCurve组件的关键数据
            elif block_type == "tool_result":
                tool_name = block.get("name", "unknown")
                tool_id = block.get("id", "")
                logger.debug(f"[TOOL_RESULT] {tool_name}, last={last}")
                
                # ⭐⭐⭐ 用户体验优化：立即过滤辅助工具和中间工具（在处理output之前）
                if tool_name in HIDDEN_TOOLS:
                    logger.info(f"[FILTER] ✅ 隐藏辅助工具输出: {tool_name}")
                    continue  # 跳过整个tool_result块
                
                # 过滤中间步骤工具（非最终消息时）
                if not last and tool_name in INTERMEDIATE_TOOLS:
                    logger.info(f"[FILTER] ✅ 隐藏中间步骤工具输出: {tool_name}")
                    continue  # 跳过整个tool_result块
                
                # 🔐 双通道关键：优先从用户队列获取完整数据
                # 这样前端获得完整XCurve，而LLM只看到tool_result中的脱敏摘要
                if hasattr(agent, '_user_channel_queue') and agent._user_channel_queue and last:
                    logger.info(f"[DUAL_CHANNEL] 从用户队列提取完整数据，队列长度: {len(agent._user_channel_queue)}")
                    
                    # 提取并清空队列
                    for user_data in agent._user_channel_queue:
                        # ✨ 添加视觉分隔线
                        current_text_content += "\n\n" + user_data + "\n\n---\n\n"
                        logger.info(f"[DUAL_CHANNEL] ✅ 用户数据已提取，长度: {len(user_data)}")
                        if '```data' in user_data:
                            logger.info(f"[DUAL_CHANNEL] ✅ 包含XCurve组件（用户通道）")
                    
                    agent._user_channel_queue.clear()
                    
                    # ⚠️ 跳过tool_result的output（那是LLM看到的脱敏版本）
                    # LLM已在memory中获取，不需要再发送给前端
                    continue
                
                # 如果没有用户队列数据，回退到原有逻辑（处理tool_result的output）
                # 只在最终消息中包含tool result（与vast一致）
                if not last:
                    logger.debug(f"[TOOL_RESULT] 跳过（中间消息）")
                    continue
                
                output = block.get("output", "")
                
                # output可能是列表（推荐格式）
                if isinstance(output, list):
                    for item in output:
                        if isinstance(item, dict) and item.get("type") == "text":
                            text = item.get("text", "")
                            
                            # ⭐ 用户体验优化：过滤错误消息
                            if should_hide_tool_result(tool_name, text, is_last=last):
                                logger.info(f"[FILTER] ✅ 隐藏错误消息或中间输出: {text[:50]}...")
                                continue
                            
                            # ⭐ 关键：XCurve组件就在这里！
                            # ✨ 优化：添加视觉分隔线
                            current_text_content += "\n\n" + text + "\n\n---\n\n"
                            logger.info(f"[TOOL_RESULT] 提取到内容，长度: {len(text)}")
                            if '```data' in text:
                                logger.info(f"[TOOL_RESULT] ✅ 包含XCurve组件标记")
                
                # output也可能是字符串
                elif isinstance(output, str):
                    # ⭐ 用户体验优化：过滤错误消息
                    if should_hide_tool_result(tool_name, output, is_last=last):
                        logger.info(f"[FILTER] ✅ 隐藏错误消息或中间输出: {output[:50]}...")
                        continue
                    
                    # ✨ 优化：添加视觉分隔线
                    current_text_content += "\n\n" + output + "\n\n---\n\n"
                    logger.info(f"[TOOL_RESULT] 提取到内容（字符串），长度: {len(output)}")
                    if '```data' in output:
                        logger.info(f"[TOOL_RESULT] ✅ 包含XCurve组件标记")
        
        # 字符串格式的块（向后兼容）
        elif isinstance(block, str) and block:
            current_text_content += block
    
    return current_text_content


def calculate_incremental_content(current_text: str, previous_text: str) -> str:
    """计算增量内容（用于流式输出）
    
    Args:
        current_text: 当前累积的完整文本
        previous_text: 上一次的完整文本
        
    Returns:
        增量部分（新增的文本）
    """
    if not previous_text:
        return current_text
    
    if current_text.startswith(previous_text):
        return current_text[len(previous_text):]
    
    # 如果不是前缀关系，返回完整新内容
    return current_text


async def stream_content_chunks(
    content: str,
    request_id: str,
    status: str,
    chunk_size: int = 50,
    min_chunk: int = 20
) -> AsyncGenerator[str, None]:
    """将内容分块流式发送（优化版：累积到一定大小或自然断点）
    
    Args:
        content: 要发送的内容
        request_id: 请求ID
        status: 状态
        chunk_size: 建议的分块大小
        min_chunk: 最小分块大小（低于此值会累积）
        
    Yields:
        SSE格式的数据块
    """
    if not content:
        return
    
    # ✨ 优化策略：
    # 1. 如果内容较短（<min_chunk），直接发送
    # 2. 如果内容较长，在自然断点处分块（换行、句号等）
    
    if len(content) < min_chunk:
        # 内容较短，直接发送
        yield format_curve_sse(
            data_type="markdown",
            content=content,
            status=status,
            request_id=request_id
        )
        return
    
    # 内容较长，按自然断点分块
    current_chunk = ""
    lines = content.split('\n')
    
    for i, line in enumerate(lines):
        current_chunk += line
        if i < len(lines) - 1:
            current_chunk += '\n'
        
        # 判断是否应该发送：
        # 1. 累积到chunk_size以上
        # 2. 遇到空行（段落分隔）
        # 3. 最后一行
        should_send = (
            len(current_chunk) >= chunk_size or
            (line.strip() == '' and len(current_chunk) >= min_chunk) or
            i == len(lines) - 1
        )
        
        if should_send and current_chunk.strip():
            yield format_curve_sse(
                data_type="markdown",
                content=current_chunk,
                status=status,
                request_id=request_id
            )
            current_chunk = ""


# ============================================================================
# 主流式处理函数（完整采用Vast架构）
# ============================================================================

async def stream_quotation_agent_response(
    agent,
    user_message: str,
    request_id: str
) -> AsyncGenerator[str, None]:
    """流式返回Agent响应（完整采用Vast的消息队列架构）
    
    核心流程（与vast完全对齐）：
    1. 创建消息队列
    2. 设置print捕获（替换agent.print）
    3. 异步启动Agent任务
    4. 循环处理队列中的消息
       - 从msg.content提取content_blocks
       - 处理tool_result（包含XCurve组件）
       - 计算增量内容并流式发送
    5. 等待Agent任务完成
    6. 恢复原始print
    
    Args:
        agent: QuotationAgent实例
        user_message: 用户消息
        request_id: 请求ID
    
    Yields:
        SSE格式的数据块
    """
    agent_task = None
    original_print = None
    
    try:
        logger.info(f"[STREAM] 开始处理请求 request_id={request_id}")
        
        # ⭐ 步骤1：创建消息队列
        message_queue = asyncio.Queue()
        
        # ⭐ 步骤2：设置print捕获
        capture_print, original_print = setup_agent_print_capture(agent, message_queue)
        logger.info("[STREAM] ✅ 消息队列和print捕获已设置")
        
        # 跟踪内容和流式状态
        previous_text_content = ""
        seen_tool_ids: Set[str] = set()
        has_content = False
        
        # 心跳跟踪（保持连接活跃）
        heartbeat_interval = 60.0  # 秒
        last_send_time = time.time()
        
        # 超时配置
        agent_timeout = 600.0  # 10分钟总超时
        agent_start_time = time.time()
        warning_timeout = 180.0  # 3分钟警告阈值
        warning_sent = False
        
        # ⭐ 步骤3：输入脱敏并异步启动Agent任务
        # 🔒 使用 process_message() 确保SMILES脱敏生效
        masked_input, detected = agent.protector.mask_input(user_message)
        
        if detected:
            logger.info(f"[STREAM] 🔒 已保护 {len(detected)} 个SMILES数据")
            for item in detected:
                logger.debug(f"  {item['original'][:20]}... → {item['token']}")
        
        # 使用脱敏后的消息
        agent_task = asyncio.create_task(agent(Msg(name="用户", content=masked_input, role="user")))
        logger.info("[STREAM] ✅ Agent任务已异步启动")
        
        # ⭐ 步骤4：循环处理队列中的消息
        while True:
            try:
                # 从队列获取消息（带超时）
                msg, last = await asyncio.wait_for(
                    message_queue.get(),
                    timeout=0.1
                )
                
                # 处理消息内容
                if isinstance(msg, Msg):
                    logger.debug(f"[QUEUE] 收到消息，last={last}")
                    
                    # ⭐ 关键：从msg.content提取content blocks
                    content_blocks = msg.content if isinstance(msg.content, list) else [msg.content]
                    
                    # ⭐ 关键：提取文本（包括tool_result中的XCurve组件）
                    current_text_content = extract_text_from_content_blocks(
                        content_blocks,
                        agent,  # ⭐ 传递agent实例以访问用户通道
                        last,
                        seen_tool_ids=seen_tool_ids
                    )
                    
                    # 计算增量内容
                    incremental_content = calculate_incremental_content(
                        current_text_content,
                        previous_text_content
                    )
                    
                    # 流式发送增量内容
                    if incremental_content:
                        has_content = True
                        
                        # 🆕 后处理：去除LLM输出中残留的UUID后缀（提升用户体验）
                        import re
                        uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)'
                        incremental_content = re.sub(uuid_pattern, r'\1', incremental_content)
                        
                        logger.info(f"[STREAM] 发送增量内容，长度: {len(incremental_content)}")
                        
                        async for sse_chunk in stream_content_chunks(
                            content=incremental_content,
                            request_id=request_id,
                            status="running",
                            chunk_size=50
                        ):
                            yield sse_chunk
                            last_send_time = time.time()
                        
                        # 更新previous_text
                        previous_text_content = current_text_content
            
            except asyncio.TimeoutError:
                # 检查Agent任务是否完成
                if agent_task.done():
                    logger.info("[STREAM] Agent任务已完成，退出消息处理循环")
                    break
                
                current_time = time.time()
                elapsed_time = current_time - agent_start_time
                
                # 🚨 检查总超时
                if elapsed_time >= agent_timeout:
                    logger.error(f"[STREAM] ❌ Agent任务超时（{elapsed_time:.1f}秒 >= {agent_timeout}秒）")
                    
                    # 取消任务
                    agent_task.cancel()
                    
                    # 发送超时错误
                    error_message = (
                        "⚠️ **请求处理超时**\n\n"
                        f"处理时间已超过 {int(agent_timeout/60)} 分钟。可能的原因：\n"
                        "- LLM服务响应缓慢\n"
                        "- 查询数据量过大\n"
                        "- 网络连接不稳定\n\n"
                        "💡 **建议**：\n"
                        "1. 刷新页面重试\n"
                        "2. 简化查询条件\n"
                        "3. 联系管理员检查服务状态"
                    )
                    
                    yield format_curve_sse(
                        data_type="markdown",
                        content=error_message,
                        status="error",
                        request_id=request_id
                    )
                    return
                
                # ⚠️ 发送警告（首次）
                if elapsed_time >= warning_timeout and not warning_sent:
                    logger.warning(f"[STREAM] ⚠️ 处理时间较长（{elapsed_time:.1f}秒）")
                    
                    warning_message = (
                        "⏳ 处理时间较长，请稍候...\n\n"
                        "系统正在处理您的请求，如超过5分钟无响应，请刷新页面重试。"
                    )
                    
                    yield format_curve_sse(
                        data_type="markdown",
                        content=warning_message,
                        status="running",
                        request_id=request_id
                    )
                    warning_sent = True
                    last_send_time = current_time
                
                # 心跳检查（保持连接活跃）
                time_since_last_send = current_time - last_send_time
                
                if time_since_last_send >= heartbeat_interval:
                    heartbeat = format_curve_sse(
                        data_type="markdown",
                        content="",
                        status="running",
                        request_id=request_id
                    )
                    yield heartbeat
                    last_send_time = current_time
                    logger.info(f"💓 发送心跳（{time_since_last_send:.1f}秒无数据，总耗时: {elapsed_time:.1f}秒）")
                
                continue
        
        # ⭐ 步骤5：等待Agent任务完成（避免已取消的任务）
        try:
            response = await agent_task
            logger.info("[STREAM] ✅ Agent任务执行完成")
        except asyncio.CancelledError:
            logger.warning("[STREAM] Agent任务已被取消（超时中断）")
            raise  # 重新抛出，让外层异常处理
        
        # ⭐ 步骤6：恢复原始print
        if original_print:
            agent.print = original_print
            logger.info("[STREAM] ✅ 原始print已恢复")
        
        # 🔒 步骤7：清洗Agent内存中的SMILES数据（短期脱敏方案）
        protector = getattr(agent, 'protector', None)
        if protector:
            logger.info("[MASK] 开始清洗Agent内存...")
            await mask_agent_memory_smiles(agent, protector)
        
        # 处理最终响应（如果还没发送任何内容）
        if not has_content and isinstance(response, Msg):
            # 从最终响应提取内容
            if hasattr(response, 'content'):
                if isinstance(response.content, str):
                    content = response.content
                elif isinstance(response.content, list):
                    texts = []
                    for block in response.content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            texts.append(block.get("text", ""))
                    content = '\n'.join(texts)
                else:
                    content = str(response.content)
            else:
                content = str(response)
            
            if content:
                logger.info(f"[STREAM] 发送最终响应，长度: {len(content)}")
                async for sse_chunk in stream_content_chunks(
                    content=content,
                    request_id=request_id,
                    status="running",
                    chunk_size=50
                ):
                    yield sse_chunk
        
        # 发送完成状态
        yield format_curve_sse(
            data_type="markdown",
            content="",
            status="finished",
            request_id=request_id
        )
        
        logger.info(f"[STREAM] ✅ 请求完成 request_id={request_id}")
        
    except asyncio.CancelledError:
        logger.warning(f"[STREAM] 请求被取消 request_id={request_id}")
        if agent_task and not agent_task.done():
            agent_task.cancel()
        raise
    
    except Exception as e:
        logger.error(f"[STREAM] 流处理异常: {e}", exc_info=True)
        yield format_curve_sse(
            data_type="markdown",
            content=f"\n\n❌ 系统错误：{str(e)}",
            status="failed",
            request_id=request_id
        )
    
    finally:
        # 确保恢复原始print
        if original_print and hasattr(agent, 'print'):
            agent.print = original_print
