# -*- coding: utf-8 -*-
"""数据库操作工具 - Dict传参通用版

优化说明：
1. 使用Dict传参，支持动态字段扩展
2. 集成Schema Registry，支持字段别名和默认值
3. 支持Excel批量导入
4. 通用查询条件，支持操作符
5. 生产级别：备份、事务、日志
"""
import sqlite3
import os
import logging
import shutil
from datetime import datetime
from typing import Optional, Dict, Any, List
from agentscope.tool import ToolResponse
from agentscope.message import TextBlock

# 配置日志系统
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('database_operations.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ==================== 文件字段配置 ====================
# 所有需要特殊处理的文件字段（追加模式、归档、链接生成）
FILE_FIELDS = ["quotation_files", "qc_files", "final_report_files", "other_files"]

# 文件字段的显示名称映射
FILE_FIELD_LABELS = {
    "quotation_files": "报价文件",
    "qc_files": "QC数据",
    "final_report_files": "Final Report",
    "other_files": "其他附件"
}
# ===================================================

# ==================== 文件操作辅助函数 ====================
def _find_file_in_nfs(filename: str, record_id: str = None) -> Optional[str]:
    """在NFS挂载目录中查找文件的真实路径
    
    查找顺序：
    1. 全局永久目录: /opt/nfs-share/attachments/{record_id}/{filename}
    2. 会话临时目录（如果有context_path）
    3. VAST标准路径（向后兼容）
    
    Args:
        filename: 文件名（可能包含UUID后缀，如 test_uuid.jpg）
        record_id: 记录ID（可选）
    
    Returns:
        str: 文件的完整路径，如果未找到返回None
    """
    import os
    from pathlib import Path
    
    # 智能生成glob模式以匹配带UUID后缀的文件
    # 例如: 
    #   报价4.pdf -> 报价4*.pdf (匹配 报价4_xxx.pdf)
    #   test.cdxml -> test*.cdxml (匹配 test_xxx.cdxml)
    parts = filename.rsplit('.', 1)  # 分离扩展名
    if len(parts) == 2:
        base = parts[0]  # 报价4 或 test
        ext = parts[1]   # pdf 或 cdxml
        
        # 如果base中已有下划线，可能需要更智能的处理
        if '_' in base:
            name_parts = base.split('_')
            # 检查最后一部分是否像UUID
            last_part = name_parts[-1]
            if len(last_part) >= 8 and any(c.isdigit() for c in last_part) and any(c.isalpha() for c in last_part):
                # 已经带UUID后缀，去除UUID生成模式
                clean_base = '_'.join(name_parts[:-1])
                glob_pattern = f"{clean_base}*.{ext}"
            else:
                # 不是UUID，使用原文件名匹配
                glob_pattern = f"{base}*.{ext}"
        else:
            # 无下划线，生成通配符模式
            glob_pattern = f"{base}*.{ext}"
    else:
        # 没有扩展名
        glob_pattern = f"{filename}*"
    
    # 1. 优先检查全局永久目录（如果有record_id）
    if record_id:
        global_dir = Path(f"/opt/nfs-share/attachments/{record_id}")
        if global_dir.exists():
            # 精确匹配
            exact_file = global_dir / filename
            if exact_file.exists():
                return str(exact_file)
            
            # 模糊匹配（带UUID后缀的文件）
            import glob as glob_module
            matches = list(global_dir.glob(glob_pattern))
            if matches:
                return str(matches[0])
    
    # 2. 检查会话临时目录（从Agent获取context_path）
    try:
        from xcs_genius.core.protected_tools import _agent
        if _agent and hasattr(_agent, 'context_path'):
            context_path = _agent.context_path
            if context_path:
                # 检查 projects 子目录
                session_dir = Path(context_path) / "projects"
                if session_dir.exists():
                    import glob as glob_module
                    # 递归搜索所有子目录
                    matches = list(session_dir.rglob(glob_pattern))
                    if matches:
                        return str(matches[0])
    except:
        pass
    
    # 3. VAST标准路径（向后兼容）
    vast_paths = [
        Path("/opt/nfs-share/images/attachments") / filename,
        Path("/data/images/attachments") / filename
    ]
    for path in vast_paths:
        if path.exists():
            return str(path)
    
    # 未找到
    logger.warning(f"[FILE] 文件未找到: {filename} (record_id={record_id})")
    return None


def _archive_attachments(files: List[str], record_id: str, field_name: str):
    """将临时目录的文件归档到全局永久目录
    
    归档路径: /opt/nfs-share/attachments/{record_id}/{filename}
    
    Args:
        files: 文件路径列表（可能是完整路径或纯文件名）
        record_id: 记录ID
        field_name: 字段名（用于日志）
    """
    import os
    import shutil
    from pathlib import Path
    
    if not files:
        return
    
    # 创建全局永久目录
    global_dir = Path(f"/opt/nfs-share/attachments/{record_id}")
    global_dir.mkdir(parents=True, exist_ok=True)
    
    for file_input in files:
        try:
            # 智能判断：是完整路径还是纯文件名
            file_path = Path(file_input)
            
            if file_path.is_absolute():
                # 路径是绝对路径
                if file_path.exists():
                    # 情况1：完整路径且文件存在 ✅
                    source_path = file_path
                    original_filename = file_path.name  # 报价4_xxx.pdf
                else:
                    # 情况2：完整路径但文件不存在 ⚠️
                    # 🔧 关键修复：提取纯文件名，然后在NFS中查找
                    original_filename = file_path.name  # ← 修复点：从路径中提取文件名
                    logger.debug(f"[ARCHIVE] 路径不存在，尝试通过文件名查找: {original_filename}")
                    source_path = _find_file_in_nfs(original_filename, record_id)
                    if not source_path:
                        logger.warning(f"[ARCHIVE] ⚠️ 源文件未找到: {original_filename}")
                        continue
                    source_path = Path(source_path)
            else:
                # 情况3：纯文件名（不是绝对路径）✅
                original_filename = str(file_input)
                source_path = _find_file_in_nfs(original_filename, record_id)
                if not source_path:
                    logger.warning(f"[ARCHIVE] ⚠️ 源文件未找到: {original_filename}")
                    continue
                source_path = Path(source_path)
            
            # 🆕 去除UUID后缀，生成用户友好的文件名
            import re
            clean_filename = original_filename
            uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
            match = re.search(uuid_pattern, original_filename)
            if match:
                base = original_filename[:match.start()]  # 报价4
                ext = match.group(1)  # .pdf
                clean_filename = base + ext  # 报价4.pdf
            
            # 目标路径（使用去除UUID后的文件名）
            dest_path = global_dir / clean_filename
            
            # 如果目标文件已存在且内容相同，跳过
            if dest_path.exists():
                import filecmp
                if filecmp.cmp(source_path, dest_path, shallow=False):
                    logger.info(f"[ARCHIVE] ⏭️ 文件已存在且相同: {clean_filename}")
                    continue
            
            # 复制文件
            shutil.copy2(source_path, dest_path)
            logger.info(f"[ARCHIVE] ✅ 文件已归档: {original_filename} -> {clean_filename} ({dest_path})")
            
        except Exception as e:
            logger.error(f"[ARCHIVE] ❌ 归档失败 ({original_filename}): {e}")
            # 不抛出异常，继续处理下一个文件
# =======================================================


# 导入Schema Registry
from xcs_genius.schema_registry import (
    get_schema,
    resolve_field_aliases,
    fill_defaults,
    validate_fields,
    get_schema_for_prompt,
    build_alias_map,
    get_all_tables
)

# 导入SMILES工具
from xcs_genius.core.smiles_utils import canonicalize_smiles

# 导入时间规范化工具
from xcs_genius.core.datetime_utils import normalize_datetime, validate_datetime_range

# ⭐ 表格显示优化：定义核心字段（精简输出，提升可读性）
# 核心字段：用于查询结果表格的默认显示字段（最重要的8个字段）
CORE_DISPLAY_FIELDS = [
    'id',                # 流水号（记录标识）
    'smiles',            # 分子结构（核心查询条件）
    'requester',         # 需求方/客户（业务关键）
    'applicant',         # 申请报价人（业务关键）
    'quoter',            # 报价人（业务关键）
    'quotation_amount',  # 报价金额（业务关键）
    'quotation_time',    # 报价时间（时间信息）
    'is_deal'            # 是否成单（业务结果）
]

# 扩展字段：通常为N/A，按需显示
EXTENDED_FIELDS = [
    'application_time', 'loss_reason', 'contract_number', 'project_name',
    'project_director', 'project_leader', 'project_start_time', 'compound_id',
    'synthesis_status', 'batch_id', 'delivery_amount'
]

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False


# ==================== 数据库连接管理 ====================

import queue
import threading

class DatabaseManager:
    """数据库连接管理器（支持连接池和WAL模式）"""
    
    def __init__(self, db_path: str = "text_data.db", pool_size: int = 5):
        self.db_path = db_path
        self.pool_size = pool_size
        self.connection_pool = queue.Queue(maxsize=pool_size)
        self._pool_lock = threading.Lock()
        self._init_database()
        self._init_connection_pool()
    
    def _create_connection(self):
        """创建优化配置的数据库连接"""
        conn = sqlite3.connect(
            self.db_path,
            timeout=30.0,  # 增加超时时间到30秒
            check_same_thread=False  # 允许多线程共享连接（配合锁使用）
        )
        # 启用WAL模式（Write-Ahead Logging）提升并发性能
        conn.execute("PRAGMA journal_mode=WAL")
        # 设置同步模式为NORMAL（平衡性能和安全性）
        conn.execute("PRAGMA synchronous=NORMAL")
        # 增加缓存大小（2MB）
        conn.execute("PRAGMA cache_size=-2000")
        return conn
    
    def _init_database(self):
        """初始化数据库表结构和索引"""
        conn = self._create_connection()
        cursor = conn.cursor()
        
        # 创建报价记录表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS quotation_records (
                id TEXT PRIMARY KEY,
                smiles TEXT NOT NULL,
                canonical_smiles TEXT,
                requester TEXT NOT NULL,
                applicant TEXT NOT NULL,
                application_time TEXT DEFAULT 'N/A',
                quoter TEXT NOT NULL,
                quotation_amount REAL NOT NULL,
                quotation_time TEXT DEFAULT 'N/A',
                is_deal INTEGER NOT NULL DEFAULT 0,
                loss_reason TEXT DEFAULT 'N/A',
                contract_number TEXT DEFAULT 'N/A',
                project_name TEXT DEFAULT 'N/A',
                project_director TEXT DEFAULT 'N/A',
                project_leader TEXT DEFAULT 'N/A',
                project_start_time TEXT DEFAULT 'N/A',
                compound_id TEXT DEFAULT 'N/A',
                synthesis_status TEXT DEFAULT 'N/A',
                batch_id TEXT DEFAULT 'N/A',
                delivery_amount TEXT DEFAULT 'N/A'
            )
        """)
        
        # 创建索引以提升查询性能
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_canonical_smiles 
            ON quotation_records(canonical_smiles)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_requester 
            ON quotation_records(requester)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_applicant 
            ON quotation_records(applicant)
        """)
        
        conn.commit()
        conn.close()
        logger.info("[DB_INIT] 数据库初始化完成（WAL模式已启用，索引已创建）")
    
    def _init_connection_pool(self):
        """初始化连接池"""
        for _ in range(self.pool_size):
            conn = self._create_connection()
            self.connection_pool.put(conn)
        logger.info(f"[POOL] 连接池初始化完成（大小: {self.pool_size}）")
    
    def get_connection(self):
        """从连接池获取数据库连接"""
        try:
            # 尝试从池中获取连接（超时5秒）
            conn = self.connection_pool.get(timeout=5)
            return conn
        except queue.Empty:
            # 池已空，创建临时连接
            logger.warning("[POOL] 连接池已满，创建临时连接")
            return self._create_connection()
    
    def return_connection(self, conn):
        """将连接归还到连接池"""
        try:
            # 只归还池内连接
            if self.connection_pool.qsize() < self.pool_size:
                self.connection_pool.put_nowait(conn)
            else:
                # 临时连接直接关闭
                conn.close()
        except queue.Full:
            conn.close()
    
    def close_all(self):
        """关闭所有连接（程序退出时调用）"""
        while not self.connection_pool.empty():
            try:
                conn = self.connection_pool.get_nowait()
                conn.close()
            except queue.Empty:
                break
        logger.info("[POOL] 所有连接已关闭")


# 全局数据库管理器实例
# 从配置文件读取数据库路径
from xcs_genius.config import settings
_db_manager = DatabaseManager(db_path=settings.DB_PATH, pool_size=settings.DB_POOL_SIZE)


# ==================== 连接上下文管理器 ====================

class DatabaseConnection:
    """数据库连接上下文管理器（自动归还连接）"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.conn = None
    
    def __enter__(self):
        self.conn = self.db_manager.get_connection()
        return self.conn
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.conn:
            if exc_type is None:
                # 无异常，正常提交
                try:
                    self.conn.commit()
                except Exception as e:
                    logger.error(f"[POOL] 提交失败: {e}")
                    self.conn.rollback()
            else:
                # 有异常，回滚
                try:
                    self.conn.rollback()
                except Exception as e:
                    logger.error(f"[POOL] 回滚失败: {e}")
            
            # 归还连接到池
            self.db_manager.return_connection(self.conn)
        return False  # 不抑制异常


def get_db_connection():
    """获取数据库连接上下文管理器"""
    return DatabaseConnection(_db_manager)


# ==================== 辅助函数 ====================

def _error_response(message: str) -> ToolResponse:
    """生成错误响应"""
    return ToolResponse(
        content=[TextBlock(type="text", text=f"[ERROR] {message}")]
    )


def _success_response(message: str) -> ToolResponse:
    """生成成功响应"""
    return ToolResponse(
        content=[TextBlock(type="text", text=message)]
    )


def _validate_business_rules(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
    """验证业务规则
    
    Args:
        data: 字段-值字典
        
    Returns:
        tuple[bool, Optional[str]]: (是否有效, 错误信息)
    """
    # 验证报价金额必须>0
    if "quotation_amount" in data:
        try:
            amount = float(data["quotation_amount"])
            if amount <= 0:
                return False, "报价金额必须大于0"
        except (ValueError, TypeError):
            return False, "报价金额必须是有效的数字"
    
    # 验证is_deal只能是0或1
    if "is_deal" in data:
        value = data["is_deal"]
        # ⭐ 调试日志
        logger.info(f"[VALIDATE_DEBUG] is_deal原始值: {repr(value)}, 类型: {type(value)}")
        
        # ⭐ 增强验证：处理更多边界情况
        # 空字符串、None、空值都视为无效
        if value in [None, "", " "]:
            return False, f"是否成单字段不能为空！必须明确指定：0（未成单）或 1（已成单）\n当前值: {repr(value)}"
        
        # 检查是否在允许的值列表中
        if value not in [0, 1, "0", "1", True, False]:
            return False, f"是否成单字段只能是0（未成单）或1（已成单）\n当前值: {repr(value)}，类型: {type(value).__name__}"
        
        # 统一转换为整数（支持字符串"0"/"1"和布尔值）
        try:
            if isinstance(value, bool):
                data["is_deal"] = 1 if value else 0
            else:
                data["is_deal"] = int(value)
            logger.info(f"[VALIDATE_DEBUG] is_deal转换后: {data['is_deal']}")
        except (ValueError, TypeError) as e:
            return False, f"是否成单字段转换失败: {str(e)}"
    
    # 验证交货量（如果提供）必须是有效数字或"N/A"
    if "delivery_amount" in data and data["delivery_amount"] is not None:
        value = str(data["delivery_amount"]).strip()
        if value != "N/A":
            try:
                amount = float(value)
                if amount < 0:
                    return False, "交货量不能为负数"
            except (ValueError, TypeError):
                return False, "交货量必须是有效的数字或 'N/A'"
    
    return True, None


def _backup_for_operation(db_path: str = "text_data.db") -> Optional[str]:
    """为操作备份数据库（单文件覆盖式）
    
    每次操作前调用此函数，会将当前数据库备份到固定文件 last_operation_backup.db
    新的备份会覆盖旧的备份，只保留最近一次操作前的状态，用于撤销操作
    
    Args:
        db_path: 数据库文件路径
        
    Returns:
        str: 备份文件路径（last_operation_backup.db），失败返回None
    """
    try:
        if not os.path.exists(db_path):
            logger.warning(f"[BACKUP] 数据库文件不存在，无需备份: {db_path}")
            return None
        
        # 固定的备份文件名（覆盖式）
        backup_file = "last_operation_backup.db"
        
        # 复制文件（覆盖旧备份）
        shutil.copy2(db_path, backup_file)
        
        # 获取文件大小
        size_mb = os.path.getsize(backup_file) / (1024 * 1024)
        
        logger.info(f"[BACKUP] 操作前备份: {backup_file} ({size_mb:.2f}MB)")
        
        return backup_file
        
    except Exception as e:
        logger.error(f"[BACKUP] 备份失败: {str(e)}")
        return None


def _save_last_operation(operation_info: dict):
    """保存最后一次操作信息
    
    Args:
        operation_info: 操作信息字典
    """
    try:
        import json
        with open("last_operation.json", "w", encoding="utf-8") as f:
            json.dump(operation_info, f, ensure_ascii=False, indent=2)
        logger.debug(f"[OPERATION] 已记录操作: {operation_info.get('type')}")
    except Exception as e:
        logger.warning(f"[OPERATION] 保存操作信息失败: {str(e)}")


def _load_last_operation() -> Optional[dict]:
    """加载最后一次操作信息
    
    Returns:
        dict: 操作信息，不存在返回None
    """
    try:
        import json
        if not os.path.exists("last_operation.json"):
            return None
        
        with open("last_operation.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"[OPERATION] 加载操作信息失败: {str(e)}")
        return None


def _clear_last_operation():
    """清除操作记录"""
    try:
        if os.path.exists("last_operation.json"):
            os.remove("last_operation.json")
            logger.debug("[OPERATION] 已清除操作记录")
    except Exception as e:
        logger.warning(f"[OPERATION] 清除操作记录失败: {str(e)}")


def _generate_serial_number(conn) -> str:
    """生成12位流水号：YYYYMMDD0001
    
    规则：
    - 前8位：年月日（YYYYMMDD）
    - 后4位：当天序号（0001-9999）
    - 每天从0001重新开始
    
    示例：
    - 2026年1月19日第1条：202601190001
    - 2026年1月19日第2条：202601190002
    - 2026年1月20日第1条：202601200001（新的一天，重置）
    
    Returns:
        str: 12位流水号字符串
        
    Raises:
        ValueError: 当天流水号已达上限（9999条）
    """
    # datetime 已在文件顶部全局导入，不需要重复导入
    
    # 获取当前年月日
    now = datetime.now()
    year_month_day = now.strftime("%Y%m%d")  # "20260119"
    
    # 查询当天最大流水号
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id FROM quotation_records 
        WHERE id LIKE ? 
        ORDER BY id DESC 
        LIMIT 1
    """, (f"{year_month_day}%",))
    
    result = cursor.fetchone()
    
    if result:
        # 提取后4位序号
        last_serial = int(result[0][-4:])
        new_serial = last_serial + 1
        
        # 检查是否超过9999
        if new_serial > 9999:
            raise ValueError(f"当天流水号已达上限（{year_month_day}9999）")
    else:
        # 当天第一条
        new_serial = 1
    
    # 组装：YYYYMMDD + 0001
    serial_number = f"{year_month_day}{new_serial:04d}"
    
    return serial_number


def _filter_hidden_fields(table: str, records: List[Dict]) -> List[Dict]:
    """过滤隐藏字段（如SMILES），确保不返回给用户
    
    Args:
        table: 表名
        records: 记录列表，每条记录是一个字典
        
    Returns:
        List[Dict]: 过滤后的记录列表
    """
    schema = get_schema(table)
    if not schema:
        return records
    
    # 获取所有标记为hidden的字段
    hidden_fields = set()
    for field_name, field_info in schema["fields"].items():
        if field_info.get("hidden", False):
            hidden_fields.add(field_name)
    
    # 如果没有隐藏字段，直接返回
    if not hidden_fields:
        return records
    
    # 过滤每条记录
    filtered = []
    for record in records:
        filtered_record = {
            k: v for k, v in record.items()
            if k not in hidden_fields
        }
        filtered.append(filtered_record)
    
    return filtered


def _build_display_text(record: Dict[str, Any], table: str, exclude_fields: set = None) -> str:
    """构建记录显示文本（自动排除隐藏字段）
    
    Args:
        record: 记录字典
        table: 表名
        exclude_fields: 额外需要排除的字段集合
        
    Returns:
        str: 格式化的显示文本
    """
    schema = get_schema(table)
    if not schema:
        return str(record)
    
    # 获取隐藏字段
    hidden_fields = set()
    for field_name, field_info in schema["fields"].items():
        if field_info.get("hidden", False):
            hidden_fields.add(field_name)
    
    # 合并排除字段
    if exclude_fields:
        hidden_fields.update(exclude_fields)
    
    # 构建显示文本
    lines = []
    for field_name, value in record.items():
        if field_name not in hidden_fields:
            lines.append(f"  {field_name}: {value}")
    
    return "\n".join(lines)


