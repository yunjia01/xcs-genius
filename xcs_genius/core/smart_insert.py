# -*- coding: utf-8 -*-
"""智能插入工具 - 集成字段映射和验证

功能：
1. 从自然语言输入中提取数据值
2. 使用确定性规则映射字段（不依赖LLM猜测）
3. 自动调用insert_record完成插入
4. 一站式完成用户提出的步骤2-6

设计理念：
- 字段映射是代码逻辑，不是LLM的"理解"
- 绕过AgentScope的参数序列化Bug
- 减少LLM的决策点（从多个工具调用 → 一个工具调用）
"""
import re
from typing import Dict, Any, Optional
from agentscope.tool import ToolResponse
from agentscope.message import TextBlock
import logging

logger = logging.getLogger(__name__)

# 🆕 全局缓存：存储待确认的重复插入数据
# 格式: {smiles: str -> {data: dict, user_input: str, timestamp: float}}
_pending_duplicates = {}
_PENDING_TTL = 300  # 5分钟过期


def cleanup_pending_duplicates():
    """清理过期的待确认重复数据（由 server.py 定时任务调用）"""
    import time
    now = time.time()
    expired = [k for k, v in _pending_duplicates.items() if now - v['timestamp'] > _PENDING_TTL]
    for k in expired:
        del _pending_duplicates[k]
    if expired:
        logger.info(f"[SMART_INSERT] 已清理 {len(expired)} 条过期待确认数据")


def extract_smiles_candidates(text: str) -> list:
    """从文本中智能提取SMILES候选（支持Token格式和原始SMILES）
    
    原始设计理念：
    1. 扫描文本，从SMILES字符或Token开始收集候选片段
    2. 遇到非SMILES字符停止当前候选
    3. 通过RDKit验证每个候选的化学有效性（或识别Token格式）
    4. 返回所有通过验证的有效SMILES或Token
    
    优势：
    - 无需关键词前缀（smiles:）
    - 支持Token格式（SMILES_xxx）
    - 基于化学验证，不依赖正则猜测
    - 支持多SMILES输入
    - 容错性强
    
    Args:
        text: 用户输入文本
        
    Returns:
        List[str]: 有效的SMILES字符串或Token列表
        
    Examples:
        >>> extract_smiles_candidates("插入 CCO；需求方：客户A")
        ['CCO']
        
        >>> extract_smiles_candidates("插入 CC1C(F)CCCC1CN1CCOC(...)；需求方：需求2")
        ['CC1C(F)CCCC1CN1CCOC(...)']
        
        >>> extract_smiles_candidates("插入SMILES_513fec4a；需求方：需求2")
        ['SMILES_513fec4a']
    """
    from xcs_genius.core.smiles_utils import validate_smiles
    
    # SMILES合法字符集（包括大小写字母、数字、化学符号）
    # 参考：https://en.wikipedia.org/wiki/Simplified_molecular-input_line-entry_system
    smiles_chars = set('CNOPSFIBrClcnops0123456789@+-=#[]()/.\\%*')
    
    candidates = []
    i = 0
    
    while i < len(text):
        # 🆕 Step 1: 优先检测Token格式（SMILES_xxx）
        if i + 7 < len(text) and text[i:i+7] == 'SMILES_':
            # 提取完整Token（SMILES_后跟16进制字符）
            j = i + 7
            while j < len(text) and text[j] in 'abcdef0123456789':
                j += 1
            
            token = text[i:j]
            # Token格式：SMILES_xxx，至少8个字符
            if len(token) >= 8:
                candidates.append(token)
                logger.info(f"[EXTRACT_SMILES] ✅ 找到Token: {token}")
                i = j
                continue
        
        # Step 2: 查找原始SMILES起始字符（大写字母或小写c/n/o/s）
        if text[i] in 'CNOPSFIBrcnops' or (text[i].isupper() and text[i] in smiles_chars):
            candidate = ""
            j = i
            
            # 收集连续的SMILES字符
            while j < len(text) and text[j] in smiles_chars:
                candidate += text[j]
                j += 1
            
            # 长度过滤（至少3个字符，避免误匹配单个字母）
            if len(candidate) >= 3:
                # RDKit验证（这是关键！确保提取的是真正的化学结构）
                is_valid, error_msg = validate_smiles(candidate)
                if is_valid:
                    candidates.append(candidate)
                    logger.info(f"[EXTRACT_SMILES] ✅ 找到有效SMILES: {candidate[:30]}...")
                else:
                    # 尝试逐步缩短候选（处理末尾可能有多余字符的情况）
                    for k in range(len(candidate) - 1, 2, -1):
                        shorter = candidate[:k]
                        is_valid_shorter, _ = validate_smiles(shorter)
                        if is_valid_shorter:
                            candidates.append(shorter)
                            logger.info(f"[EXTRACT_SMILES] ✅ 找到有效SMILES（截短）: {shorter[:30]}...")
                            break
            
            i = j  # 跳过已处理的部分
        else:
            i += 1
    
    logger.info(f"[EXTRACT_SMILES] 扫描完成，找到 {len(candidates)} 个有效SMILES/Token")
    return candidates


