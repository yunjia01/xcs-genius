# -*- coding: utf-8 -*-
"""API请求和响应模型"""
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class Message(BaseModel):
    """消息模型"""
    role: str = Field(..., description="角色：user 或 agent")
    content: str = Field(..., description="消息内容")


class ChatMessagesCurveRequest(BaseModel):
    """Curve协议请求模型（对齐xcurve-agent）"""
    message_id: str = Field(..., description="唯一消息ID（前端生成）")
    messages: List[Message] = Field(..., description="对话历史（包含当前消息）")
    response_mode: str = Field(default="streaming", description="响应模式（仅支持streaming）")
    context_link: Optional[str] = Field(None, description="上下文路径（用于文件操作，如 /opt/nfs-share/project1）")
    model_provider: Optional[str] = Field(None, description="模型提供商（暂未使用）")
    model_name: Optional[str] = Field(None, description="模型名称（暂未使用）")
    enable_studio_tracking: Optional[bool] = Field(True, description="启用Studio追踪")
    show_tool_use: Optional[bool] = Field(True, description="显示工具调用信息")
    metadata: Optional[Dict[str, Any]] = Field(None, description="元数据（用于表单提交等扩展功能）")
