# -*- coding: utf-8 -*-
"""文件操作工具 - 用于访问context_link目录中的文件

这个模块提供了文件系统操作工具，允许Agent：
1. 列出目录中的文件
2. 读取文件内容（支持多种格式）
3. 搜索文件内容

整合说明：
- 从vast项目移植的文件操作工具
- 与react_database的excel/cdxml工具配合使用
- 通过context_link参数指定工作目录
- 支持智能路径查找（VAST标准 + 前端projects结构）
"""

import os
import json
import csv
import glob as glob_module
from pathlib import Path
from typing import List, Dict, Any, Optional
from agentscope.tool import ToolResponse
import logging

logger = logging.getLogger(__name__)

# 尝试导入pandas（用于Excel和CSV处理）
try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False
    logger.warning("[FILE_OPS] pandas未安装，Excel/CSV高级功能将受限")


# ==================== 智能路径查找辅助函数 ====================

def _find_files_smart(context_path: str, pattern: str) -> tuple[List[Path], List[Path]]:
    """智能查找文件（区分当前会话和其他会话）
    
    Args:
        context_path: context路径
        pattern: 文件匹配模式（如 *.cdxml）
        
    Returns:
        (当前会话文件列表, 其他会话文件列表)
    """
    import re
    current_files = []
    other_files = []
    
    # 方式1：VAST标准路径（当前会话）
    path = Path(context_path)
    if path.exists() and path.is_dir():
        current_files.extend([f for f in path.glob(pattern) if f.is_file()])
        if current_files:
            logger.info(f"[SMART_FIND] ✅ 在VAST标准路径找到{len(current_files)}个文件")
    
    # 提取当前会话UUID
    uuid_match = re.search(r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', context_path)
    current_uuid = uuid_match.group(1) if uuid_match else None
    
    # 方式2：当前会话的projects目录
    if current_uuid:
        current_project_dir = Path(f"/opt/nfs-share/projects/{current_uuid}")
        if current_project_dir.exists():
            current_files.extend([f for f in current_project_dir.glob(pattern) if f.is_file()])
            if current_files:
                logger.info(f"[SMART_FIND] ✅ 在当前会话projects找到{len(current_files)}个文件")
    
    # 方式3：其他会话的projects目录
    nfs_root = "/opt/nfs-share"
    projects_dir = Path(nfs_root) / "projects"
    
    if projects_dir.exists():
        search_pattern = f"{projects_dir}/*/{pattern}"
        matches = glob_module.glob(search_pattern)
        for match in matches:
            match_path = Path(match)
            if not match_path.is_file():
                continue
            # 检查是否属于当前会话
            if current_uuid and current_uuid in str(match_path):
                continue  # 跳过当前会话文件（已在方式2添加）
            other_files.append(match_path)
        if other_files:
            logger.info(f"[SMART_FIND] ℹ️  在其他会话找到{len(other_files)}个文件")
    
    # 方式4：递归搜索context_path（当前会话兜底）
    if not current_files and path.exists() and path.is_dir():
        search_pattern = f"{path}/**/{pattern}"
        matches = glob_module.glob(search_pattern, recursive=True)
        current_files.extend([Path(f) for f in matches if Path(f).is_file()])
        if current_files:
            logger.info(f"[SMART_FIND] ✅ 递归搜索找到{len(current_files)}个文件")
    
    return current_files, other_files


def _find_file_smart(context_path: str, filename: str) -> Optional[Path]:
    """智能查找单个文件
    
    Args:
        context_path: context路径
        filename: 文件名
        
    Returns:
        找到的文件路径（Path对象），未找到返回None
    """
    # 方式1：VAST标准路径
    standard_path = Path(context_path) / filename
    if standard_path.exists() and standard_path.is_file():
        logger.info(f"[SMART_FIND] ✅ 找到文件（VAST标准）: {standard_path}")
        return standard_path
    
    # 方式2：在projects目录搜索
    base_name = Path(filename).stem
    extension = Path(filename).suffix
    nfs_root = "/opt/nfs-share"
    projects_dir = Path(nfs_root) / "projects"
    
    if projects_dir.exists():
        # 精确匹配
        pattern1 = f"{projects_dir}/*/{filename}"
        matches = glob_module.glob(pattern1)
        if matches:
            logger.info(f"[SMART_FIND] ✅ 找到文件（前端projects，精确）: {matches[0]}")
            return Path(matches[0])
        
        # UUID后缀匹配
        pattern2 = f"{projects_dir}/*/{base_name}_*{extension}"
        matches = glob_module.glob(pattern2)
        if matches:
            matches.sort(key=os.path.getmtime, reverse=True)
            logger.info(f"[SMART_FIND] ✅ 找到文件（前端projects，UUID）: {matches[0]}")
            return Path(matches[0])
    
    # 方式3：递归搜索
    path = Path(context_path)
    if path.exists():
        pattern3 = f"{path}/**/{filename}"
        matches = glob_module.glob(pattern3, recursive=True)
        if matches:
            logger.info(f"[SMART_FIND] ✅ 找到文件（递归搜索）: {matches[0]}")
            return Path(matches[0])
    
    logger.warning(f"[SMART_FIND] ❌ 未找到文件: {filename}")
    return None


# ==================== 文件操作工具函数 ====================

def list_files(context_path: str, pattern: str = "*") -> ToolResponse:
    """列出目录中的文件（支持智能路径查找）
    
    允许Agent发现context目录中有哪些文件可用。
    自动搜索VAST标准路径和前端projects目录。
    
    Args:
        context_path: 上下文目录路径（来自API请求的context_link）
        pattern: 通配符模式，用于过滤文件（默认: "*" 表示所有文件）
                 示例: "*.csv", "*.xlsx", "*.cdxml"
        
    Returns:
        ToolResponse: 包含文件列表和大小的格式化字符串
        
    示例:
        >>> list_files("/opt/data/", "*.csv")
        "找到3个文件:\n1. experiment_data.csv (12.5 KB)..."
    """
    logger.info(f"[LIST_FILES] 目录={context_path}, 模式={pattern}")
    
    try:
        # ⭐ 使用智能查找（返回当前会话和其他会话文件）
        current_files, other_files = _find_files_smart(context_path, pattern)
        
        if not current_files and not other_files:
            text = f"❌ 未找到匹配 '{pattern}' 的文件\n\n💡 提示：\n- 请通过前端上传文件到当前会话\n- 文件会自动保存到以下位置之一：\n  • {context_path}\n  • /opt/nfs-share/projects/当前会话UUID/"
            logger.info(f"[LIST_FILES] {text}")
            return ToolResponse(content=[{"type": "text", "text": text}])
        
        lines = []
        
        # ⭐ 只显示当前会话文件（不显示其他会话）
        if current_files:
            current_files = sorted(current_files, key=lambda f: f.name)
            lines.append(f"📁 找到 {len(current_files)} 个匹配 '{pattern}' 的文件:")
            for idx, file_path in enumerate(current_files, 1):
                size = file_path.stat().st_size
                size_str = _format_file_size(size)
                # 显示文件名（当前会话可直接使用文件名）
                lines.append(f"{idx}. {file_path.name} ({size_str})")
        else:
            # 当前会话没有文件
            lines.append(f"❌ 当前会话未找到匹配 '{pattern}' 的文件")
            lines.append("")
            lines.append("💡 提示：")
            lines.append("- 请通过前端上传文件到当前会话")
            lines.append(f"- 文件会自动保存到以下位置之一：")
            lines.append(f"  • {context_path}")
            lines.append(f"  • /opt/nfs-share/projects/当前会话UUID/")
        
        text = "\n".join(lines)
        logger.info(f"[LIST_FILES] ✅ 成功列出 当前:{len(current_files)}, 其他:{len(other_files)}")
        return ToolResponse(content=[{"type": "text", "text": text}])
    
    except Exception as e:
        text = f"❌ 列出文件时出错: {str(e)}"
        logger.error(f"[LIST_FILES] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])


def read_file(context_path: str, filename: str, max_lines: Optional[int] = None) -> ToolResponse:
    """读取文件内容（支持智能路径查找）
    
    允许Agent读取实验数据、参数文件等。
    自动搜索VAST标准路径和前端projects目录。
    
    Args:
        context_path: 上下文目录路径（来自API请求的context_link）
        filename: 要读取的文件名（可以是相对路径，如 "data/exp.csv"）
        max_lines: 最多读取的行数（用于大文件，可选）
        
    Returns:
        ToolResponse: 包含文件内容的格式化字符串
        
    示例:
        >>> read_file("/opt/data/", "experiment_data.csv")
        "文件: experiment_data.csv\n类型: CSV\n\n内容:\n<格式化的CSV数据>"
    """
    logger.info(f"[READ_FILE] 目录={context_path}, 文件={filename}, 限制行数={max_lines}")
    
    try:
        # ⭐ 使用智能查找
        file_path = _find_file_smart(context_path, filename)
        
        if not file_path:
            text = f"❌ 错误：文件 '{filename}' 未找到\n\n💡 提示：\n- 请检查文件名是否正确\n- 支持的搜索位置：\n  1. VAST标准：{context_path}/{filename}\n  2. 前端projects：/opt/nfs-share/projects/*/{filename}\n  3. 递归搜索：{context_path}/**/{filename}"
            logger.error(f"[READ_FILE] {text}")
            return ToolResponse(content=[{"type": "text", "text": text}])
        
        if not file_path.is_file():
            text = f"❌ 错误：'{filename}' 不是一个文件"
            logger.error(f"[READ_FILE] {text}")
            return ToolResponse(content=[{"type": "text", "text": text}])
        
        # 根据文件类型读取
        ext = file_path.suffix.lower()
        
        if ext == ".json":
            content = _read_json_file(file_path)
        elif ext == ".csv":
            content = _read_csv_file(file_path, max_lines)
        elif ext in [".xlsx", ".xls"]:
            content = _read_excel_file(file_path, max_lines)
        elif ext in [".txt", ".log", ".md"]:
            content = _read_text_file(file_path, max_lines)
        elif ext in [".cdxml", ".cdx", ".mol", ".sdf"]:
            # 化学结构文件，显示基本信息
            content = _read_chemical_file_info(file_path)
        else:
            # 尝试作为文本读取
            content = _read_text_file(file_path, max_lines)
        
        logger.info(f"[READ_FILE] ✅ 成功读取文件，长度={len(content)}")
        return ToolResponse(content=[{"type": "text", "text": content}])
    
    except Exception as e:
        text = f"❌ 读取文件 '{filename}' 时出错: {str(e)}"
        logger.error(f"[READ_FILE] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])


def search_files(context_path: str, search_term: str, file_pattern: str = "*") -> ToolResponse:
    """在文件中搜索关键词（支持智能路径查找）
    
    允许Agent在多个文件中搜索特定内容。
    自动搜索VAST标准路径和前端projects目录。
    
    Args:
        context_path: 上下文目录路径（来自API请求的context_link）
        search_term: 要搜索的关键词（不区分大小写）
        file_pattern: 通配符模式，用于过滤文件（默认: "*"）
        
    Returns:
        ToolResponse: 包含匹配文件和出现次数的格式化字符串
        
    示例:
        >>> search_files("/opt/data/", "catalyst", "*.txt")
        "在2个文件中找到 'catalyst':\n1. notes.txt (3次)\n2. protocol.txt (1次)"
    """
    logger.info(f"[SEARCH_FILES] 目录={context_path}, 关键词={search_term}, 模式={file_pattern}")
    
    try:
        # ⭐ 使用智能查找（优先搜索当前会话文件）
        current_files, other_files = _find_files_smart(context_path, file_pattern)
        files = current_files + other_files  # 优先使用当前会话文件
        
        if not files:
            text = f"未找到匹配 '{file_pattern}' 的文件\n\n💡 提示：请先使用 list_files 查看可用文件"
            logger.info(f"[SEARCH_FILES] {text}")
            return ToolResponse(content=[{"type": "text", "text": text}])
        
        # 在每个文件中搜索
        results = []
        search_term_lower = search_term.lower()
        
        for file_path in files:
            try:
                # 只在文本文件中搜索
                if file_path.suffix.lower() not in [
                    ".txt", ".csv", ".json", ".md", ".log", ".py", ".yml", ".yaml"
                ]:
                    continue
                
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read().lower()
                    count = content.count(search_term_lower)
                    if count > 0:
                        results.append((file_path.name, count))
            except Exception:
                continue
        
        if not results:
            text = f"在匹配 '{file_pattern}' 的文件中未找到 '{search_term}'"
            logger.info(f"[SEARCH_FILES] {text}")
            return ToolResponse(content=[{"type": "text", "text": text}])
        
        # 格式化输出
        lines = [f"🔍 在 {len(results)} 个文件中找到 '{search_term}':"]
        for idx, (filename, count) in enumerate(results, 1):
            plural = "次" if count == 1 else "次"
            lines.append(f"{idx}. {filename} ({count}{plural})")
        
        text = "\n".join(lines)
        logger.info(f"[SEARCH_FILES] ✅ 在{len(results)}个文件中找到关键词")
        return ToolResponse(content=[{"type": "text", "text": text}])
    
    except Exception as e:
        text = f"❌ 搜索文件时出错: {str(e)}"
        logger.error(f"[SEARCH_FILES] {text}")
        return ToolResponse(content=[{"type": "text", "text": text}])


# ==================== 辅助函数 ====================

def _format_file_size(size_bytes: int) -> str:
    """格式化文件大小为人类可读格式"""
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


def _read_text_file(file_path: Path, max_lines: Optional[int] = None) -> str:
    """读取文本文件"""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        if max_lines:
            lines = [f.readline() for _ in range(max_lines)]
            content = "".join(lines)
            truncated = f" (仅显示前{max_lines}行)" if len(lines) == max_lines else ""
        else:
            content = f.read()
            truncated = ""
    
    return f"📄 文件: {file_path.name}\n类型: 文本文件{truncated}\n\n内容:\n{content}"


def _read_json_file(file_path: Path) -> str:
    """读取JSON文件"""
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    formatted = json.dumps(data, indent=2, ensure_ascii=False)
    return f"📄 文件: {file_path.name}\n类型: JSON\n\n内容:\n{formatted}"


def _read_csv_file(file_path: Path, max_lines: Optional[int] = None) -> str:
    """读取CSV文件"""
    if not PANDAS_AVAILABLE:
        # 回退到基本CSV读取
        with open(file_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            lines = list(reader)
            if max_lines:
                lines = lines[:max_lines]
                truncated = f" (仅显示前{max_lines}行)"
            else:
                truncated = ""
            content = "\n".join([",".join(row) for row in lines])
            return f"📄 文件: {file_path.name}\n类型: CSV{truncated}\n\n内容:\n{content}"
    
    try:
        df = pd.read_csv(file_path)
        
        if max_lines:
            df = df.head(max_lines)
            truncated = f" (仅显示前{max_lines}行)" if len(df) == max_lines else ""
        else:
            truncated = ""
        
        info = f"维度: {df.shape[0]} 行 × {df.shape[1]} 列"
        columns = f"列名: {', '.join(df.columns.tolist())}"
        data = df.to_string(index=False)
        
        return f"📄 文件: {file_path.name}\n类型: CSV\n{info}\n{columns}{truncated}\n\n内容:\n{data}"
    
    except Exception as e:
        return f"❌ 读取CSV文件失败: {str(e)}"


def _read_excel_file(file_path: Path, max_lines: Optional[int] = None) -> str:
    """读取Excel文件"""
    if not PANDAS_AVAILABLE:
        return f"❌ 需要安装pandas库才能读取Excel文件: pip install pandas openpyxl"
    
    try:
        df = pd.read_excel(file_path)
        
        if max_lines:
            df = df.head(max_lines)
            truncated = f" (仅显示前{max_lines}行)" if len(df) == max_lines else ""
        else:
            truncated = ""
        
        info = f"维度: {df.shape[0]} 行 × {df.shape[1]} 列"
        columns = f"列名: {', '.join(df.columns.tolist())}"
        data = df.to_string(index=False)
        
        return f"📄 文件: {file_path.name}\n类型: Excel\n{info}\n{columns}{truncated}\n\n内容:\n{data}"
    
    except Exception as e:
        return f"❌ 读取Excel文件失败: {str(e)}"


def _read_chemical_file_info(file_path: Path) -> str:
    """读取化学结构文件的基本信息（不解析结构）"""
    size = file_path.stat().st_size
    size_str = _format_file_size(size)
    ext = file_path.suffix.lower()
    
    type_map = {
        ".cdxml": "ChemDraw XML",
        ".cdx": "ChemDraw Binary",
        ".mol": "MDL Molfile",
        ".sdf": "Structure Data File"
    }
    
    file_type = type_map.get(ext, "化学结构文件")
    
    return (
        f"🧪 文件: {file_path.name}\n"
        f"类型: {file_type}\n"
        f"大小: {size_str}\n"
        f"路径: {file_path}\n\n"
        f"💡 提示: 这是一个化学结构文件。\n"
        f"   - 要查询此文件中的分子，请使用: query_from_cdxml(\"{file_path.name}\")\n"
        f"   - 文件将自动提取SMILES并查询数据库"
    )
