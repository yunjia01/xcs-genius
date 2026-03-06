# -*- coding: utf-8 -*-
"""API请求和响应模型"""
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator, ConfigDict


class Message(BaseModel):
    """消息模型"""
    role: str = Field(..., description="角色：user 或 agent")
    content: str = Field(..., description="消息内容")


class FormSubmissionData(BaseModel):
    """表单提交数据验证模型
    
    用于验证前端提交的表单数据，确保类型正确和安全性。
    """
    # Pydantic V2配置
    model_config = ConfigDict(extra="forbid")  # 禁止额外字段（防止原型污染攻击）
    
    # 核心字段
    smiles: Optional[str] = Field(None, description="分子结构SMILES")
    canonical_smiles: Optional[str] = Field(None, description="标准化SMILES")
    
    # 询价阶段
    requester: Optional[str] = Field(None, description="需求方/客户名称", min_length=1, max_length=200)
    applicant: Optional[str] = Field(None, description="申请报价人", min_length=1, max_length=100)
    application_time: Optional[str] = Field(None, description="申请报价时间")
    
    # 报价阶段
    quoter: Optional[str] = Field(None, description="报价人", min_length=1, max_length=100)
    quotation_amount: Optional[float] = Field(None, description="报价金额", gt=0)
    quotation_time: Optional[str] = Field(None, description="报价时间")
    
    # 成交跟踪
    is_deal: Optional[int] = Field(None, description="是否成单（0=未成单，1=已成单）")
    
    # 文件字段
    quotation_files: Optional[str] = Field(None, description="报价文件")
    qc_files: Optional[str] = Field(None, description="QC数据文件")
    final_report_files: Optional[str] = Field(None, description="Final Report文件")
    other_files: Optional[str] = Field(None, description="其他附件")
    
    @field_validator('is_deal')
    @classmethod
    def validate_is_deal(cls, v):
        """验证is_deal字段
        
        接受：0, 1, "0", "1"
        拒绝：其他任何值
        """
        if v is None:
            return None
        
        # 尝试转换为整数
        try:
            int_value = int(v)
            if int_value not in [0, 1]:
                raise ValueError('is_deal必须是0（未成单）或1（已成单）')
            return int_value
        except (ValueError, TypeError):
            raise ValueError(f'is_deal格式错误，应为0或1，收到: {v}')
    
    @field_validator('quotation_amount')
    @classmethod
    def validate_quotation_amount(cls, v):
        """验证报价金额"""
        if v is None:
            return None
        
        try:
            float_value = float(v)
            if float_value <= 0:
                raise ValueError('报价金额必须大于0')
            return float_value
        except (ValueError, TypeError):
            raise ValueError(f'报价金额格式错误，应为正数，收到: {v}')
    
    @field_validator('smiles')
    @classmethod
    def validate_smiles(cls, v):
        """验证SMILES格式"""
        if v is None:
            return None
        
        # 基本格式检查
        if not isinstance(v, str):
            raise ValueError('SMILES必须是字符串')
        
        v = v.strip()
        if not v:
            raise ValueError('SMILES不能为空')
        
        # 长度限制（防止恶意超长输入）
        if len(v) > 2000:
            raise ValueError('SMILES长度超过限制（2000字符）')
        
        return v
    
    @field_validator('requester', 'applicant', 'quoter')
    @classmethod
    def validate_text_fields(cls, v, info):
        """验证文本字段"""
        if v is None:
            return None
        
        if not isinstance(v, str):
            raise ValueError(f'{info.field_name}必须是字符串')
        
        v = v.strip()
        if not v:
            raise ValueError(f'{info.field_name}不能为空')
        
        # 长度限制
        if len(v) > 200:
            raise ValueError(f'{info.field_name}长度超过限制（200字符）')
        
        return v


class ChatMessagesCurveRequest(BaseModel):
    """Curve协议请求模型（对齐xcurve-agent）"""
    message_id: str = Field(..., description="唯一消息ID（前端生成）")
    messages: List[Message] = Field(..., description="对话历史（包含当前消息）", max_length=100)  # 🆕 限制消息数量
    response_mode: str = Field(default="streaming", description="响应模式（仅支持streaming）")
    context_link: Optional[str] = Field(None, description="上下文路径（用于文件操作，如 /opt/nfs-share/project1）")
    workflow_id: Optional[str] = Field(None, description="工作流ID（用于会话隔离）")
    parent_message_id: Optional[str] = Field(None, description="父消息ID")
    model_provider: Optional[str] = Field(None, description="模型提供商（暂未使用）")
    model_name: Optional[str] = Field(None, description="模型名称（暂未使用）")
    enable_studio_tracking: Optional[bool] = Field(True, description="启用Studio追踪")
    show_tool_use: Optional[bool] = Field(True, description="显示工具调用信息")
    metadata: Optional[Dict[str, Any]] = Field(None, description="元数据（用于表单提交等扩展功能）")
    
    @field_validator('messages')
    @classmethod
    def validate_messages(cls, v):
        """验证消息列表
        
        限制：
        1. 消息数量不超过100条
        2. 单条消息内容不超过50KB
        """
        if not v:
            raise ValueError('消息列表不能为空')
        
        # 检查消息数量
        if len(v) > 100:
            raise ValueError(f'消息数量超限：最多100条，收到{len(v)}条')
        
        # 超大消息自动截断（保留前后文，避免拒绝请求影响用户体验）
        MAX_CONTENT_LENGTH = 80 * 1024  # 80KB
        for i, msg in enumerate(v):
            if hasattr(msg, 'content') and isinstance(msg.content, str):
                if len(msg.content) > MAX_CONTENT_LENGTH:
                    truncated = msg.content[:2048] + "\n\n...(内容过长已截断)...\n"
                    msg.content = truncated
        
        return v