def _parse_condition_field(field: str) -> tuple[str, str]:
    """解析条件字段，支持操作符后缀
    
    Args:
        field: 字段名，可能包含操作符，如 "price__lt", "content__like"
        
    Returns:
        tuple[str, str]: (实际字段名, 操作符)
    """
    if "__" in field:
        parts = field.rsplit("__", 1)
        return parts[0], parts[1]
    return field, "eq"


def _build_where_clause(conditions: Dict[str, Any], table_name: str) -> tuple[str, List[Any], Optional[Dict[str, Any]]]:
    """构建WHERE子句
    
    Args:
        conditions: 查询条件字典
        table_name: 表名
        
    Returns:
        tuple[str, List[Any], Optional[Dict[str, Any]]]: (WHERE子句, 参数列表, SMILES特殊条件)
        SMILES特殊条件格式: {"smiles": "SMILES值", "mode": "exact"或"similarity", "threshold": 相似度阈值}
    """
    if not conditions:
        return "", [], None
    
    # 解析字段别名
    alias_map = build_alias_map(table_name)
    resolved_conditions = {}
    for key, value in conditions.items():
        actual_field = alias_map.get(key.lower(), key)
        resolved_conditions[actual_field] = value
    
    where_parts = []
    params = []
    smiles_condition = None
    
    for field, value in resolved_conditions.items():
        actual_field, operator = _parse_condition_field(field)
        
        # SMILES字段特殊处理
        if actual_field == "smiles":
            if operator == "similarity" or operator == "similar":
                # 模糊检索：相似度检索
                threshold = 0.2  # ⭐ 默认相似度阈值0.2
                if isinstance(value, dict):
                    threshold = value.get("threshold", 0.2)  # ⭐ 默认0.2
                    smiles_value = value.get("smiles", value)
                else:
                    smiles_value = value
                smiles_condition = {
                    "smiles": smiles_value,
                    "mode": "similarity",
                    "threshold": threshold
                }
                # 不在SQL WHERE子句中处理，后续在Python中处理
                continue
            elif operator == "exact" or operator == "eq" or operator == field:
                # 精确检索：字符串严格匹配（基于标准化SMILES）
                smiles_condition = {
                    "smiles": value,
                    "mode": "exact"
                }
                # 不在SQL WHERE子句中处理，后续在Python中处理
                continue
            else:
                # 默认精确匹配
                smiles_condition = {
                    "smiles": value,
                    "mode": "exact"
                }
                continue
        
        # 其他字段的正常处理
        if operator == "like":
            where_parts.append(f"{actual_field} LIKE ?")
            params.append(f"%{value}%")
        elif operator == "lt":
            where_parts.append(f"{actual_field} < ?")
            params.append(value)
        elif operator == "gt":
            where_parts.append(f"{actual_field} > ?")
            params.append(value)
        elif operator == "lte":
            where_parts.append(f"{actual_field} <= ?")
            params.append(value)
        elif operator == "gte":
            where_parts.append(f"{actual_field} >= ?")
            params.append(value)
        elif operator == "eq" or operator == field:
            where_parts.append(f"{actual_field} = ?")
            params.append(value)
        else:
            # 默认精确匹配
            where_parts.append(f"{actual_field} = ?")
            params.append(value)
    
    where_clause = " WHERE " + " AND ".join(where_parts) if where_parts else ""
    return where_clause, params, smiles_condition


def _match_single_smiles(
    query_smiles: str,
    all_records: List[tuple],
    fields: List[str],
    mode: str,
    threshold: float = 0.2  # ⭐ 默认阈值0.2
) -> Dict[str, Any]:
    """对单个SMILES执行相似度匹配（统一使用Tanimoto相似度）
    
    ⭐ 改进：
    1. 移除精确匹配优先逻辑，统一使用相似度计算
    2. 限制返回前5条最相似的结果
    
    Args:
        query_smiles: 查询的SMILES字符串
        all_records: 所有数据库记录
        fields: 字段列表
        mode: 匹配模式（已废弃，保留兼容性）
        threshold: 相似度阈值（默认0.2）
        
    Returns:
        Dict: {
            "matches": [...],           # 匹配的记录（按相似度降序，最多5条）
            "match_type": "exact/similarity/none",  # exact表示相似度=1.0
            "similarities": [...]       # 每条记录的相似度值
        }
    """
    from xcs_genius.core.smiles_utils import calculate_tanimoto_similarity
    
    filtered_results = []
    smiles_errors = []
    match_type = "none"
    similarities = []
    
    # 找到smiles字段的索引
    smiles_idx = fields.index("smiles") if "smiles" in fields else None
    if smiles_idx is None:
        return {
            "matches": [],
            "match_type": "none",
            "similarities": [],
            "errors": ["表中没有smiles字段"]
        }
    
    # 统一进行相似度计算
    for record in all_records:
        db_smiles = record[smiles_idx]
        if not db_smiles:
            continue
        
        # 计算Tanimoto相似度
        similarity, error = calculate_tanimoto_similarity(query_smiles, db_smiles)
        
        if error:
            # 记录错误但不中断，继续处理其他记录
            if error not in smiles_errors:
                smiles_errors.append(error)
            logger.debug(f"[SIMILARITY] 计算失败: query={query_smiles[:30]}..., db={db_smiles[:30]}..., error={error}")
            continue
        
        # 调试日志
        logger.debug(f"[SIMILARITY] query={query_smiles[:30]}... vs db={db_smiles[:30]}... → {similarity:.3f}")
        
        # 过滤：相似度 >= 阈值
        if similarity >= threshold:
            filtered_results.append(record)
            similarities.append(similarity)
            logger.debug(f"[SIMILARITY] ✅ 匹配成功（{similarity:.3f} >= {threshold}）")
    
    # 按相似度降序排序，并限制返回前5条
    if filtered_results and similarities:
        # 将记录和相似度配对后排序
        paired = list(zip(filtered_results, similarities))
        paired.sort(key=lambda x: x[1], reverse=True)  # 按相似度降序
        # 限制每个分子返回前5条最相似的结果
        paired = paired[:5]
        filtered_results = [p[0] for p in paired]
        similarities = [p[1] for p in paired]
    
    # 判断匹配类型
    if filtered_results:
        # 检查最高相似度是否为1.0（精确匹配）
        if similarities and similarities[0] == 1.0:
            match_type = "exact"  # 相似度=1.0，视为精确匹配
        else:
            match_type = "similarity"
    
    return {
        "matches": filtered_results,
        "match_type": match_type,
        "similarities": similarities,
        "errors": smiles_errors
    }


def _query_by_smiles(
    table: str,
    smiles_list: List[str],
    other_conditions: Optional[Dict[str, Any]],
    fields: List[str],
    mode: str,
    threshold: float,
    limit: int,
    offset: int
) -> ToolResponse:
    """统一的SMILES查询逻辑（支持单个和多个SMILES）
    
    Args:
        table: 表名
        smiles_list: SMILES列表（可以是1个或多个）
        other_conditions: 其他查询条件
        fields: 字段列表
        mode: 匹配模式
        threshold: 相似度阈值
        limit: 结果限制
        offset: 偏移量
        
    Returns:
        ToolResponse: 查询结果
    """
    conn = _db_manager.get_connection()
    cursor = conn.cursor()
    
    try:
        # 1. 标准化所有SMILES并去重
        canonical_map = {}  # {canonical: [original_smiles]}
        invalid_smiles = []
        
        for smiles in smiles_list:
            canonical, error = canonicalize_smiles(smiles)
            if not canonical:
                invalid_smiles.append({"smiles": smiles, "error": error})
                continue
            
            if canonical not in canonical_map:
                canonical_map[canonical] = []
            canonical_map[canonical].append(smiles)
        
        if not canonical_map:
            # 所有SMILES都无效
            error_msg = "所有SMILES都无法标准化\n\n"
            for item in invalid_smiles:
                error_msg += f"- {item['smiles']}: {item['error']}\n"
            conn.close()
            return _error_response(error_msg)
        
        # 2. 构建基础查询（应用其他筛选条件，不包含SMILES）
        base_query = f"SELECT {', '.join(fields)} FROM {table}"
        where_clause, params, _ = _build_where_clause(other_conditions, table)
        
        # 执行查询获取所有记录
        cursor.execute(f"{base_query}{where_clause}", params)
        all_records = cursor.fetchall()
        conn.close()
        
        if not all_records:
            return _success_response(f"未找到匹配的记录（表: {table}）")
        
        # 3. 对每个canonical SMILES执行匹配
        results_by_canonical = {}
        
        for canonical in canonical_map.keys():
            result = _match_single_smiles(
                query_smiles=canonical,
                all_records=all_records,
                fields=fields,
                mode=mode,
                threshold=threshold
            )
            results_by_canonical[canonical] = {
                "original_smiles": canonical_map[canonical],
                "matches": result["matches"],
                "match_type": result["match_type"],
                "similarities": result.get("similarities", []),
                "errors": result.get("errors", [])
            }
        
        # 4. 格式化输出
        return _format_smiles_query_results(
            results_by_canonical=results_by_canonical,
            fields=fields,
            table=table,
            invalid_smiles=invalid_smiles,
            mode=mode,
            threshold=threshold,
            limit=limit,
            offset=offset
        )
        
    except Exception as e:
        if 'conn' in locals():
            conn.close()
        return _error_response(f"SMILES查询失败: {str(e)}")


def _format_general_query_results_with_xcurve(
    results: List[tuple],
    fields: List[str],
    table: str,
    total_count: int,
    offset: int,
    conditions: Optional[Dict[str, Any]] = None
) -> ToolResponse:
    """通用查询结果格式化（使用XCurve表格展示）
    
    ⭐ 适用于所有非SMILES查询的结果展示
    
    Args:
        results: 查询结果列表（tuple列表）
        fields: 字段列表
        table: 表名
        total_count: 总记录数
        offset: 偏移量
        conditions: 查询条件（用于显示）
        
    Returns:
        ToolResponse: 格式化后的查询结果（包含XCurve表格）
    """
    import json
    
    # 导入XCurve组件
    try:
        from xcurve_protocol import (
            build_multi_component_response,
            embed_smiles_in_markdown,
            OutputMode
        )
        use_xcurve = True
    except ImportError:
        logger.warning("[QUERY] xcurve_protocol未安装，使用传统文本输出")
        use_xcurve = False
    
    # 将结果转换为字典列表
    formatted_results = []
    for row in results:
        record = {}
        for i, field in enumerate(fields):
            record[field] = row[i]
        formatted_results.append(record)
    
    # 构建JSON数据
    json_data = {
        "status": "success",
        "table": table,
        "query_info": {
            "total_count": total_count,
            "returned_count": len(results),
            "offset": offset,
            "conditions": conditions or {}
        },
        "results": formatted_results
    }
    
    # ==================== 使用XCurve可视化（如果可用） ====================
    if use_xcurve:
        try:
            components = []
            
            # 1. 标题组件
            title_md = f"## 📊 查询结果\n\n"
            title_md += f"**表**: {table}  \n"
            title_md += f"**总记录数**: {total_count}  \n"
            title_md += f"**当前显示**: 第 {offset + 1}-{offset + len(results)} 条  \n"
            
            if conditions:
                title_md += f"**查询条件**: {', '.join([f'{k}={v}' for k, v in conditions.items()])}  \n"
            
            components.append({
                "description": title_md,
                "type": "markdown",
                "data": {}
            })
            
            # 2. 数据表格（⭐ 显示全部字段，参考vast布局）
            if results:
                # 构建表格Markdown
                table_md = "### 📋 数据详情\n\n"
                
                # ⭐ 显示全部字段（移除Structure列，Markdown表格不支持XCurve组件）
                non_canonical_fields = [f for f in fields if f != 'canonical_smiles']
                
                # 表头 - Row + 所有字段
                display_fields = ['Row'] + non_canonical_fields
                
                header = "| " + " | ".join(display_fields) + " |\n"
                separator = "|" + "|".join(["---" for _ in display_fields]) + "|\n"
                table_md += header + separator
                
                # 数据行
                for row_idx, record in enumerate(formatted_results):
                    # ⭐ 第一列：Row（从1开始）
                    row_values = [str(row_idx + 1)]
                    
                    # 获取canonical_smiles用于可视化
                    canonical_smiles = record.get('canonical_smiles', '')
                    
                    # 处理所有字段
                    for field in non_canonical_fields:
                        if field == 'canonical_smiles':
                            # ⭐ 跳过canonical_smiles列（不显示）
                            continue
                        elif field == 'smiles':
                            # ⭐ smiles列：显示原始字符串（完整显示）
                            # 注意：用反引号包裹防止Markdown特殊字符被解析
                            original_smiles = record.get('smiles', 'N/A')
                            if original_smiles and original_smiles != 'N/A':
                                row_values.append(f"`{str(original_smiles)}`")
                            else:
                                row_values.append('N/A')
                        elif field == 'is_deal':
                            # 成交状态用图标
                            value = record.get(field, 0)
                            row_values.append('✅' if value == 1 else '❌')
                        elif field in FILE_FIELDS:
                            # ⭐ 所有文件字段：单文件显示文件名，多文件显示数量
                            files_json = record.get(field, '[]')
                            try:
                                import json as json_lib
                                files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                if files and len(files) > 0:
                                    if len(files) == 1:
                                        # 单文件：查找文件真实路径，生成可点击的内联file_link组件
                                        filename = files[0]
                                        record_id = record.get('id', '')
                                        file_path = _find_file_in_nfs(filename, record_id)
                                        
                                        if file_path:
                                            # 提取纯文件名
                                            import os
                                            display_name = os.path.basename(filename)
                                            
                                            # 🆕 使用内联XCurve file_link组件（嵌入表格cell，不带图标）
                                            row_values.append(f'```data {{\"data_type\": \"file_link\", \"content\": {{\"label\": \"{display_name}\", \"link\": \"{file_path}\", \"view\": \"outer\"}}}}```')
                                        else:
                                            # 找不到文件，回退到纯文本
                                            row_values.append(filename)
                                    else:
                                        # 多文件：显示数量
                                        row_values.append(f"{len(files)}个文件")
                                else:
                                    row_values.append('[]')
                            except Exception as e:
                                logger.warning(f"[QUERY] 文件字段处理失败 ({field}): {e}")
                                row_values.append('[]')
                        else:
                            # 其他字段正常显示
                            value = record.get(field, 'N/A')
                            if value is None or value == '':
                                row_values.append('N/A')
                            elif isinstance(value, float):
                                # ⭐ 金额字段格式化（添加千分位）
                                if field == 'quotation_amount':
                                    row_values.append(f"¥{value:,.1f}")
                                else:
                                    row_values.append(f"{value:.1f}")
                            elif isinstance(value, int):
                                row_values.append(str(value))
                            else:
                                # 文本值，截断过长的内容
                                value_str = str(value)
                                if len(value_str) > 30:
                                    value_str = value_str[:27] + "..."
                                row_values.append(value_str)
                    
                    table_md += "| " + " | ".join(row_values) + " |\n"
                
                # 分页提示（参考vast的简洁风格）
                if offset + len(results) < total_count:
                    table_md += f"\n💡 还有 {total_count - offset - len(results)} 条记录，使用 `offset={offset + len(results)}` 查看下一页\n"
                
                components.append({
                    "description": table_md,
                    "type": "markdown",
                    "data": {}
                })
                
                # ⭐ 3. 文件附件区域（表格下方显示所有文件字段的文件链接）
                has_files = False
                for record in formatted_results:
                    for file_field in FILE_FIELDS:
                        files_json = record.get(file_field, '[]')
                        try:
                            import json as json_lib
                            files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                            if files and len(files) > 0:
                                has_files = True
                                break
                        except:
                            pass
                    if has_files:
                        break
                
                if has_files:
                    # 从Agent获取context_path
                    from xcs_genius.core.protected_tools import _agent
                    context_path = getattr(_agent, 'context_path', None) if _agent else None
                    
                    if context_path:
                        components.append({
                            "description": "\n## 📎 相关文件",
                            "type": "markdown",
                            "data": {}
                        })
                        
                        # 为每条有文件的记录添加文件链接（按文件字段分组）
                        for record in formatted_results:
                            record_id = record.get('id', 'Unknown')
                            has_any_files = False
                            
                            # 检查这条记录是否有任何文件
                            for file_field in FILE_FIELDS:
                                files_json = record.get(file_field, '[]')
                                try:
                                    import json as json_lib
                                    files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                    if files and len(files) > 0:
                                        has_any_files = True
                                        break
                                except:
                                    pass
                            
                            if not has_any_files:
                                continue
                            
                            # 记录标题
                            components.append({
                                "description": f"### 📋 记录 {record_id}",
                                "type": "markdown",
                                "data": {}
                            })
                            
                            # 为每个文件字段添加文件链接（带字段标题）
                            for file_field in FILE_FIELDS:
                                files_json = record.get(file_field, '[]')
                                try:
                                    import json as json_lib
                                    files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                    if not files or len(files) == 0:
                                        continue
                                    
                                    # 添加字段标题
                                    field_label = FILE_FIELD_LABELS.get(file_field, file_field)
                                    components.append({
                                        "description": f"**{field_label}**:",
                                        "type": "markdown",
                                        "data": {}
                                    })
                                    
                                    # 为每个文件添加下载链接
                                    for filename in files:
                                        # 查找文件真实路径
                                        file_path = _find_file_in_nfs(filename, record_id)
                                        if not file_path:
                                            logger.warning(f"[QUERY] 文件未找到: {filename} (record_id={record_id})")
                                            continue
                                        
                                        # 提取纯文件名（向后兼容：如果数据库存储的是完整路径）
                                        import os
                                        display_name = os.path.basename(filename)
                                        
                                        # 根据文件扩展名判断图标和预览模式
                                        file_ext = display_name.split('.')[-1].lower() if '.' in display_name else ''
                                        icon_map = {
                                            'pdf': '📄', 'doc': '📝', 'docx': '📝',
                                            'xls': '📊', 'xlsx': '📊', 'csv': '📊',
                                            'ppt': '📊', 'pptx': '📊',
                                            'png': '🖼️', 'jpg': '🖼️', 'jpeg': '🖼️', 'gif': '🖼️',
                                            'txt': '📃', 'log': '📃'
                                        }
                                        icon = icon_map.get(file_ext, '📎')
                                        
                                        # 统一使用outer模式，点击后下载或在新标签页打开
                                        # 不使用inner预览，避免图片直接显示无法点击的问题
                                        view_mode = "outer"
                                        
                                        components.append({
                                            "description": "",
                                            "type": "file_link",
                                            "data": {
                                                "label": f"{icon} {display_name}",  # 只显示纯文件名
                                                "link": file_path,  # 使用真实文件系统路径
                                                "view": view_mode
                                            }
                                        })
                                except Exception as e:
                                    logger.warning(f"[QUERY] 处理文件链接失败 ({file_field}): {e}")
                                    continue
            else:
                components.append({
                    "description": "*未找到匹配的记录*\n\n",
                    "type": "markdown",
                    "data": {}
                })
            
            # ⭐ 不再输出JSON（避免大模型看到真实SMILES）
            # XCurve组件已包含所有可视化数据，前端可直接解析
            
            # 使用XCurve构建多组件响应
            logger.info(f"[QUERY] 使用XCurve表格输出 ({len(components)}个组件)")
            return build_multi_component_response(
                components=components,
                prefix_text="✅ 查询完成",
                output_mode=OutputMode.RESPONSE
            )
            
        except Exception as e:
            logger.error(f"[QUERY] XCurve可视化失败: {e}，回退到传统输出")
            use_xcurve = False
    
    # ==================== 传统文本输出（XCurve不可用或失败时） ====================
    if not use_xcurve:
        # 构建显示文本（包含所有字段）
        if conditions:
            result_text = f"[OK] 查询结果（表: {table}）：\n"
        else:
            result_text = f"[OK] 所有记录（表: {table}）：\n"
        
        result_text += f"共找到 {total_count} 条，当前显示第 {offset + 1}-{offset + len(results)} 条\n\n"
        
        for record in formatted_results:
            result_text += f"[ID: {record.get('id', 'N/A')}]\n"
            for field_name, value in record.items():
                if field_name != 'id':
                    result_text += f"  {field_name}: {value}\n"
            result_text += "\n"
        
        result_text += f"\n[JSON数据]\n{json.dumps(json_data, ensure_ascii=False, indent=2)}"
        
        return _success_response(result_text)


