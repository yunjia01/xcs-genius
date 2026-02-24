# -*- coding: utf-8 -*-
"""表单组件Pydantic模型（对齐VAST协议）"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Union
from enum import Enum


class FormFieldType(str, Enum):
    """表单字段类型枚举"""
    STRING = "String"
    NUMBER = "Number"
    BOOLEAN = "Boolean"
    SELECT = "Select"
    CHECKBOX = "Checkbox"
    TIME = "Time"
    TEXT = "Text"
    HTML = "Html"
    STRUCTURE = "Structure"


class ActionType(str, Enum):
    """表单提交动作类型"""
    CHAT = "chat"
    FORM = "form"


class ConditionOperator(str, Enum):
    """条件操作符"""
    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    LT = "lt"


class FieldCondition(BaseModel):
    """字段显示条件"""
    field: str = Field(description="依赖字段名")
    operator: ConditionOperator = Field(description="条件操作符")
    value: Any = Field(description="条件值")


class FormField(BaseModel):
    """表单字段定义"""
    field: str = Field(description="字段名")
    type: FormFieldType = Field(description="字段类型")
    label: str = Field(description="显示标签")
    value: Any = Field(default=None, description="默认值")
    required: bool = Field(default=False, description="是否必填")
    placeholder: Optional[str] = Field(default=None, description="占位符")
    options: Optional[List[Dict[str, str]]] = Field(default=None, description="下拉选项")
    booleanOptions: Optional[List[str]] = Field(default=None, description="布尔选项")
    regex: Optional[str] = Field(default=None, description="正则校验")
    regexErrorMessage: Optional[str] = Field(default=None, description="校验错误提示")
    condition: Optional[FieldCondition] = Field(default=None, description="显示条件")
    disabled: bool = Field(default=False, description="是否禁用")
    hint: Optional[str] = Field(default=None, description="提示信息")
    order: int = Field(default=0, description="排序")


class FormSchema(BaseModel):
    """表单结构定义"""
    fields: List[FormField] = Field(description="表单字段列表")


class FormAction(BaseModel):
    """表单提交动作"""
    type: ActionType = Field(description="提交动作类型")
    value: Union[str, 'FormComponent'] = Field(description="提交内容")


class FormComponent(BaseModel):
    """表单组件（完整定义）"""
    schema: FormSchema = Field(description="表单结构")
    action: FormAction = Field(description="提交动作")
    title: Optional[str] = Field(default=None, description="表单标题")


# 重建模型以解析前向引用
FormAction.model_rebuild()
