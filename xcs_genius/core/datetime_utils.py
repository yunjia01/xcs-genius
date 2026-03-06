# -*- coding: utf-8 -*-
"""时间格式规范化工具

功能：
1. 自动识别多种时间格式
2. 统一规范化为标准格式：YYYY-MM-DD（精确到日）
3. 输入中的时分秒部分会被忽略
"""
import re
from typing import Optional, Tuple
from datetime import datetime


def normalize_datetime(time_str: str, default_time: str = "00:00:00") -> Tuple[Optional[str], Optional[str]]:
    """规范化时间格式（精确到日）

    Args:
        time_str: 用户输入的时间字符串
        default_time: 保留参数兼容性，不再使用

    Returns:
        tuple[Optional[str], Optional[str]]: (规范化后的日期, 错误信息)
        - 成功：("2024-01-15", None)
        - 失败：(None, "错误描述")

    支持的格式：
    - 标准格式：2024-01-15 10:00:00 ✅
    - 日期+时间：2024-01-15 10:00 ✅
    - 只有日期：2024-01-15 ✅
    - 点分隔：2024.01.15 ✅
    - 点分隔不规范：2026..01.12 ✅
    - 紧凑格式：20240115 ✅
    - 中文日期：2024年1月15日 ✅
    - 斜杠分隔：2024/01/15 ✅
    """
    if not time_str or not isinstance(time_str, str):
        return None, "时间不能为空"

    time_str = time_str.strip()

    # 所有格式统一提取年月日，忽略时分秒
    date_fmt = lambda m: f"{int(m[0]):04d}-{int(m[1]):02d}-{int(m[2]):02d}"

    patterns = [
        # 格式1: YYYY-MM-DD HH:MM:SS
        r'^(\d{4})-(\d{1,2})-(\d{1,2})\s+\d{1,2}:\d{1,2}:\d{1,2}$',
        # 格式2: YYYY-MM-DD HH:MM
        r'^(\d{4})-(\d{1,2})-(\d{1,2})\s+\d{1,2}:\d{1,2}$',
        # 格式3: YYYY-MM-DD
        r'^(\d{4})-(\d{1,2})-(\d{1,2})$',
        # 格式4: YYYY.MM.DD（点分隔，支持多个点）
        r'^(\d{4})\.+(\d{1,2})\.+(\d{1,2})$',
        # 格式5: YYYY.MM.DD HH:MM:SS
        r'^(\d{4})\.+(\d{1,2})\.+(\d{1,2})\s+\d{1,2}:\d{1,2}:\d{1,2}$',
        # 格式6: YYYY/MM/DD
        r'^(\d{4})/(\d{1,2})/(\d{1,2})$',
        # 格式7: YYYY/MM/DD HH:MM:SS
        r'^(\d{4})/(\d{1,2})/(\d{1,2})\s+\d{1,2}:\d{1,2}:\d{1,2}$',
        # 格式8: YYYYMMDD
        r'^(\d{4})(\d{2})(\d{2})$',
        # 格式9: YYYYMMDDHHMMSS（取前8位日期部分）
        r'^(\d{4})(\d{2})(\d{2})\d{6}$',
        # 格式10: 中文日期 YYYY年MM月DD日
        r'^(\d{4})年(\d{1,2})月(\d{1,2})日$',
    ]

    for pattern in patterns:
        match = re.match(pattern, time_str)
        if match:
            try:
                normalized = date_fmt(match.groups())

                # 验证日期有效性
                try:
                    datetime.strptime(normalized, "%Y-%m-%d")
                except ValueError as e:
                    return None, f"日期无效：{str(e)}"

                return normalized, None
            except Exception as e:
                return None, f"时间格式解析失败：{str(e)}"

    return None, (
        f"无法识别的时间格式：{time_str}\n"
        f"支持的格式示例：\n"
        f"  - 2024-01-15（标准格式）\n"
        f"  - 2024.01.15（点分隔）\n"
        f"  - 2024/01/15（斜杠分隔）\n"
        f"  - 20240115（紧凑格式）\n"
        f"  - 2024年1月15日（中文）"
    )


def validate_datetime_range(time_str: str, min_year: int = 2000, max_year: int = 2100) -> Tuple[bool, Optional[str]]:
    """验证时间是否在合理范围内

    Args:
        time_str: 规范化后的时间字符串（YYYY-MM-DD 或 YYYY-MM-DD HH:MM:SS 均支持）
        min_year: 最小年份
        max_year: 最大年份

    Returns:
        tuple[bool, Optional[str]]: (是否有效, 错误信息)
    """
    try:
        # 兼容旧格式（YYYY-MM-DD HH:MM:SS）和新格式（YYYY-MM-DD）
        date_part = time_str[:10]
        dt = datetime.strptime(date_part, "%Y-%m-%d")

        if dt.year < min_year or dt.year > max_year:
            return False, f"年份必须在 {min_year} 到 {max_year} 之间"

        return True, None
    except ValueError as e:
        return False, f"时间验证失败：{str(e)}"