def smart_insert_record(user_input: str, table: str = "quotation_records", confirm_duplicate: bool = False) -> ToolResponse:
    """智能插入记录 - 一站式完成字段提取、映射和插入
    
    这个工具集成了完整的插入流程：
    1. 从用户自然语言中提取数据值
    2. 使用确定性规则映射到数据库字段
    3. 验证必填字段
    4. 调用insert_record完成插入
    
    Args:
        user_input: 用户的自然语言输入（原始输入，包含SMILES Token）
        table: 目标表名（默认quotation_records）
        confirm_duplicate: 是否确认插入重复SMILES（默认False）
        
    Returns:
        ToolResponse: 插入结果
        
    示例：
        user_input: "插入以下信息：smiles: CCO，需求方：甲，申请报价人：乙，报价人：丙，报价金额：5000，已成单"
        → 自动提取并映射所有字段
        → 调用insert_record插入
        
        如果检测到重复SMILES，再次调用:
        smart_insert_record(user_input="原始输入", confirm_duplicate=True)
    """
    try:
        logger.info(f"[SMART_INSERT] ═══ 开始智能插入 ═══")
        logger.info(f"[SMART_INSERT] 用户输入: {user_input[:100]}...")
        logger.info(f"[SMART_INSERT] 目标表: {table}")
        logger.info(f"[SMART_INSERT] 重复确认标志: {confirm_duplicate}")
        
        # 🆕 P0修复: 处理AgentScope参数序列化Bug
        if isinstance(confirm_duplicate, str):
            confirm_duplicate = confirm_duplicate.lower() in ('true', '1', 'yes')
            logger.warning(f"[SMART_INSERT] ⚠️ confirm_duplicate参数被序列化为字符串，已修复: {confirm_duplicate}")
        
        # ★ Step 0.0: 表单提交检测（最高优先级）
        from xcs_genius.core import tool_interceptor
        if tool_interceptor._has_pending_form and tool_interceptor._cached_form_data:
            logger.info(f"[SMART_INSERT] 🔒 检测到表单提交，直接消费表单数据")
            form_data = dict(tool_interceptor._cached_form_data)
            tool_interceptor._has_pending_form = False
            tool_interceptor._cached_form_data = None
            from xcs_genius.core.tools import insert_record
            result = insert_record(
                table=table,
                data=form_data,
                use_form=False,
                confirm_duplicate=True
            )
            return result
        
        # 🆕 Step 0.1: 检查用户输入是否为"确认"关键词
        # 收紧匹配：仅当输入是纯确认短消息时触发（≤10字符），避免"好的，查询CCO"误触发
        confirmation_keywords = ['确认', '确定', '是的', '继续', '允许', 'yes', 'ok', '好的']
        stripped_input = user_input.strip()
        is_confirmation_input = (
            len(stripped_input) <= 10
            and any(kw in stripped_input.lower() for kw in confirmation_keywords)
            and bool(_pending_duplicates)
        )
        
        if is_confirmation_input and not confirm_duplicate:
            logger.info(f"[SMART_INSERT] 检测到用户确认关键词，尝试从缓存中查找最近的待确认数据...")
            
            # 查找最近的缓存（按时间戳降序）
            import time
            if _pending_duplicates:
                latest_entry = max(_pending_duplicates.items(), key=lambda x: x[1]['timestamp'])
                smiles_key, cache_data = latest_entry
                
                logger.info(f"[SMART_INSERT] ✅ 找到最近的待确认数据，SMILES: {smiles_key[:20]}...")
                
                # 使用缓存的数据
                data = cache_data['data']
                original_user_input = cache_data['user_input']
                
                logger.info(f"[SMART_INSERT] ✅ 使用缓存数据: {len(data)}个字段")
                for key, value in data.items():
                    if key == 'smiles':
                        logger.info(f"[SMART_INSERT]   - {key}: {str(value)[:20]}...")
                    else:
                        logger.info(f"[SMART_INSERT]   - {key}: {value}")
                
                # 重复确认后 → 生成全字段表单（让用户补全所有信息）
                from xcs_genius.core.tools import insert_record
                result = insert_record(
                    table=table,
                    data=data,
                    generate_full_form=True,
                    confirm_duplicate=True
                )
                
                # 清理缓存（表单生成后不再需要）
                del _pending_duplicates[smiles_key]
                logger.info(f"[SMART_INSERT] ✅ 已清理缓存，表单已生成")
                
                logger.info(f"[SMART_INSERT] ✅ 重复确认后生成全字段表单")
                return result
            else:
                logger.warning(f"[SMART_INSERT] ⚠️ 未找到待确认的重复数据，尝试正常处理...")
        
        # 🆕 Step 0.2: 检查是否是重复确认请求（LLM显式传递confirm_duplicate=True）
        if confirm_duplicate:
            logger.info(f"[SMART_INSERT] 检测到重复确认请求，尝试从缓存恢复数据...")
            
            # 从缓存中查找对应的数据
            cached_entry = None
            for smiles_key, cache_data in _pending_duplicates.items():
                if cache_data['user_input'] == user_input:
                    cached_entry = cache_data
                    logger.info(f"[SMART_INSERT] ✅ 找到缓存数据，SMILES: {smiles_key[:20]}...")
                    break
            
            if cached_entry:
                # 使用缓存的数据，直接跳到插入步骤
                data = cached_entry['data']
                logger.info(f"[SMART_INSERT] ✅ 使用缓存数据: {len(data)}个字段")
                for key, value in data.items():
                    if key == 'smiles':
                        logger.info(f"[SMART_INSERT]   - {key}: {str(value)[:20]}...")
                    else:
                        logger.info(f"[SMART_INSERT]   - {key}: {value}")
                
                # 重复确认后 → 生成全字段表单
                from xcs_genius.core.tools import insert_record
                result = insert_record(
                    table=table,
                    data=data,
                    generate_full_form=True,
                    confirm_duplicate=True
                )
                
                # 清理缓存（表单生成后不再需要）
                smiles_key = data.get('smiles', '')
                if smiles_key in _pending_duplicates:
                    del _pending_duplicates[smiles_key]
                    logger.info(f"[SMART_INSERT] ✅ 已清理缓存，表单已生成")
                
                logger.info(f"[SMART_INSERT] ✅ 重复确认后生成全字段表单（LLM显式确认）")
                return result
            else:
                logger.warning(f"[SMART_INSERT] ⚠️ 未找到缓存数据，继续重新提取...")
        
        # Step 1: 初始化data字典
        data = {}
        
        # Step 2: 提取SMILES（混合方案：前缀匹配 + 智能扫描）
        # 
        # 🔄 向后兼容策略：
        # 1. 优先使用显式前缀匹配（smiles:、分子:）- 保持现有行为
        # 2. 如果前缀匹配失败，启用智能扫描 - 恢复原始设计
        # 
        # 优势：
        # - 不破坏现有使用"smiles:"前缀的用户习惯
        # - 支持自然语言输入（如"插入CCO"）
        # - 通过RDKit验证确保准确性
        
        smiles_patterns = [
            r'smiles[：:]\s*(SMILES_[a-f0-9]+)',  # Token格式
            r'smiles[：:]\s*([A-Za-z0-9@+\-\[\]()=#/\\.%]+)',  # 原始SMILES
            r'分子[：:]\s*(SMILES_[a-f0-9]+)',
            r'分子[：:]\s*([A-Za-z0-9@+\-\[\]()=#/\\.%]+)',
        ]
        
        smiles_value = None
        
        # 🆕 Step 2.1: 优先尝试前缀匹配（向后兼容）
        for pattern in smiles_patterns:
            if match := re.search(pattern, user_input, re.IGNORECASE):
                smiles_value = match.group(1).strip()
                logger.info(f"[SMART_INSERT] ✅ 提取SMILES（前缀匹配）: {smiles_value[:20]}...")
                break
        
        # 🆕 Step 2.2: 如果前缀匹配失败，启用智能扫描（恢复原始设计）
        if not smiles_value:
            logger.info("[SMART_INSERT] 前缀匹配失败，启动智能SMILES扫描...")
            candidates = extract_smiles_candidates(user_input)
            
            if candidates:
                smiles_value = candidates[0]  # 取第一个有效SMILES
                logger.info(f"[SMART_INSERT] ✅ 智能扫描找到SMILES: {smiles_value[:30]}...")
                
                if len(candidates) > 1:
                    logger.warning(
                        f"[SMART_INSERT] ⚠️ 检测到{len(candidates)}个SMILES，"
                        f"使用第一个: {smiles_value[:30]}..."
                    )
        
        if not smiles_value:
            return ToolResponse(
                content=[TextBlock(
                    type="text",
                    text="❌ 错误：未找到SMILES。请在输入中包含 'smiles: <SMILES字符串>'"
                )]
            )
        
        # ⭐ Step 2.5: 如果SMILES是Token格式，需要还原为真实SMILES
        if smiles_value.startswith("SMILES_"):
            logger.info(f"[SMART_INSERT] 检测到SMILES Token: {smiles_value}")
            
            # 从Token存储中获取真实SMILES
            from xcs_genius.core.token_store import create_token_store
            token_store = create_token_store()
            
            token_key = f"token:{smiles_value}"
            token_data = token_store.get(token_key)
            
            if token_data and 'canonical' in token_data:
                # 使用canonical SMILES（标准化的）
                data['smiles'] = token_data['canonical']
                logger.info(f"[SMART_INSERT] ✅ Token已还原: {smiles_value} → {data['smiles'][:30]}...")
            else:
                logger.error(f"[SMART_INSERT] ❌ Token失效或不存在: {smiles_value}")
                return ToolResponse(
                    content=[TextBlock(
                        type="text",
                        text=f"❌ 错误：SMILES Token无效（{smiles_value}）。\n\n可能原因：\n1. Token已过期\n2. 请重新输入SMILES字符串\n3. 或上传CDXML文件"
                    )]
                )
        else:
            # 直接使用原始SMILES
            data['smiles'] = smiles_value
            logger.info(f"[SMART_INSERT] 使用原始SMILES: {data['smiles'][:30]}...")
        
        # Step 3: 提取需求方
        requester_patterns = [
            r'需求方[：:]\s*([^\s，,。；;]+)',
            r'客户[：:]\s*([^\s，,。；;]+)',
            r'客户名称[：:]\s*([^\s，,。；;]+)',
        ]
        for pattern in requester_patterns:
            if match := re.search(pattern, user_input):
                data['requester'] = match.group(1).strip()
                logger.info(f"[SMART_INSERT] ✅ 提取需求方: {data['requester']}")
                break
        
        # Step 4: 提取申请报价人
        applicant_patterns = [
            r'申请报价人[：:]\s*([^\s，,。；;]+)',
            r'申请人[：:]\s*([^\s，,。；;]+)',
        ]
        for pattern in applicant_patterns:
            if match := re.search(pattern, user_input):
                data['applicant'] = match.group(1).strip()
                logger.info(f"[SMART_INSERT] ✅ 提取申请报价人: {data['applicant']}")
                break
        
        # Step 5: 提取报价人
        quoter_patterns = [
            r'报价人[：:]\s*([^\s，,。；;]+)',
        ]
        for pattern in quoter_patterns:
            if match := re.search(pattern, user_input):
                data['quoter'] = match.group(1).strip()
                logger.info(f"[SMART_INSERT] ✅ 提取报价人: {data['quoter']}")
                break
        
        # Step 6: 提取报价金额
        amount_patterns = [
            r'报价金额[：:]\s*(\d+(?:\.\d+)?)',
            r'金额[：:]\s*(\d+(?:\.\d+)?)',
            r'价格[：:]\s*(\d+(?:\.\d+)?)',
            r'报价[：:]\s*(\d+(?:\.\d+)?)',
        ]
        for pattern in amount_patterns:
            if match := re.search(pattern, user_input):
                data['quotation_amount'] = float(match.group(1))
                logger.info(f"[SMART_INSERT] ✅ 提取报价金额: {data['quotation_amount']}")
                break
        
        # Step 7: 提取是否成单 - ⭐ 关键步骤，使用确定性规则
        is_deal_value = None
        
        # 方式1: 显式指定 "是否成单: 1" 或 "是否成单: 0"
        if match := re.search(r'是否成单[：:]\s*([01])', user_input):
            is_deal_value = int(match.group(1))
            logger.info(f"[SMART_INSERT] ✅ 提取是否成单(显式): {is_deal_value}")
        
        # 方式2: 关键词识别 - 成单
        elif any(kw in user_input for kw in ['已成单', '成单', '成交', '已成交']):
            is_deal_value = 1
            logger.info(f"[SMART_INSERT] ✅ 提取是否成单(关键词-成单): 1")
        
        # 方式3: 关键词识别 - 未成单
        elif any(kw in user_input for kw in ['未成单', '未成交', '丢单', '失单']):
            is_deal_value = 0
            logger.info(f"[SMART_INSERT] ✅ 提取是否成单(关键词-未成单): 0")
        
        # 设置is_deal值（如果找到）
        if is_deal_value is not None:
            data['is_deal'] = is_deal_value
        
        # Step 8: 日志输出提取的数据
        logger.info(f"[SMART_INSERT] 提取的数据字段数: {len(data)}")
        for key, value in data.items():
            if key == 'smiles':
                logger.info(f"[SMART_INSERT]   - {key}: {str(value)[:20]}...")
            else:
                logger.info(f"[SMART_INSERT]   - {key}: {value}")
        
        # Step 9: 调用标准insert_record工具
        logger.info(f"[SMART_INSERT] 调用 insert_record(table={table}, data={len(data)}字段, confirm_duplicate={confirm_duplicate})")
        
        from xcs_genius.core.tools import insert_record
        result = insert_record(
            table=table,
            data=data,
            generate_full_form=True,
            confirm_duplicate=confirm_duplicate
        )
        
        # ⭐ 检查结果是否为重复警告，如果是，缓存数据并修改提示
        if result.content and len(result.content) > 0:
            text_content = result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
            
            if '检测到重复SMILES' in text_content and not confirm_duplicate:
                # 🆕 缓存数据到全局字典
                import time
                smiles_key = data.get('smiles', '')
                _pending_duplicates[smiles_key] = {
                    'data': data.copy(),  # 深拷贝防止修改
                    'user_input': user_input,
                    'timestamp': time.time()
                }
                logger.info(f"[SMART_INSERT] ✅ 已缓存待确认数据，SMILES: {smiles_key[:20]}...")
                
                from xcs_genius.core import operation_guard
                operation_guard.register(f"insert_dup:{table}")
                
                # 🎯 提取已存在记录的关键信息（用于用户友好提示）
                existing_records = []
                
                # 提取所有已存在记录的信息
                record_pattern = r'记录 (\d+):\s+id: ([\w\d]+).*?requester: ([^\n]+).*?quotation_amount: ([\d.]+)'
                for match in re.finditer(record_pattern, text_content, re.DOTALL):
                    existing_records.append({
                        'index': match.group(1),
                        'id': match.group(2),
                        'requester': match.group(3),
                        'amount': match.group(4)
                    })
                
                # 🆕 提取canonical_smiles（从insert_record的警告文本中）
                canonical_smiles = None
                if canonical_match := re.search(r'canonical_smiles:\s*`([^`]+)`', text_content):
                    canonical_smiles = canonical_match.group(1)
                    logger.info(f"[SMART_INSERT] 提取到canonical_smiles: {canonical_smiles[:30]}...")
                
                # ⭐ Phase 10: 构建用户友好的提示（增加表名显示）
                modified_text = (
                    "⚠️ 检测到重复SMILES记录！\n\n"
                    f"表: {table}\n\n"
                    "系统中已存在相同化学结构的记录：\n\n"
                )
                
                # 列出已存在的记录
                for rec in existing_records:
                    modified_text += f"- 记录ID: {rec['id']}, 客户: {rec['requester']}, 金额: ¥{rec['amount']}\n"
                
                # 🆕 显示待插入数据（包含SMILES对比）
                modified_text += "\n您的待插入数据：\n"
                
                # 🆕 添加SMILES显示（与查询结果格式一致）
                original_smiles = data.get('smiles')
                if original_smiles and canonical_smiles:
                    if original_smiles != canonical_smiles:
                        # 输入和标准化不同，显示对比
                        modified_text += f"- 输入SMILES: `{original_smiles}`\n"
                        modified_text += f"- 标准化SMILES: `{canonical_smiles}`\n"
                        modified_text += "  💡 注: 系统基于标准化SMILES检测重复\n"
                    else:
                        # 输入已是标准化格式
                        modified_text += f"- SMILES: `{original_smiles}`\n"
                elif original_smiles:
                    # 只有原始输入（未能提取canonical）
                    modified_text += f"- SMILES: `{original_smiles}`\n"
                
                modified_text += (
                    f"- 客户: {data.get('requester', 'N/A')}\n"
                    f"- 报价金额: ¥{data.get('quotation_amount', 'N/A')}\n"
                    f"- 是否成单: {'是' if data.get('is_deal') == 1 else ('否' if data.get('is_deal') == 0 else 'N/A')}\n"
                    "\n如需继续插入，请回复 **确认**"
                )
                
                # 创建新的响应
                result = ToolResponse(
                    content=[TextBlock(type="text", text=modified_text)]
                )
                logger.info(f"[SMART_INSERT] ⚠️ 检测到重复，已缓存数据并生成用户友好提示")
        
        logger.info(f"[SMART_INSERT] ✅ 插入完成")
        return result
        
    except Exception as e:
        logger.error(f"[SMART_INSERT] ❌ 智能插入失败: {e}", exc_info=True)
        return ToolResponse(
            content=[TextBlock(
                type="text",
                text=f"❌ 智能插入失败: {str(e)}\n\n请检查输入格式是否正确。"
            )]
        )
