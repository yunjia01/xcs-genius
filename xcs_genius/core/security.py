# -*- coding: utf-8 -*-
"""安全验证工具 - 输入验证和安全检查"""
import os
import re
from pathlib import Path
from typing import Optional


def validate_context_link(path: Optional[str]) -> Optional[str]:
    """验证context_link路径，防止路径遍历攻击
    
    安全检查：
    1. 拒绝相对路径（..）
    2. 必须是绝对路径
    3. 规范化路径
    4. 可选：检查路径是否在允许的目录范围内
    
    Args:
        path: 用户提供的路径
        
    Returns:
        规范化后的安全路径
        
    Raises:
        ValueError: 路径不安全
    """
    if not path:
        return None
    
    # 规范化路径（解析.和..）
    try:
        normalized = os.path.normpath(path)
    except Exception as e:
        raise ValueError(f"路径格式错误: {e}")
    
    # 检查是否包含路径遍历
    if ".." in normalized:
        raise ValueError("非法路径：不允许包含'..'（路径遍历攻击）")
    
    # 检查是否为绝对路径
    if not os.path.isabs(normalized):
        raise ValueError("路径必须是绝对路径")
    
    # 可选：检查路径是否在允许的范围内
    # 例如：只允许/opt/nfs-share/下的路径
    # allowed_prefix = "/opt/nfs-share"
    # if not normalized.startswith(allowed_prefix):
    #     raise ValueError(f"路径必须在 {allowed_prefix} 目录下")
    
    return normalized


def validate_file_path(file_path: str, allowed_extensions: Optional[list] = None) -> str:
    """验证文件路径安全性
    
    Args:
        file_path: 文件路径
        allowed_extensions: 允许的文件扩展名列表（如['.pdf', '.png']）
        
    Returns:
        规范化后的文件路径
        
    Raises:
        ValueError: 文件路径不安全
    """
    # 基本路径验证
    normalized = validate_context_link(file_path)
    
    if allowed_extensions:
        # 检查文件扩展名
        ext = Path(normalized).suffix.lower()
        if ext not in allowed_extensions:
            raise ValueError(f"不允许的文件类型: {ext}，允许的类型: {allowed_extensions}")
    
    return normalized


def sanitize_table_name(table: str) -> str:
    """清理和验证表名
    
    Args:
        table: 表名
        
    Returns:
        清理后的表名
        
    Raises:
        ValueError: 表名不合法
    """
    # 白名单验证
    ALLOWED_TABLES = ["quotation_records"]
    
    if table not in ALLOWED_TABLES:
        raise ValueError(f"非法表名: {table}，允许的表: {ALLOWED_TABLES}")
    
    # 额外检查：防止SQL注入
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', table):
        raise ValueError(f"表名格式错误: {table}")
    
    return table


def sanitize_field_name(field: str) -> str:
    """清理和验证字段名
    
    Args:
        field: 字段名
        
    Returns:
        清理后的字段名
        
    Raises:
        ValueError: 字段名不合法
    """
    # 检查字段名格式（只允许字母、数字、下划线）
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', field):
        raise ValueError(f"字段名格式错误: {field}")
    
    # 长度限制
    if len(field) > 64:
        raise ValueError(f"字段名过长: {field}")
    
    return field


def validate_smiles(smiles: str, max_length: int = 2000) -> str:
    """验证SMILES格式
    
    Args:
        smiles: SMILES字符串
        max_length: 最大长度
        
    Returns:
        清理后的SMILES
        
    Raises:
        ValueError: SMILES不合法
    """
    if not isinstance(smiles, str):
        raise ValueError("SMILES必须是字符串")
    
    smiles = smiles.strip()
    
    if not smiles:
        raise ValueError("SMILES不能为空")
    
    if len(smiles) > max_length:
        raise ValueError(f"SMILES长度超过限制（{max_length}字符）")
    
    # 基本字符检查（SMILES通常只包含特定字符）
    # 注意：这是一个简化的检查，完整的SMILES验证需要RDKit
    allowed_chars = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@()[]=#+-/\\.')
    invalid_chars = set(smiles) - allowed_chars
    if invalid_chars:
        raise ValueError(f"SMILES包含非法字符: {invalid_chars}")
    
    return smiles
