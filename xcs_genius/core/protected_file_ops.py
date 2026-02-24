# -*- coding: utf-8 -*-
"""文件操作工具的保护层包装 - 自动注入context_path

这个模块为file_operations.py的工具函数提供包装，
自动从Agent实例获取context_path，简化LLM的调用。

架构：
LLM → protected_file_ops (自动注入context_path) → file_operations.py
"""

from typing import Optional
from agentscope.tool import ToolResponse
import logging

logger = logging.getLogger(__name__)

# 全局Agent引用（由quotation_agent设置）
_agent = None


def set_agent(agent):
    """设置全局Agent实例
    
    Args:
        agent: QuotationAgent实例
    """
    global _agent
    _agent = agent


def list_files(pattern: str = "*") -> ToolResponse:
    """列出目录中的文件（自动使用context_path）
    
    Args:
        pattern: 通配符模式，用于过滤文件（默认: "*" 表示所有文件）
                示例: "*.csv", "*.xlsx", "*.cdxml"
        
    Returns:
        ToolResponse: 包含文件列表和大小的格式化字符串
        
    示例:
        >>> list_files("*.xlsx")
        "找到3个文件:\n1. quotations.xlsx (12.5 KB)..."
    """
    if not _agent or not hasattr(_agent, 'context_path') or not _agent.context_path:
        text = "❌ 错误：未设置context_link，无法列出文件\n\n💡 请在API请求中提供context_link参数"
        logger.warning(f"[LIST_FILES] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])
    
    # 调用原始工具，自动注入context_path
    from xcs_genius.core.file_operations import list_files as _list_files
    logger.info(f"[LIST_FILES] 自动使用context_path: {_agent.context_path}")
    return _list_files(context_path=_agent.context_path, pattern=pattern)


def read_file(filename: str, max_lines: Optional[int] = None) -> ToolResponse:
    """读取文件内容（自动使用context_path）
    
    Args:
        filename: 要读取的文件名（相对路径，如 "data/exp.csv"）
        max_lines: 最多读取的行数（用于大文件，可选）
        
    Returns:
        ToolResponse: 包含文件内容的格式化字符串
        
    示例:
        >>> read_file("experiment_data.csv", max_lines=10)
        "文件: experiment_data.csv\n类型: CSV\n\n内容:\n..."
    """
    if not _agent or not hasattr(_agent, 'context_path') or not _agent.context_path:
        text = "❌ 错误：未设置context_link，无法读取文件\n\n💡 请在API请求中提供context_link参数"
        logger.warning(f"[READ_FILE] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])
    
    # 调用原始工具，自动注入context_path
    from xcs_genius.core.file_operations import read_file as _read_file
    logger.info(f"[READ_FILE] 自动使用context_path: {_agent.context_path}, 文件: {filename}")
    return _read_file(context_path=_agent.context_path, filename=filename, max_lines=max_lines)


def search_files(search_term: str, file_pattern: str = "*") -> ToolResponse:
    """在文件中搜索关键词（自动使用context_path）
    
    Args:
        search_term: 要搜索的关键词（不区分大小写）
        file_pattern: 通配符模式，用于过滤文件（默认: "*"）
        
    Returns:
        ToolResponse: 包含匹配文件和出现次数的格式化字符串
        
    示例:
        >>> search_files("catalyst", "*.txt")
        "在2个文件中找到 'catalyst':\n1. notes.txt (3次)..."
    """
    if not _agent or not hasattr(_agent, 'context_path') or not _agent.context_path:
        text = "❌ 错误：未设置context_link，无法搜索文件\n\n💡 请在API请求中提供context_link参数"
        logger.warning(f"[SEARCH_FILES] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])
    
    # 调用原始工具，自动注入context_path
    from xcs_genius.core.file_operations import search_files as _search_files
    logger.info(f"[SEARCH_FILES] 自动使用context_path: {_agent.context_path}, 关键词: {search_term}")
    return _search_files(context_path=_agent.context_path, search_term=search_term, file_pattern=file_pattern)
