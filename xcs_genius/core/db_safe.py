# -*- coding: utf-8 -*-
"""数据库安全包装器 - 增强异常处理和安全性

功能：
1. 表名白名单验证
2. 统一异常处理
3. 连接池管理增强
4. SQL注入防护
"""
import sqlite3
import logging
from typing import Optional, List, Tuple, Any
from contextlib import contextmanager

logger = logging.getLogger(__name__)

# 表名白名单（防止SQL注入）
ALLOWED_TABLES = {
    "quotation_records",
    # 可以在这里添加更多允许的表名
}


class DatabaseError(Exception):
    """数据库操作异常基类"""
    pass


class TableNotAllowedError(DatabaseError):
    """表名不在白名单中"""
    pass


class ConnectionError(DatabaseError):
    """数据库连接错误"""
    pass


def validate_table_name(table: str) -> str:
    """验证表名是否在白名单中
    
    Args:
        table: 表名
        
    Returns:
        str: 验证通过的表名
        
    Raises:
        TableNotAllowedError: 表名不在白名单中
    """
    if table not in ALLOWED_TABLES:
        logger.error(f"[SECURITY] 尝试访问未授权的表: {table}")
        raise TableNotAllowedError(f"Table '{table}' is not allowed")
    return table


@contextmanager
def safe_db_connection(db_path: str, timeout: float = 30.0):
    """安全的数据库连接上下文管理器
    
    Args:
        db_path: 数据库路径
        timeout: 连接超时时间（秒）
        
    Yields:
        sqlite3.Connection: 数据库连接
        
    Raises:
        ConnectionError: 连接失败
    """
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=timeout)
        conn.row_factory = sqlite3.Row  # 使用Row工厂以支持字段名访问
        yield conn
        conn.commit()
    except sqlite3.Error as e:
        if conn:
            conn.rollback()
        logger.error(f"[DB_ERROR] 数据库错误: {e}")
        raise ConnectionError(f"Database error: {e}")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"[DB_ERROR] 未知错误: {e}")
        raise
    finally:
        if conn:
            conn.close()


def safe_execute(
    conn: sqlite3.Connection,
    query: str,
    params: Optional[Tuple] = None,
    operation: str = "query"
) -> Optional[sqlite3.Cursor]:
    """安全执行SQL查询
    
    Args:
        conn: 数据库连接
        query: SQL查询语句
        params: 查询参数（使用参数化查询防止SQL注入）
        operation: 操作类型（用于日志）
        
    Returns:
        sqlite3.Cursor: 查询结果游标
        
    Raises:
        DatabaseError: 执行失败
    """
    try:
        cursor = conn.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        
        logger.debug(f"[DB] {operation}执行成功: {query[:100]}...")
        return cursor
        
    except sqlite3.IntegrityError as e:
        logger.error(f"[DB_ERROR] 完整性约束错误 ({operation}): {e}")
        raise DatabaseError(f"Integrity constraint violation: {e}")
    
    except sqlite3.OperationalError as e:
        logger.error(f"[DB_ERROR] 操作错误 ({operation}): {e}")
        raise DatabaseError(f"Database operational error: {e}")
    
    except sqlite3.DatabaseError as e:
        logger.error(f"[DB_ERROR] 数据库错误 ({operation}): {e}")
        raise DatabaseError(f"Database error: {e}")
    
    except Exception as e:
        logger.error(f"[DB_ERROR] 未知错误 ({operation}): {e}")
        raise DatabaseError(f"Unexpected error: {e}")


def safe_fetchall(cursor: sqlite3.Cursor, operation: str = "fetch") -> List[sqlite3.Row]:
    """安全获取所有查询结果
    
    Args:
        cursor: 查询结果游标
        operation: 操作类型（用于日志）
        
    Returns:
        List[sqlite3.Row]: 查询结果列表
        
    Raises:
        DatabaseError: 获取失败
    """
    try:
        results = cursor.fetchall()
        logger.debug(f"[DB] {operation}获取了 {len(results)} 条记录")
        return results
    except Exception as e:
        logger.error(f"[DB_ERROR] 获取结果失败 ({operation}): {e}")
        raise DatabaseError(f"Failed to fetch results: {e}")


def safe_fetchone(cursor: sqlite3.Cursor, operation: str = "fetch") -> Optional[sqlite3.Row]:
    """安全获取单条查询结果
    
    Args:
        cursor: 查询结果游标
        operation: 操作类型（用于日志）
        
    Returns:
        Optional[sqlite3.Row]: 查询结果，无结果时返回None
        
    Raises:
        DatabaseError: 获取失败
    """
    try:
        result = cursor.fetchone()
        if result:
            logger.debug(f"[DB] {operation}获取了 1 条记录")
        else:
            logger.debug(f"[DB] {operation}未找到记录")
        return result
    except Exception as e:
        logger.error(f"[DB_ERROR] 获取结果失败 ({operation}): {e}")
        raise DatabaseError(f"Failed to fetch result: {e}")


# 使用示例：
"""
from xcs_genius.core.db_safe import (
    validate_table_name,
    safe_db_connection,
    safe_execute,
    safe_fetchall
)

def query_records_safe(table: str, conditions: dict):
    # 验证表名
    table = validate_table_name(table)
    
    # 使用安全连接
    with safe_db_connection(DB_PATH) as conn:
        query = f"SELECT * FROM {table} WHERE ..."
        cursor = safe_execute(conn, query, params=(value,), operation="query")
        results = safe_fetchall(cursor, operation="query_records")
        return results
"""
