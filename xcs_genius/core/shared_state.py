# -*- coding: utf-8 -*-
"""跨模块共享的 ContextVar 状态，避免 server ↔ tools 循环导入"""

from contextvars import ContextVar

current_session_preview_cache: ContextVar[dict] = ContextVar(
    'session_preview_cache', default={}
)
