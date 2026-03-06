"""表单构建器模块 - 用于生成数据库操作相关的表单

此模块提供了统一的表单字段构建逻辑，支持：
- 多种字段类型（String/Number/Boolean/Select/Structure等）
- 智能字段类型推断
- 数据验证规则
- 用户体验优化（提示、占位符、默认值）

参考：XCurve-Agent项目的表单设计模式
"""

import logging
from typing import List, Dict, Any, Optional
from xcs_genius.schema_registry import TABLE_SCHEMAS

logger = logging.getLogger(__name__)


class QuotationFormBuilder:
    """报价记录表单构建器
    
    负责生成插入、更新等操作的表单字段配置。
    支持字段类型自动推断、数据验证、用户体验优化。
    """
    
    # 常用人员缓存（可以从数据库动态加载）
    _RECENT_USERS_CACHE = {
        "applicant": [],  # 申请人
        "quoter": []      # 报价人
    }
    
    @classmethod
    def build_insert_fields(
        cls,
        table: str,
        provided_data: Dict[str, Any],
        missing_fields: Dict[str, Dict]
    ) -> List[Dict[str, Any]]:
        """构建插入表单的字段列表
        
        Args:
            table: 表名
            provided_data: 用户已提供的数据
            missing_fields: 缺少的必填字段配置
            
        Returns:
            字段配置列表，可直接传递给 build_form_response()
        """
        fields = []
        
        # 1. 添加提示信息字段（只读文本）
        fields.append({
            "field": "_hint",
            "type": "Text",
            "label": "📝 信息提示",
            "value": f"检测到缺少 {len(missing_fields)} 个必填字段\n\n"
                     f"已提供的信息将自动填充，您只需补充缺失的字段即可。",
            "disabled": True,
            "required": False,
            "order": 0
        })
        
        # 2. 构建各个缺失字段
        order = 1
        for field_name, field_config in missing_fields.items():
            field_def = cls._build_field(
                field_name=field_name,
                field_config=field_config,
                provided_data=provided_data,
                order=order,
                table=table
            )
            fields.append(field_def)
            order += 1
        
        logger.info(f"[FORM_BUILDER] 构建了 {len(fields)} 个字段（含提示）")
        return fields
    
    # 全字段表单排除集合（仅系统字段）
    _EXCLUDED_FIELDS = {
        'id', 'canonical_smiles'
    }

    # 基础字段（表单初始始终可见，不加 condition）
    _BASE_FIELDS = {
        'smiles', 'requester', 'applicant', 'application_time',
        'quoter', 'quotation_amount', 'quotation_time', 'is_deal'
    }
    
    @classmethod
    def build_full_insert_fields(
        cls,
        table: str,
        provided_data: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """构建全字段插入表单（用于表单插入流程）
        
        遍历表结构中所有可见字段，生成完整表单。
        已知数据自动预填充，SMILES字段设为只读。
        
        Args:
            table: 表名
            provided_data: 已知数据（含标准化后的SMILES等）
            
        Returns:
            字段配置列表，可直接传递给 build_form_response()
        """
        schema = TABLE_SCHEMAS.get(table, {})
        fields_meta = schema.get("fields", {})
        
        fields = []
        order = 0
        
        for field_name, field_info in fields_meta.items():
            if field_name in cls._EXCLUDED_FIELDS:
                continue
            
            field_aliases = field_info.get("aliases", [])
            field_label = field_aliases[0] if field_aliases else field_name
            
            field_config = {
                "label": field_label,
                "required": field_info.get("required", False),
                "type": field_info.get("type", "TEXT"),
                "description": field_info.get("description", "")
            }
            
            field_def = cls._build_field(
                field_name=field_name,
                field_config=field_config,
                provided_data=provided_data,
                order=order,
                table=table
            )
            
            if field_name == "smiles":
                field_def["disabled"] = True
                field_def["hint"] = "该字段已通过校验，不可修改"
            
            # 条件显示：非基础字段根据 is_deal 值动态展开
            if field_name not in cls._BASE_FIELDS:
                if field_name == "loss_reason":
                    field_def["condition"] = {
                        "field": "is_deal",
                        "operator": "eq",
                        "value": 0
                    }
                else:
                    field_def["condition"] = {
                        "field": "is_deal",
                        "operator": "eq",
                        "value": 1
                    }
            
            fields.append(field_def)
            order += 1
        
        logger.info(f"[FORM_BUILDER] 构建全字段表单: {len(fields)} 个字段")
        return fields
    
    @classmethod
    def _build_field(
        cls,
        field_name: str,
        field_config: Dict,
        provided_data: Dict,
        order: int,
        table: str
    ) -> Dict[str, Any]:
        """构建单个字段配置
        
        根据字段名称和类型，智能选择最合适的表单控件类型
        """
        # 基础字段定义
        field_def = {
            "field": field_name,
            "label": field_config.get("label", field_name),
            "required": field_config.get("required", False),
            "order": order,
            "value": provided_data.get(field_name, "")
        }
        
        # 添加字段描述作为提示
        if "description" in field_config:
            field_def["hint"] = field_config["description"]
        
        # 根据字段名称和类型，选择合适的表单控件
        if field_name == "smiles":
            # SMILES字段 - 使用化学结构编辑器
            field_def.update({
                "type": "Structure",
                "placeholder": "输入SMILES字符串或绘制分子结构",
                "hint": "支持标准SMILES格式，例如：CCO（乙醇）",
                "regex": r"^[A-Za-z0-9\[\]()=#@+\-\\/\\%\.\s]+$",
                "regexErrorMessage": "请输入有效的SMILES格式"
            })
            
        elif field_name == "quotation_amount":
            # 报价金额 - 使用数字输入
            field_def.update({
                "type": "Number",
                "placeholder": "输入金额（大于0）",
                "hint": "金额必须大于0，支持小数点后2位",
                "regex": r"^\d+(\.\d{1,2})?$",
                "regexErrorMessage": "请输入有效金额（例如：8450.50）"
            })
            
        elif field_name == "is_deal":
            field_def.update({
                "type": "Select",
                "options": [
                    {"label": "未成单", "value": 0},
                    {"label": "已成单", "value": 1},
                ],
                "value": provided_data.get("is_deal") if provided_data.get("is_deal") is not None else None,
                "hint": "选择该报价是否已成功成单"
            })
            
        elif field_name in ["applicant", "quoter"]:
            # 申请人/报价人 - 文本输入 + hint 显示历史选项
            label = field_config.get('label', field_name)
            recent_users = cls._get_recent_users(field_name, table)
            
            field_def.update({
                "type": "String",
                "placeholder": f"输入{label}",
            })
            
            if recent_users:
                field_def["hint"] = f"常用: {', '.join(recent_users[:5])}"
                
        elif field_name == "requester":
            # 需求方/客户 - 文本输入
            field_def.update({
                "type": "String",
                "placeholder": "输入客户名称或编号",
                "hint": "例如：客户QJ-53"
            })
            
        elif field_name in ("quotation_files", "qc_files", "final_report_files", "other_files"):
            _ATTACHMENT_LABELS = {
                "quotation_files": "报价文件",
                "qc_files": "QC数据",
                "final_report_files": "Final Report",
                "other_files": "其他附件"
            }
            field_def.update({
                "type": "Attachment",
                "label": _ATTACHMENT_LABELS.get(field_name, field_name),
                "required": False,
                "placeholder": f"上传{_ATTACHMENT_LABELS.get(field_name, '文件')}",
                "hint": f"支持上传多个文件",
                "multiple": True,
                "value": provided_data.get(field_name, "")
            })

        elif field_name == "loss_reason":
            field_def.update({
                "type": "String",
                "placeholder": "如果未成单，请说明原因",
                "hint": "可选填写，帮助分析流失原因",
                "required": False,
                "condition": {
                    "field": "is_deal",
                    "operator": "eq",
                    "value": 0
                }
            })
            
        elif field_name in ["application_time", "quotation_time", "project_start_time"]:
            field_def.update({
                "type": "String",
                "placeholder": "输入日期，如 2026-03-02",
                "hint": "格式：YYYY-MM-DD"
            })

        elif field_name == "synthesis_status":
            field_def.update({
                "type": "Select",
                "options": [
                    {"label": "未合成", "value": "未合成"},
                    {"label": "已完成", "value": "已完成"},
                ],
                "value": provided_data.get("synthesis_status") if provided_data.get("synthesis_status") is not None else "未合成",
                "hint": "选择当前分子的合成状态"
            })

        else:
            # 默认 - 文本输入
            field_def.update({
                "type": "String",
                "placeholder": f"输入{field_config.get('label', field_name)}"
            })
        
        return field_def
    
    @classmethod
    def _get_recent_users(cls, field_name: str, table: str) -> List[str]:
        """获取最近使用的用户名列表
        
        Args:
            field_name: 字段名（applicant或quoter）
            table: 表名
            
        Returns:
            用户名列表（去重排序）
        """
        # 检查缓存
        if cls._RECENT_USERS_CACHE.get(field_name):
            return cls._RECENT_USERS_CACHE[field_name]
        
        # 从数据库查询最近使用的用户
        try:
            from xcs_genius.core.tools import _db_manager
            
            conn = _db_manager.get_connection()
            cursor = conn.cursor()
            
            # 查询最近20条记录中的不重复用户
            cursor.execute(
                f"SELECT DISTINCT {field_name} FROM {table} "
                f"WHERE {field_name} IS NOT NULL AND {field_name} != '' "
                f"ORDER BY id DESC LIMIT 20"
            )
            
            users = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            # 更新缓存
            cls._RECENT_USERS_CACHE[field_name] = users[:10]  # 保留最多10个
            
            logger.info(f"[FORM_BUILDER] 从数据库加载了 {len(users)} 个{field_name}")
            return users
            
        except Exception as e:
            logger.warning(f"[FORM_BUILDER] 加载用户列表失败: {e}")
            return []
    
    @classmethod
    def clear_cache(cls):
        """清除用户缓存（在插入新记录后调用）"""
        cls._RECENT_USERS_CACHE = {
            "applicant": [],
            "quoter": []
        }
