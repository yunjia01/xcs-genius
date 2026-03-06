# -*- coding: utf-8 -*-
"""XCurve组件响应构建器（对齐VAST协议）"""
import json
from typing import List, Dict, Any, Optional
from agentscope.tool import ToolResponse
from agentscope.message import TextBlock


def embed_component_in_markdown(component_type: str, data: Dict[str, Any]) -> str:
    """将XCurve组件嵌入Markdown（对齐XCurve协议SDK格式）
    
    Args:
        component_type: 组件类型（如 "form", "smiles", "file_link"）
        data: 组件数据（字典）
    
    Returns:
        Markdown格式的组件字符串
    
    Example:
        >>> embed_component_in_markdown("form", {"schema": {...}})
        '\\n\\n```data {"data_type": "form", "content": {"schema": {...}}}```\\n\\n'
    """
    component_block = {
        "data_type": component_type,
        "content": data
    }
    json_str = json.dumps(component_block, ensure_ascii=False)
    return f"\n\n```data {json_str}```\n\n"


def build_form_response(
    fields: List[Dict[str, Any]],
    action_type: str = "chat",
    action_value: str = "",
    title: Optional[str] = None,
    description: Optional[str] = None,
    prefix_text: Optional[str] = None
) -> ToolResponse:
    """构建表单响应（返回ToolResponse）
    
    Args:
        fields: 表单字段列表（字典列表）
        action_type: 提交动作类型（"chat" 或 "form"）
        action_value: 提交后的值（字符串模板，如 "插入数据：{field1}, {field2}"）
        title: 表单标题（可选）
        description: 描述文本（显示在表单上方）
        prefix_text: 前缀文本（显示在最上方）
    
    Returns:
        ToolResponse对象，包含XCurve表单组件
    
    Example:
        >>> build_form_response(
        ...     fields=[
        ...         {"field": "name", "type": "String", "label": "姓名", "required": True},
        ...         {"field": "age", "type": "Number", "label": "年龄"}
        ...     ],
        ...     action_type="chat",
        ...     action_value="提交：name={name}, age={age}",
        ...     title="用户信息"
        ... )
    """
    # 构建表单数据结构
    form_data = {
        "schema": {"fields": fields},
        "action": {"type": action_type, "value": action_value}
    }
    if title:
        form_data["title"] = title
    
    # 生成Markdown输出
    output_parts = []
    if prefix_text:
        output_parts.append(prefix_text)
    if description:
        output_parts.append(description)
    
    # 嵌入表单组件
    form_markdown = embed_component_in_markdown("form", form_data)
    output_parts.append(form_markdown)
    
    result_text = "\n\n".join(output_parts)
    
    return ToolResponse(
        content=[TextBlock(type="text", text=result_text)]
    )
