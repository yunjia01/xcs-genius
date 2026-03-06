# -*- coding: utf-8 -*-
"""SMILES数据保护器 - 实现Token化和脱敏

功能：
1. 输入脱敏：将用户输入的SMILES替换为Token
2. Token还原：将Token还原为真实SMILES（供工具函数使用）
3. 输出过滤：移除工具返回中的SMILES字段
4. 映射管理：维护Token与SMILES的映射关系（支持持久化）
"""
import hashlib
import re
import logging
from typing import Dict, Any, List, Tuple, Optional, Set

logger = logging.getLogger(__name__)


class SMILESProtector:
    """SMILES数据保护器（带持久化支持）
    
    核心功能：
    - mask_input(): 输入脱敏，SMILES → Token
    - unmask_for_tools(): Token还原，Token → {original, canonical}
    - mask_output(): 输出脱敏（本方案中简化，主要靠字段过滤）
    - 支持Token持久化存储（Redis/JSON）
    """
    
    # SMILES合法字符集
    SMILES_VALID_CHARS = set(
        'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
        '0123456789@+\\-=#$:/.()[]%'
    )
    
    def __init__(self, debug: bool = False, token_store=None):
        """初始化保护器
        
        Args:
            debug: 是否开启调试模式
            token_store: Token持久化存储实例（可选）
        """
        self.debug = debug
        self.token_store = token_store
        
        # 内存映射表（用于快速访问）
        # 映射表1: Token → {original_smiles, canonical_smiles}
        self.token_to_data: Dict[str, Dict[str, str]] = {}
        
        # 映射表2: Canonical SMILES → Token
        self.canonical_to_token: Dict[str, str] = {}
        
        # 映射表3: Original SMILES → Token
        self.original_to_token: Dict[str, str] = {}
        
        # 缓存：SMILES标准化结果
        self._validation_cache: Dict[str, Tuple[bool, Optional[str], Optional[str]]] = {}
        
        if token_store:
            logger.info("[SMILES_PROTECTOR] ✅ Token持久化已启用")
            # 🆕 关键修复：从持久化存储同步数据到内存映射表
            self._load_from_store()
        else:
            logger.warning("[SMILES_PROTECTOR] ⚠️  Token持久化未启用（仅内存存储）")
    
    def _load_from_store(self):
        """从持久化存储加载Token到内存映射表
        
        遍历token_store中的所有数据，重建内存映射表：
        - token:SMILES_xxx → token_to_data
        - canonical:CCO → canonical_to_token
        """
        if not self.token_store:
            return
        
        try:
            # JSONTokenStore的数据存储在self.data中
            if hasattr(self.token_store, 'data'):
                data = self.token_store.data
                loaded_count = 0
                
                for key, value in data.items():
                    if key.startswith('token:'):
                        # 加载到 token_to_data
                        token = key.replace('token:', '')
                        self.token_to_data[token] = {
                            'original': value.get('original'),
                            'canonical': value.get('canonical')
                        }
                        loaded_count += 1
                    elif key.startswith('canonical:'):
                        # 加载到 canonical_to_token
                        canonical = key.replace('canonical:', '')
                        token = value.get('token')
                        if token:
                            self.canonical_to_token[canonical] = token
                            # 同时建立original到token的映射
                            original = value.get('original')
                            if original and original not in self.original_to_token:
                                self.original_to_token[original] = token
                
                logger.info(f"[SMILES_PROTECTOR] ✅ 从持久化存储加载了 {loaded_count} 个Token到内存")
                logger.info(f"[SMILES_PROTECTOR] 📊 内存统计: token_to_data={len(self.token_to_data)}, canonical_to_token={len(self.canonical_to_token)}, original_to_token={len(self.original_to_token)}")
            else:
                logger.warning("[SMILES_PROTECTOR] ⚠️  token_store没有data属性，跳过加载")
        except Exception as e:
            logger.error(f"[SMILES_PROTECTOR] ❌ 从持久化存储加载失败: {e}")

    
    def mask_input(self, user_input: str) -> Tuple[str, List[Dict[str, str]]]:
        """输入脱敏：将用户输入中的SMILES替换为Token
        
        Args:
            user_input: 用户原始输入
            
        Returns:
            Tuple[str, List[Dict]]: (脱敏后的文本, 检测到的SMILES列表)
        """
        if not user_input or not isinstance(user_input, str):
            return user_input, []
        
        # ⭐ 优化：如果输入全是非ASCII字符，直接跳过（避免中文等导致的死循环）
        if not any(c.isascii() for c in user_input):
            if self.debug:
                print("[DEBUG] 输入不包含ASCII字符，跳过SMILES检测")
            return user_input, []
        
        # ⭐ 异常保护：提取候选时捕获异常
        try:
            # 提取所有可能的SMILES候选
            candidates = self._extract_candidates_by_scan(user_input)
        except Exception as e:
            if self.debug:
                print(f"[DEBUG] 提取SMILES候选时出错: {e}")
            return user_input, []
        
        if not candidates:
            return user_input, []
        
        # 验证和Token化
        detected_smiles = []
        replacements = []  # (原始SMILES, Token, 起始位置, 结束位置)
        
        for candidate, start_pos, end_pos in candidates:
            # 快速过滤明显不是SMILES的字符串
            if not self._quick_filter(candidate):
                continue
            
            # ⭐ 异常保护：验证SMILES时捕获异常
            try:
                # 使用RDKit验证并标准化
                success, canonical, error = self._canonicalize_cached(candidate)
            except Exception as e:
                if self.debug:
                    print(f"[DEBUG] 验证SMILES '{candidate}' 时出错: {e}")
                continue
            
            if success and canonical:
                # 生成或获取Token
                token = self._generate_token(candidate, canonical)
                
                replacements.append((candidate, token, start_pos, end_pos))
                detected_smiles.append({
                    'original': candidate,
                    'canonical': canonical,
                    'token': token
                })
                
                if self.debug:
                    print(f"[DEBUG] 检测到SMILES: {candidate} → {token}")
        
        # 替换（从后往前替换，避免位置偏移）
        masked_input = user_input
        for original, token, start_pos, end_pos in reversed(replacements):
            masked_input = masked_input[:start_pos] + token + masked_input[end_pos:]
        
        return masked_input, detected_smiles
    
    def unmask_for_tools(self, tool_params: Dict[str, Any]) -> Dict[str, Any]:
        """Token还原：将工具参数中的Token还原为真实SMILES
        
        Args:
            tool_params: 工具函数参数字典
            
        Returns:
            Dict[str, Any]: 还原后的参数字典
        """
        if not tool_params:
            return tool_params
        
        return self._unmask_recursive(tool_params)
    
    def _unmask_recursive(self, obj: Any) -> Any:
        """递归还原Token
        
        Args:
            obj: 任意对象（dict, list, str等）
            
        Returns:
            Any: 还原后的对象
        """
        if isinstance(obj, dict):
            result = {}
            for key, value in obj.items():
                result[key] = self._unmask_recursive(value)
            return result
        
        elif isinstance(obj, list):
            return [self._unmask_recursive(item) for item in obj]
        
        elif isinstance(obj, str):
            # 检查是否是Token
            if obj.startswith("SMILES_") and len(obj) == 15:  # SMILES_ + 8位哈希
                token_data = self.token_to_data.get(obj)
                if token_data:
                    # 返回完整的SMILES数据（包含original和canonical）
                    return {
                        'original': token_data['original'],
                        'canonical': token_data['canonical']
                    }
                else:
                    # 🆕 Token失效：明确记录日志并返回错误标记
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(f"[SMILES_PROTECTOR] ❌ Token失效或不存在: {obj}")
                    logger.error(f"[SMILES_PROTECTOR] 可能原因: 1) Token已被删除 2) 数据库损坏 3) Token格式错误")
                    # 返回特殊标记，让下游识别这是Token失效
                    return f"__INVALID_TOKEN__:{obj}"
            return obj
        
        else:
            return obj
    
    def mask_output(self, content: str) -> str:
        """输出脱敏：将输出中的SMILES替换为Token（可选）
        
        注意：本方案中主要通过字段过滤实现，此函数作为补充
        
        Args:
            content: 工具输出内容
            
        Returns:
            str: 脱敏后的内容
        """
        if not content or not isinstance(content, str):
            return content
        
        # 遍历所有已知的canonical SMILES，替换为Token
        masked_content = content
        for canonical, token in self.canonical_to_token.items():
            if canonical in masked_content:
                masked_content = masked_content.replace(canonical, token)
        
        return masked_content
    
    def _extract_candidates_by_scan(self, text: str) -> List[Tuple[str, int, int]]:
        """通过字符扫描提取SMILES候选
        
        Args:
            text: 输入文本
            
        Returns:
            List[Tuple[str, int, int]]: [(候选SMILES, 起始位置, 结束位置), ...]
        """
        candidates = []
        i = 0
        
        while i < len(text):
            char = text[i]
            
            # ⭐ 修复：SMILES必须以ASCII字母或方括号开头（排除中文等Unicode字符）
            if (char.isascii() and char.isalpha()) or char == '[':
                # 扫描连续的SMILES字符
                start = i
                while i < len(text) and text[i] in self.SMILES_VALID_CHARS:
                    i += 1
                
                candidate = text[start:i]
                if len(candidate) >= 2:  # SMILES至少2个字符
                    candidates.append((candidate, start, i))
            else:
                i += 1
        
        return candidates
    
    def _quick_filter(self, candidate: str) -> bool:
        """快速过滤明显不是SMILES的字符串
        
        Args:
            candidate: 候选字符串
            
        Returns:
            bool: True表示可能是SMILES，需要进一步验证
        """
        # 长度检查
        if len(candidate) < 2 or len(candidate) > 500:
            return False
        
        # ⭐ 修复：必须以ASCII字母或方括号开头
        if not ((candidate[0].isascii() and candidate[0].isalpha()) or candidate[0] == '['):
            return False
        
        # 不能是纯数字
        if candidate.isdigit():
            return False
        
        # ⭐ 优化：至少包含一个字母（排除纯符号）
        if not any(c.isalpha() for c in candidate):
            return False
        
        # 常见的非SMILES关键词（中文、常见英文词）
        non_smiles_keywords = {
            '申请', '报价', '金额', '成单', '未成单', '时间', '日期',
            'insert', 'query', 'update', 'delete', 'table', 'data',
            'true', 'false', 'null', 'none', 'select', 'from', 'where'
        }
        if candidate.lower() in non_smiles_keywords:
            return False
        
        return True
    
    def _canonicalize_cached(self, smiles: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """标准化SMILES（带缓存）
        
        Args:
            smiles: 原始SMILES字符串
            
        Returns:
            Tuple[bool, Optional[str], Optional[str]]: (是否成功, canonical_smiles, 错误信息)
        """
        # 检查缓存
        if smiles in self._validation_cache:
            return self._validation_cache[smiles]
        
        # ⭐ 安全检查：空字符串或过长
        if not smiles or len(smiles) > 1000:
            error_msg = "SMILES为空或过长"
            self._validation_cache[smiles] = (False, None, error_msg)
            return False, None, error_msg
        
        # 调用smiles_utils进行标准化
        try:
            from xcs_genius.core.smiles_utils import canonicalize_smiles
            canonical, error = canonicalize_smiles(smiles)
            success = (canonical is not None)
            
            # 缓存结果
            self._validation_cache[smiles] = (success, canonical, error)
            
            return success, canonical, error
        except Exception as e:
            error_msg = f"标准化失败: {str(e)}"
            self._validation_cache[smiles] = (False, None, error_msg)
            return False, None, error_msg
    
    def _generate_token(self, original: str, canonical: str) -> str:
        """生成Token（基于canonical SMILES，支持持久化）
        
        Args:
            original: 原始SMILES
            canonical: 标准化SMILES
            
        Returns:
            str: Token字符串，格式为 SMILES_<8位哈希>
        """
        # 🆕 步骤1：检查持久化存储中是否已存在
        if self.token_store:
            store_key = f"canonical:{canonical}"
            cached_data = self.token_store.get(store_key)
            if cached_data and 'token' in cached_data:
                existing_token = cached_data['token']
                logger.debug(f"[TOKEN] 从持久化存储获取: {canonical[:10]}... → {existing_token}")
                
                # 同步到内存映射表
                self.canonical_to_token[canonical] = existing_token
                self.token_to_data[existing_token] = {
                    'original': original,
                    'canonical': canonical
                }
                if original not in self.original_to_token:
                    self.original_to_token[original] = existing_token
                
                return existing_token
        
        # 步骤2：检查内存中是否已存在
        if canonical in self.canonical_to_token:
            existing_token = self.canonical_to_token[canonical]
            
            # 更新original到Token的映射
            if original not in self.original_to_token:
                self.original_to_token[original] = existing_token
            
            return existing_token
        
        # 步骤3：生成新Token（基于canonical SMILES的哈希）
        hash_obj = hashlib.md5(canonical.encode('utf-8'))
        hash_hex = hash_obj.hexdigest()[:8]
        token = f"SMILES_{hash_hex}"
        
        # 步骤4：更新内存映射表
        self.token_to_data[token] = {
            'original': original,
            'canonical': canonical
        }
        self.canonical_to_token[canonical] = token
        self.original_to_token[original] = token
        
        # 🆕 步骤5：持久化到存储
        if self.token_store:
            try:
                # 存储 canonical → token 映射
                self.token_store.set(
                    f"canonical:{canonical}",
                    {'token': token, 'original': original, 'canonical': canonical},
                    ttl=None  # 永不过期
                )
                
                # 存储 token → data 映射
                self.token_store.set(
                    f"token:{token}",
                    {'original': original, 'canonical': canonical},
                    ttl=None
                )
                
                logger.debug(f"[TOKEN] 已持久化: {token} ← {canonical[:10]}...")
            except Exception as e:
                logger.error(f"[TOKEN] 持久化失败: {e}")
        
        if self.debug:
            print(f"[DEBUG] 生成Token: {original} → {canonical} → {token}")
        
        return token
    
    def get_stats(self) -> Dict[str, int]:
        """获取保护器统计信息
        
        Returns:
            Dict[str, int]: 统计信息
        """
        return {
            'total_tokens': len(self.token_to_data),
            'unique_canonical': len(self.canonical_to_token),
            'unique_original': len(self.original_to_token),
            'cache_size': len(self._validation_cache)
        }
