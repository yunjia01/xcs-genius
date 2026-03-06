# -*- coding: utf-8 -*-
"""操作日志审计模块 - 记录表单提交和关键操作"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional
from enum import Enum

logger = logging.getLogger(__name__)


class AuditEventType(str, Enum):
    """审计事件类型"""
    FORM_GENERATED = "form_generated"          # 表单生成
    FORM_SUBMITTED = "form_submitted"          # 表单提交
    FORM_VALIDATION_FAILED = "form_validation_failed"  # 验证失败
    RECORD_INSERTED = "record_inserted"        # 记录插入
    RECORD_UPDATED = "record_updated"          # 记录更新
    RECORD_DELETED = "record_deleted"          # 记录删除
    RECORD_QUERIED = "record_queried"          # 记录查询
    ERROR_OCCURRED = "error_occurred"          # 错误发生


class AuditLogger:
    """审计日志记录器
    
    功能：
    1. 记录表单提交历史（时间戳、用户、数据）
    2. 记录数据库操作（增删改查）
    3. 记录验证失败和错误
    4. 支持JSON格式导出
    """
    
    def __init__(self, log_dir: str = "logs/audit"):
        """初始化审计日志器
        
        Args:
            log_dir: 日志目录路径
        """
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # 日志文件按日期分割
        today = datetime.now().strftime("%Y%m%d")
        self.log_file = self.log_dir / f"audit_{today}.jsonl"
        
        logger.info(f"[AUDIT] 审计日志已初始化: {self.log_file}")
    
    def log_event(
        self,
        event_type: AuditEventType,
        session_id: Optional[str] = None,
        message_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """记录审计事件
        
        Args:
            event_type: 事件类型
            session_id: 会话ID（workflow_id）
            message_id: 消息ID
            data: 事件相关数据（如表单数据、查询条件）
            error: 错误信息（如果有）
            metadata: 额外元数据
        """
        try:
            audit_record = {
                "timestamp": datetime.now().isoformat(),
                "event_type": event_type.value,
                "session_id": session_id,
                "message_id": message_id,
                "data": self._sanitize_data(data) if data else None,
                "error": error,
                "metadata": metadata or {}
            }
            
            # 写入JSONL文件（每行一个JSON对象）
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(json.dumps(audit_record, ensure_ascii=False) + '\n')
            
            # 同时输出到标准日志（简化版）
            event_summary = f"[AUDIT] {event_type.value} | session={session_id} | message={message_id}"
            if error:
                logger.error(f"{event_summary} | error={error}")
            else:
                logger.info(event_summary)
        
        except Exception as e:
            logger.error(f"[AUDIT] 审计日志写入失败: {e}", exc_info=True)
    
    def _sanitize_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """清理敏感数据（如SMILES）
        
        Args:
            data: 原始数据
            
        Returns:
            清理后的数据
        """
        sanitized = {}
        for key, value in data.items():
            # SMILES字段只记录前10个字符
            if key.lower() in ['smiles', 'canonical_smiles']:
                if isinstance(value, str) and len(value) > 10:
                    sanitized[key] = value[:10] + "..." + f"[{len(value)} chars]"
                else:
                    sanitized[key] = value
            else:
                sanitized[key] = value
        
        return sanitized
    
    def log_form_generated(self, session_id: str, message_id: str, table: str, missing_fields: list):
        """记录表单生成事件"""
        self.log_event(
            event_type=AuditEventType.FORM_GENERATED,
            session_id=session_id,
            message_id=message_id,
            metadata={
                "table": table,
                "missing_fields": missing_fields,
                "field_count": len(missing_fields)
            }
        )
    
    def log_form_submitted(self, session_id: str, message_id: str, form_data: Dict[str, Any], submission_count: int):
        """记录表单提交事件"""
        self.log_event(
            event_type=AuditEventType.FORM_SUBMITTED,
            session_id=session_id,
            message_id=message_id,
            data=form_data,
            metadata={
                "submission_count": submission_count,
                "field_count": len(form_data)
            }
        )
    
    def log_form_validation_failed(self, session_id: str, message_id: str, errors: list):
        """记录表单验证失败事件"""
        self.log_event(
            event_type=AuditEventType.FORM_VALIDATION_FAILED,
            session_id=session_id,
            message_id=message_id,
            error=json.dumps(errors, ensure_ascii=False),
            metadata={"error_count": len(errors)}
        )
    
    def log_record_inserted(self, session_id: str, message_id: str, table: str, record_id: str, data: Dict[str, Any]):
        """记录记录插入事件"""
        self.log_event(
            event_type=AuditEventType.RECORD_INSERTED,
            session_id=session_id,
            message_id=message_id,
            data=data,
            metadata={
                "table": table,
                "record_id": record_id
            }
        )
    
    def log_record_queried(self, session_id: str, message_id: str, table: str, conditions: Dict[str, Any], result_count: int):
        """记录查询事件"""
        self.log_event(
            event_type=AuditEventType.RECORD_QUERIED,
            session_id=session_id,
            message_id=message_id,
            data=conditions,
            metadata={
                "table": table,
                "result_count": result_count
            }
        )
    
    def log_error(self, session_id: str, message_id: str, error: str, context: Optional[Dict[str, Any]] = None):
        """记录错误事件"""
        self.log_event(
            event_type=AuditEventType.ERROR_OCCURRED,
            session_id=session_id,
            message_id=message_id,
            error=error,
            metadata=context or {}
        )


# 全局审计日志器实例
_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    """获取全局审计日志器实例（单例模式）"""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger
