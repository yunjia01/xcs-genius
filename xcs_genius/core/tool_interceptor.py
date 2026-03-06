# -*- coding: utf-8 -*-
"""工具调用拦截器 - 系统级参数注入

功能：
1. 拦截insert_record调用，自动注入表单数据
2. 强制执行表单提交的系统级保障
3. 不依赖LLM理解Prompt指令

设计原则：
- LLM辅助判断（可能出错）+ 系统强制保障（不会出错）
- 双重保障：既通过Prompt指导LLM，又在代码层面强制执行

注意：由于会话锁是异步的，拦截器需要在同步上下文中调用，
因此我们在set_current_session时预先检查并缓存状态。
"""
import logging
from typing import Dict, Any, Optional
import asyncio

logger = logging.getLogger(__name__)

# 全局会话引用（由server.py在处理请求时设置）
_current_session = None
_has_pending_form = False  # 🔧 新增：缓存的表单状态
_cached_form_data = None  # 🔧 新增：缓存的表单数据


async def set_current_session(session):
    """设置当前会话（在处理请求时调用）
    
    Args:
        session: AgentSession实例
    """
    global _current_session, _has_pending_form, _cached_form_data
    _current_session = session
    
    # 🔧 修复：预先检查并缓存表单状态（因为后续是同步调用）
    if session:
        _has_pending_form = await session.has_pending_form()
        if _has_pending_form:
            _cached_form_data = session.pending_form_data
            logger.info(f"[INTERCEPTOR] 会话上下文已设置，检测到待处理表单")
    else:
        _has_pending_form = False
        _cached_form_data = None


def clear_current_session():
    """清除当前会话（请求结束时调用）"""
    global _current_session, _has_pending_form, _cached_form_data
    _current_session = None
    _has_pending_form = False
    _cached_form_data = None


def get_current_session():
    """获取当前会话
    
    Returns:
        AgentSession实例或None
    """
    return _current_session


def intercept_insert_record(params: Dict[str, Any]) -> Dict[str, Any]:
    """拦截insert_record调用，注入表单数据（系统级保障）
    
    工作原理：
    1. 检查缓存的表单状态
    2. 如果有，自动注入到params["data"]中
    3. 强制设置confirm_duplicate=True（表单提交=用户确认）
    4. 标记需要清空表单状态（在后续流程中清空）
    
    这样即使LLM忽略[FORM_SUBMISSION_CONTEXT]标记，系统也会强制执行。
    
    Args:
        params: 工具调用参数（dict）
        
    Returns:
        Dict[str, Any]: 修正后的参数
    """
    global _has_pending_form, _cached_form_data
    
    # 🔧 修复：使用缓存的状态而非同步调用
    if _has_pending_form and _cached_form_data:
        form_data = _cached_form_data
        
        logger.info(f"[INTERCEPTOR] 🔒 系统级保障触发：检测到待处理表单数据")
        
        # 合并表单数据到params
        if "data" in params and params["data"]:
            # LLM提供了部分数据，合并（表单数据优先）
            original_data = params["data"]
            params["data"] = {**original_data, **form_data}
            logger.info(f"[INTERCEPTOR] ✅ 合并LLM数据和表单数据（表单优先）")
        else:
            # LLM未提供data参数（错误调用），直接使用表单数据
            params["data"] = form_data
            logger.info(f"[INTERCEPTOR] ✅ LLM未提供data，使用表单数据")
        
        params["confirm_duplicate"] = True
        logger.info(f"[INTERCEPTOR] ✅ 强制设置confirm_duplicate=True")
        
        _has_pending_form = False
        _cached_form_data = None
        logger.info(f"[INTERCEPTOR] 🎯 系统级保障完成：表单数据已注入并消费，字段数={len(params['data'])}")
    
    return params