def _format_smiles_query_results(
    results_by_canonical: Dict[str, Dict],
    fields: List[str],
    table: str,
    invalid_smiles: List[Dict],
    mode: str,
    threshold: float,
    limit: int,
    offset: int
) -> ToolResponse:
    """格式化SMILES查询结果（支持单个和多个分子）
    
    ⭐ 增强：
    1. 使用XCurve组件展示分子结构（SMILES可视化）
    2. 在表格中内联展示小尺寸分子图
    3. 提供完整JSON数据用于前端解析
    
    Args:
        results_by_canonical: 按标准化SMILES分组的结果
        fields: 字段列表
        table: 表名
        invalid_smiles: 无效的SMILES列表
        mode: 匹配模式
        threshold: 相似度阈值
        limit: 结果限制（已废弃，由单分子限制替代）
        offset: 偏移量
        
    Returns:
        ToolResponse: 格式化后的查询结果（包含可视化组件和JSON数据）
    """
    import json
    
    # 导入XCurve组件
    try:
        from xcurve_protocol import (
            build_multi_component_response,
            embed_smiles_in_markdown,
            OutputMode
        )
        use_xcurve = True
    except ImportError:
        logger.warning("[SMILES_QUERY] xcurve_protocol未安装，使用传统文本输出")
        use_xcurve = False
    
    output = []
    
    # ⭐ SMILES脱敏：初始化保护器并预加载所有需要脱敏的SMILES
    from xcs_genius.core.smiles_protector import SMILESProtector
    protector = SMILESProtector(debug=False)
    
    # 预加载所有SMILES以生成Token
    for canonical, result in results_by_canonical.items():
        # 为每个canonical SMILES生成Token
        if canonical:
            protector._generate_token(canonical, canonical)
        # 为original SMILES生成Token
        for orig_smiles in result.get('original_smiles', []):
            if orig_smiles:
                protector._generate_token(orig_smiles, canonical)
    
    # 定义脱敏函数
    def mask_smiles(text: str) -> str:
        """对文本中的SMILES进行脱敏"""
        if not text or not isinstance(text, str):
            return text
        return protector.mask_output(text)
    
    # 统计信息
    total_molecules = len(results_by_canonical)
    total_records = sum(len(r["matches"]) for r in results_by_canonical.values())
    exact_count = sum(1 for r in results_by_canonical.values() if r["match_type"] == "exact")
    similarity_count = sum(1 for r in results_by_canonical.values() if r["match_type"] == "similarity")
    no_match_count = sum(1 for r in results_by_canonical.values() if r["match_type"] == "none")
    
    # 判断是单分子还是多分子查询
    is_multi = total_molecules > 1
    
    # ==================== 构建JSON数据（用于前端） ====================
    json_data = {
        "status": "success",
        "table": table,
        "query_info": {
            "total_molecules": total_molecules,
            "total_records": total_records,
            "threshold": threshold,
            "max_results_per_molecule": 5
        },
        "results": []
    }
    
    # ==================== 构建文本输出（用于大模型） ====================
    
    # 标题
    if is_multi:
        output.append(f"[OK] 多SMILES查询结果（表: {table}）")
        output.append(f"共查询 {total_molecules} 个分子，找到 {total_records} 条记录（每个分子最多返回前5条）\n")
    else:
        output.append(f"[OK] 查询结果（表: {table}）")
        output.append(f"找到 {total_records} 条记录（最多显示前5条）\n")
    
    # 逐个分子输出
    for idx, (canonical, result) in enumerate(results_by_canonical.items(), 1):
        # 构建JSON：分子结果
        molecule_json = {
            "molecule_index": idx,
            "query_smiles": result['original_smiles'][0] if result['original_smiles'] else canonical,
            "canonical_smiles": canonical,
            "match_type": result["match_type"],
            "records": []
        }
        
        # 文本输出：分子标题
        if is_multi:
            output.append("=" * 50)
            output.append(f"[分子 {idx}]")
            # ⭐ SMILES脱敏：对显示的SMILES进行脱敏
            original_smiles_str = ', '.join(result['original_smiles'])
            output.append(f"查询SMILES: {mask_smiles(original_smiles_str)}")
            output.append(f"标准化SMILES: {mask_smiles(canonical)}")
            
            # 匹配方式（简化标签）
            if result["match_type"] == "exact":
                output.append(f"匹配方式: 相似度匹配（最高相似度=1.000）")
            elif result["match_type"] == "similarity":
                output.append(f"匹配方式: 相似度匹配")
            else:
                output.append(f"匹配方式: 无匹配")
            
            output.append(f"匹配记录: {len(result['matches'])} 条")
            output.append("=" * 50)
            output.append("")
        
        # 输出记录（统一显示相似度）
        for rec_idx, record in enumerate(result["matches"], 1):
            # 构建记录字典
            record_dict = {}
            for field_idx, field_name in enumerate(fields):
                record_dict[field_name] = record[field_idx]
            
            # 添加相似度到记录字典
            if result["similarities"] and rec_idx - 1 < len(result["similarities"]):
                sim = result["similarities"][rec_idx - 1]
                record_dict["similarity"] = round(sim, 3)
                
                # 文本输出：相似度标签
                label = f"相似度: {sim:.3f}"
                output.append(f"  [记录 {rec_idx}] ({label})")
            else:
                output.append(f"  [记录 {rec_idx}]")
            
            # JSON：添加记录（保留原始SMILES用于内部处理）
            molecule_json["records"].append(record_dict)
            
            # 文本输出：所有字段
            for field_idx, field_name in enumerate(fields):
                value = record[field_idx]
                # ⭐ SMILES脱敏：对smiles相关字段进行脱敏
                if field_name in ['smiles', 'canonical_smiles'] and value:
                    value = mask_smiles(str(value))
                output.append(f"    {field_name}: {value}")
            output.append("")
        
        # 将分子结果添加到JSON
        json_data["results"].append(molecule_json)
    
    # 统计摘要（多分子时显示）
    if is_multi:
        output.append("=" * 50)
        output.append("[INFO] 查询统计：")
        
        # 收集所有相似度值
        all_similarities = []
        for result in results_by_canonical.values():
            if result["similarities"]:
                all_similarities.extend(result["similarities"])
        
        if all_similarities:
            # 相似度分布统计
            exact_sims = [s for s in all_similarities if s == 1.0]
            high_sims = [s for s in all_similarities if 0.95 <= s < 1.0]
            medium_sims = [s for s in all_similarities if 0.85 <= s < 0.95]
            low_sims = [s for s in all_similarities if threshold <= s < 0.85]
            
            output.append(f"  总记录数: {len(all_similarities)}")
            output.append(f"  相似度分布:")
            if exact_sims:
                output.append(f"    • 相似度=1.000: {len(exact_sims)} 条")
            if high_sims:
                output.append(f"    • 相似度 0.95-1.0: {len(high_sims)} 条")
            if medium_sims:
                output.append(f"    • 相似度 0.85-0.95: {len(medium_sims)} 条")
            if low_sims:
                output.append(f"    • 相似度 {threshold:.2f}-0.85: {len(low_sims)} 条")
            
            # 统计信息
            avg_sim = sum(all_similarities) / len(all_similarities)
            output.append(f"  相似度统计:")
            output.append(f"    • 平均值: {avg_sim:.3f}")
            output.append(f"    • 最高值: {max(all_similarities):.3f}")
            output.append(f"    • 最低值: {min(all_similarities):.3f}")
            output.append(f"    • 阈值: {threshold:.3f}")
            
            # 添加到JSON
            json_data["statistics"] = {
                "total_records": len(all_similarities),
                "avg_similarity": round(avg_sim, 3),
                "max_similarity": round(max(all_similarities), 3),
                "min_similarity": round(min(all_similarities), 3),
                "threshold": threshold,
                "distribution": {
                    "exact_match": len(exact_sims),
                    "high_similarity": len(high_sims),
                    "medium_similarity": len(medium_sims),
                    "low_similarity": len(low_sims)
                }
            }
        
        if exact_count > 0:
            output.append(f"  最高相似度=1.000的分子数: {exact_count}")
        if similarity_count > 0:
            output.append(f"  相似度<1.000的分子数: {similarity_count}")
        if no_match_count > 0:
            output.append(f"  无匹配分子数: {no_match_count}")
    
    # 无效SMILES提示
    if invalid_smiles:
        output.append("\n[WARN] 以下SMILES无法标准化，已跳过：")
        for item in invalid_smiles:
            # ⭐ SMILES脱敏：对无效SMILES也进行脱敏（尽可能）
            masked_smiles = mask_smiles(item['smiles']) if item['smiles'] else item['smiles']
            output.append(f"  - {masked_smiles}: {item['error']}")
        
        # 添加到JSON
        json_data["invalid_smiles"] = invalid_smiles
    
    # ==================== 使用XCurve可视化（如果可用） ====================
    if use_xcurve:
        try:
            # 构建XCurve组件列表
            components = []
            
            # 1. 简洁标题（参考vast）
            title_md = f"查询到 {total_records} 条匹配记录"
            if total_molecules == 1:
                # 单分子查询，显示查询分子
                first_canonical = list(results_by_canonical.keys())[0]
                title_md += f"（查询分子: {first_canonical}）"
            else:
                # 多分子查询
                title_md += f"（{total_molecules} 个查询分子）"
            title_md += "\n\n"
            
            components.append({
                "description": title_md,
                "type": "markdown",
                "data": {}
            })
            
            # 2. 为每个分子创建可视化
            for idx, (canonical, result) in enumerate(results_by_canonical.items(), 1):
                # 2.1 分子结构可视化（简化标题）
                section_title = f"### 🧪 查询分子" if total_molecules == 1 else f"### 🧪 分子 {idx}"
                components.append({
                    "description": section_title + "\n\n",
                    "type": "smiles",
                    "data": {
                        "value": canonical,  # ✅ 真实的标准化SMILES
                        "ui_size": "Large"  # ⭐ 增大查询分子展示（与vast一致）
                    }
                })
                
                # 2.2 构建记录表格（⭐ 显示全部字段，参考vast布局）
                if result['matches']:
                    table_md = ""  # 直接显示表格，无标题（参考vast）
                    
                    # ⭐ 恢复显示全部字段 + Structure列
                    non_canonical_fields = [f for f in fields if f != 'canonical_smiles']
                    
                    # 找到smiles字段的位置，在其后插入Similarity列（移除Structure列）
                    if 'smiles' in non_canonical_fields:
                        smiles_idx = non_canonical_fields.index('smiles')
                        # 列顺序：Row + [id] + smiles + Similarity + [其他所有字段]
                        display_fields = (
                            ['Row'] + 
                            non_canonical_fields[:smiles_idx] +   # smiles前的字段（如id）
                            ['smiles'] +                           # smiles列（原始字符串）
                            ['Similarity'] +                       # 相似度列
                            non_canonical_fields[smiles_idx+1:]    # smiles后的其他字段
                        )
                    else:
                        # 如果没有smiles列（不太可能）
                        display_fields = ['Row'] + non_canonical_fields + ['Similarity']
                    
                    # 表头
                    header = "| " + " | ".join(display_fields) + " |\n"
                    separator = "|" + "|".join(["---" for _ in display_fields]) + "|\n"
                    table_md += header + separator
                    
                    # 数据行
                    for rec_idx, record in enumerate(result["matches"]):
                        record_dict = dict(zip(fields, record))
                        
                        # 获取canonical_smiles用于生成可视化
                        db_canonical_smiles = record_dict.get('canonical_smiles', '')
                        
                        # 相似度
                        sim = result["similarities"][rec_idx] if rec_idx < len(result["similarities"]) else 0.0
                        
                        # ⭐ 构建行数据：先添加Row（精确匹配时高亮，上下排列居中）
                        if sim == 1.0:
                            row_number = f"{rec_idx + 1}<br>⭐"  # 精确匹配高亮（上下排列）
                        else:
                            row_number = str(rec_idx + 1)
                        row_values = [row_number]  # 第一列：Row（从1开始）
                        
                        # 添加所有字段（按顺序）
                        for field in non_canonical_fields:
                            if field == 'canonical_smiles':
                                # ⭐ 跳过canonical_smiles列（不显示）
                                continue
                            elif field == 'smiles':
                                # ⭐ smiles列：显示原始字符串（完整显示）
                                # 注意：用反引号包裹防止Markdown特殊字符被解析
                                original_smiles = record_dict.get('smiles', 'N/A')
                                if original_smiles and original_smiles != 'N/A':
                                    row_values.append(f"`{str(original_smiles)}`")
                                else:
                                    row_values.append('N/A')
                                
                                # ⭐ 添加相似度列
                                row_values.append(f"{sim:.3f}")
                            elif field == 'is_deal':
                                # 成交状态用图标
                                value = record_dict.get(field, 0)
                                row_values.append('✅' if value == 1 else '❌')
                            elif field == 'quotation_files':
                                # ⭐ 报价文件字段：单文件显示文件名，多文件显示数量
                                files_json = record_dict.get(field, '[]')
                                try:
                                    import json as json_lib
                                    files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                    if files and len(files) > 0:
                                        if len(files) == 1:
                                            # 单文件：显示文件名
                                            row_values.append(files[0])
                                        else:
                                            # 多文件：显示数量 + 下箭头提示
                                            row_values.append(f"{len(files)}个文件 ↓")
                                    else:
                                        row_values.append('[]')
                                except:
                                    row_values.append('[]')
                            elif field in FILE_FIELDS:
                                # 🆕 其他文件字段：QC数据、Final Report、其他附件
                                files_json = record_dict.get(field, '[]')
                                try:
                                    import json as json_lib
                                    files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                    if files and len(files) > 0:
                                        if len(files) == 1:
                                            # 单文件：显示文件名
                                            row_values.append(files[0])
                                        else:
                                            # 多文件：显示数量 + 下箭头提示
                                            row_values.append(f"{len(files)}个文件 ↓")
                                    else:
                                        row_values.append('[]')
                                except:
                                    row_values.append('[]')
                                    row_values.append(str(files_json) if files_json else '[]')
                            else:
                                # 其他字段正常显示
                                value = record_dict.get(field, 'N/A')
                                if value is None or value == '':
                                    row_values.append('N/A')
                                elif isinstance(value, float):
                                    # ⭐ 金额字段格式化（添加千分位）
                                    if field == 'quotation_amount':
                                        row_values.append(f"¥{value:,.1f}")
                                    else:
                                        row_values.append(f"{value:.1f}")
                                else:
                                    # 文本值，截断过长的内容
                                    value_str = str(value)
                                    if len(value_str) > 30:
                                        value_str = value_str[:27] + "..."
                                    row_values.append(value_str)
                        
                        # 构建表格行
                        table_md += "| " + " | ".join(row_values) + " |\n"
                    
                    components.append({
                        "description": table_md,
                        "type": "markdown",
                        "data": {}
                    })
                else:
                    components.append({
                        "description": "*未找到匹配记录*\n\n",
                        "type": "markdown",
                        "data": {}
                    })
                
                # 添加分隔线
                if idx < len(results_by_canonical):
                    components.append({
                        "description": "\n---\n\n",
                        "type": "markdown",
                        "data": {}
                    })
            
            # ⭐ 2.5 文件附件区域（在所有分子表格后，统计前）
            all_matches = []
            for result in results_by_canonical.values():
                for record in result['matches']:
                    all_matches.append(dict(zip(fields, record)))
            
            # 检查是否有任何文件字段包含文件
            has_files = False
            for record in all_matches:
                for file_field in FILE_FIELDS:
                    files_json = record.get(file_field, '[]')
                    try:
                        import json as json_lib
                        files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                        if files and len(files) > 0:
                            has_files = True
                            break
                    except:
                        pass
                if has_files:
                    break
            
            if has_files:
                components.append({
                    "description": "\n## 📎 相关文件",
                    "type": "markdown",
                    "data": {}
                })
                
                # 为每条有文件的记录添加文件链接（按字段分组）
                for record in all_matches:
                    record_id = record.get('id', 'Unknown')
                    
                    # 检查当前记录是否有任何文件
                    record_has_files = False
                    for file_field in FILE_FIELDS:
                        files_json = record.get(file_field, '[]')
                        try:
                            import json as json_lib
                            files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                            if files and len(files) > 0:
                                record_has_files = True
                                break
                        except:
                            pass
                    
                    if not record_has_files:
                        continue
                    
                    # 记录标题
                    components.append({
                        "description": f"### 📋 记录 {record_id}",
                        "type": "markdown",
                        "data": {}
                    })
                    
                    # 遍历所有文件字段
                    for file_field in FILE_FIELDS:
                        files_json = record.get(file_field, '[]')
                        try:
                            import json as json_lib
                            files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                            if not files or len(files) == 0:
                                continue
                            
                            # 字段标题
                            field_label = FILE_FIELD_LABELS.get(file_field, file_field)
                            components.append({
                                "description": f"**{field_label}**:",
                                "type": "markdown",
                                "data": {}
                            })
                            
                            # 为每个文件添加下载链接
                            for filename in files:
                                # 使用真实文件路径（而非HTTP URL）
                                file_path = _find_file_in_nfs(filename, record_id)
                                if not file_path:
                                    logger.warning(f"[SMILES_QUERY] 文件未找到: {filename} (record_id={record_id})")
                                    continue
                                
                                # 提取纯文件名（去除UUID）
                                import os, re
                                display_name = os.path.basename(filename)
                                uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                                match = re.search(uuid_pattern, display_name)
                                if match:
                                    base = display_name[:match.start()]
                                    ext = match.group(1)
                                    display_name = base + ext
                                
                                # 根据文件扩展名判断图标
                                file_ext = display_name.split('.')[-1].lower() if '.' in display_name else ''
                                icon_map = {
                                    'pdf': '📄', 'doc': '📝', 'docx': '📝',
                                    'xls': '📊', 'xlsx': '📊', 'csv': '📊',
                                    'ppt': '📊', 'pptx': '📊',
                                    'png': '🖼️', 'jpg': '🖼️', 'jpeg': '🖼️', 'gif': '🖼️',
                                    'txt': '📃', 'log': '📃'
                                }
                                icon = icon_map.get(file_ext, '📎')
                                
                                # 统一使用outer模式，点击后下载或在新标签页打开
                                view_mode = "outer"
                                
                                components.append({
                                    "description": "",
                                    "type": "file_link",
                                    "data": {
                                        "label": f"{icon} {display_name}",
                                        "link": file_path,  # 使用真实文件路径
                                        "view": view_mode
                                    }
                                })
                        except Exception as e:
                            logger.warning(f"[SMILES_QUERY] 处理文件链接失败 ({file_field}): {e}")
                            continue
                        except Exception as e:
                            logger.warning(f"[SMILES_QUERY] 处理文件链接失败: {e}")
                            continue
            
            # 3. 统计信息组件
            if is_multi and json_data.get("statistics"):
                stats = json_data["statistics"]
                stats_md = "### 📊 查询统计\n\n"
                stats_md += f"- **总记录数**: {stats['total_records']}  \n"
                stats_md += f"- **平均相似度**: {stats['avg_similarity']:.3f}  \n"
                stats_md += f"- **相似度范围**: {stats['min_similarity']:.3f} ~ {stats['max_similarity']:.3f}  \n"
                stats_md += f"- **阈值**: {stats['threshold']}  \n\n"
                
                dist = stats['distribution']
                stats_md += "**相似度分布**:  \n"
                if dist['exact_match'] > 0:
                    stats_md += f"- 精确匹配 (1.000): {dist['exact_match']} 条  \n"
                if dist['high_similarity'] > 0:
                    stats_md += f"- 高度相似 (0.95-1.0): {dist['high_similarity']} 条  \n"
                if dist['medium_similarity'] > 0:
                    stats_md += f"- 较高相似 (0.85-0.95): {dist['medium_similarity']} 条  \n"
                if dist['low_similarity'] > 0:
                    stats_md += f"- 中等相似 ({threshold:.2f}-0.85): {dist['low_similarity']} 条  \n"
                
                components.append({
                    "description": stats_md,
                    "type": "markdown",
                    "data": {}
                })
            
            # ⭐ 不再输出JSON（避免大模型看到真实SMILES）
            # XCurve组件已包含所有可视化数据，前端可直接解析
            
            # 使用XCurve构建多组件响应
            logger.info(f"[SMILES_QUERY] 使用XCurve可视化输出 ({len(components)}个组件)")
            return build_multi_component_response(
                components=components,
                prefix_text="✅ 查询完成",
                output_mode=OutputMode.RESPONSE
            )
            
        except Exception as e:
            logger.error(f"[SMILES_QUERY] XCurve可视化失败: {e}，回退到传统输出")
            # 发生错误时回退到传统输出
            use_xcurve = False
    
    # ==================== 传统文本输出（XCurve不可用或失败时） ====================
    if not use_xcurve:
        # ⭐ 不再输出JSON（避免大模型看到真实SMILES）
        return _success_response("\n".join(output))


# ==================== 数据库操作工具函数 ====================

def insert_record(table: str, data: Dict[str, Any], confirm_duplicate: bool = False, use_form: bool = False) -> ToolResponse:
    """插入一条记录到数据库（通用版本）
    
    [IMPORTANT] 此函数需要两个必填参数：table 和 data，缺一不可！
    
    Args:
        table (str): 表名（必填），如 "quotation_records"
        data (dict): 字段-值字典（必填），如 {"smiles": "CCO", "requester": "客户A", "applicant": "张三", ...}
                    支持字段别名，如 {"SMILES": "CCO", "需求方": "客户A"}
        confirm_duplicate (bool): 是否确认插入重复SMILES（默认False）
        use_form (bool): 当缺少必填字段时，是否返回表单让用户补全（默认False）
        
    Returns:
        ToolResponse: 操作结果，包含插入的记录ID和内容
        
    正确示例：
        insert_record(table="quotation_records", data={"smiles": "CCO", "requester": "客户A", "applicant": "张三", "quoter": "李四", "quotation_amount": 5000, "is_deal": 0})
        insert_record(table="quotation_records", data={...}, confirm_duplicate=True)  # 确认插入重复SMILES
        insert_record(table="quotation_records", data={"smiles": "CCO"}, use_form=True)  # 缺少字段时返回表单
    
    错误示例（会导致错误）：
        insert_record(table="quotation_records")  # [ERROR] 缺少data参数
        insert_record(data={"smiles": "CCO"})  # [ERROR] 缺少table参数
        
    特殊说明：
        - 流水号（id）由系统自动生成（YYYYMMDD0001格式），无需用户提供
        - SMILES字段会自动校验合法性，无效的SMILES会被拒绝
        - 插入前会检查SMILES重复（基于标准化SMILES），检测到重复需用户确认
        - 数据库存储原始SMILES字符串和标准化SMILES，用于检索和重复检查
    """
    logger.info(f"[INSERT] 开始插入: 表={table}, confirm_duplicate={confirm_duplicate}")
    
    # 操作前备份
    backup_file = _backup_for_operation()
    
    try:
        # 0. 参数验证
        if not table:
            return _error_response(
                "[ERROR] 缺少 table 参数！\n"
                "insert_record 函数需要两个必填参数：table 和 data\n"
                "正确调用方式: insert_record(table=\"quotation_records\", data={\"smiles\": \"CCO\", \"applicant\": \"张三\"})\n"
                "示例: insert_record(table=\"quotation_records\", data={\"smiles\": \"CCO\", \"applicant\": \"张三\", \"application_time\": \"2024-01-01 10:00:00\"})"
            )
        
        if not data or not isinstance(data, dict):
            return _error_response(
                f"[ERROR] 缺少或格式错误的 data 参数！\n"
                f"insert_record 函数需要两个必填参数：table 和 data\n"
                f"data 必须是字典类型，包含要插入的字段和值\n"
                f"正确调用方式: insert_record(table=\"{table}\", data={{\"smiles\": \"CCO\", \"applicant\": \"张三\"}})\n"
                f"示例: insert_record(table=\"{table}\", data={{\"smiles\": \"CCO\", \"applicant\": \"张三\", \"application_time\": \"2024-01-01 10:00:00\"}})"
            )
        
        # 1. 验证表是否存在
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在。可用表: {', '.join(get_all_tables())}")
        
        # 2. 解析字段别名
        resolved_data = resolve_field_aliases(table, data)
        
        # 2.5. 处理时间字段（自动规范化）
        time_fields = ["application_time", "quotation_time", "project_start_time"]
        for time_field in time_fields:
            if time_field in resolved_data and resolved_data[time_field] not in [None, "", "N/A"]:
                time_value = resolved_data[time_field]
                if isinstance(time_value, str):
                    normalized_time, time_error = normalize_datetime(time_value)
                    if time_error:
                        return _error_response(f"{time_field}时间格式错误：{time_error}")
                    
                    # 验证时间范围
                    is_valid, range_error = validate_datetime_range(normalized_time)
                    if not is_valid:
                        return _error_response(f"{time_field}时间范围错误：{range_error}")
                    
                    resolved_data[time_field] = normalized_time
        
        # 3. 处理SMILES字段（支持Token还原后的dict格式）
        if "smiles" in resolved_data:
            smiles_value = resolved_data["smiles"]
            
            if isinstance(smiles_value, dict):
                # Token还原后的格式：{"original": "CCO", "canonical": "CCO"}
                original_smiles = smiles_value.get("original")
                canonical_smiles = smiles_value.get("canonical")
                
                if not original_smiles or not canonical_smiles:
                    return _error_response("SMILES数据格式错误：缺少original或canonical字段")
                
                # 使用原始SMILES作为smiles字段值
                resolved_data["smiles"] = original_smiles
                # 添加canonical_smiles字段
                resolved_data["canonical_smiles"] = canonical_smiles
                
            elif isinstance(smiles_value, str):
                # 直接输入的原始SMILES字符串（需要标准化）
                from xcs_genius.core.smiles_utils import canonicalize_smiles
                canonical, error = canonicalize_smiles(smiles_value)
                if not canonical:
                    return _error_response(f"SMILES标准化失败: {error}")
                
                # 保持原始SMILES，添加canonical_smiles
                resolved_data["canonical_smiles"] = canonical
            else:
                return _error_response("SMILES字段必须是字符串或字典类型")
        
        # 3.5. 标准化所有文件字段（JSON数组）
        for file_field in FILE_FIELDS:
            if file_field in resolved_data:
                resolved_data[file_field] = _normalize_files_field(resolved_data[file_field])
        
        # 3.6. SMILES重复检查（基于标准化SMILES，除非用户已确认）
        if "canonical_smiles" in resolved_data and not confirm_duplicate:
            canonical = resolved_data["canonical_smiles"]
            original = resolved_data["smiles"]
            
            # 查询是否存在相同的标准化SMILES
            conn = _db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, smiles, canonical_smiles, requester, applicant, 
                       quotation_amount, is_deal
                FROM quotation_records 
                WHERE canonical_smiles = ?
            """, (canonical,))
            
            existing_records = cursor.fetchall()
            conn.close()
            
            if existing_records:
                # 构建完整预览（包含所有字段，包括SMILES）
                # ResultInterceptor会自动过滤SMILES行给LLM
                preview = "[WARN] 检测到重复SMILES（相同化学结构）！\n\n"
                
                # 待插入数据（完整）
                preview += "【待插入数据】\n"
                preview += f"  smiles: {original}\n"
                preview += f"  canonical_smiles: {canonical}\n"
                preview += f"  requester: {resolved_data.get('requester', 'N/A')}\n"
                preview += f"  applicant: {resolved_data.get('applicant', 'N/A')}\n"
                preview += f"  quoter: {resolved_data.get('quoter', 'N/A')}\n"
                preview += f"  quotation_amount: {resolved_data.get('quotation_amount', 'N/A')}\n"
                preview += f"  is_deal: {resolved_data.get('is_deal', 'N/A')}\n"
                preview += "\n"
                
                # 已存在记录（完整）
                preview += f"【已存在 {len(existing_records)} 条相同化学结构的记录】\n"
                for idx, rec in enumerate(existing_records, 1):
                    preview += f"\n记录 {idx}:\n"
                    preview += f"  id: {rec[0]}\n"
                    preview += f"  smiles: {rec[1]}\n"
                    preview += f"  canonical_smiles: {rec[2]}\n"
                    preview += f"  requester: {rec[3]}\n"
                    preview += f"  applicant: {rec[4]}\n"
                    preview += f"  quotation_amount: {rec[5]}\n"
                    preview += f"  is_deal: {'是' if rec[6] == 1 else '否'}\n"
                
                preview += "\n[INFO] 注意：\n"
                preview += "   - 重复检查基于标准化SMILES（化学结构）\n"
                preview += "   - 详细的分子结构信息已在\"完整数据\"框中展示给用户\n"
                preview += "   - 即使SMILES写法不同，只要化学结构相同就会被检测\n"
                preview += "\n"
                preview += "[WARN] 如需继续插入，请用户确认后调用：\n"
                preview += f"insert_record(\n"
                preview += f"    table=\"{table}\",\n"
                preview += f"    data={resolved_data},\n"
                preview += f"    confirm_duplicate=True\n"
                preview += f")"
                
                return _error_response(preview)
        
        # 4. 验证字段（包括SMILES校验）
        is_valid, error_msg = validate_fields(table, resolved_data)
        if not is_valid:
            # 🆕 检查是否为缺失必填字段的情况，且use_form=True
            if use_form and "缺少必填信息" in error_msg:
                # 生成表单让用户补全
                from xcs_genius.core.response_builder import build_form_response
                from xcs_genius.schema_registry import TABLE_SCHEMAS
                
                logger.info(f"[INSERT_FORM] 缺少必填字段，生成表单")
                
                schema = TABLE_SCHEMAS.get(table, {})
                fields_meta = schema.get("fields", {})
                
                # 提取缺失的字段（从error_msg中解析）
                # error_msg格式包含缺失字段的描述
                form_fields = []
                
                # 遍历所有必填字段
                for field_name, field_info in fields_meta.items():
                    if field_info.get("required") and field_name not in resolved_data:
                        field_type_db = field_info.get("type", "TEXT")
                        
                        # 映射数据库类型到表单类型
                        if field_type_db == "REAL":
                            form_type = "Number"
                        elif field_type_db == "INTEGER":
                            if field_name == "is_deal":
                                form_type = "Select"
                            else:
                                form_type = "Number"
                        else:
                            form_type = "String"
                        
                        # 获取字段别名作为标签
                        field_aliases = field_info.get("aliases", [])
                        field_label = field_aliases[0] if field_aliases else field_name
                        
                        field_config = {
                            "field": field_name,
                            "type": form_type,
                            "label": field_label,
                            "required": True,
                            "placeholder": f"请输入{field_label}",
                            "hint": field_info.get("description", "")
                        }
                        
                        # 特殊字段：is_deal添加选项
                        if field_name == "is_deal":
                            field_config["options"] = [
                                {"label": "未成单", "value": "0"},
                                {"label": "已成单", "value": "1"}
                            ]
                            field_config["placeholder"] = "请选择成单状态"
                        
                        form_fields.append(field_config)
                
                # 已有数据作为默认值
                for field in form_fields:
                    field_name = field["field"]
                    if field_name in resolved_data:
                        field["value"] = resolved_data[field_name]
                
                return build_form_response(
                    fields=form_fields,
                    action_type="chat",
                    action_value=f"插入记录到{table}表",
                    title=f"补全{table}表必填字段",
                    description=f"检测到缺失必填字段，请填写完整信息。",
                    prefix_text="⚠️ 插入操作需要更多信息"
                )
            else:
                # 原有逻辑：返回错误
                return _error_response(error_msg)
        
        # 4.5. 业务规则验证
        is_valid, error_msg = _validate_business_rules(resolved_data)
        if not is_valid:
            return _error_response(error_msg)
        
        # 5. 填充默认值
        complete_data = fill_defaults(table, resolved_data)
        
        # 5.5. 流水号自动生成（用户无需提供）
        # 如果用户提供了id，移除它（系统自动生成）
        if "id" in complete_data:
            del complete_data["id"]
        
        # 连接数据库准备生成流水号
        conn = _db_manager.get_connection()
        
        # 生成流水号
        try:
            record_id = _generate_serial_number(conn)
            complete_data["id"] = record_id
        except Exception as e:
            conn.close()
            return _error_response(f"流水号生成失败：{str(e)}")
        
        # 6. 准备插入字段（包含id和canonical_smiles）
        fields_to_insert = []
        values_to_insert = []
        for field_name, field_info in schema["fields"].items():
            # id和canonical_smiles虽然auto=True，但需要插入
            if field_name in complete_data:
                fields_to_insert.append(field_name)
                values_to_insert.append(complete_data[field_name])
        
        if not fields_to_insert:
            conn.close()
            return _error_response("没有可插入的字段")
        
        # 7. 执行插入（conn已在步骤5.5打开）
        cursor = conn.cursor()
        
        placeholders = ", ".join(["?"] * len(fields_to_insert))
        fields_str = ", ".join(fields_to_insert)
        
        try:
            cursor.execute(
                f"INSERT INTO {table} ({fields_str}) VALUES ({placeholders})",
                values_to_insert
            )
            # 使用系统生成的流水号
            record_id = complete_data["id"]
            conn.commit()
            
            # 🆕 文件归档：将临时目录的文件复制到全局永久目录
            # 在commit成功后立即执行，确保数据库和文件系统一致
            for file_field in FILE_FIELDS:
                if file_field in resolved_data and resolved_data[file_field]:
                    try:
                        # resolved_data 中可能包含完整路径（从前端上传）或纯文件名（从DB恢复）
                        # _archive_attachments 会智能处理
                        original_files = data.get(file_field, [])  # 使用原始data（可能包含完整路径）
                        if original_files:
                            _archive_attachments(
                                files=original_files if isinstance(original_files, list) else [original_files],
                                record_id=record_id,
                                field_name=file_field
                            )
                    except Exception as archive_error:
                        # 文件归档失败不影响插入成功，只记录警告
                        logger.warning(f"[INSERT] 文件归档失败 (record_id={record_id}, field={file_field}): {archive_error}")
        except Exception as e:
            conn.rollback()
            # 捕获UNIQUE constraint错误
            if "UNIQUE constraint failed" in str(e) or "unique" in str(e).lower():
                conn.close()
                return _error_response(
                    f"❌ 错误：流水号重复！\n"
                    f"表 {table} 中已存在相同的流水号\n"
                    f"流水号必须唯一，请使用其他流水号\n"
                    f"详细错误: {str(e)}"
                )
            conn.close()
            raise
        
        conn.close()
        
        # 记录操作信息（用于撤销）
        _save_last_operation({
            "timestamp": datetime.now().isoformat(),
            "type": "INSERT",
            "table": table,
            "record_id": record_id,
            "backup_file": backup_file if backup_file else "last_operation_backup.db"
        })
        
        # 8. ⭐ 使用表格格式展示插入结果（只显示表格，不显示查询相关信息）
        # 查询刚插入的记录并格式化为表格
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        # 获取表字段
        schema = get_schema(table)
        fields = list(schema["fields"].keys())
        fields_str = ", ".join(fields)
        
        # 查询刚插入的记录
        cursor.execute(f"SELECT {fields_str} FROM {table} WHERE id = ?", (record_id,))
        inserted_record = cursor.fetchone()
        conn.close()
        
        if inserted_record:
            # 使用统一的表格格式化函数
            formatted_result = _format_general_query_results_with_xcurve(
                results=[inserted_record],
                fields=fields,
                table=table,
                total_count=1,
                offset=0,
                conditions={"id": record_id}
            )
            
            # ⭐ 提取表格内容，逐行过滤掉查询相关的标题
            result_text = ""
            if hasattr(formatted_result, 'content'):
                for block in formatted_result.content:
                    block_text = ""
                    
                    if hasattr(block, 'text'):
                        block_text = block.text
                    elif isinstance(block, dict) and 'text' in block:
                        block_text = block['text']
                    elif isinstance(block, str):
                        block_text = block
                    
                    # ⭐ 逐行过滤，只删除查询相关的行，保留表格和文件链接
                    if block_text:
                        lines = block_text.split('\n')
                        filtered_lines = []
                        for line in lines:
                            # 过滤掉包含查询语义的行
                            if any(keyword in line for keyword in [
                                "## 📊 查询结果",
                                "**总记录数**:",
                                "**当前显示**:",
                                "**查询条件**:",
                                "✅ 查询完成",
                                "💡 还有"
                            ]):
                                continue  # 跳过这一行
                            filtered_lines.append(line)
                        
                        # 将过滤后的内容添加到结果中
                        result_text += '\n'.join(filtered_lines)
            
            # 添加插入成功提示信息（放在最前面）
            success_message = f"✅ **插入成功** - 新增1条记录\n\n"
            success_message += f"**流水号**: {record_id}  \n"
            success_message += f"**表名**: {table}  \n\n"
            
            # 将成功信息添加到表格前
            result_text = success_message + result_text
            
            return _success_response(result_text)
        else:
            # 回退到纯文本格式（理论上不应该发生）
            result_text = f"[OK] 成功插入1条记录\n"
            result_text += f"表: {table}\n"
            result_text += f"流水号(ID): {record_id}\n"
            for field, value in complete_data.items():
                if field != "id":
                    result_text += f"{field}: {value}\n"
            return _success_response(result_text)
        
    except Exception as e:
        return _error_response(f"插入失败: {str(e)}")


def query_records(
    table: str,
    conditions: Optional[Dict[str, Any]] = None,
    limit: int = 5,
    offset: int = 0
) -> ToolResponse:
    """查询数据库中的记录（通用版本，统一使用相似度匹配）
    
    ⭐ 改进：所有SMILES查询统一使用Tanimoto相似度，按相似度降序返回
    
    Args:
        table: 表名（必填），如 "quotation_records"
        conditions: 查询条件字典（可选），如 {"applicant": "张三"} 或 {"smiles": "CCO"}
                   支持操作符: __like(模糊), __lt(小于), __gt(大于), __eq(等于，默认)
                   SMILES字段特殊检索（统一使用相似度匹配）：
                   - 单分子查询: {"smiles": "CCO"}
                     → 计算所有记录的相似度，返回相似度>=0.8的结果（降序排列）
                   - 多分子查询: {"smiles": ["CCO", "CCCO"]}
                     → 对每个SMILES分别计算相似度并返回
                   - 自定义阈值: {"smiles": {"smiles": "CCO", "threshold": 0.9}}
                     → 使用自定义相似度阈值
                   ✅ 优化：相似度=1.0时自动识别为精确匹配，结果按相似度排序
        limit: 返回结果数量限制，默认 5
        offset: 偏移量，用于分页，默认 0
        
    Returns:
        ToolResponse: 查询结果（包含相似度值）
        
    示例：
        query_records(table="quotation_records")  # 查询所有记录
        query_records(table="quotation_records", conditions={"id": 5})  # 按ID查询
        query_records(table="quotation_records", conditions={"smiles": "CCO"})  # SMILES相似度查询
        query_records(table="quotation_records", conditions={"smiles": ["CCO", "CCCO"]})  # 多SMILES查询
    """
    try:
        # 参数验证
        if not table:
            return _error_response("table 参数不能为空。正确调用方式: query_records(table=\"quotation_records\")")
        
        # ⭐ 修复：验证并规范化 limit 和 offset 参数
        # 处理空字符串、None、负数等异常值
        try:
            if limit is None or limit == "" or (isinstance(limit, str) and limit.strip() == ""):
                limit = 5  # 默认值
            limit = int(limit)
            if limit < 0:
                limit = 5
        except (ValueError, TypeError):
            limit = 5
        
        try:
            if offset is None or offset == "" or (isinstance(offset, str) and offset.strip() == ""):
                offset = 0  # 默认值
            offset = int(offset)
            if offset < 0:
                offset = 0
        except (ValueError, TypeError):
            offset = 0
        
        # 验证表是否存在
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在。可用表: {', '.join(get_all_tables())}")
        
        fields = list(schema["fields"].keys())
        
        # ⭐ 统一处理：检测SMILES查询并转换为列表
        smiles_list = None
        smiles_mode = "similarity"  # 统一使用相似度模式
        threshold = 0.2  # ⭐ 默认阈值0.2
        other_conditions = conditions.copy() if conditions else {}
        
        if conditions:
            # 检查smiles查询条件
            for key in list(conditions.keys()):
                if key.startswith("smiles"):
                    smiles_value = conditions[key]
                    
                    # 统一使用相似度模式
                    smiles_mode = "similarity"
                    
                    # 提取阈值（如果用户指定）
                    if isinstance(smiles_value, dict):
                        threshold = smiles_value.get("threshold", 0.2)  # ⭐ 默认阈值0.2
                        smiles_value = smiles_value.get("smiles", smiles_value)
                    
                    # 统一转换为列表
                    if isinstance(smiles_value, list):
                        # 已经是列表
                        smiles_list = smiles_value
                    elif isinstance(smiles_value, str):
                        # 单个SMILES，转成列表
                        smiles_list = [smiles_value]
                    elif isinstance(smiles_value, dict):
                        # Token还原后的格式
                        canonical = smiles_value.get("canonical")
                        if canonical:
                            smiles_list = [canonical]
                    
                    # 从other_conditions中移除SMILES条件
                    del other_conditions[key]
                    break
        
        # 如果有SMILES条件，使用统一的SMILES查询逻辑
        if smiles_list:
            return _query_by_smiles(
                table=table,
                smiles_list=smiles_list,
                other_conditions=other_conditions,
                fields=fields,
                mode=smiles_mode,
                threshold=threshold,
                limit=limit,
                offset=offset
            )
        
        # 以下是非SMILES的普通查询逻辑（保持原有逻辑）
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        # 构建查询
        fields_str = ", ".join(fields)
        base_query = f"SELECT {fields_str} FROM {table}"
        
        # 构建WHERE子句（此时已经不会有SMILES条件了）
        where_clause, params, _ = _build_where_clause(other_conditions, table)
        
        # 普通查询（无SMILES条件）
        # 获取总数
        count_query = f"SELECT COUNT(*) FROM {table}{where_clause}"
        cursor.execute(count_query, params)
        total_count = cursor.fetchone()[0]
        
        # 执行查询
        query = f"{base_query}{where_clause} ORDER BY id DESC LIMIT ? OFFSET ?"
        query_params = params + [limit, offset]
        cursor.execute(query, query_params)
        results = cursor.fetchall()
        
        conn.close()
        
        if not results:
            if conditions:
                return _success_response(f"未找到匹配条件的记录（共 {total_count} 条）")
            else:
                return _success_response("数据库中暂无记录")
        
        # ⭐ 使用统一的xcurve表格格式化（包含分页信息）
        return _format_general_query_results_with_xcurve(
            results=results,
            fields=fields,
            table=table,
            total_count=total_count,
            offset=offset,
            conditions=other_conditions if other_conditions else None
        )
        
    except Exception as e:
        return _error_response(f"查询失败: {str(e)}")


def query_from_cdxml(
    cdxml_path: str,
    table: str = "quotation_records",
    conditions: Optional[Dict[str, Any]] = None,
    limit: int = 5,
    offset: int = 0,
    mode: Optional[str] = None  # 保留参数以兼容旧调用，但已不使用
) -> ToolResponse:
    """
    从CDXML文件提取SMILES并查询数据库（简化版）
    
    核心设计理念：
        CDXML只负责转换为SMILES，然后直接使用现有的query_records查询
        不做额外的复杂处理，保持简单高效
    
    支持的文件格式:
        - .mol: MDL Molfile格式（推荐）
        - .sdf: Structure Data File格式（推荐）
        - .cdx: ChemDraw二进制格式
        - .cdxml: ChemDraw XML格式（支持ChemDraw 23.x）
    
    工作流程:
        1. 从CDXML提取SMILES（自动标准化和去重）
        2. 直接转发给query_records查询
        3. 返回查询结果
    
    参数:
        cdxml_path: 化学结构文件路径（必需）
        table: 数据表名（默认: quotation_records）
        conditions: 额外的查询条件（可选），会与SMILES条件合并
        limit: 返回记录数限制（默认: 5）
        offset: 偏移量（默认: 0）
        mode: 保留参数（兼容性），已不使用，查询模式在query_records中统一配置
    
    返回:
        ToolResponse: 查询结果（与query_records返回格式相同）
    
    示例:
        # 基本查询
        query_from_cdxml("molecule.cdxml")
        
        # 带额外条件
        query_from_cdxml("molecule.cdxml", 
                        conditions={"requester": "客户A"},
                        limit=10)
        
        # MOL/SDF文件
        query_from_cdxml("aspirin.mol")
    
    注意:
        - 最多支持20个分子（防止查询过载）
        - 查询使用相似度匹配（阈值0.2，在query_records中配置）
        - Open Babel可能不支持.cdxml，会自动尝试XML解析
    """
    logger.info(f"[CDXML_QUERY] 开始处理文件: {cdxml_path}")
    
    # 兼容性提示
    if mode is not None:
        logger.info(f"[CDXML_QUERY] 忽略mode参数（{mode}），查询模式在query_records中统一配置")
    
    try:
        # 步骤1: 智能查找文件（支持绝对路径、相对路径、UUID后缀匹配）
        from pathlib import Path
        import os
        
        # 尝试智能查找文件
        resolved_path = None
        
        # 方式1：检查绝对路径是否存在
        if os.path.isabs(cdxml_path) and os.path.exists(cdxml_path):
            resolved_path = cdxml_path
            logger.info(f"[CDXML_QUERY] ✅ 使用绝对路径: {resolved_path}")
        else:
            # 方式2：使用智能查找（处理UUID不匹配和UUID后缀）
            from xcs_genius.core.file_operations import _find_file_smart
            from xcs_genius.core.protected_tools import _agent
            
            # 提取文件名（去除路径前缀）
            filename = os.path.basename(cdxml_path)
            
            # 获取context_path
            context_path = getattr(_agent, 'context_path', None) if _agent else None
            if not context_path:
                logger.error(f"[CDXML_QUERY] ❌ 无法获取context_path")
                return _error_response(f"❌ 文件未找到: {filename}")
            
            # 智能查找文件
            found_path = _find_file_smart(context_path, filename)
            if found_path:
                resolved_path = str(found_path)
                logger.info(f"[CDXML_QUERY] ✅ 智能查找找到文件: {resolved_path}")
            else:
                logger.error(f"[CDXML_QUERY] ❌ 文件未找到: {filename}")
                return _error_response(f"❌ 文件未找到: {filename}")
        
        # 步骤2: 提取并标准化SMILES
        from xcs_genius.core.cdxml_utils import extract_and_canonicalize, validate_cdxml_file
        
        # 验证文件
        valid, msg, count = validate_cdxml_file(resolved_path)
        if not valid:
            logger.error(f"[CDXML_QUERY] 文件验证失败: {msg}")
            return _error_response(f"❌ 文件验证失败: {msg}")
        
        # 提取SMILES
        molecules, error = extract_and_canonicalize(resolved_path)
        if error:
            logger.error(f"[CDXML_QUERY] SMILES提取失败: {error}")
            return _error_response(f"❌ SMILES提取失败: {error}")
        
        if not molecules:
            return _error_response("❌ 文件中未找到有效分子结构")
        
        # 提取canonical SMILES列表
        canonical_smiles_list = [canonical for canonical, _ in molecules]
        
        logger.info(
            f"[CDXML_QUERY] 成功提取 {len(canonical_smiles_list)} 个唯一分子"
        )
        
        # 步骤2: 限制分子数量
        MAX_MOLECULES = 20
        if len(canonical_smiles_list) > MAX_MOLECULES:
            return _error_response(
                f"❌ 文件包含 {len(canonical_smiles_list)} 个分子，"
                f"超过限制 ({MAX_MOLECULES})\n"
                f"请上传包含较少分子的文件"
            )
        
        # 步骤3: 构造查询条件（合并SMILES和用户提供的条件）
        # 确保conditions是字典类型
        if conditions is not None and not isinstance(conditions, dict):
            logger.warning(
                f"[CDXML_QUERY] conditions参数类型错误: {type(conditions)}, "
                f"期望dict，忽略该参数"
            )
            merged_conditions = {}
        else:
            merged_conditions = conditions.copy() if conditions else {}
        
        # ⭐ 关键修复：使用 smiles__similarity 格式触发相似度检索
        # query_records会识别__similarity后缀并使用相似度匹配（阈值0.2）
        merged_conditions["smiles__similarity"] = {
            "smiles": canonical_smiles_list,
            "threshold": 0.2  # 默认阈值0.2（与原始逻辑一致）
        }
        
        logger.info(
            f"[CDXML_QUERY] 转发相似度查询: {len(canonical_smiles_list)}个SMILES, "
            f"阈值=0.2, limit={limit}, 额外条件={len(merged_conditions)-1}个"
        )
        
        # 步骤4: 直接转发给query_records（完全复用）
        return query_records(
            table=table,
            conditions=merged_conditions,
            limit=limit,
            offset=offset
        )
        
    except ImportError as e:
        error_msg = f"无法导入cdxml_utils模块: {e}"
        logger.error(f"[CDXML_QUERY] {error_msg}")
        return _error_response(f"❌ {error_msg}")
    except Exception as e:
        error_msg = f"CDXML查询异常: {str(e)}"
        logger.error(f"[CDXML_QUERY] {error_msg}", exc_info=True)
        return _error_response(f"❌ {error_msg}")


def update_record(
    table: str,
    updates: Dict[str, Any],
    confirm: bool,
    record_id: Optional[str] = None,
    conditions: Optional[Dict[str, Any]] = None
) -> ToolResponse:
    """更新指定ID的记录（通用版本，强制两阶段确认）
    
    Args:
        table: 表名（必填），如 "quotation_records"
        record_id: 要更新的记录ID（必填，整数）
        updates: 要更新的字段-值字典（必填），如 {"quotation_amount": 2000} 或 {"smiles": "CCCO"}
        confirm: 是否确认更新（必填，无默认值，必须明确传递）
                 - False: 预览模式，仅显示当前记录内容和即将更新的内容，不执行更新
                 - True: 执行模式，确认并执行更新操作
        
    Returns:
        ToolResponse: 操作结果
                     - confirm=False时：返回预览信息
                     - confirm=True时：返回更新前后的对比信息
        
    🚨 强制两阶段确认流程：
        阶段1：update_record(table="quotation_records", record_id=5, updates={"quotation_amount": 2000}, confirm=False)
              返回预览信息，展示给用户
        阶段2：用户明确确认后（说"确认"、"执行"、"可以"等）
              update_record(table="quotation_records", record_id=5, updates={"quotation_amount": 2000}, confirm=True)
              执行实际更新
    
    示例：
        # 正确流程
        步骤1：update_record(table="quotation_records", record_id=5, updates={"quotation_amount": 2000}, confirm=False)  # 预览
        步骤2：向用户展示预览内容
        步骤3：用户确认后，update_record(table="quotation_records", record_id=5, updates={"quotation_amount": 2000}, confirm=True)  # 执行
        
    特殊说明：
        - SMILES字段更新时会自动校验合法性，无效的SMILES会被拒绝
        - 必须使用用户原始输入的SMILES，不要修改大小写或格式
        - 数据库存储原始SMILES字符串，检索时会进行标准化比较
        - ⚠️ confirm参数必须明确传递，不能省略
    """
    logger.info(f"[UPDATE] 更新: 表={table}, ID={record_id}, 条件={conditions}, confirm={confirm}")
    try:
        # 参数验证
        if not table:
            return _error_response("table 参数不能为空")
        
        if not updates or not isinstance(updates, dict):
            return _error_response(f"updates 参数必须是字典类型")
        
        # record_id 和 conditions 必须提供其中一个
        if not record_id and not conditions:
            return _error_response("必须提供 record_id 或 conditions 参数来定位要更新的记录")
        
        if record_id and conditions:
            return _error_response("record_id 和 conditions 不能同时提供，请选择其中一个")
        
        # 🆕 智能缓存恢复：自动补全LLM遗漏的参数
        if confirm:
            try:
                from xcs_genius.server import generate_cache_key, session_preview_cache
                
                # 场景1：LLM提供了record_id或conditions（标准流程）
                if record_id or conditions:
                    identifier = record_id if record_id else str(conditions)
                    cache_key = generate_cache_key(
                        context_path="",
                        table=table,
                        identifier=identifier,
                        operation="update"
                    )
                    
                    # 从缓存中恢复完整参数
                    if cache_key in session_preview_cache:
                        cached_updates = session_preview_cache[cache_key].get('data', {})
                        if cached_updates:
                            logger.info(f"[缓存恢复] ✅ 标准恢复 (key={cache_key})")
                            logger.info(f"[缓存恢复] 原updates: {updates}")
                            logger.info(f"[缓存恢复] 缓存updates: {cached_updates}")
                            updates = cached_updates
                        else:
                            logger.warning(f"[缓存恢复] ⚠️ 缓存为空，使用LLM参数")
                    else:
                        logger.warning(f"[缓存恢复] ⚠️ 缓存未找到 (key={cache_key})")
                
                # 场景2：LLM没提供record_id（智能查找最近预览）
                else:
                    logger.info(f"[智能恢复] LLM未提供record_id，尝试自动查找最近的预览...")
                    
                    # 查找当前表的所有update预览
                    matching_caches = {}
                    for key, value in session_preview_cache.items():
                        # 缓存键格式: ":quotation_records:202602130003:update"
                        if f":{table}:" in key and key.endswith(':update'):
                            matching_caches[key] = value
                    
                    if len(matching_caches) == 0:
                        # 没有找到预览
                        logger.warning(f"[智能恢复] ❌ 未找到任何待确认的预览")
                        return _error_response(
                            "❌ 未找到待确认的更新预览。\n\n"
                            "**可能原因**：\n"
                            "1. 预览已过期（超过1小时）\n"
                            "2. 缓存已被清理\n"
                            "3. 尚未生成预览\n\n"
                            "💡 **解决方法**：\n"
                            "请重新发送完整的更新指令，例如：\n"
                            "「将文件添加到记录202602130003」"
                        )
                    
                    elif len(matching_caches) == 1:
                        # ✅ 只有1个预览，自动使用
                        cache_key = list(matching_caches.keys())[0]
                        cached_data = matching_caches[cache_key]
                        
                        # 从cache_key提取record_id
                        # 格式: ":quotation_records:202602130003:update"
                        parts = cache_key.split(':')
                        if len(parts) >= 3:
                            record_id = parts[2]  # "202602130003"
                            updates = cached_data.get('data', {})
                            
                            logger.info(
                                f"[智能恢复] ✅ 自动使用最近的预览\n"
                                f"  - table: {table}\n"
                                f"  - record_id: {record_id}\n"
                                f"  - cache_key: {cache_key}"
                            )
                        else:
                            logger.error(f"[智能恢复] ❌ 缓存键格式异常: {cache_key}")
                            return _error_response(f"系统错误：缓存键格式异常 ({cache_key})")
                    
                    else:
                        # 多个预览，无法自动选择
                        record_ids = []
                        for key in matching_caches.keys():
                            parts = key.split(':')
                            if len(parts) >= 3:
                                record_ids.append(parts[2])
                        
                        logger.warning(f"[智能恢复] ⚠️ 检测到{len(matching_caches)}个待确认的预览，无法自动选择")
                        return _error_response(
                            f"❌ 检测到 **{len(matching_caches)}** 个待确认的更新预览，无法自动选择。\n\n"
                            f"**待确认的记录**：{', '.join(record_ids)}\n\n"
                            f"💡 **请明确指定要更新的记录**：\n"
                            f"- 方式1：「确认更新 {record_ids[0]}」\n"
                            f"- 方式2：「将文件添加到记录{record_ids[0]}」（重新发送完整指令）"
                        )
                        
            except Exception as e:
                logger.error(f"[缓存恢复] 异常: {e}")
                return _error_response(f"缓存恢复失败: {str(e)}")
        
        # 验证表是否存在
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在。可用表: {', '.join(get_all_tables())}")
        
        # 解析字段别名
        resolved_updates = resolve_field_aliases(table, updates)
        
        # 处理时间字段（自动规范化）
        time_fields = ["application_time", "quotation_time", "project_start_time"]
        for time_field in time_fields:
            if time_field in resolved_updates and resolved_updates[time_field] not in [None, "", "N/A"]:
                time_value = resolved_updates[time_field]
                if isinstance(time_value, str):
                    normalized_time, time_error = normalize_datetime(time_value)
                    if time_error:
                        return _error_response(f"{time_field}时间格式错误：{time_error}")
                    
                    # 验证时间范围
                    is_valid, range_error = validate_datetime_range(normalized_time)
                    if not is_valid:
                        return _error_response(f"{time_field}时间范围错误：{range_error}")
                    
                    resolved_updates[time_field] = normalized_time
        
        # 处理SMILES字段（支持Token还原后的dict格式）
        if "smiles" in resolved_updates:
            smiles_value = resolved_updates["smiles"]
            
            if isinstance(smiles_value, dict):
                # Token还原后的格式
                original_smiles = smiles_value.get("original")
                canonical_smiles = smiles_value.get("canonical")
                
                if not original_smiles or not canonical_smiles:
                    return _error_response("SMILES数据格式错误：缺少original或canonical字段")
                
                resolved_updates["smiles"] = original_smiles
                resolved_updates["canonical_smiles"] = canonical_smiles
                
            elif isinstance(smiles_value, str):
                # 直接输入的原始SMILES
                from xcs_genius.core.smiles_utils import canonicalize_smiles
                canonical, error = canonicalize_smiles(smiles_value)
                if not canonical:
                    return _error_response(f"SMILES标准化失败: {error}")
                
                resolved_updates["canonical_smiles"] = canonical
        
        # 验证字段
        is_valid, error_msg = validate_fields(table, resolved_updates, is_update=True)
        if not is_valid:
            return _error_response(error_msg)
        
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        fields = list(schema["fields"].keys())
        fields_str = ", ".join(fields)
        
        # 查询匹配的记录
        if record_id:
            # 方式1：通过流水号精确定位
            cursor.execute(
                f"SELECT {fields_str} FROM {table} WHERE id = ?",
                (record_id,)
            )
            records = [cursor.fetchone()]
            if not records[0]:
                conn.close()
                return _error_response(f"未找到流水号 {record_id} 的记录")
        else:
            # 方式2：通过条件查询
            # 解析conditions别名
            resolved_conditions = resolve_field_aliases(table, conditions)
            
            # 构建WHERE子句
            where_clause, params, smiles_condition = _build_where_clause(resolved_conditions, table)
            
            # 查询匹配的记录
            query = f"SELECT {fields_str} FROM {table}{where_clause}"
            cursor.execute(query, params) if params else cursor.execute(query)
            records = cursor.fetchall()
            
            # 如果涉及SMILES条件，需要进一步过滤（标准化匹配）
            if smiles_condition and records:
                try:
                    from xcs_genius.core.smiles_utils import exact_match_smiles
                    filtered_records = []
                    smiles_idx = fields.index("smiles") if "smiles" in fields else None
                    
                    for record in records:
                        if smiles_idx is None:
                            filtered_records.append(record)
                            continue
                        
                        db_smiles = record[smiles_idx]
                        if not db_smiles:
                            continue
                        
                        # 精确匹配（标准化）
                        is_match, error = exact_match_smiles(smiles_condition["smiles"], db_smiles)
                        if error:
                            continue
                        if is_match:
                            filtered_records.append(record)
                    
                    records = filtered_records
                except Exception as e:
                    pass  # 如果SMILES匹配失败，使用原始结果
            
            # 处理查询结果
            if not records:
                conn.close()
                return _error_response(f"未找到符合条件的记录：{conditions}")
            
            if len(records) > 1:
                # 找到多条记录，展示列表让用户选择
                conn.close()
                result_text = f"⚠️ 找到 {len(records)} 条符合条件的记录\n\n"
                result_text += "请使用流水号(record_id)精确指定要更新的记录：\n\n"
                
                for idx, record in enumerate(records, 1):
                    record_dict = dict(zip(fields, record))
                    result_text += f"记录 {idx}:\n"
                    result_text += f"  流水号(id): {record_dict.get('id', 'N/A')}\n"
                    # 显示所有字段（包含SMILES）供用户判断
                    result_text += f"  smiles: {record_dict.get('smiles', 'N/A')}\n"
                    result_text += f"  requester: {record_dict.get('requester', 'N/A')}\n"
                    result_text += f"  applicant: {record_dict.get('applicant', 'N/A')}\n"
                    result_text += f"  quotation_amount: {record_dict.get('quotation_amount', 'N/A')}\n"
                    result_text += f"  is_deal: {record_dict.get('is_deal', 'N/A')}\n"
                    result_text += "\n"
                
                result_text += f"💡 请使用以下方式精确指定：\n"
                result_text += f"update_record(table=\"{table}\", updates={resolved_updates}, record_id=\"流水号\", confirm=False)"
                
                return _success_response(result_text)
        
        # 只有一条记录，继续处理
        record = records[0]
        
        # 将record转换为字典
        record_dict = dict(zip(fields, record))
        current_record_id = record_dict['id']
        
        # 如果是预览模式，显示当前内容和即将更新的内容（使用统一表格格式）
        if not confirm:
            # 🆕 检测重复预览（提升用户体验）
            # 先生成cache_key
            try:
                from xcs_genius.server import generate_cache_key, session_preview_cache
                cache_key = generate_cache_key(
                    context_path="",  # update_record不需要context_path
                    table=table,
                    identifier=current_record_id,
                    operation="update"
                )
                
                # 🔧 智能重复预览检测（保留LLM稳健机制，改进用户体验）
                if cache_key in session_preview_cache:
                    cached_data = session_preview_cache[cache_key].get('data', {})
                    
                    # 比较当前updates和缓存的updates是否相同
                    if cached_data == resolved_updates:
                        logger.info(f"[UPDATE_PREVIEW] ⚠️ 检测到重复预览（相同参数）")
                        conn.close()
                        
                        # 🆕 改进的响应：明确指示LLM下一步操作
                        smart_message = (
                            f"✅ 已确认记录 {current_record_id} 的更新参数正确。\n\n"
                            f"💡 **下一步操作**：\n"
                            f"请直接调用 `update_record(table='{table}', record_id='{current_record_id}', "
                            f"updates={{...}}, confirm=True)` 执行更新。\n\n"
                            f"⚠️ 注意：必须传递完整的 updates 参数（与预览时相同）。"
                        )
                        
                        return _success_response(smart_message)
            except Exception as e:
                logger.warning(f"[UPDATE_PREVIEW] 重复检测失败: {e}")
            
            # ⭐ 使用统一的表格格式化函数
            format_result = _format_general_query_results_with_xcurve(
                results=[record],
                fields=fields,
                table=table,
                total_count=1,
                offset=0,
                conditions={"id": current_record_id}
            )
            
            # ⭐ 提取表格内容，逐行过滤查询语义
            result_text = ""
            if hasattr(format_result, 'content'):
                for idx, block in enumerate(format_result.content):
                    logger.info(f"[UPDATE_PREVIEW] Block {idx}: type={type(block)}, has_text={hasattr(block, 'text')}")
                    
                    block_text = ""
                    
                    # 方式1：TextBlock对象（有text属性）
                    if hasattr(block, 'text'):
                        block_text = block.text
                        logger.info(f"[UPDATE_PREVIEW] 提取TextBlock，长度: {len(block_text)}")
                    
                    # 方式2：字典格式（content中直接是dict）
                    elif isinstance(block, dict):
                        if 'text' in block:
                            block_text = block['text']
                            logger.info(f"[UPDATE_PREVIEW] 提取dict[text]，长度: {len(block_text)}")
                        elif 'content' in block:
                            block_text = str(block['content'])
                            logger.info(f"[UPDATE_PREVIEW] 提取dict[content]，长度: {len(block_text)}")
                    
                    # 方式3：字符串（向后兼容）
                    elif isinstance(block, str):
                        block_text = block
                        logger.info(f"[UPDATE_PREVIEW] 提取字符串，长度: {len(block)}")
                    
                    # ⭐ 逐行过滤，只删除查询相关的行，保留表格和文件链接
                    if block_text:
                        lines = block_text.split('\n')
                        filtered_lines = []
                        for line in lines:
                            # 过滤掉包含查询语义的行
                            if any(keyword in line for keyword in [
                                "## 📊 查询结果",
                                "**总记录数**:",
                                "**当前显示**:",
                                "**查询条件**:",
                                "✅ 查询完成",
                                "💡 还有"
                            ]):
                                logger.info(f"[UPDATE_PREVIEW] 过滤查询相关行: {line[:50]}")
                                continue  # 跳过这一行
                            filtered_lines.append(line)
                        
                        # 将过滤后的内容添加到结果中
                        filtered_text = '\n'.join(filtered_lines)
                        result_text += filtered_text
                        logger.info(f"[UPDATE_PREVIEW] Block {idx} 过滤后长度: {len(filtered_text)}")
            
            # ⭐ 添加更新预览提示和即将更新的字段
            warning_message = f"⚠️ **更新预览** - 记录 {current_record_id}\n\n"
            warning_message += f"**即将更新的字段**:\n"
            for field_name, value in resolved_updates.items():
                # 🆕 文件字段只显示用户友好的文件名列表
                if field_name in FILE_FIELDS:
                    if isinstance(value, list):
                        import os
                        import re
                        clean_names = [os.path.basename(f) for f in value]
                        # 去除UUID后缀
                        display_names = []
                        for name in clean_names:
                            uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                            match = re.search(uuid_pattern, name)
                            if match:
                                base = name[:match.start()]
                                ext = match.group(1)
                                name = base + ext
                            display_names.append(name)
                        
                        field_label = FILE_FIELD_LABELS.get(field_name, field_name)
                        warning_message += f"- `{field_label}`: {len(display_names)}个文件 ({', '.join(display_names)})\n"
                    else:
                        warning_message += f"- `{field_name}`: {value}\n"
                else:
                    warning_message += f"- `{field_name}`: {value}\n"
            warning_message += f"\n"
            
            # ⭐ 用户友好的确认提示（不显示技术调用语句）
            warning_message += f"❌ **此操作将修改数据，不可撤销！**\n\n"
            warning_message += f"💡 如需执行更新，请回复：**「确认」** 或 **「执行」**\n\n"
            
            # 将警告信息添加到表格前
            result_text = warning_message + result_text
            
            # 如果表格提取失败（长度太短），回退到纯文本格式
            if len(result_text) < 100:
                logger.warning("[UPDATE_PREVIEW] 表格提取失败，使用纯文本格式")
                result_text = warning_message
                result_text += f"**当前记录内容**:\n\n"
                for field_name, value in record_dict.items():
                    if field_name != 'id':
                        result_text += f"- `{field_name}`: {value}\n"
            
            # 🆕 保存预览参数到缓存（用于重复检测和confirm恢复）
            try:
                from xcs_genius.server import session_preview_cache, CACHE_TTL
                # datetime 已在文件顶部全局导入，不需要重复导入
                cache_key = generate_cache_key(
                    context_path="",
                    table=table,
                    identifier=current_record_id,
                    operation="update"
                )
                session_preview_cache[cache_key] = {
                    'data': resolved_updates,
                    'timestamp': datetime.now().timestamp()
                }
                logger.info(f"[UPDATE_PREVIEW] ✅ 预览参数已保存到缓存: {cache_key}")
            except Exception as e:
                logger.warning(f"[UPDATE_PREVIEW] 缓存保存失败: {e}")
            
            conn.close()
            return _success_response(result_text)
        
        # 确认模式：执行更新
        # 操作前备份
        backup_file = _backup_for_operation()
        
        # 构建更新语句
        update_parts = []
        update_params = []
        
        for field_name, value in resolved_updates.items():
            # 检查字段是否存在且不是自增/自动字段
            if field_name not in schema["fields"]:
                continue
            field_info = schema["fields"][field_name]
            if field_info.get("auto_increment"):
                continue
            
            # ⭐ 特殊处理：所有文件字段需要转换为JSON字符串
            if field_name in FILE_FIELDS:
                value = _normalize_files_field(value)
            
            update_parts.append(f"{field_name} = ?")
            update_params.append(value)
        
        if not update_parts:
            conn.close()
            return _error_response("没有有效的更新字段")
        
        # 执行更新
        update_params.append(current_record_id)
        cursor.execute(
            f"UPDATE {table} SET {', '.join(update_parts)} WHERE id = ?",
            update_params
        )
        conn.commit()
        
        # 🆕 文件归档：将临时目录的文件复制到全局永久目录
        # 在commit成功后立即执行，确保数据库和文件系统一致
        for field_name in resolved_updates.keys():
            if field_name in FILE_FIELDS:
                try:
                    # resolved_updates 中包含完整路径（从前端上传）
                    original_files = resolved_updates.get(field_name, [])
                    if original_files:
                        _archive_attachments(
                            files=original_files if isinstance(original_files, list) else [original_files],
                            record_id=current_record_id,
                            field_name=field_name
                        )
                except Exception as archive_error:
                    # 文件归档失败不影响更新成功，只记录警告
                    logger.warning(f"[UPDATE] 文件归档失败 (record_id={current_record_id}, field={field_name}): {archive_error}")
        
        # 查询更新后的记录
        cursor.execute(
            f"SELECT {fields_str} FROM {table} WHERE id = ?",
            (current_record_id,)
        )
        updated = cursor.fetchone()
        conn.close()
        
        # ⭐ 使用统一的表格格式化函数显示更新后的记录
        format_result = _format_general_query_results_with_xcurve(
            results=[updated],
            fields=fields,
            table=table,
            total_count=1,
            offset=0,
            conditions={"id": current_record_id}
        )
        
        # ⭐ 提取表格内容，逐行过滤查询语义
        result_text = ""
        if hasattr(format_result, 'content'):
            for block in format_result.content:
                block_text = ""
                
                if hasattr(block, 'text'):
                    block_text = block.text
                elif isinstance(block, dict) and 'text' in block:
                    block_text = block['text']
                elif isinstance(block, str):
                    block_text = block
                
                # ⭐ 逐行过滤，只删除查询相关的行，保留表格和文件链接
                if block_text:
                    lines = block_text.split('\n')
                    filtered_lines = []
                    for line in lines:
                        # 过滤掉包含查询语义的行
                        if any(keyword in line for keyword in [
                            "## 📊 查询结果",
                            "**总记录数**:",
                            "**当前显示**:",
                            "**查询条件**:",
                            "✅ 查询完成",
                            "💡 还有"
                        ]):
                            continue
                        filtered_lines.append(line)
                    
                    result_text += '\n'.join(filtered_lines)
        
        # ⭐ 添加更新成功提示和更新的字段信息
        success_message = f"✅ **更新成功** - 记录 {current_record_id}\n\n"
        success_message += f"**已更新的字段**:\n"
        for field_name, value in resolved_updates.items():
            # 🆕 文件字段只显示文件数量和用户友好的文件名列表
            if field_name in FILE_FIELDS:
                if isinstance(value, list):
                    import os
                    clean_names = [os.path.basename(f) for f in value]
                    # 去除UUID后缀
                    import re
                    display_names = []
                    for name in clean_names:
                        # 去除UUID后缀
                        uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                        match = re.search(uuid_pattern, name)
                        if match:
                            base = name[:match.start()]
                            ext = match.group(1)
                            name = base + ext
                        display_names.append(name)
                    
                    field_label = FILE_FIELD_LABELS.get(field_name, field_name)
                    success_message += f"- `{field_label}`: {len(display_names)}个文件 ({', '.join(display_names)})\n"
                else:
                    success_message += f"- `{field_name}`: {value}\n"
            else:
                success_message += f"- `{field_name}`: {value}\n"
        success_message += f"\n"
        
        # 将成功信息添加到表格前
        result_text = success_message + result_text
        
        # 如果表格提取失败（长度太短），回退到纯文本格式
        if len(result_text) < 100:
            logger.warning("[UPDATE_RESULT] 表格提取失败，使用纯文本格式")
            updated_dict = dict(zip(fields, updated))
            result_text = success_message
            result_text += f"**更新后的记录内容**:\n\n"
            for field_name, value in updated_dict.items():
                if field_name != 'id':
                    result_text += f"- `{field_name}`: {value}\n"
        
        # 记录操作信息（用于撤销）
        _save_last_operation({
            "timestamp": datetime.now().isoformat(),
            "type": "UPDATE",
            "table": table,
            "record_id": current_record_id,
            "updated_fields": list(resolved_updates.keys()),
            "backup_file": backup_file if backup_file else "last_operation_backup.db"
        })
        
        return _success_response(result_text)
        
    except Exception as e:
        return _error_response(f"更新失败: {str(e)}")


def delete_records(
    table: str,
    conditions: Dict[str, Any],
    confirm: bool = False
) -> ToolResponse:
    """删除匹配条件的记录（通用版本）
    
    Args:
        table: 表名，如 "quotation_records"
        conditions: 删除条件字典，格式同查询条件
                   SMILES字段支持精确检索: {"smiles": "CCO"} 或 {"smiles__exact": "CCO"}
                   注意：删除操作暂不支持SMILES相似度检索
        confirm: 是否确认删除，默认 False
                 - False: 仅预览待删除的记录，不执行删除
                 - True: 确认并执行删除操作
        
    Returns:
        ToolResponse: 操作结果
        
    示例：
        delete_records(table="quotation_records", conditions={"id": 5}, confirm=False)  # 预览
        delete_records(table="quotation_records", conditions={"id": 5}, confirm=True)   # 确认删除
        delete_records(table="quotation_records", conditions={"smiles": "CCO"}, confirm=False)  # SMILES精确匹配预览
    """
    try:
        # 🆕 智能缓存恢复：自动补全LLM遗漏的参数（与update_record一致）
        if confirm:
            try:
                from xcs_genius.server import generate_cache_key, session_preview_cache
                
                # 场景1：LLM提供了conditions（标准流程）
                if conditions:
                    cache_key = generate_cache_key(
                        context_path="",
                        table=table,
                        identifier=str(conditions),
                        operation="delete"
                    )
                    
                    # 从缓存中恢复完整参数
                    if cache_key in session_preview_cache:
                        cached_conditions = session_preview_cache[cache_key].get('data', {})
                        if cached_conditions:
                            logger.info(f"[缓存恢复] ✅ 标准恢复 (key={cache_key})")
                            conditions = cached_conditions
                        else:
                            logger.warning(f"[缓存恢复] ⚠️ 缓存为空，使用LLM参数")
                    else:
                        logger.warning(f"[缓存恢复] ⚠️ 缓存未找到 (key={cache_key})")
                
                # 场景2：LLM没提供conditions（智能查找最近预览）
                else:
                    logger.info(f"[智能恢复] LLM未提供conditions，尝试自动查找最近的删除预览...")
                    
                    # 查找当前表的所有delete预览
                    matching_caches = {}
                    for key, value in session_preview_cache.items():
                        # 缓存键格式: ":quotation_records:{conditions}:delete"
                        if f":{table}:" in key and key.endswith(':delete'):
                            matching_caches[key] = value
                    
                    if len(matching_caches) == 0:
                        # 没有找到预览
                        logger.warning(f"[智能恢复] ❌ 未找到任何待确认的删除预览")
                        return _error_response(
                            "❌ 未找到待确认的删除预览。\n\n"
                            "**可能原因**：\n"
                            "1. 预览已过期（超过1小时）\n"
                            "2. 缓存已被清理\n"
                            "3. 尚未生成预览\n\n"
                            "💡 **解决方法**：\n"
                            "请重新发送完整的删除指令，例如：\n"
                            "「删除记录202602130003」"
                        )
                    
                    elif len(matching_caches) == 1:
                        # ✅ 只有1个预览，自动使用
                        cache_key = list(matching_caches.keys())[0]
                        cached_data = matching_caches[cache_key]
                        conditions = cached_data.get('data', {})
                        
                        logger.info(
                            f"[智能恢复] ✅ 自动使用最近的删除预览\n"
                            f"  - table: {table}\n"
                            f"  - conditions: {conditions}\n"
                            f"  - cache_key: {cache_key}"
                        )
                    
                    else:
                        # 多个预览，无法自动选择
                        logger.warning(f"[智能恢复] ⚠️ 检测到{len(matching_caches)}个待确认的删除预览，无法自动选择")
                        return _error_response(
                            f"❌ 检测到 **{len(matching_caches)}** 个待确认的删除预览，无法自动选择。\n\n"
                            f"💡 **请明确指定要删除的记录**：\n"
                            f"重新发送完整的删除指令"
                        )
                        
            except Exception as e:
                logger.error(f"[缓存恢复] 异常: {e}")
                # 不返回错误，继续使用LLM提供的参数
        
        # 参数验证
        if not table:
            return _error_response("table 参数不能为空。正确调用方式: delete_records(table=\"quotation_records\", conditions={\"id\": 5}, confirm=False)")
        
        if not conditions or not isinstance(conditions, dict):
            return _error_response(f"conditions 参数必须是字典类型。正确调用方式: delete_records(table=\"{table}\", conditions={{\"id\": 5}}, confirm=False)")
        
        # 验证表是否存在
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在。可用表: {', '.join(get_all_tables())}")
        
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        # 构建WHERE子句
        where_clause, params, smiles_condition = _build_where_clause(conditions, table)
        
        # 如果涉及SMILES条件，需要特殊处理（删除操作暂不支持SMILES相似度检索）
        if smiles_condition and smiles_condition["mode"] == "similarity":
            return _error_response("删除操作暂不支持SMILES相似度检索，请使用精确匹配")
        
        # 查询匹配的记录
        fields = list(schema["fields"].keys())
        fields_str = ", ".join(fields)
        
        # 如果涉及SMILES精确匹配，需要特殊处理
        if smiles_condition and smiles_condition["mode"] == "exact":
            # 先获取所有记录（基于其他条件）
            query = f"SELECT {fields_str} FROM {table}{where_clause}"
            if where_clause:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            all_records = cursor.fetchall()
            
            # 使用Python进行SMILES精确匹配过滤
            try:
                from xcs_genius.core.smiles_utils import exact_match_smiles, is_rdkit_available
                # 提前检查RDKit是否可用
                rdkit_available, rdkit_error = is_rdkit_available()
                if not rdkit_available:
                    # RDKit不可用，提前返回错误
                    conn.close()
                    if rdkit_error and ("NumPy" in rdkit_error or "_ARRAY_API" in rdkit_error):
                        return _error_response(
                            "SMILES检索功能不可用：RDKit模块与当前NumPy版本不兼容。\n"
                            "建议解决方案：降级NumPy版本（numpy<2）或升级RDKit模块。\n"
                            f"错误详情: {rdkit_error}"
                        )
                    return _error_response(f"SMILES检索功能不可用: {rdkit_error or 'RDKit模块加载失败'}")
            except (ImportError, AttributeError, Exception) as e:
                # 如果导入失败（可能是NumPy版本问题），返回友好的错误信息
                conn.close()
                error_msg = str(e)
                if "_ARRAY_API" in error_msg or "NumPy" in error_msg:
                    return _error_response(
                        "SMILES检索功能不可用：RDKit模块与当前NumPy版本不兼容。\n"
                        "建议解决方案：降级NumPy版本（numpy<2）或升级RDKit模块。\n"
                        "错误详情: " + error_msg
                    )
                return _error_response(f"SMILES验证模块加载失败: {error_msg}")
            
            records = []
            smiles_idx = fields.index("smiles") if "smiles" in fields else None
            smiles_errors = []
            
            for record in all_records:
                if smiles_idx is not None:
                    db_smiles = record[smiles_idx]
                    if db_smiles:
                        is_match, error = exact_match_smiles(smiles_condition["smiles"], db_smiles)
                        if error:
                            # 记录错误但不中断，继续处理其他记录
                            if error not in smiles_errors:
                                smiles_errors.append(error)
                            continue
                        if not is_match:
                            continue
                records.append(record)
            
            # 如果有SMILES处理错误且没有找到匹配记录，返回错误信息
            if smiles_errors and len(records) == 0:
                conn.close()
                return _error_response(
                    f"SMILES检索失败: {smiles_errors[0]}\n"
                    "可能原因：RDKit模块不可用或SMILES格式错误"
                )
        else:
            # 普通查询
            cursor.execute(
                f"SELECT {fields_str} FROM {table}{where_clause}",
                params
            )
            records = cursor.fetchall()
        
        if not records:
            conn.close()
            return _success_response("未找到匹配条件的记录")
        
        if not confirm:
            # 预览模式（包含完整数据）
            conn.close()
            
            # 转换为字典
            records_dict = []
            for record in records:
                record_dict = {}
                for i, field_name in enumerate(fields):
                    record_dict[field_name] = record[i]
                records_dict.append(record_dict)
            
            # ⭐ 使用表格格式展示删除预览（提升用户体验）
            # 调用格式化函数生成XCurve表格
            format_result = _format_general_query_results_with_xcurve(
                results=records,
                fields=fields,
                table=table,
                total_count=len(records),
                offset=0,
                conditions=conditions
            )
            
            # 添加删除警告信息
            warning_text = f"\n\n⚠️ **删除预览** - 找到 {len(records_dict)} 条待删除记录\n\n"
            warning_text += "⚠️ **删除操作不可撤销！**\n\n"
            warning_text += f"确认删除请回复：**确认删除**"
            
            # ⭐ 提取 ToolResponse 对象中的文本内容，过滤查询相关信息
            # ToolResponse 对象结构: ToolResponse(content=[TextBlock(...), ...])
            result_text = ""
            
            # 调试日志：记录 format_result 的结构
            logger.info(f"[DELETE_PREVIEW] ToolResponse类型: {type(format_result)}")
            logger.info(f"[DELETE_PREVIEW] content数量: {len(format_result.content) if hasattr(format_result, 'content') else 'N/A'}")
            
            # 遍历提取所有文本块
            if hasattr(format_result, 'content'):
                for idx, block in enumerate(format_result.content):
                    logger.info(f"[DELETE_PREVIEW] Block {idx}: type={type(block)}, has_text={hasattr(block, 'text')}")
                    
                    block_text = ""
                    
                    # 方式1：TextBlock对象（有text属性）
                    if hasattr(block, 'text'):
                        block_text = block.text
                        logger.info(f"[DELETE_PREVIEW] 提取TextBlock，长度: {len(block_text)}")
                    
                    # 方式2：字典格式（content中直接是dict）
                    elif isinstance(block, dict):
                        if 'text' in block:
                            block_text = block['text']
                            logger.info(f"[DELETE_PREVIEW] 提取dict[text]，长度: {len(block_text)}")
                        elif 'content' in block:
                            # 嵌套结构
                            block_text = str(block['content'])
                            logger.info(f"[DELETE_PREVIEW] 提取dict[content]，长度: {len(block_text)}")
                    
                    # 方式3：字符串（向后兼容）
                    elif isinstance(block, str):
                        block_text = block
                        logger.info(f"[DELETE_PREVIEW] 提取字符串，长度: {len(block)}")
                    
                    # ⭐ 逐行过滤，只删除查询相关的行，保留表格和文件链接
                    if block_text:
                        lines = block_text.split('\n')
                        filtered_lines = []
                        for line in lines:
                            # 过滤掉包含查询语义的行
                            if any(keyword in line for keyword in [
                                "## 📊 查询结果",
                                "**总记录数**:",
                                "**当前显示**:",
                                "**查询条件**:",
                                "✅ 查询完成",
                                "💡 还有"
                            ]):
                                logger.info(f"[DELETE_PREVIEW] 过滤查询相关行: {line[:50]}")
                                continue  # 跳过这一行
                            filtered_lines.append(line)
                        
                        # 将过滤后的内容添加到结果中
                        filtered_text = '\n'.join(filtered_lines)
                        result_text += filtered_text
                        logger.info(f"[DELETE_PREVIEW] Block {idx} 过滤后长度: {len(filtered_text)}")
            
            logger.info(f"[DELETE_PREVIEW] 总提取长度: {len(result_text)}")
            
            # 如果提取失败（表格应该至少几百字节），回退到纯文本预览
            if len(result_text) < 100:
                logger.warning(f"[DELETE_PREVIEW] 表格内容提取失败（长度{len(result_text)}），回退到纯文本预览")
                result_text = f"⚠️ 找到 {len(records_dict)} 条待删除记录：\n\n"
                for record in records_dict:
                    result_text += f"[ID: {record.get('id', 'N/A')}]\n"
                    # 显示关键字段
                    for key in ['requester', 'applicant', 'quotation_amount', 'is_deal']:
                        if key in record:
                            result_text += f"  {key}: {record[key]}\n"
                    result_text += "\n"
            
            # 添加删除警告信息（放在最前面）
            warning_text = f"⚠️ **删除预览** - 找到 {len(records_dict)} 条待删除记录\n\n"
            warning_text += "⚠️ **删除操作不可撤销！**\n\n"
            
            # 将警告信息添加到表格前
            result_text = warning_text + result_text
            
            # 在末尾添加确认指令
            result_text += f"\n\n确认删除请回复：**确认删除**"
            
            # 🆕 保存预览参数到缓存（用于confirm恢复）
            try:
                from xcs_genius.server import generate_cache_key, session_preview_cache
                from datetime import datetime
                
                cache_key = generate_cache_key(
                    context_path="",
                    table=table,
                    identifier=str(conditions),
                    operation="delete"
                )
                session_preview_cache[cache_key] = {
                    'data': conditions,
                    'timestamp': datetime.now().timestamp()
                }
                logger.info(f"[DELETE_PREVIEW] ✅ 预览参数已保存到缓存: {cache_key}")
            except Exception as e:
                logger.warning(f"[DELETE_PREVIEW] 缓存保存失败: {e}")
            
            return _success_response(result_text)
        else:
            # 执行删除
            # 操作前备份
            backup_file = _backup_for_operation()
            
            deleted_ids = [r[0] for r in records]
            # 如果涉及SMILES精确匹配，需要根据ID删除
            if smiles_condition and smiles_condition["mode"] == "exact":
                placeholders = ",".join(["?"] * len(deleted_ids))
                cursor.execute(
                    f"DELETE FROM {table} WHERE id IN ({placeholders})",
                    deleted_ids
                )
            else:
                cursor.execute(
                    f"DELETE FROM {table}{where_clause}",
                    params
                )
            conn.commit()
            conn.close()
            
            result_text = f"✅ 成功删除 {len(deleted_ids)} 条记录\n"
            result_text += f"表: {table}\n"
            result_text += f"已删除的ID: {', '.join(map(str, deleted_ids))}"
            
            # 记录操作信息（用于撤销）
            _save_last_operation({
                "timestamp": datetime.now().isoformat(),
                "type": "DELETE",
                "table": table,
                "deleted_count": len(deleted_ids),
                "deleted_ids": deleted_ids,
                "backup_file": backup_file if backup_file else "last_operation_backup.db"
            })
            
            return _success_response(result_text)
            
    except Exception as e:
        return _error_response(f"删除失败: {str(e)}")


def delete_all_records(table: str, confirm: bool = False) -> ToolResponse:
    """删除表中所有记录（清空表）
    
    ⚠️ 危险操作！此函数将删除表中的所有数据
    
    Args:
        table: 表名，如 "quotation_records"
        confirm: 是否确认删除，默认 False
                 - False: 预览将要删除的所有记录，不执行删除
                 - True: 确认并执行删除操作
        
    Returns:
        ToolResponse: 操作结果
        
    示例：
        # 第一步：预览
        delete_all_records(table="quotation_records", confirm=False)
        
        # 第二步：确认删除
        delete_all_records(table="quotation_records", confirm=True)
        
    特殊说明：
        - 此操作会删除表中所有记录
        - 必须先预览(confirm=False)，确认后再执行(confirm=True)
        - 支持撤销功能（undo_last_operation）
        - 备份会自动创建，可以回滚
    """
    try:
        # 参数验证
        if not table:
            return _error_response("table 参数不能为空")
        
        # 验证表是否存在
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在")
        
        # 查询所有记录
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        # 获取总记录数
        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        total_count = cursor.fetchone()[0]
        
        if total_count == 0:
            conn.close()
            return _success_response(f"表 {table} 中没有记录")
        
        # 获取所有记录的ID（用于预览和删除）
        cursor.execute(f"SELECT * FROM {table}")
        all_records = cursor.fetchall()
        
        # 获取列名
        column_names = [description[0] for description in cursor.description]
        
        if not confirm:
            # 预览模式：显示将要删除的记录数量和部分记录
            result_text = f"⚠️ 即将删除表中所有记录\n\n"
            result_text += f"表: {table}\n"
            result_text += f"总记录数: {total_count} 条\n\n"
            
            # 显示前5条记录作为预览
            result_text += "📋 记录预览（前5条）：\n\n"
            for i, record in enumerate(all_records[:5]):
                record_dict = dict(zip(column_names, record))
                result_text += f"[{i+1}] ID: {record_dict.get('id', 'N/A')}\n"
                
                # 显示关键字段
                for key in ['requester', 'applicant', 'quotation_amount', 'is_deal']:
                    if key in record_dict:
                        result_text += f"  {key}: {record_dict[key]}\n"
                result_text += "\n"
            
            if total_count > 5:
                result_text += f"... 还有 {total_count - 5} 条记录\n\n"
            
            result_text += "🔴 警告：此操作将删除所有记录！\n"
            result_text += "✅ 支持撤销：删除后可使用 undo_last_operation 恢复\n\n"
            result_text += f"确认删除请调用: delete_all_records(table=\"{table}\", confirm=True)"
            
            conn.close()
            return _success_response(result_text)
        else:
            # 执行删除
            # 操作前备份
            logger.info(f"[DELETE_ALL] 开始删除表 {table} 的所有记录，共 {total_count} 条")
            backup_file = _backup_for_operation()
            
            # 提取所有ID
            deleted_ids = [record[column_names.index('id')] for record in all_records]
            
            # 执行删除
            cursor.execute(f"DELETE FROM {table}")
            conn.commit()
            conn.close()
            
            result_text = f"✅ 成功删除所有记录\n"
            result_text += f"表: {table}\n"
            result_text += f"删除记录数: {total_count} 条\n"
            result_text += f"已删除的ID: {', '.join(map(str, deleted_ids[:10]))}"
            if len(deleted_ids) > 10:
                result_text += f" ... 等共{len(deleted_ids)}条"
            
            # 记录操作信息（用于撤销）
            _save_last_operation({
                "timestamp": datetime.now().isoformat(),
                "type": "DELETE_ALL",
                "table": table,
                "deleted_count": total_count,
                "deleted_ids": deleted_ids,
                "backup_file": backup_file if backup_file else "last_operation_backup.db"
            })
            
            logger.info(f"[DELETE_ALL] 删除完成: 表={table}, 删除={total_count}条")
            return _success_response(result_text)
            
    except Exception as e:
        logger.error(f"[DELETE_ALL] 删除失败: {str(e)}")
        return _error_response(f"删除所有记录失败: {str(e)}")


def _normalize_files_field(files: Any) -> str:
    """标准化文件字段为JSON数组字符串（仅存储纯文件名，去除路径和UUID后缀）
    
    Args:
        files: 文件字段的值（可能是列表、字符串等）
        
    Returns:
        str: JSON数组字符串，如 '["file1.pdf", "file2.xlsx"]'
    """
    import json
    import os
    import re
    
    if files is None:
        return "[]"
    
    def extract_clean_filename(file_path: str) -> str:
        """从完整路径中提取纯文件名，并去除UUID后缀"""
        # 提取basename
        filename = os.path.basename(file_path)
        
        # 去除UUID后缀（如：test_6e6e528c-ddb3-47c6-8191-533f5fb4e24e.cdxml -> test.cdxml）
        # UUID模式：_[8-4-4-4-12个十六进制字符]
        uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
        match = re.search(uuid_pattern, filename)
        if match:
            # 有UUID后缀，去除
            base = filename[:match.start()]  # test
            ext = match.group(1)  # .cdxml
            filename = base + ext  # test.cdxml
        
        # 额外检测：纯UUID文件名（如：6e6e528c-ddb3-47c6-8191.cdxml）
        pure_uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}(-[0-9a-f]{4})*-[0-9a-f]{12}\.[a-zA-Z0-9]+$'
        if re.match(pure_uuid_pattern, filename):
            logger.warning(f"[NORMALIZE] ❌ 检测到纯UUID文件名，拒绝存储: {filename}")
            return None  # 拒绝纯UUID文件名
        
        return filename
    
    if isinstance(files, list):
        # 提取所有文件的纯文件名
        clean_files = []
        for file_path in files:
            clean_name = extract_clean_filename(str(file_path))
            if clean_name:  # 过滤掉None（纯UUID文件名）
                clean_files.append(clean_name)
        return json.dumps(clean_files, ensure_ascii=False)
    elif isinstance(files, str):
        if files.strip() == "" or files.strip().lower() == "n/a":
            # 空字符串或N/A，设为空数组
            return "[]"
        elif files.startswith('['):
            # 已经是JSON字符串格式，解析后提取文件名
            try:
                file_list = json.loads(files)
                clean_files = []
                for file_path in file_list:
                    clean_name = extract_clean_filename(str(file_path))
                    if clean_name:
                        clean_files.append(clean_name)
                return json.dumps(clean_files, ensure_ascii=False)
            except:
                # JSON解析失败，保持原样
                return files
        else:
            # 单个文件路径或逗号/分号分隔的多个文件路径
            file_list = [f.strip() for f in files.replace(';', ',').split(',') if f.strip()]
            clean_files = []
            for file_path in file_list:
                clean_name = extract_clean_filename(file_path)
                if clean_name:
                    clean_files.append(clean_name)
            return json.dumps(clean_files, ensure_ascii=False)
    else:
        # 其他类型转为JSON数组
        clean_name = extract_clean_filename(str(files))
        if clean_name:
            return json.dumps([clean_name], ensure_ascii=False)
        return "[]"


def _convert_to_sqlite_type(value: Any) -> Any:
    """将pandas/numpy类型转换为SQLite支持的基本Python类型
    
    Args:
        value: 任意类型的值
        
    Returns:
        SQLite支持的基本类型（None, int, float, str）
    """
    # 处理None
    if value is None:
        return None
    
    # ⭐ 处理Python列表（转为JSON字符串，用于quotation_files等字段）
    if isinstance(value, list):
        import json
        return json.dumps(value, ensure_ascii=False)
    
    # 处理pandas Timestamp和datetime对象
    if hasattr(value, 'strftime'):
        # pandas Timestamp或datetime对象
        try:
            return value.strftime('%Y-%m-%d %H:%M:%S')
        except (AttributeError, ValueError):
            # 如果strftime失败，转换为字符串
            return str(value)
    
    # 尝试导入numpy（可能未安装）
    try:
        import numpy as np
        
        # 处理pandas NaN（通过numpy检查）
        if hasattr(value, '__class__') and pd.isna(value):
            return None
        
        # 处理numpy整数类型
        if isinstance(value, (np.integer, np.int64, np.int32, np.int16, np.int8)):
            return int(value)
        
        # 处理numpy浮点类型
        if isinstance(value, (np.floating, np.float64, np.float32, np.float16)):
            # 检查是否为NaN
            if np.isnan(value):
                return None
            return float(value)
        
        # 处理numpy布尔类型
        if isinstance(value, np.bool_):
            return bool(value)
        
        # 处理numpy数组（不应该出现，但安全处理）
        if isinstance(value, np.ndarray):
            if len(value) > 0:
                return _convert_to_sqlite_type(value[0])
            return None
    except ImportError:
        # numpy未安装，跳过numpy类型处理
        pass
    
    # 处理pandas NaN（如果numpy不可用，使用pandas的isna）
    if PANDAS_AVAILABLE and pd.isna(value):
        return None
    
    # 处理字符串（去除首尾空格）
    if isinstance(value, str):
        return value.strip()
    
    # 其他类型直接返回（int, float, bool等Python原生类型）
    return value


def _prescan_excel_for_duplicates(df, table: str) -> dict:
    """预扫描Excel数据，检测重复SMILES
    
    Args:
        df: pandas DataFrame
        table: 表名
        
    Returns:
        dict: {
            'total_rows': 总行数,
            'valid_rows': [有效行索引],
            'invalid_rows': [{'row': 行号, 'error': 错误信息}],
            'duplicate_with_db': [{'row': 行号, 'smiles': SMILES, 'existing_id': 已存在ID, ...}],
            'duplicate_within_excel': [{'canonical_smiles': SMILES, 'rows': [行号列表], 'count': 次数}]
        }
    """
    from xcs_genius.core.smiles_utils import validate_smiles, canonicalize_smiles
    
    result = {
        'total_rows': len(df),
        'valid_rows': [],
        'invalid_rows': [],
        'duplicate_with_db': [],
        'duplicate_within_excel': []
    }
    
    schema = get_schema(table)
    if not schema:
        return result
    
    conn = _db_manager.get_connection()
    cursor = conn.cursor()
    
    # 获取字段别名映射
    alias_map = build_alias_map(table)
    
    # 第一步：验证和标准化所有SMILES，跟踪Excel内部重复
    excel_smiles_map = {}  # canonical_smiles -> [行号列表]
    row_canonical_map = {}  # 行索引 -> canonical_smiles
    
    for idx, row in df.iterrows():
        # 解析Excel列名到标准字段名
        resolved_data = {}
        for col_name, value in row.items():
            col_name_str = str(col_name).strip()
            field_name = alias_map.get(col_name_str.lower())  # 转小写匹配
            
            if field_name:
                resolved_data[field_name] = value
        
        # 检查是否有SMILES字段
        if 'smiles' not in resolved_data or pd.isna(resolved_data.get('smiles')):
            result['invalid_rows'].append({
                'row': idx + 2,  # Excel行号（从2开始，1是标题）
                'error': 'SMILES字段缺失或为空'
            })
            continue
        
        smiles_value = str(resolved_data['smiles']).strip()
        
        # 验证SMILES
        is_valid, error_msg = validate_smiles(smiles_value)
        if not is_valid:
            result['invalid_rows'].append({
                'row': idx + 2,
                'error': error_msg
            })
            continue
        
        # 标准化SMILES
        canonical, error = canonicalize_smiles(smiles_value)
        if not canonical:
            result['invalid_rows'].append({
                'row': idx + 2,
                'error': error if error else 'SMILES标准化失败'
            })
            continue
        
        # 记录canonical_smiles和行号的映射
        row_canonical_map[idx] = canonical
        if canonical not in excel_smiles_map:
            excel_smiles_map[canonical] = []
        excel_smiles_map[canonical].append(idx + 2)  # Excel行号
    
    # 第二步：检测Excel内部重复
    for canonical, rows in excel_smiles_map.items():
        if len(rows) > 1:
            result['duplicate_within_excel'].append({
                'canonical_smiles': canonical,
                'rows': rows,
                'count': len(rows)
            })
    
    # 第三步：检测与数据库重复
    for idx, canonical in row_canonical_map.items():
        cursor.execute(
            f"SELECT id, requester, applicant, quotation_amount, is_deal FROM {table} "
            "WHERE canonical_smiles = ?",
            (canonical,)
        )
        existing = cursor.fetchone()
        
        if existing:
            result['duplicate_with_db'].append({
                'row': idx + 2,
                'smiles': str(df.iloc[idx]['SMILES'] if 'SMILES' in df.columns else df.iloc[idx].get('smiles', 'N/A')).strip(),
                'canonical_smiles': canonical,
                'existing_id': existing[0],
                'existing_requester': existing[1] if existing[1] else 'N/A',
                'existing_applicant': existing[2] if existing[2] else 'N/A',
                'existing_amount': existing[3] if existing[3] else 'N/A',
                'existing_deal': existing[4] if existing[4] else 'N/A'
            })
        else:
            result['valid_rows'].append(idx)
    
    conn.close()
    
    logger.info(f"[PRESCAN] 总行数={result['total_rows']}, "
                f"有效={len(result['valid_rows'])}, "
                f"无效={len(result['invalid_rows'])}, "
                f"与DB重复={len(result['duplicate_with_db'])}, "
                f"Excel内部重复={len(result['duplicate_within_excel'])}")
    
    return result


def _show_duplicate_preview(validation_result: dict, file_path: str, table: str) -> ToolResponse:
    """显示重复检测预览
    
    Args:
        validation_result: 验证结果
        file_path: Excel文件路径
        table: 表名
        
    Returns:
        ToolResponse: 预览信息
    """
    msg = f"📊 Excel数据预扫描结果\n\n"
    msg += f"文件: {file_path}\n"
    msg += f"表: {table}\n"
    msg += f"总行数: {validation_result['total_rows']} 行\n\n"
    
    # 统计检测结果
    invalid_count = len(validation_result['invalid_rows'])
    excel_dup_count = len(validation_result.get('duplicate_within_excel', []))
    db_dup_count = len(validation_result.get('duplicate_with_db', []))
    
    msg += "检测结果：\n"
    if invalid_count > 0:
        msg += f"  ❌ 无效记录: {invalid_count} 条\n"
    if excel_dup_count > 0:
        msg += f"  ⚠️  Excel内部重复: {excel_dup_count} 个SMILES\n"
    if db_dup_count > 0:
        msg += f"  ⚠️  与数据库重复: {db_dup_count} 行\n"
    
    # 如果没有任何问题
    if invalid_count == 0 and excel_dup_count == 0 and db_dup_count == 0:
        msg += f"  ✅ 全部有效，无重复\n"
    
    msg += "\n"
    
    # 显示无效行详情
    if validation_result['invalid_rows']:
        msg += "❌ 无效记录：\n\n"
        for invalid in validation_result['invalid_rows'][:5]:  # 最多显示5条
            msg += f"第{invalid['row']}行: {invalid['error']}\n"
        if len(validation_result['invalid_rows']) > 5:
            msg += f"... 还有 {len(validation_result['invalid_rows']) - 5} 条无效记录\n"
        msg += "\n"
    
    # 显示Excel内部重复详情
    if validation_result.get('duplicate_within_excel'):
        msg += "⚠️ 检测到Excel内部重复SMILES：\n\n"
        for dup in validation_result['duplicate_within_excel']:
            rows_str = "、".join([f"第{r}行" for r in dup['rows']])
            msg += f"SMILES: {dup['canonical_smiles']}\n"
            msg += f"出现在: {rows_str} (共{dup['count']}次)\n\n"
        
        msg += "💡 这是同一分子的不同报价记录吗？\n"
        msg += f"  → 是，允许导入: insert_from_excel(table=\"{table}\", file_path=\"{file_path}\", handle_duplicates=\"allow\")\n"
        msg += f"  → 否，仅保留第一次出现: insert_from_excel(table=\"{table}\", file_path=\"{file_path}\", handle_duplicates=\"skip\")\n\n"
    
    # 显示与数据库重复详情
    if validation_result.get('duplicate_with_db'):
        msg += "⚠️ 检测到与已有报价记录重复：\n\n"
        for dup in validation_result['duplicate_with_db'][:5]:  # 最多显示5条
            msg += f"第{dup['row']}行:\n"
            msg += f"  smiles: {dup['smiles']}\n"
            msg += f"  canonical_smiles: {dup['canonical_smiles']}\n"
            msg += f"  与已有报价记录重复:\n"
            msg += f"    流水号: {dup['existing_id']}\n"
            msg += f"    需求方: {dup['existing_requester']}\n"
            msg += f"    申请人: {dup['existing_applicant']}\n"
            msg += f"    报价金额: {dup['existing_amount']}\n"
            msg += f"    是否成单: {dup['existing_deal']}\n\n"
        
        if len(validation_result.get('duplicate_with_db', [])) > 5:
            msg += f"... 还有 {len(validation_result['duplicate_with_db']) - 5} 条与数据库重复\n\n"
        
        msg += "❓ 如何处理与数据库重复的记录？\n\n"
        msg += "选项1: 跳过重复行（推荐）\n"
        msg += f"  → insert_from_excel(table=\"{table}\", file_path=\"{file_path}\", handle_duplicates=\"skip\")\n\n"
        msg += "选项2: 允许插入重复行（同一分子的不同报价）\n"
        msg += f"  → insert_from_excel(table=\"{table}\", file_path=\"{file_path}\", handle_duplicates=\"allow\")\n"
    
    return _success_response(msg)


def insert_from_excel(table: str, file_path: str, handle_duplicates: str = None) -> ToolResponse:
    """从Excel文件批量插入记录（支持重复检测预扫描）
    
    Args:
        table: 表名，如 "quotation_records"
        file_path: Excel文件路径（相对路径或绝对路径）
                   Excel第一行必须是字段名（支持字段别名）
        handle_duplicates: 如何处理重复SMILES
                          - None: 检测到重复时返回预览，要求用户确认（默认）
                          - "skip": 跳过重复行
                          - "allow": 允许插入重复行（同一分子的不同报价）
        
    Returns:
        ToolResponse: 操作结果，包含成功和失败的条数
        
    示例：
        # 第一次调用：自动检测重复
        insert_from_excel(table="quotation_records", file_path="data.xlsx")
        
        # 根据预览结果，用户选择跳过重复
        insert_from_excel(table="quotation_records", file_path="data.xlsx", handle_duplicates="skip")
        
        # 或者用户选择允许重复
        insert_from_excel(table="quotation_records", file_path="data.xlsx", handle_duplicates="allow")
        
    特殊说明：
        - SMILES字段会自动校验合法性，无效的SMILES会被拒绝并记录错误
        - 默认会预扫描检测重复，发现重复时返回预览信息
        - 用户确认处理方式后，再次调用并指定handle_duplicates参数执行导入
        - Excel中的原始SMILES会在导入前进行标准化处理
    """
    # 记录开始日志
    logger.info(f"[EXCEL_IMPORT] 开始导入: 表={table}, 文件={file_path}, handle_duplicates={handle_duplicates}")
    
    backup_file = None
    try:
        if not PANDAS_AVAILABLE:
            logger.error("[EXCEL_IMPORT] pandas库未安装")
            return _error_response("需要安装pandas库：pip install pandas openpyxl")
        
        # 验证表是否存在
        schema = get_schema(table)
        if not schema:
            logger.error(f"[EXCEL_IMPORT] 表不存在: {table}")
            return _error_response(f"表 {table} 不存在")
        
        # 🆕 智能查找文件（支持绝对路径、相对路径、UUID后缀匹配）
        resolved_path = None
        
        # 方式1：检查绝对路径是否存在
        if os.path.isabs(file_path) and os.path.exists(file_path):
            resolved_path = file_path
            logger.info(f"[EXCEL_IMPORT] ✅ 使用绝对路径: {resolved_path}")
        else:
            # 方式2：使用智能查找（处理UUID不匹配和UUID后缀）
            from xcs_genius.core.file_operations import _find_file_smart
            from xcs_genius.core.protected_tools import _agent
            
            # 提取文件名（去除路径前缀）
            filename = os.path.basename(file_path)
            
            # 获取context_path
            context_path = getattr(_agent, 'context_path', None) if _agent else None
            if not context_path:
                logger.error(f"[EXCEL_IMPORT] ❌ 无法获取context_path")
                return _error_response(f"❌ 文件未找到: {filename}")
            
            # 智能查找文件
            found_path = _find_file_smart(context_path, filename)
            if found_path:
                resolved_path = str(found_path)
                logger.info(f"[EXCEL_IMPORT] ✅ 智能查找找到文件: {resolved_path}")
            else:
                logger.error(f"[EXCEL_IMPORT] ❌ 文件未找到: {filename}")
                return _error_response(f"❌ 文件未找到: {filename}")
        
        # 读取Excel文件
        try:
            df = pd.read_excel(resolved_path)
            logger.info(f"[EXCEL_IMPORT] Excel读取成功: {len(df)}行")
        except Exception as e:
            logger.error(f"[EXCEL_IMPORT] Excel读取失败: {str(e)}")
            return _error_response(f"读取Excel文件失败: {str(e)}")
        
        if df.empty:
            logger.warning("[EXCEL_IMPORT] Excel文件为空")
            return _error_response("Excel文件为空")
        
        # 如果handle_duplicates为None，执行预扫描
        auto_import = False  # 标记是否自动导入
        if handle_duplicates is None:
            logger.info("[EXCEL_IMPORT] 执行预扫描，检测重复SMILES")
            validation_result = _prescan_excel_for_duplicates(df, table)
            
            # 检查是否有任何问题
            has_invalid = len(validation_result['invalid_rows']) > 0
            has_excel_dup = len(validation_result.get('duplicate_within_excel', [])) > 0
            has_db_dup = len(validation_result.get('duplicate_with_db', [])) > 0
            
            # 如果有任何问题，返回预览让用户确认
            if has_invalid or has_excel_dup or has_db_dup:
                return _show_duplicate_preview(validation_result, file_path, table)
            
            # 没有任何问题，自动导入
            if len(validation_result['valid_rows']) > 0:
                logger.info("[EXCEL_IMPORT] 预扫描通过，无重复无错误，自动执行导入")
                handle_duplicates = "skip"  # 自动设置为skip继续执行
                auto_import = True  # 标记为自动导入
            else:
                return _error_response("Excel中没有有效记录")
        else:
            auto_import = False
        
        # 操作前备份
        logger.info("[EXCEL_IMPORT] 开始备份数据库...")
        backup_file = _backup_for_operation()
        if backup_file:
            logger.info(f"[EXCEL_IMPORT] 备份完成: {backup_file}")
        
        # 解析字段别名，将Excel列名转换为实际字段名
        alias_map = build_alias_map(table)
        column_mapping = {}
        for col in df.columns:
            # 尝试匹配别名（不区分大小写）
            actual_field = alias_map.get(str(col).lower(), str(col))
            column_mapping[col] = actual_field
        
        # 验证字段是否存在
        valid_fields = set(schema["fields"].keys())
        for col, field in column_mapping.items():
            if field not in valid_fields:
                return _error_response(f"Excel列 '{col}' 无法映射到表字段。可用字段: {', '.join(valid_fields)}")
        
        # P0-2: 执行批量插入（使用事务）
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        # 开始事务
        logger.info("[EXCEL_IMPORT] 开始事务...")
        
        success_count = 0
        fail_count = 0
        fail_details = []
        
        # 获取要插入的字段（包括id和canonical_smiles）
        fields_to_insert = []
        for field_name, field_info in schema["fields"].items():
            # 所有字段都需要插入（id和canonical_smiles虽然auto=True，但也需要插入）
            fields_to_insert.append(field_name)
        
        # 为每行数据填充默认值
        for idx, row in df.iterrows():
            try:
                # 构建数据字典
                data = {}
                for col, field in column_mapping.items():
                    if field in fields_to_insert:
                        value = row[col]
                        # 处理NaN值
                        if pd.isna(value):
                            continue
                        # 转换为SQLite支持的类型
                        data[field] = _convert_to_sqlite_type(value)
                
                # 解析字段别名（虽然已经映射，但为了统一处理）
                resolved_data = resolve_field_aliases(table, data)
                
                # 验证字段（包括SMILES校验）
                # validate_fields已经包含了SMILES的合法性校验，只有在基本验证通过后才会进行SMILES验证
                # 这样可以避免在数据不合法时还导入可能有问题的模块
                is_valid, error_msg = validate_fields(table, resolved_data)
                if not is_valid:
                    fail_count += 1
                    # 如果是SMILES相关错误，使用可被脱敏的格式
                    if "smiles" in error_msg.lower() and "smiles" in resolved_data:
                        fail_details.append(
                            f"第{idx+2}行错误:\n"
                            f"  smiles: {resolved_data.get('smiles', 'N/A')}\n"
                            f"  错误原因: {error_msg}"
                        )
                    else:
                        fail_details.append(f"第{idx+2}行: {error_msg}")  # +2因为Excel从第2行开始（第1行是标题）
                    continue
                
                # 注意：SMILES的合法性已经在validate_fields中验证过了，这里不再重复验证
                # 数据库存储原始SMILES字符串，检索时会进行标准化比较
                
                # SMILES标准化处理（如果存在smiles字段）
                if "smiles" in resolved_data:
                    smiles_value = resolved_data["smiles"]
                    if isinstance(smiles_value, dict):
                        # Token还原后的格式：{"original": "CCO", "canonical": "CCO"}
                        original_smiles = smiles_value.get("original")
                        canonical_smiles = smiles_value.get("canonical")
                        if original_smiles and canonical_smiles:
                            resolved_data["smiles"] = original_smiles
                            resolved_data["canonical_smiles"] = canonical_smiles
                    elif isinstance(smiles_value, str):
                        # 直接输入的原始SMILES字符串（需要标准化）
                        canonical, error = canonicalize_smiles(smiles_value)
                        if not canonical:
                            fail_count += 1
                            fail_details.append(f"第{idx+2}行: SMILES标准化失败: {error}")
                            continue
                        # 保持原始SMILES，添加canonical_smiles
                        resolved_data["canonical_smiles"] = canonical
                
                # 填充默认值
                complete_data = fill_defaults(table, resolved_data)
                
                # SMILES重复检查（基于标准化SMILES，根据handle_duplicates参数处理）
                if "canonical_smiles" in complete_data and handle_duplicates != "allow":
                    canonical = complete_data["canonical_smiles"]
                    original = complete_data.get("smiles", "N/A")
                    
                    # 查询是否存在相同的标准化SMILES
                    cursor.execute("""
                        SELECT id, smiles, canonical_smiles, requester, applicant, 
                               quotation_amount, is_deal
                        FROM quotation_records 
                        WHERE canonical_smiles = ?
                    """, (canonical,))
                    
                    existing_records = cursor.fetchall()
                    
                    if existing_records:
                        # 记录重复信息（Excel批量导入时，重复的记录会被跳过）
                        existing_info = []
                        for rec in existing_records[:3]:  # 最多显示3条
                            existing_info.append(
                                f"    流水号: {rec[0]}, "
                                f"需求方: {rec[3]}, "
                                f"申请报价人: {rec[4]}, "
                                f"报价金额: {rec[5]}, "
                                f"是否成单: {'是' if rec[6] == 1 else '否'}"
                            )
                        
                        fail_count += 1
                        fail_details.append(
                            f"第{idx+2}行: 检测到重复SMILES（相同化学结构）\n"
                            f"  smiles: {original}\n"
                            f"  canonical_smiles: {canonical}\n"
                            f"  数据库中已存在相同结构的记录：\n" + "\n".join(existing_info) +
                            (f"\n  （共{len(existing_records)}条重复记录）" if len(existing_records) > 3 else "")
                        )
                        continue
                
                # 生成流水号（如果Excel中没有提供）
                if "id" not in complete_data or not complete_data.get("id"):
                    # 生成YYYYMMDDHHHH格式的流水号
                    try:
                        new_id = _generate_serial_number(conn)
                        complete_data["id"] = new_id
                    except Exception as e:
                        fail_count += 1
                        fail_details.append(f"第{idx+2}行: 流水号生成失败: {str(e)}")
                        continue
                
                # 检查流水号（id）是否已存在
                if "id" in complete_data:
                    check_id = complete_data["id"]
                    cursor.execute(f"SELECT id FROM {table} WHERE id = ?", (check_id,))
                    if cursor.fetchone():
                        fail_count += 1
                        fail_details.append(f"第{idx+2}行: 流水号 {check_id} 已存在，流水号必须唯一")
                        continue
                
                # 构建插入语句
                insert_fields = []
                insert_values = []
                for field in fields_to_insert:
                    if field in complete_data:
                        insert_fields.append(field)
                        # 确保所有值都转换为SQLite支持的类型
                        insert_values.append(_convert_to_sqlite_type(complete_data[field]))
                
                if not insert_fields:
                    fail_count += 1
                    fail_details.append(f"第{idx+2}行: 没有可插入的字段")
                    continue
                
                placeholders = ", ".join(["?"] * len(insert_fields))
                fields_str = ", ".join(insert_fields)
                
                try:
                    cursor.execute(
                        f"INSERT INTO {table} ({fields_str}) VALUES ({placeholders})",
                        insert_values
                    )
                    success_count += 1
                except Exception as e:
                    # 捕获UNIQUE constraint错误
                    if "UNIQUE constraint failed" in str(e) or "unique" in str(e).lower():
                        fail_count += 1
                        fail_details.append(f"第{idx+2}行: 流水号重复或唯一性约束冲突")
                    else:
                        raise
                
            except Exception as e:
                fail_count += 1
                fail_details.append(f"第{idx+2}行: {str(e)}")
        
        # P0-2: 提交事务
        conn.commit()
        logger.info(f"[EXCEL_IMPORT] 事务提交成功: 成功={success_count}, 失败={fail_count}")
        conn.close()
        
        # 记录操作信息（用于撤销）
        _save_last_operation({
            "timestamp": datetime.now().isoformat(),
            "type": "EXCEL_IMPORT",
            "table": table,
            "file_path": file_path,
            "success_count": success_count,
            "fail_count": fail_count,
            "backup_file": backup_file if backup_file else "last_operation_backup.db"
        })
        
        # 格式化结果
        result_text = f"✅ Excel批量插入完成\n"
        if auto_import:
            result_text += "（预扫描通过，已自动导入）\n\n"
        result_text += f"表: {table}\n"
        result_text += f"文件: {file_path}\n"
        result_text += f"成功插入: {success_count} 条\n"
        result_text += f"失败: {fail_count} 条\n"
        
        if fail_details:
            result_text += f"\n失败的记录详情：\n"
            for detail in fail_details[:10]:  # 最多显示10条错误
                result_text += f"  - {detail}\n"
            if len(fail_details) > 10:
                result_text += f"  ... 还有 {len(fail_details) - 10} 条错误未显示\n"
            logger.warning(f"[EXCEL_IMPORT] 部分记录失败: {fail_count}条")
        
        logger.info(f"[EXCEL_IMPORT] 导入完成: 成功={success_count}, 失败={fail_count}")
        return _success_response(result_text)
        
    except Exception as e:
        # P0-2: 发生异常时回滚事务
        logger.error(f"[EXCEL_IMPORT] 导入失败，回滚事务: {str(e)}", exc_info=True)
        try:
            if 'conn' in locals():
                conn.rollback()
                conn.close()
                logger.info("[EXCEL_IMPORT] 事务已回滚")
        except:
            pass
        
        # 如果有备份，提示用户可以恢复
        error_msg = f"Excel导入失败: {str(e)}"
        if backup_file:
            error_msg += f"\n\n已自动回滚，数据未受影响"
            error_msg += f"\n备份文件: {backup_file}"
            logger.info(f"[EXCEL_IMPORT] 备份文件可用于恢复: {backup_file}")
        
        return _error_response(error_msg)


def get_table_schema(table: str) -> ToolResponse:
    """获取数据库表结构信息
    
    Args:
        table: 表名
        
    Returns:
        ToolResponse: 表结构信息，包含字段定义和当前记录数
    """
    try:
        schema = get_schema(table)
        if not schema:
            return _error_response(f"表 {table} 不存在")
        
        conn = _db_manager.get_connection()
        cursor = conn.cursor()
        
        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        total_count = cursor.fetchone()[0]
        
        conn.close()
        
        schema_text = f"📋 数据库表结构\n"
        schema_text += "=" * 50 + "\n"
        schema_text += f"表名: {table} ({schema['description']})\n\n"
        schema_text += "字段列表：\n"
        schema_text += "┌────────────┬──────────┬────────────────────┐\n"
        schema_text += "│ 字段名      │ 类型     │ 说明                │\n"
        schema_text += "├────────────┼──────────┼────────────────────┤\n"
        
        for field_name, field_info in schema["fields"].items():
            dtype = field_info["type"]
            desc = field_info["description"]
            required = "必填" if field_info.get("required") else "可选"
            default = field_info.get("default")
            default_str = f"，默认: {default}" if default is not None else ""
            
            schema_text += f"│ {field_name:<10} │ {dtype:<8} │ {desc} [{required}]{default_str:<18} │\n"
        
        schema_text += "└────────────┴──────────┴────────────────────┘\n"
        schema_text += f"\n总记录数: {total_count}\n"
        
        return _success_response(schema_text)
        
    except Exception as e:
        return _error_response(f"获取表结构失败: {str(e)}")


def undo_last_operation(confirm: bool = False) -> ToolResponse:
    """撤销上一步操作（恢复到操作前状态）
    
    功能说明：
        撤销最近一次的数据变更操作（插入、更新、删除、Excel导入），
        将数据库恢复到该操作之前的状态。
    
    Args:
        confirm: 是否确认撤销（默认False，需二次确认）
                 - False: 预览模式，显示将要撤销的操作信息
                 - True: 执行模式，确认并执行撤销操作
    
    Returns:
        ToolResponse: 撤销结果
        
    使用示例：
        # 步骤1：预览
        undo_last_operation(confirm=False)
        
        # 步骤2：确认撤销
        undo_last_operation(confirm=True)
    
    注意事项：
        - 只能撤销最后一次操作，无法撤销更早的操作
        - 撤销操作不可逆，执行新操作后旧备份会被覆盖
        - 撤销会将数据库完整恢复到操作前状态
    """
    logger.info(f"[UNDO] 撤销请求: confirm={confirm}")
    
    try:
        # 1. 读取上一次操作信息
        last_op = _load_last_operation()
        
        if not last_op:
            return _error_response("没有可撤销的操作")
        
        # 2. 预览模式
        if not confirm:
            operation_type_map = {
                "INSERT": "插入记录",
                "UPDATE": "更新记录",
                "DELETE": "删除记录",
                "EXCEL_IMPORT": "Excel批量导入"
            }
            
            preview = f"⚠️ 即将撤销以下操作：\n\n"
            preview += f"操作类型: {operation_type_map.get(last_op['type'], last_op['type'])}\n"
            preview += f"操作时间: {last_op['timestamp']}\n"
            preview += f"操作表: {last_op.get('table', 'N/A')}\n"
            
            if last_op['type'] == 'INSERT':
                preview += f"插入记录ID: {last_op.get('record_id', 'N/A')}\n"
            elif last_op['type'] == 'UPDATE':
                preview += f"更新记录ID: {last_op.get('record_id', 'N/A')}\n"
                preview += f"更新字段: {', '.join(last_op.get('updated_fields', []))}\n"
            elif last_op['type'] == 'DELETE':
                preview += f"删除记录数: {last_op.get('deleted_count', 0)}\n"
                preview += f"删除ID: {', '.join(map(str, last_op.get('deleted_ids', [])))}\n"
            elif last_op['type'] == 'EXCEL_IMPORT':
                preview += f"导入文件: {last_op.get('file_path', 'N/A')}\n"
                preview += f"成功插入: {last_op.get('success_count', 0)} 条\n"
                preview += f"失败: {last_op.get('fail_count', 0)} 条\n"
            
            preview += f"\n⚠️ 警告：撤销后，该操作产生的所有数据变更都会丢失！\n"
            preview += f"数据库将完整恢复到 {last_op['timestamp']} 之前的状态。\n\n"
            preview += f"确认撤销请调用: undo_last_operation(confirm=True)"
            
            return _success_response(preview)
        
        # 3. 执行撤销
        backup_file = last_op.get('backup_file', 'last_operation_backup.db')
        
        if not os.path.exists(backup_file):
            return _error_response(f"备份文件不存在: {backup_file}\n无法执行撤销操作")
        
        # 恢复备份
        try:
            db_path = "text_data.db"
            shutil.copy2(backup_file, db_path)
            
            size_mb = os.path.getsize(db_path) / (1024 * 1024)
            logger.info(f"[UNDO] 已从备份恢复: {backup_file} ({size_mb:.2f}MB)")
            
            # 清除操作记录
            _clear_last_operation()
            
            result_text = f"✅ 撤销成功\n\n"
            result_text += f"已撤销操作: {last_op['type']}\n"
            result_text += f"操作时间: {last_op['timestamp']}\n"
            result_text += f"\n数据库已恢复到该操作之前的状态。"
            
            return _success_response(result_text)
            
        except Exception as e:
            logger.error(f"[UNDO] 撤销失败: {str(e)}", exc_info=True)
            return _error_response(f"撤销失败: {str(e)}")
        
    except Exception as e:
        logger.error(f"[UNDO] 撤销操作异常: {str(e)}", exc_info=True)
        return _error_response(f"撤销操作失败: {str(e)}")


def get_last_operation() -> ToolResponse:
    """查看上一次操作信息
    
    功能说明：
        显示最近一次数据变更操作的详细信息，包括操作类型、时间、影响范围等。
        如果存在可撤销的操作，会提示如何撤销。
    
    Returns:
        ToolResponse: 操作信息
        
    使用示例：
        get_last_operation()
    """
    logger.info("[OPERATION] 查询最后操作")
    
    try:
        last_op = _load_last_operation()
        
        if not last_op:
            return _success_response("暂无可撤销的操作")
        
        operation_type_map = {
            "INSERT": "插入记录",
            "UPDATE": "更新记录",
            "DELETE": "删除记录",
            "EXCEL_IMPORT": "Excel批量导入"
        }
        
        info = f"📋 上一次操作信息：\n\n"
        info += f"操作类型: {operation_type_map.get(last_op['type'], last_op['type'])}\n"
        info += f"操作时间: {last_op['timestamp']}\n"
        info += f"操作表: {last_op.get('table', 'N/A')}\n"
        
        if last_op['type'] == 'INSERT':
            info += f"插入记录ID: {last_op.get('record_id', 'N/A')}\n"
        elif last_op['type'] == 'UPDATE':
            info += f"更新记录ID: {last_op.get('record_id', 'N/A')}\n"
            info += f"更新字段: {', '.join(last_op.get('updated_fields', []))}\n"
        elif last_op['type'] == 'DELETE':
            info += f"删除记录数: {last_op.get('deleted_count', 0)}\n"
        elif last_op['type'] == 'EXCEL_IMPORT':
            info += f"导入文件: {last_op.get('file_path', 'N/A')}\n"
            info += f"成功插入: {last_op.get('success_count', 0)} 条\n"
        
        info += f"\n可使用 undo_last_operation() 撤销此操作"
        
        return _success_response(info)
        
    except Exception as e:
        logger.error(f"[OPERATION] 查询操作信息失败: {str(e)}")
        return _error_response(f"查询操作信息失败: {str(e)}")
