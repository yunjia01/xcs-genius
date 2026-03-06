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
import re
import logging
import shutil
from datetime import datetime
from typing import Optional, Dict, Any, List
from agentscope.tool import ToolResponse
from agentscope.message import TextBlock

# 配置日志系统
# ⚠️ 使用线程安全的RotatingFileHandler替代FileHandler
# 避免并发写入时的字符覆盖问题
from logging.handlers import RotatingFileHandler

# 只在未配置时设置（避免与server.py冲突）
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            RotatingFileHandler(
                'database_operations.log',
                encoding='utf-8',
                maxBytes=50*1024*1024,  # 50MB
                backupCount=3,
                delay=False  # 立即打开文件，避免延迟写入
            ),
            logging.StreamHandler()
        ]
    )

logger = logging.getLogger(__name__)

# 🆕 上下文变量: 当前会话的预览缓存（从 shared_state 导入，避免循环导入）
from xcs_genius.core.shared_state import current_session_preview_cache

def _get_session_cache() -> dict:
    """获取当前会话的预览缓存
    
    这个函数通过contextvars获取当前会话的缓存,确保不同会话的缓存互不干扰。
    
    Returns:
        dict: 当前会话的缓存字典 {cache_key: {'data': ..., 'timestamp': ..., 'operation': ...}}
    """
    try:
        cache = current_session_preview_cache.get()
        if cache is None:
            logger.warning("[CACHE] ⚠️ 当前会话缓存为None,返回空字典")
            return {}
        return cache
    except LookupError:
        logger.warning("[CACHE] ⚠️ 无法获取当前会话缓存(LookupError),返回空字典")
        return {}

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

EXPORT_EXCLUDE_FIELDS = {"canonical_smiles"}

TIME_DISPLAY_FIELDS = {"application_time", "quotation_time", "project_start_time"}
# ===================================================


# ==================== Excel 导出辅助函数 ====================
def _export_query_to_excel(records: List[dict], fields: List[str], table: str) -> Optional[tuple]:
    """将查询结果导出为 Excel 文件
    
    Args:
        records: 字典列表（每条记录）
        fields: 数据库字段名列表
        table: 表名
        
    Returns:
        (文件绝对路径, 文件名) 或 None
    """
    try:
        import openpyxl
    except ImportError:
        logger.warning("[EXPORT] openpyxl 未安装，跳过 Excel 导出")
        return None

    export_dir = "/opt/nfs-share/exports"
    os.makedirs(export_dir, exist_ok=True)

    ts = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    filename = f"export_{ts}.xlsx"
    filepath = os.path.join(export_dir, filename)

    export_fields = [f for f in fields if f not in EXPORT_EXCLUDE_FIELDS]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "查询结果"
    ws.append(export_fields)

    id_col_idx = (export_fields.index('id') + 1) if 'id' in export_fields else None

    uuid_pat = re.compile(r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$')

    for row_idx, record in enumerate(records, start=2):
        for col_idx, f in enumerate(export_fields, start=1):
            val = record.get(f, '')
            if f == 'is_deal':
                val = '已成单' if val == 1 else '未成单'
            elif f == 'synthesis_status':
                val = val if val in ('未合成', '已完成') else 'N/A'
            elif f in FILE_FIELDS:
                try:
                    import json as _json
                    flist = _json.loads(val) if isinstance(val, str) else (val or [])
                    clean_names = []
                    for fn in flist:
                        bn = os.path.basename(fn)
                        m = uuid_pat.search(bn)
                        if m:
                            bn = bn[:m.start()] + m.group(1)
                        clean_names.append(bn)
                    val = ', '.join(clean_names) if clean_names else ''
                except Exception:
                    val = str(val) if val else ''
            elif f in TIME_DISPLAY_FIELDS:
                val = str(val)[:10] if val else ''
            elif val is None:
                val = ''
            cell = ws.cell(row=row_idx, column=col_idx, value=str(val) if f == 'id' else val)
            if col_idx == id_col_idx:
                cell.data_type = 's'
                cell.number_format = '@'

    wb.save(filepath)
    logger.info(f"[EXPORT] ✅ Excel 导出成功: {filepath} ({len(records)} 条记录)")
    return filepath, filename


def _export_attachments_zip(records: List[dict]) -> Optional[tuple]:
    """将查询结果中的所有附件打包为 zip（按 record_id 分子目录）

    zip 内结构: {record_id}/{clean_filename}
    同一物理文件只打包一次（基于物理路径去重）

    Returns:
        (zip路径, zip文件名, 文件总数) 或 None（无附件时）
    """
    import zipfile
    import json as _json

    export_dir = "/opt/nfs-share/exports"
    os.makedirs(export_dir, exist_ok=True)

    ts = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    zip_filename = f"attachments_{ts}.zip"
    zip_path = os.path.join(export_dir, zip_filename)

    uuid_pat = re.compile(
        r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
    )

    seen_paths = set()
    entries = []

    for record in records:
        record_id = str(record.get('id', ''))
        if not record_id:
            continue
        for field in FILE_FIELDS:
            raw = record.get(field, '[]')
            try:
                flist = _json.loads(raw) if isinstance(raw, str) else (raw or [])
            except Exception:
                continue
            for fn in flist:
                if not fn:
                    continue
                phys = _find_file_in_nfs(fn, record_id)
                if not phys or phys in seen_paths:
                    continue
                seen_paths.add(phys)
                dn = os.path.basename(fn)
                m = uuid_pat.search(dn)
                if m:
                    dn = dn[:m.start()] + m.group(1)
                arcname = f"{record_id}/{dn}"
                entries.append((arcname, phys))

    if not entries:
        return None

    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for arcname, phys in entries:
                zf.write(phys, arcname)
        logger.info(f"[EXPORT] ✅ 附件zip导出: {zip_path} ({len(entries)}个文件)")
        return zip_path, zip_filename, len(entries)
    except Exception as e:
        logger.warning(f"[EXPORT] 附件zip导出失败: {e}")
        return None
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
                for subdir in ["projects", "uploads"]:
                    session_dir = Path(context_path) / subdir
                    if session_dir.exists():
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


def _archive_attachments(files: List[str], record_id: str, field_name: str) -> List[str]:
    """将临时目录的文件归档到全局永久目录
    
    归档路径: /opt/nfs-share/attachments/{record_id}/{filename}
    
    Args:
        files: 文件路径列表（可能是完整路径或纯文件名）
        record_id: 记录ID
        field_name: 字段名（用于日志）
    
    Returns:
        List[str]: 成功归档的文件名列表（清理后的文件名，带扩展名）
    """
    import os
    import shutil
    from pathlib import Path
    
    archived_files = []  # 记录成功归档的文件名
    
    if not files:
        return archived_files
    
    # 创建全局永久目录
    global_dir = Path(f"/opt/nfs-share/attachments/{record_id}")
    global_dir.mkdir(parents=True, exist_ok=True)
    
    for file_input in files:
        try:
            if isinstance(file_input, dict):
                file_input = file_input.get("link", file_input.get("label", ""))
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
            
            # 如果目标文件已存在且内容相同,跳过物理复制,但仍记录为成功
            if dest_path.exists():
                import filecmp
                if filecmp.cmp(source_path, dest_path, shallow=False):
                    logger.info(f"[ARCHIVE] ⏭️ 文件已存在且相同: {clean_filename}")
                    # 🔧 关键修复：即使跳过物理复制，也要记录文件名（用于数据库更新）
                    archived_files.append(clean_filename)
                    continue
            
            # 复制文件
            shutil.copy2(source_path, dest_path)
            logger.info(f"[ARCHIVE] ✅ 文件已归档: {original_filename} -> {clean_filename} ({dest_path})")
            
            # 记录成功归档的文件名（使用清理后的文件名）
            archived_files.append(clean_filename)
            
        except Exception as e:
            logger.error(f"[ARCHIVE] ❌ 归档失败 ({original_filename}): {e}")
            # 不抛出异常，继续处理下一个文件
    
    return archived_files


def _infer_extension_from_archived_file(filename: str, record_id: str) -> Optional[str]:
    """从已归档的文件推断扩展名
    
    用于文件已存在于attachments目录时,推断其完整文件名(含扩展名)
    
    Args:
        filename: 文件名(可能无扩展名,如"报价1")
        record_id: 记录ID
    
    Returns:
        带扩展名的文件名,如"报价1.doc",找不到返回None
    
    Example:
        >>> _infer_extension_from_archived_file("报价1", "202602260013")
        "报价1.doc"
    """
    from pathlib import Path
    
    attach_dir = Path(f"/opt/nfs-share/attachments/{record_id}")
    
    if not attach_dir.exists():
        return None
    
    # 如果已有扩展名,直接检查是否存在
    if '.' in filename:
        file_path = attach_dir / filename
        if file_path.exists():
            return filename
    
    # 无扩展名,尝试模糊匹配
    base_name = filename.split('.')[0] if '.' in filename else filename
    
    for file_path in attach_dir.iterdir():
        # 匹配策略: 文件名相同(忽略扩展名)
        if file_path.stem == base_name:
            return file_path.name
    
    return None


def _match_and_archive_file(
    filename: str, 
    attachments_dir: str, 
    record_id: str, 
    field_name: str
) -> Optional[str]:
    """
    从指定目录匹配文件并归档（用于Excel批量导入）
    
    支持智能匹配：
    1. 精确匹配优先（如 "报价.pdf" → "报价.pdf"）
    2. 模糊匹配支持UUID后缀（如 "报价.pdf" → "报价_xxx-uuid-xxx.pdf"）
    3. 支持子目录（如 "客户A/报价.pdf"）
    
    Args:
        filename: 文件名（来自Excel，如 "客户A-报价.pdf" 或 "客户A/报价.pdf"）
        attachments_dir: 附件临时目录（如 "/opt/nfs-share/upload-batch-20260226/"）
        record_id: 记录ID（如 "202602260001"）
        field_name: 字段名（如 "quotation_files"）
    
    Returns:
        成功返回文件名，失败返回None
    
    示例：
        _match_and_archive_file(
            filename="客户A-报价.pdf",
            attachments_dir="/opt/nfs-share/upload-batch/",
            record_id="202602260001",
            field_name="quotation_files"
        )
    """
    from pathlib import Path
    import glob
    
    # Step 1: 尝试精确匹配（无UUID后缀）
    source_path = Path(attachments_dir) / filename
    
    if source_path.exists():
        logger.info(f"[EXCEL_ARCHIVE] ✅ 精确匹配: {filename}")
        try:
            archived = _archive_attachments(
                files=[str(source_path)],
                record_id=record_id,
                field_name=field_name
            )
            if archived:
                logger.info(f"[EXCEL_ARCHIVE] ✅ 归档成功: {filename} → {archived[0]}")
                return archived[0]  # 返回归档后的文件名（带扩展名）
            else:
                # 🔧 关键修复: 即使_archive_attachments返回空(文件已存在被跳过)
                # 也要尝试从已归档文件推断扩展名
                logger.info(f"[EXCEL_ARCHIVE] ⚙️ 归档返回空,尝试从已归档文件推断扩展名: {filename}")
                inferred_name = _infer_extension_from_archived_file(filename, record_id)
                if inferred_name:
                    logger.info(f"[EXCEL_ARCHIVE] ✅ 推断成功: {filename} → {inferred_name}")
                    return inferred_name
                logger.warning(f"[EXCEL_ARCHIVE] ⚠️ 无法推断扩展名: {filename}")
                return None
        except Exception as e:
            logger.error(f"[EXCEL_ARCHIVE] ❌ 归档失败: {filename} → {e}")
            return None
    
    # Step 2: 🆕 模糊匹配（支持UUID后缀）
    # 生成glob模式
    parts = filename.rsplit('.', 1)
    if len(parts) == 2:
        base = parts[0]  # 如 "报价" 或 "客户A/报价"
        ext = parts[1]   # 如 "pdf"
        glob_pattern = f"{base}*.{ext}"  # 生成 "报价*.pdf"
    else:
        # 没有扩展名的情况
        glob_pattern = f"{filename}*"
    
    # 在attachments_dir中搜索匹配的文件
    pattern_path = str(Path(attachments_dir) / glob_pattern)
    matches = glob.glob(pattern_path)
    
    if matches:
        # 找到匹配的文件
        # 排序：优先选择文件名最短的（更可能是原始文件）
        matches.sort(key=lambda x: len(Path(x).name))
        source_path = matches[0]
        actual_filename = Path(source_path).name
        
        logger.info(
            f"[EXCEL_ARCHIVE] ✅ 模糊匹配: {filename} → {actual_filename} "
            f"(找到 {len(matches)} 个匹配)"
        )
        
        try:
            archived = _archive_attachments(
                files=[str(source_path)],
                record_id=record_id,
                field_name=field_name
            )
            if archived:
                logger.info(f"[EXCEL_ARCHIVE] ✅ 归档成功: {filename} → {archived[0]}")
                return archived[0]  # 返回归档后的文件名（带扩展名）
            else:
                # 🔧 关键修复: 即使_archive_attachments返回空,也要推断扩展名
                logger.info(f"[EXCEL_ARCHIVE] ⚙️ 归档返回空,尝试从已归档文件推断扩展名: {filename}")
                inferred_name = _infer_extension_from_archived_file(filename, record_id)
                if inferred_name:
                    logger.info(f"[EXCEL_ARCHIVE] ✅ 推断成功: {filename} → {inferred_name}")
                    return inferred_name
                logger.warning(f"[EXCEL_ARCHIVE] ⚠️ 无法推断扩展名: {filename}")
                return None
        except Exception as e:
            logger.error(f"[EXCEL_ARCHIVE] ❌ 归档失败: {actual_filename} → {e}")
            return None
    
    # Step 3: 都找不到 - 提供详细的诊断信息
    import os
    dir_exists = os.path.exists(attachments_dir) if attachments_dir else False
    
    if dir_exists:
        # 列出目录中的所有文件，帮助诊断
        try:
            all_files = os.listdir(attachments_dir)
            logger.warning(
                f"[EXCEL_ARCHIVE] ❌ 文件不存在: {filename} "
                f"| 目录: {attachments_dir} "
                f"| 目录文件数: {len(all_files)} "
                f"| 示例文件: {all_files[:3] if all_files else '无'}"
            )
        except Exception as e:
            logger.warning(
                f"[EXCEL_ARCHIVE] ❌ 文件不存在且无法列出目录: {filename} "
                f"| 目录: {attachments_dir} | 错误: {e}"
            )
    else:
        logger.warning(
            f"[EXCEL_ARCHIVE] ❌ 文件不存在（目录也不存在）: {filename} "
            f"| 目录: {attachments_dir}"
        )
    
    return None


def _batch_archive_files_for_excel(
    pending_archives: List[Dict], 
    attachments_dir: str
) -> Dict[str, Any]:
    """
    批量归档Excel导入的文件，并返回归档后的文件名映射（用于更新数据库）
    
    Args:
        pending_archives: 待归档文件列表，格式：
            [
                {
                    'record_id': '202602260001',
                    'files': {
                        'quotation_files': ['file1.pdf', 'file2.doc'],
                        'qc_files': ['qc.xlsx']
                    }
                },
                ...
            ]
        attachments_dir: 附件临时目录（如 "/opt/nfs-share/upload-batch-20260226/"）
    
    Returns:
        归档统计信息：
        {
            'total': 总文件数,
            'archived': 成功归档数,
            'failed': 失败数,
            'failed_details': [失败文件详情列表],
            'filename_mapping': {  # 🆕 新增：文件名映射（Excel名 → 归档后的名）
                'record_id': {
                    'field_name': {
                        '报价1': '报价1.doc',  # Excel中无扩展名 → 归档后有扩展名
                        '报价2': '报价2.jpg'
                    }
                }
            }
        }
    
    示例：
        stats = _batch_archive_files_for_excel(
            pending_archives=[...],
            attachments_dir="/opt/nfs-share/upload-batch/"
        )
        # stats = {'total': 15, 'archived': 13, 'failed': 2, ...}
    """
    total_files = 0
    archived_files = 0
    failed_files = []
    filename_mapping = {}  # 🆕 记录文件名映射
    
    logger.info(f"[BATCH_ARCHIVE] 开始批量归档: {len(pending_archives)}条记录, 附件目录: {attachments_dir}")
    
    # 🆕 每处理10个文件输出一次进度
    progress_interval = 10
    
    for item in pending_archives:
        record_id = item['record_id']
        files_dict = item['files']
        
        # 初始化该record的映射
        if record_id not in filename_mapping:
            filename_mapping[record_id] = {}
        
        for field_name, filenames in files_dict.items():
            if field_name not in FILE_FIELDS:
                continue
            
            # 初始化该字段的映射
            if field_name not in filename_mapping[record_id]:
                filename_mapping[record_id][field_name] = {}
            
            for filename in filenames:
                total_files += 1
                result = _match_and_archive_file(
                    filename=filename,
                    attachments_dir=attachments_dir,
                    record_id=record_id,
                    field_name=field_name
                )
                
                if result:
                    archived_files += 1
                    # 🆕 记录文件名映射
                    filename_mapping[record_id][field_name][filename] = result
                    logger.debug(f"[BATCH_ARCHIVE] 映射: {filename} → {result}")
                else:
                    failed_files.append({
                        'filename': filename,
                        'record_id': record_id,
                        'field': field_name
                    })
                
                # 🆕 输出进度（每10个文件）
                if total_files % progress_interval == 0:
                    logger.info(
                        f"[BATCH_ARCHIVE] 进度: {archived_files}/{total_files} "
                        f"(成功率: {archived_files*100//total_files if total_files>0 else 0}%)"
                    )
    
    logger.info(
        f"[BATCH_ARCHIVE] 归档完成: "
        f"总计={total_files}, 成功={archived_files}, 失败={len(failed_files)}"
    )
    
    return {
        'total': total_files,
        'archived': archived_files,
        'failed': len(failed_files),
        'failed_details': failed_files,
        'filename_mapping': filename_mapping  # 🆕 返回映射
    }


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
    
    def __init__(self, db_path: str = "data/xcs_genius.db", pool_size: int = 5):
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


def _backup_for_operation(db_path: str = "data/xcs_genius.db") -> Optional[str]:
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
    """清除操作记录和备份文件"""
    try:
        if os.path.exists("last_operation.json"):
            os.remove("last_operation.json")
            logger.debug("[OPERATION] 已清除操作记录")
        if os.path.exists("last_operation_backup.db"):
            os.remove("last_operation_backup.db")
            logger.debug("[OPERATION] 已清除备份文件")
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
    schema = get_schema(table_name)
    valid_fields = set(schema["fields"].keys()) if schema else set()
    
    known_operators = {"eq", "ne", "lt", "gt", "lte", "gte", "like", "in", "is_null", "is_not_null", "exact", "similarity", "similar"}
    resolved_conditions = {}
    for key, value in conditions.items():
        raw_base, raw_op = _parse_condition_field(key)
        lookup_key = raw_base.lower()
        resolved_base = alias_map.get(lookup_key, raw_base)
        base_field = resolved_base
        if valid_fields and base_field not in valid_fields:
            logger.warning(f"[WHERE] 拒绝非法字段名: {key} → {base_field}")
            continue
        if raw_op in known_operators:
            resolved_key = f"{resolved_base}__{raw_op}"
        else:
            resolved_key = resolved_base
        resolved_conditions[resolved_key] = value
    
    where_parts = []
    params = []
    smiles_condition = None
    
    for field, value in resolved_conditions.items():
        actual_field, operator = _parse_condition_field(field)
        
        # SMILES字段特殊处理
        if actual_field == "smiles":
            if operator == "similarity" or operator == "similar":
                # 模糊检索：相似度检索
                threshold = 0.3  # ⭐ 默认相似度阈值0.3
                if isinstance(value, dict):
                    threshold = value.get("threshold", 0.3)  # ⭐ 默认0.3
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
        elif operator == "ne":
            where_parts.append(f"{actual_field} != ?")
            params.append(value)
        elif operator == "in":
            if isinstance(value, list):
                if len(value) == 0:
                    where_parts.append("1 = 0")
                else:
                    placeholders = ", ".join(["?"] * len(value))
                    where_parts.append(f"{actual_field} IN ({placeholders})")
                    params.extend(value)
            else:
                where_parts.append(f"{actual_field} = ?")
                params.append(value)
        elif operator == "is_null":
            if value:
                where_parts.append(f"({actual_field} IS NULL OR {actual_field} = '')")
            else:
                where_parts.append(f"({actual_field} IS NOT NULL AND {actual_field} != '')")
        elif operator == "is_not_null":
            if value:
                where_parts.append(f"({actual_field} IS NOT NULL AND {actual_field} != '')")
            else:
                where_parts.append(f"({actual_field} IS NULL OR {actual_field} = '')")
        elif operator == "eq" or operator == field:
            where_parts.append(f"{actual_field} = ?")
            params.append(value)
        else:
            where_parts.append(f"{actual_field} = ?")
            params.append(value)
    
    where_clause = " WHERE " + " AND ".join(where_parts) if where_parts else ""
    return where_clause, params, smiles_condition


def _match_single_smiles(
    query_smiles: str,
    all_records: List[tuple],
    fields: List[str],
    mode: str,
    threshold: float = 0.3  # ⭐ 默认阈值0.3
) -> Dict[str, Any]:
    """对单个SMILES执行相似度匹配（统一使用Tanimoto相似度）
    
    ⭐ 改进：
    1. 移除精确匹配优先逻辑，统一使用相似度计算
    2. 返回所有超过阈值的记录（按相似度降序，最多50条）
    
    Args:
        query_smiles: 查询的SMILES字符串
        all_records: 所有数据库记录
        fields: 字段列表
        mode: 匹配模式（已废弃，保留兼容性）
        threshold: 相似度阈值（默认0.3）
        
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
    
    # 按相似度降序排序，返回所有超过阈值的记录（最多50条保护）
    total_matches = 0  # 🆕 记录总匹配数
    if filtered_results and similarities:
        # 将记录和相似度配对后排序
        paired = list(zip(filtered_results, similarities))
        paired.sort(key=lambda x: x[1], reverse=True)  # 按相似度降序
        total_matches = len(paired)  # 🆕 保存总匹配数
        
        # 🆕 极端保护：最多返回50条（避免界面过载）
        MAX_RETURN = 50
        if len(paired) > MAX_RETURN:
            logger.warning(f"[SIMILARITY] 匹配{len(paired)}条记录，限制返回前{MAX_RETURN}条（阈值{threshold}）")
            paired = paired[:MAX_RETURN]
        # 否则返回全部
        
        filtered_results = [p[0] for p in paired]
        similarities = [p[1] for p in paired]
        logger.info(f"[SIMILARITY] 返回{len(filtered_results)}条记录（总匹配{total_matches}条）")
    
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
        "total_matches": total_matches,  # 🆕 添加总匹配数字段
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
        # 🆕 保存原始输入映射 {canonical: original_input}
        original_input_map = {}
        
        # 1. 标准化所有SMILES并去重
        canonical_map = {}  # {canonical: [original_smiles]}
        invalid_smiles = []
        
        for smiles in smiles_list:
            # 🆕 保存第一次见到这个SMILES的原始值
            if smiles not in original_input_map.values():
                original_for_this = smiles
            else:
                original_for_this = smiles
            
            canonical, error = canonicalize_smiles(smiles)
            if not canonical:
                invalid_smiles.append({"smiles": smiles, "error": error})
                continue
            
            # 🆕 保存原始输入到canonical的映射
            if canonical not in original_input_map:
                original_input_map[canonical] = smiles  # 保存第一个原始输入
            
            if canonical not in canonical_map:
                canonical_map[canonical] = []
            canonical_map[canonical].append(smiles)
        
        if not canonical_map:
            # 所有SMILES都无效
            error_msg = "所有SMILES都无法标准化\n\n"
            for item in invalid_smiles:
                error_msg += f"- `{item['smiles']}`: {item['error']}\n"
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
                "original_input": original_input_map.get(canonical, canonical),  # 🆕 添加原始输入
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
                
                # ⭐ 显示全部字段 + Structure列（使用XCurve内联组件）
                non_canonical_fields = [f for f in fields if f != 'canonical_smiles']
                
                # 表头 - Row + 所有字段 + Structure列（在smiles后）
                if 'smiles' in non_canonical_fields:
                    smiles_idx = non_canonical_fields.index('smiles')
                    display_fields = (
                        ['Row'] + 
                        non_canonical_fields[:smiles_idx+1] +  # Row + ... + smiles
                        ['Structure'] +                         # 🆕 Structure列
                        non_canonical_fields[smiles_idx+1:]     # 其余字段
                    )
                else:
                    # 如果没有smiles字段，不添加Structure列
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
                                
                                # 🆕 添加Structure列（内联SMILES组件）
                                canonical = record.get('canonical_smiles', original_smiles)
                                if canonical and canonical != 'N/A':
                                    # 使用Medium尺寸适配表格单元格
                                    smiles_component = f'```data {{\"data_type\": \"smiles\", \"content\": {{\"value\": \"{canonical}\", \"ui_size\": \"Medium\"}}}}```'
                                    row_values.append(smiles_component)
                                else:
                                    row_values.append('N/A')
                            else:
                                row_values.append('N/A')
                                row_values.append('N/A')  # Structure列也显示N/A
                        elif field == 'is_deal':
                            value = record.get(field, 0)
                            row_values.append('✅' if value == 1 else '❌')
                        elif field == 'synthesis_status':
                            value = record.get(field, 'N/A')
                            if value == '已完成':
                                row_values.append('✅')
                            elif value == '未合成':
                                row_values.append('⏳')
                            else:
                                row_values.append('N/A')
                        elif field in FILE_FIELDS:
                            files_json = record.get(field, '[]')
                            try:
                                import json as json_lib, os, re
                                files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                if files and len(files) > 0:
                                    record_id = record.get('id', '')
                                    uuid_pat = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                                    links = []
                                    for filename in files:
                                        fpath = _find_file_in_nfs(filename, record_id)
                                        dn = os.path.basename(filename)
                                        m = re.search(uuid_pat, dn)
                                        if m:
                                            dn = dn[:m.start()] + m.group(1)
                                        if fpath:
                                            links.append(f'```data {{"data_type":"file_link","content":{{"label":"{dn}","link":"{fpath}","view":"outer"}}}}```')
                                        else:
                                            links.append(f"❌ {dn}")
                                    row_values.append("<br>".join(links))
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
                                if field == 'quotation_amount':
                                    row_values.append(f"¥{value:,.1f}")
                                else:
                                    row_values.append(f"{value:.1f}")
                            elif isinstance(value, int):
                                row_values.append(str(value))
                            else:
                                value_str = str(value)
                                if field in TIME_DISPLAY_FIELDS and len(value_str) >= 10:
                                    value_str = value_str[:10]
                                elif len(value_str) > 30:
                                    value_str = value_str[:27] + "..."
                                row_values.append(value_str)
                    
                    table_md += "| " + " | ".join(row_values) + " |\n"
                
                # 分页提示（参考vast的简洁风格）
                if offset + len(results) < total_count:
                    table_md += f"\n💡 还有 {total_count - offset - len(results)} 条记录，回复「下一页」查看更多\n"
                
                components.append({
                    "description": table_md,
                    "type": "markdown",
                    "data": {}
                })
                
                # 附件已在表格内联显示，不再单独列出
            else:
                components.append({
                    "description": "*未找到匹配的记录*\n\n",
                    "type": "markdown",
                    "data": {}
                })
            
            # ⭐ 不再输出JSON（避免大模型看到真实SMILES）
            # XCurve组件已包含所有可视化数据，前端可直接解析
            
            # 📥 Excel 下载链接
            try:
                export_result = _export_query_to_excel(formatted_results, fields, table)
                if export_result:
                    export_path, export_name = export_result
                    components.append({
                        "description": "",
                        "type": "file_link",
                        "data": {
                            "label": f"📥 下载Excel ({len(formatted_results)}条记录)",
                            "link": export_path,
                            "view": "outer"
                        }
                    })
            except Exception as e:
                logger.warning(f"[QUERY] Excel导出失败: {e}")

            # 📦 附件打包下载
            try:
                zip_result = _export_attachments_zip(formatted_results)
                if zip_result:
                    zip_path, _, file_count = zip_result
                    components.append({
                        "description": "",
                        "type": "file_link",
                        "data": {
                            "label": f"📦 下载附件 ({file_count}个文件)",
                            "link": zip_path,
                            "view": "outer"
                        }
                    })
            except Exception as e:
                logger.warning(f"[QUERY] 附件zip导出失败: {e}")
            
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
    
    # 统计摘要：始终生成 json_data["statistics"]，LLM 文本仅多分子时输出
    all_similarities = []
    for result in results_by_canonical.values():
        if result["similarities"]:
            all_similarities.extend(result["similarities"])
    
    if all_similarities:
        exact_sims = [s for s in all_similarities if s == 1.0]
        high_sims = [s for s in all_similarities if 0.95 <= s < 1.0]
        medium_sims = [s for s in all_similarities if 0.85 <= s < 0.95]
        low_sims = [s for s in all_similarities if threshold <= s < 0.85]
        avg_sim = sum(all_similarities) / len(all_similarities)
        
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
        
        if is_multi:
            output.append("=" * 50)
            output.append("[INFO] 查询统计：")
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
            output.append(f"  相似度统计:")
            output.append(f"    • 平均值: {avg_sim:.3f}")
            output.append(f"    • 最高值: {max(all_similarities):.3f}")
            output.append(f"    • 最低值: {min(all_similarities):.3f}")
            output.append(f"    • 阈值: {threshold:.3f}")
    
    if is_multi:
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
                first_result = results_by_canonical[first_canonical]
                original_input = first_result.get("original_input", first_canonical)  # 🆕 使用original_input
                
                # 🆕 同时显示原始输入和标准化SMILES
                if original_input == first_canonical:
                    # 输入已经是标准化格式
                    title_md += f"（查询分子: `{first_canonical}`）"
                else:
                    # 输入和标准化不同，显示对比
                    title_md += f"（查询分子: `{original_input}` → 标准化为 `{first_canonical}`）"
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
                # 🆕 使用original_input而不是original_smiles[0]
                original_input = result.get("original_input", canonical)
                
                # 🆕 调试日志
                logger.info(f"[SMILES_DISPLAY] canonical={canonical[:50]}...")
                logger.info(f"[SMILES_DISPLAY] original_input={original_input[:50] if len(original_input) > 50 else original_input}")
                logger.info(f"[SMILES_DISPLAY] 是否相同={original_input == canonical}")
                
                # 2.1 分子结构可视化（简化标题）
                section_title = f"### 🧪 查询分子" if total_molecules == 1 else f"### 🧪 分子 {idx}"
                section_title += "\n\n"
                
                # 🆕 只有当输入和标准化不同时，才在文本中显示对比说明
                # 对于CDXML查询（original == canonical），SMILES由type="smiles"组件自动显示，避免重复
                if original_input != canonical:
                    section_title += f"**输入SMILES**: `{original_input}`  \n"
                    section_title += f"**标准化SMILES**: `{canonical}`  \n"
                    section_title += "💡 *注: 两个SMILES表示同一分子，系统已自动标准化*\n\n"
                # else: 不添加SMILES文本，由下方的type="smiles"组件自动显示
                
                components.append({
                    "description": section_title,
                    "type": "smiles",
                    "data": {
                        "value": canonical,  # ✅ 真实的标准化SMILES
                        "ui_size": "Large"  # ⭐ 增大查询分子展示（与vast一致）
                    }
                })
                
                # 2.2 构建记录表格（⭐ 显示全部字段，参考vast布局）
                if result['matches']:
                    table_md = ""  # 直接显示表格，无标题（参考vast）
                    
                    # ⭐ 显示全部字段 + Structure列 + Similarity列
                    non_canonical_fields = [f for f in fields if f != 'canonical_smiles']
                    
                    # 找到smiles字段的位置，在其后插入Structure和Similarity列
                    if 'smiles' in non_canonical_fields:
                        smiles_idx = non_canonical_fields.index('smiles')
                        # 列顺序：Row + [id] + smiles + Structure + Similarity + [其他所有字段]
                        display_fields = (
                            ['Row'] + 
                            non_canonical_fields[:smiles_idx] +   # smiles前的字段（如id）
                            ['smiles'] +                           # smiles列（原始字符串）
                            ['Structure'] +                        # 🆕 Structure列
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
                                    
                                    # 🆕 添加Structure列（内联SMILES组件）
                                    if db_canonical_smiles and db_canonical_smiles != 'N/A':
                                        # 使用Medium尺寸适配表格单元格
                                        smiles_component = f'```data {{\"data_type\": \"smiles\", \"content\": {{\"value\": \"{db_canonical_smiles}\", \"ui_size\": \"Medium\"}}}}```'
                                        row_values.append(smiles_component)
                                    else:
                                        row_values.append('N/A')
                                    
                                    # ⭐ 添加相似度列
                                    row_values.append(f"{sim:.3f}")
                                else:
                                    row_values.append('N/A')
                                    row_values.append('N/A')  # Structure列
                                    row_values.append('N/A')  # Similarity列
                            elif field == 'is_deal':
                                value = record_dict.get(field, 0)
                                row_values.append('✅' if value == 1 else '❌')
                            elif field == 'synthesis_status':
                                value = record_dict.get(field, 'N/A')
                                if value == '已完成':
                                    row_values.append('✅')
                                elif value == '未合成':
                                    row_values.append('⏳')
                                else:
                                    row_values.append('N/A')
                            elif field in FILE_FIELDS or field == 'quotation_files':
                                files_json = record_dict.get(field, '[]')
                                try:
                                    import json as json_lib, os, re
                                    files = json_lib.loads(files_json) if isinstance(files_json, str) else files_json
                                    if files and len(files) > 0:
                                        record_id = record_dict.get('id', '')
                                        uuid_pat = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                                        links = []
                                        for fname in files:
                                            fpath = _find_file_in_nfs(fname, record_id)
                                            dn = os.path.basename(fname)
                                            m = re.search(uuid_pat, dn)
                                            if m:
                                                dn = dn[:m.start()] + m.group(1)
                                            if fpath:
                                                links.append(f'```data {{"data_type":"file_link","content":{{"label":"{dn}","link":"{fpath}","view":"outer"}}}}```')
                                            else:
                                                links.append(f"❌ {dn}")
                                        row_values.append("<br>".join(links))
                                    else:
                                        row_values.append('N/A')
                                except Exception as e:
                                    logger.warning(f"[SMILES_QUERY] 文件字段处理失败 ({field}): {e}")
                                    row_values.append('N/A')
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
                                    value_str = str(value)
                                    if field in TIME_DISPLAY_FIELDS and len(value_str) >= 10:
                                        value_str = value_str[:10]
                                    elif len(value_str) > 30:
                                        value_str = value_str[:27] + "..."
                                    row_values.append(value_str)
                        
                        # 构建表格行
                        table_md += "| " + " | ".join(row_values) + " |\n"
                    
                    components.append({
                        "description": table_md,
                        "type": "markdown",
                        "data": {}
                    })
                    
                    # 📥 每个分组表格下方紧贴独立下载链接
                    try:
                        group_records = [dict(zip(fields, rec)) for rec in result['matches']]
                        if group_records:
                            export_result = _export_query_to_excel(group_records, fields, table)
                            if export_result:
                                export_path, _ = export_result
                                components.append({
                                    "description": "",
                                    "type": "file_link",
                                    "data": {
                                        "label": f"📥 下载Excel ({len(group_records)}条记录)",
                                        "link": export_path,
                                        "view": "outer"
                                    }
                                })
                    except Exception as e:
                        logger.warning(f"[SMILES_QUERY] 分组Excel导出失败: {e}")

                    # 📦 附件打包下载
                    try:
                        if group_records:
                            zip_result = _export_attachments_zip(group_records)
                            if zip_result:
                                zip_path, _, file_count = zip_result
                                components.append({
                                    "description": "",
                                    "type": "file_link",
                                    "data": {
                                        "label": f"📦 下载附件 ({file_count}个文件)",
                                        "link": zip_path,
                                        "view": "outer"
                                    }
                                })
                    except Exception as e:
                        logger.warning(f"[SMILES_QUERY] 附件zip导出失败: {e}")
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
            
            # 附件已在表格内联显示，不再单独列出
            
            # 3. 统计信息组件（单分子/多分子查询均显示）
            if json_data.get("statistics"):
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
            
            # 📥 Excel 下载链接已在每个分组表格下方独立生成，此处不再重复
            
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

def insert_record(table: str, data: Dict[str, Any], confirm_duplicate: bool = False, use_form: bool = False, generate_full_form: bool = False) -> ToolResponse:
    """插入一条记录到数据库（通用版本）
    
    ⚠️⚠️⚠️ 关键规则：此函数有 2 个必填参数 ⚠️⚠️⚠️
    1. table (必填)
    2. data (必填) ← 绝对不能省略！即使 use_form=True 也必须传！
    
    💡 常见误区：
    ❌ insert_record(table="quotation_records", use_form=True)  ← 错误！缺少data
    ✅ insert_record(table="quotation_records", data={"smiles": "CCO"}, use_form=True)  ← 正确！
    
    Args:
        table (str): 【必填】表名，如 "quotation_records"
        
        data (dict): 【必填】字段-值字典，如 {"smiles": "CCO", "requester": "客户A"}
                    ⚠️ 即使信息不完整也要传！至少包含用户提供的信息
                    ⚠️ 即使 use_form=True 也要传！data用于初始化表单
                    支持字段别名，如 {"SMILES": "CCO", "需求方": "客户A"}
                    
        confirm_duplicate (bool): 【可选】是否确认插入重复SMILES（默认False）
        
        use_form (bool): 【可选】当缺少必填字段时，是否返回表单让用户补全（默认False）
                        ⚠️ 注意：use_form=True 时，data参数仍然必填！
                        data会用于初始化表单，用户只需补全缺失字段
        
        generate_full_form (bool): 【可选】重复检测通过后，生成全字段表单（默认False）
                                  用于表单插入流程：SMILES校验 → 重复检测 → 弹出全字段表单
        
    Returns:
        ToolResponse: 操作结果，包含插入的记录ID和内容
        
    ✅ 正确示例：
        # 示例1: 完整数据插入
        insert_record(
            table="quotation_records", 
            data={"smiles": "CCO", "requester": "客户A", "applicant": "张三", 
                  "quoter": "李四", "quotation_amount": 5000, "is_deal": 0}
        )
        
        # 示例2: 确认插入重复SMILES
        insert_record(
            table="quotation_records", 
            data={...}, 
            confirm_duplicate=True
        )
        
        # 示例3: 信息不完整，使用表单补全（最常用）
        insert_record(
            table="quotation_records", 
            data={"smiles": "CCO", "requester": "客户A"},  # ← data必填！
            use_form=True
        )
    
    ❌ 错误示例（会导致错误）：
        insert_record(table="quotation_records")  
        # [ERROR] 缺少data参数
        
        insert_record(table="quotation_records", use_form=True)  
        # [ERROR] 缺少data参数（即使use_form=True，data仍必填！）
        
        insert_record(data={"smiles": "CCO"})  
        # [ERROR] 缺少table参数
        
    特殊说明：
        - 流水号（id）由系统自动生成（YYYYMMDD0001格式），无需用户提供
        - SMILES字段会自动校验合法性，无效的SMILES会被拒绝
        - 插入前会检查SMILES重复（基于标准化SMILES），检测到重复需用户确认
        - 数据库存储原始SMILES字符串和标准化SMILES，用于检索和重复检查
    """
    logger.info(f"[INSERT] 开始插入: 表={table}, confirm_duplicate={confirm_duplicate}")
    
    # 🆕 P0修复: 处理AgentScope参数序列化Bug
    if isinstance(confirm_duplicate, str):
        confirm_duplicate = confirm_duplicate.lower() in ('true', '1', 'yes')
        logger.warning(f"[INSERT] ⚠️ confirm_duplicate参数被序列化为字符串，已修复: {confirm_duplicate}")
    
    if isinstance(use_form, str):
        use_form = use_form.lower() in ('true', '1', 'yes')
        logger.warning(f"[INSERT] ⚠️ use_form参数被序列化为字符串，已修复: {use_form}")
    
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
                if smiles_value.startswith("__INVALID_TOKEN__:"):
                    token = smiles_value.replace("__INVALID_TOKEN__:", "")
                    return _error_response(
                        f"❌ SMILES Token失效\n\n"
                        f"Token: {token}\n"
                        f"可能原因：\n"
                        f"1. Token已从数据库中删除\n"
                        f"2. 数据库Token表损坏\n"
                        f"3. 会话过期后Token未持久化\n\n"
                        f"解决方法：\n"
                        f"- 如果是新插入的记录，请重新提供原始SMILES字符串\n"
                        f"- 如果是引用已有记录，请从数据库查询原始SMILES"
                    )
                
                from xcs_genius.core.smiles_utils import canonicalize_smiles
                canonical, error = canonicalize_smiles(smiles_value)
                if not canonical:
                    return _error_response(f"SMILES标准化失败: {error}")
                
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
                preview += f"表: {table}\n"  # ⭐ Phase 10: 增加表名显示
                preview += "\n"
                
                # 待插入数据（完整）
                preview += "【待插入数据】\n"
                preview += f"  smiles: `{original}`\n"
                preview += f"  canonical_smiles: `{canonical}`\n"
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
                    preview += f"  smiles: `{rec[1]}`\n"
                    preview += f"  canonical_smiles: `{rec[2]}`\n"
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
                
                from xcs_genius.core import operation_guard
                operation_guard.register(f"insert_dup:{table}")
                return _error_response(preview)
        
        # 3.7. 全字段表单生成（重复检测通过后触发）
        if generate_full_form:
            from xcs_genius.core.form_builder import QuotationFormBuilder
            from xcs_genius.core.response_builder import build_form_response
            
            logger.info(f"[INSERT_FORM] 重复检测通过，生成全字段表单（已有 {len(resolved_data)} 个字段预填充）")
            
            form_fields = QuotationFormBuilder.build_full_insert_fields(
                table=table,
                provided_data=resolved_data
            )
            
            return build_form_response(
                fields=form_fields,
                action_type="chat",
                action_value=f"插入记录到{table}表",
                title="新增报价记录",
                description="请填写以下信息后提交。已知信息已自动填充，必填字段标有 * 号。",
                prefix_text="📝 请填写完整的报价记录信息"
            )
        
        # 4. 验证字段（包括SMILES校验）
        is_valid, error_msg = validate_fields(table, resolved_data)
        if not is_valid:
            # 🆕 检查是否为缺失必填字段的情况，且use_form=True
            if use_form and "缺少必填信息" in error_msg:
                # 🎯 使用新的表单构建器生成表单
                from xcs_genius.core.form_builder import QuotationFormBuilder
                from xcs_genius.schema_registry import TABLE_SCHEMAS
                
                logger.info(f"[INSERT_FORM] 缺少必填字段，使用QuotationFormBuilder生成表单")
                
                schema = TABLE_SCHEMAS.get(table, {})
                fields_meta = schema.get("fields", {})
                
                # 收集缺失的必填字段信息
                missing_fields = {}
                for field_name, field_info in fields_meta.items():
                    if field_info.get("required") and field_name not in resolved_data:
                        # 获取字段别名作为标签
                        field_aliases = field_info.get("aliases", [])
                        field_label = field_aliases[0] if field_aliases else field_name
                        
                        missing_fields[field_name] = {
                            "label": field_label,
                            "required": True,
                            "type": field_info.get("type", "TEXT"),
                            "description": field_info.get("description", "")
                        }
                
                # 使用QuotationFormBuilder构建字段
                form_fields = QuotationFormBuilder.build_insert_fields(
                    table=table,
                    provided_data=resolved_data,
                    missing_fields=missing_fields
                )
                
                # 构建友好的字段列表文本
                missing_fields_list = []
                for fname, finfo in missing_fields.items():
                    missing_fields_list.append(finfo["label"])
                missing_fields_text = "、".join(missing_fields_list)
                
                friendly_description = (
                    f"还需要以下信息：{missing_fields_text}\n\n"
                    f"已提供的信息将自动填充，您只需补充缺失的字段即可。"
                )
                
                from xcs_genius.core.response_builder import build_form_response
                return build_form_response(
                    fields=form_fields,
                    action_type="chat",
                    action_value=f"插入记录到{table}表",
                    title=f"补全 {table} 必填信息",
                    description=friendly_description,
                    prefix_text=f"📝 检测到缺少 {len(missing_fields)} 个必填字段"
                )
            else:
                # 原有逻辑：返回错误
                return _error_response(error_msg)
        
        # 4.5. 业务规则验证
        is_valid, error_msg = _validate_business_rules(resolved_data)
        if not is_valid:
            return _error_response(error_msg)
        
        # 4.6. is_deal 状态矛盾字段清洗
        # 前端 condition 仅控制可见性，切换选项后已填值仍会提交
        # 此处根据 is_deal 实际值，移除矛盾字段，让 fill_defaults 填默认值
        if "is_deal" in resolved_data:
            if resolved_data["is_deal"] == 1:
                resolved_data.pop("loss_reason", None)
            elif resolved_data["is_deal"] == 0:
                for _f in ("contract_number", "project_name", "project_director",
                           "project_leader", "project_start_time", "compound_id",
                           "synthesis_status", "batch_id", "delivery_amount",
                           "quotation_files", "qc_files", "final_report_files", "other_files"):
                    resolved_data.pop(_f, None)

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
        MAX_QUERY_LIMIT = 500
        try:
            if limit is None or limit == "" or (isinstance(limit, str) and limit.strip() == ""):
                limit = 5
            limit = int(limit)
            if limit < 0:
                limit = 5
            if limit > MAX_QUERY_LIMIT:
                limit = MAX_QUERY_LIMIT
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
        threshold = 0.3  # ⭐ 默认阈值0.3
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
                        threshold = smiles_value.get("threshold", 0.3)  # ⭐ 默认阈值0.3
                        smiles_value = smiles_value.get("smiles", smiles_value)
                    
                    # 统一转换为列表
                    if isinstance(smiles_value, list):
                        normalized = []
                        for item in smiles_value:
                            if isinstance(item, dict):
                                normalized.append(item.get('original') or item.get('canonical') or str(item))
                            else:
                                normalized.append(str(item))
                        smiles_list = normalized
                    elif isinstance(smiles_value, str):
                        # 单个SMILES，转成列表
                        smiles_list = [smiles_value]
                    elif isinstance(smiles_value, dict):
                        # Token还原后的格式 {original: xxx, canonical: xxx}
                        # 🆕 优先使用original保留用户原始输入
                        original = smiles_value.get("original")
                        canonical = smiles_value.get("canonical")
                        if original:
                            smiles_list = [original]  # 使用原始输入！
                        elif canonical:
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
            real = os.path.realpath(cdxml_path)
            if ".." in os.path.normpath(cdxml_path):
                return _error_response("❌ 非法路径：不允许包含路径遍历符号")
            resolved_path = real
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
        # query_records会识别__similarity后缀并使用相似度匹配（阈值0.3）
        merged_conditions["smiles__similarity"] = {
            "smiles": canonical_smiles_list,
            "threshold": 0.3  # 默认阈值0.3（与原始逻辑一致）
        }
        
        logger.info(
            f"[CDXML_QUERY] 转发相似度查询: {len(canonical_smiles_list)}个SMILES, "
            f"阈值=0.3, limit={limit}, 额外条件={len(merged_conditions)-1}个"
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
        
        if isinstance(updates, str):
            try:
                import json as _json_upd
                updates = _json_upd.loads(updates)
                logger.warning(f"[UPDATE] updates 从字符串自动解析为 dict: {updates}")
            except (json.JSONDecodeError, TypeError):
                pass
        
        # 🆕 P0修复: 处理AgentScope参数序列化Bug
        if isinstance(confirm, str):
            confirm = confirm.lower() in ('true', '1', 'yes')
            logger.warning(f"[UPDATE] ⚠️ confirm参数被序列化为字符串，已修复: {confirm}")
        
        # updates 类型校验：confirm=False 时必须提供；confirm=True 时允许为空（缓存恢复兜底）
        if not confirm:
            if not updates or not isinstance(updates, dict):
                return _error_response(f"updates 参数必须是字典类型，当前类型: {type(updates).__name__}")
        
        # record_id 和 conditions 必须提供其中一个
        if not record_id and not conditions:
            return _error_response("必须提供 record_id 或 conditions 参数来定位要更新的记录")
        
        if record_id and conditions:
            return _error_response("record_id 和 conditions 不能同时提供，请选择其中一个")
        
        # 智能缓存恢复：自动补全LLM遗漏的参数
        if confirm:
            try:
                from xcs_genius.server import generate_cache_key
                session_cache = _get_session_cache()  # ← 使用会话级缓存
                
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
                    if cache_key in session_cache:  # ← 使用会话级缓存
                        cached_updates = session_cache[cache_key].get('data', {})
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
                    for key, value in session_cache.items():  # ← 使用会话级缓存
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
        
        # 后置检查：缓存恢复后 updates 仍必须是有效字典
        if not updates or not isinstance(updates, dict):
            return _error_response(
                "❌ 未能恢复更新参数。\n\n"
                "**可能原因**：预览已过期或缓存被清理。\n"
                "💡 **解决方法**：请重新发送完整的更新指令。"
            )
        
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
                    result_text += f"  smiles: `{record_dict.get('smiles', 'N/A')}`\n"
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
                from xcs_genius.server import generate_cache_key
                session_cache = _get_session_cache()  # ← 使用会话级缓存
                
                cache_key = generate_cache_key(
                    context_path="",  # update_record不需要context_path
                    table=table,
                    identifier=current_record_id,
                    operation="update"
                )
                
                # 🔧 智能重复预览检测（保留LLM稳健机制，改进用户体验）
                if cache_key in session_cache:  # ← 使用会话级缓存
                    cached_data = session_cache[cache_key].get('data', {})
                    
                    # 比较当前updates和缓存的updates是否相同
                    if cached_data == resolved_updates:
                        logger.info(f"[UPDATE_PREVIEW] ⚠️ 检测到重复预览（相同参数）")
                        
                        from xcs_genius.core import operation_guard
                        operation_guard.register(f"update:{table}")
                        
                        conn.close()
                        return _success_response(
                            f"⚠️ 更新预览已展示，等待用户确认。\n"
                            f"记录: {current_record_id}\n"
                            f"请等待用户回复「确认」后再调用 confirm=True。"
                        )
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
            import json as _json
            uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
            for field_name, value in resolved_updates.items():
                if field_name in FILE_FIELDS:
                    if isinstance(value, list):
                        # 读取已有文件，合并预览
                        existing_files = []
                        try:
                            cursor.execute(f"SELECT {field_name} FROM {table} WHERE id = ?", (current_record_id,))
                            row = cursor.fetchone()
                            if row and row[0]:
                                existing_files = _json.loads(row[0]) if isinstance(row[0], str) else (row[0] or [])
                        except Exception:
                            existing_files = []
                        new_clean = []
                        for f in value:
                            bn = os.path.basename(f)
                            m = re.search(uuid_pattern, bn)
                            new_clean.append(bn[:m.start()] + m.group(1) if m else bn)
                        existing_names = {os.path.basename(f): f for f in existing_files}
                        for nc in new_clean:
                            existing_names[nc] = nc
                        merged_display = list(existing_names.keys())
                        added = [n for n in new_clean if n not in [os.path.basename(f) for f in existing_files]]
                        replaced = [n for n in new_clean if n in [os.path.basename(f) for f in existing_files]]
                        field_label = FILE_FIELD_LABELS.get(field_name, field_name)
                        hint_parts = []
                        if added:
                            hint_parts.append(f"新增: {', '.join(added)}")
                        if replaced:
                            hint_parts.append(f"覆盖: {', '.join(replaced)}")
                        hint = "（" + "；".join(hint_parts) + "）" if hint_parts else ""
                        warning_message += f"- `{field_label}`: 合并后{len(merged_display)}个文件 {hint}\n"
                    else:
                        warning_message += f"- `{field_name}`: {value}\n"
                else:
                    warning_message += f"- `{field_name}`: {value}\n"
            warning_message += f"\n"
            
            # ⭐ 用户友好的确认提示（不显示技术调用语句）
            warning_message += f"⚠️ **请谨慎操作！** 支持撤销恢复。\n\n"
            warning_message += f"💡 如需执行更新，请回复：**确认**\n\n"
            warning_message += f"🔔 **待确认操作**: 更新记录 {current_record_id}\n\n"
            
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
                from xcs_genius.server import CACHE_TTL
                session_cache = _get_session_cache()  # ← 使用会话级缓存
                
                # datetime 已在文件顶部全局导入，不需要重复导入
                cache_key = generate_cache_key(
                    context_path="",
                    table=table,
                    identifier=current_record_id,
                    operation="update"
                )
                session_cache[cache_key] = {  # ← 保存到会话级缓存
                    'data': resolved_updates,
                    'timestamp': datetime.now().timestamp()
                }
                logger.info(f"[UPDATE_PREVIEW] ✅ 预览参数已保存到会话缓存: {cache_key}")
                
                from xcs_genius.core import operation_guard
                operation_guard.register(f"update:{table}")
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
            
            # ⭐ 特殊处理：文件字段追加合并（同名覆盖）
            if field_name in FILE_FIELDS:
                import json as _json
                existing_files = []
                try:
                    cursor.execute(f"SELECT {field_name} FROM {table} WHERE id = ?", (current_record_id,))
                    row = cursor.fetchone()
                    if row and row[0]:
                        existing_files = _json.loads(row[0]) if isinstance(row[0], str) else (row[0] or [])
                except Exception:
                    existing_files = []
                new_normalized = _normalize_files_field(value)
                try:
                    new_files = _json.loads(new_normalized) if isinstance(new_normalized, str) else []
                except Exception:
                    new_files = []
                existing_names = {os.path.basename(f): f for f in existing_files}
                for nf in new_files:
                    existing_names[os.path.basename(nf)] = nf
                value = _json.dumps(list(existing_names.values()), ensure_ascii=False)
                logger.info(f"[UPDATE] 文件字段合并: {field_name} = {value}")
            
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
                    clean_names = [os.path.basename(f) for f in value]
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
        success_message += "🏁 **操作已完成** - 更新流程已结束\n\n"  # ⭐ Phase 12: 新增
        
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
        # 🆕 P0修复: 处理AgentScope参数序列化Bug
        # AgentScope可能将 confirm=False 序列化为字符串 "fals" 或 "false"
        if isinstance(confirm, str):
            confirm = confirm.lower() in ('true', '1', 'yes')
            logger.warning(f"[DELETE] ⚠️ confirm参数被序列化为字符串，已修复: {confirm}")
        
        # 🆕 智能缓存恢复：自动补全LLM遗漏的参数（与update_record一致）
        if confirm:
            try:
                from xcs_genius.server import generate_cache_key
                session_cache = _get_session_cache()  # ← 使用会话级缓存
                
                # 场景1：LLM提供了conditions（标准流程）
                if conditions:
                    cache_key = generate_cache_key(
                        context_path="",
                        table=table,
                        identifier=str(conditions),
                        operation="delete"
                    )
                    
                    # 从缓存中恢复完整参数
                    if cache_key in session_cache:  # ← 使用会话级缓存
                        cached_conditions = session_cache[cache_key].get('data', {})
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
                    for key, value in session_cache.items():  # ← 使用会话级缓存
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
                        # ⭐ 优化: 多个预览时,批量删除所有预览的记录
                        logger.info(f"[智能恢复] 检测到{len(matching_caches)}个待确认的删除预览，将批量删除")
                        
                        backup_file = _backup_for_operation()
                        
                        # 批量删除所有已预览的记录
                        deleted_count = 0
                        failed_deletes = []
                        
                        for cache_key, cached_data in matching_caches.items():
                            try:
                                conditions_to_delete = cached_data.get('data', {})
                                
                                # 构建WHERE子句
                                where_clause, params, smiles_condition = _build_where_clause(conditions_to_delete, table)
                                
                                # 执行删除
                                cursor.execute(f"DELETE FROM {table}{where_clause}", params)
                                affected = cursor.rowcount
                                deleted_count += affected
                                
                                logger.info(f"[批量删除] ✅ 已删除 {affected} 条记录 (conditions={conditions_to_delete})")
                                
                                # 删除会话级缓存
                                del session_cache[cache_key]  # ← 使用会话级缓存
                                
                            except Exception as e:
                                logger.error(f"[批量删除] ❌ 删除失败: {e}")
                                failed_deletes.append(str(conditions_to_delete))
                        
                        conn.commit()
                        conn.close()
                        
                        # 保存撤销信息
                        _save_last_operation({
                            "type": "DELETE",
                            "table": table,
                            "timestamp": _get_current_timestamp(),
                            "deleted_count": deleted_count,
                            "backup_file": backup_file if backup_file else "last_operation_backup.db"
                        })
                        
                        if failed_deletes:
                            return _success_response(
                                f"✅ 批量删除完成\n\n"
                                f"- 成功删除: {deleted_count} 条记录\n"
                                f"- 失败: {len(failed_deletes)} 个条件\n\n"
                                f"**失败的条件**: {', '.join(failed_deletes)}"
                            )
                        else:
                            return _success_response(
                                f"✅ 批量删除成功\n\n"
                                f"已删除 {deleted_count} 条记录\n\n"
                                f"💡 如需恢复，请立即执行：「撤销上次操作」"
                            )
                        
            except Exception as e:
                logger.error(f"[缓存恢复] 异常: {e}")
                # 不返回错误，继续使用LLM提供的参数
        
        # 参数验证
        if not table:
            return _error_response("table 参数不能为空。正确调用方式: delete_records(table=\"quotation_records\", conditions={\"id\": 5}, confirm=False)")
        
        if isinstance(conditions, str):
            try:
                import json as _json_cond
                conditions = _json_cond.loads(conditions)
                logger.warning(f"[DELETE] conditions 从字符串自动解析为 dict: {conditions}")
            except (json.JSONDecodeError, TypeError):
                pass
        if not conditions or not isinstance(conditions, dict):
            return _error_response(f"conditions 参数必须是字典类型（当前: {type(conditions).__name__}）。正确调用方式: delete_records(table=\"{table}\", conditions={{\"id\": 5}}, confirm=False)")
        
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
            warning_text += "⚠️ **请谨慎操作！** 支持撤销恢复。\n\n"
            warning_text += "💡 如需执行删除，请回复：**确认**\n\n"
            warning_text += "🔔 **待确认操作**: 删除上述记录"
            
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
            
            # ⭐ Phase 11: 添加删除警告信息（增加待确认操作标识）
            warning_text = f"⚠️ **删除预览**\n\n"
            warning_text += f"🔔 **待确认操作**: 删除记录\n"  # ✅ Phase 11: 新增明确的待确认标记
            warning_text += f"表: {table}\n"
            warning_text += f"删除条件: {conditions}\n"
            warning_text += f"匹配记录数: {len(records_dict)} 条\n\n"
            warning_text += "⚠️ **请谨慎操作！** 支持撤销恢复。\n\n"
            
            # 将警告信息添加到表格前
            result_text = warning_text + result_text
            
            # 在末尾添加确认指令
            result_text += f"\n\n💡 如需执行删除，请回复：**确认**"
            
            # 🆕 保存预览参数到缓存（用于confirm恢复）
            try:
                from xcs_genius.server import generate_cache_key
                session_cache = _get_session_cache()  # ← 使用会话级缓存
                
                cache_key = generate_cache_key(
                    context_path="",
                    table=table,
                    identifier=str(conditions),
                    operation="delete"
                )
                session_cache[cache_key] = {  # ← 保存到会话级缓存
                    'data': conditions,
                    'timestamp': datetime.now().timestamp()
                }
                logger.info(f"[DELETE_PREVIEW] ✅ 预览参数已保存到会话缓存: {cache_key}")
                
                from xcs_genius.core import operation_guard
                operation_guard.register(f"delete:{table}")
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
            
            # ⭐ Phase 12: 使用统一的成功消息格式（增加操作完成标记）
            success_message = f"✅ **删除成功** - 已删除 {len(deleted_ids)} 条记录\n\n"
            success_message += f"**删除详情**:\n"
            success_message += f"- 表名: `{table}`\n"
            success_message += f"- 删除的ID: {', '.join(map(str, deleted_ids))}\n"
            success_message += f"- 删除时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            success_message += "**备注**: 如需恢复，可使用撤销操作\n\n"
            success_message += "🏁 **操作已完成** - 删除流程已结束"  # ⭐ Phase 12: 新增
            
            result_text = success_message
            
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
        # 🆕 P0修复: 处理AgentScope参数序列化Bug
        if isinstance(confirm, str):
            confirm = confirm.lower() in ('true', '1', 'yes')
            logger.warning(f"[DELETE_ALL] ⚠️ confirm参数被序列化为字符串，已修复: {confirm}")
        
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
            
            result_text += "🔴 **警告：此操作将删除所有记录！**\n"
            result_text += "✅ 支持撤销：删除后可通过撤销操作恢复\n\n"
            result_text += "💡 如需执行，请回复：**确认**\n\n"
            result_text += f"🔔 **待确认操作**: 清空表 {table}"
            
            from xcs_genius.core import operation_guard
            operation_guard.register(f"delete_all:{table}")
            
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
            
            # ⭐ Phase 12: 使用统一的成功消息格式（增加操作完成标记）
            success_message = f"✅ **删除成功** - 已删除所有记录\n\n"
            success_message += f"**删除详情**:\n"
            success_message += f"- 表名: `{table}`\n"
            success_message += f"- 删除记录数: {total_count} 条\n"
            success_message += f"- 删除的ID: {', '.join(map(str, deleted_ids[:10]))}"
            if len(deleted_ids) > 10:
                success_message += f" ... 等共{len(deleted_ids)}条\n"
            else:
                success_message += "\n"
            success_message += f"- 删除时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            success_message += "**备注**: 如需恢复，可使用撤销操作\n\n"
            success_message += "🏁 **操作已完成** - 删除流程已结束"  # ⭐ Phase 12: 新增
            
            result_text = success_message
            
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
        clean_files = []
        for file_path in files:
            if isinstance(file_path, dict):
                file_path = file_path.get("link", file_path.get("label", ""))
            clean_name = extract_clean_filename(str(file_path))
            if clean_name:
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


def _convert_is_deal_value(value: Any) -> Any:
    """智能转换is_deal字段
    
    支持格式：
    - 数字：0/1
    - 布尔值：True/False
    - 中文：是/否
    - 英文：yes/no/true/false
    
    Args:
        value: 任意类型的值
        
    Returns:
        int: 0 或 1，或 None
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    
    # 处理数字和布尔值
    if isinstance(value, (int, bool)):
        return int(bool(value))
    
    # 处理字符串
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ['是', 'yes', 'true', '1']:
            return 1
        if text in ['否', 'no', 'false', '0']:
            return 0
    
    # 降级到通用转换
    return _convert_to_sqlite_type(value)


def _convert_date_value(value: Any) -> str:
    """标准化日期字段为YYYY-MM-DD格式
    
    支持格式：
    - pandas.Timestamp / datetime对象
    - ISO格式：2024-02-24
    - 中文格式：2024年2月24日
    - 斜杠格式：2024/2/24 或 2024.2.24
    
    Args:
        value: 任意类型的值
        
    Returns:
        str: YYYY-MM-DD格式字符串，或 None
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    
    # 已是标准格式（快速路径）
    if isinstance(value, str):
        import re
        if re.match(r'^\d{4}-\d{2}-\d{2}$', value.strip()):
            return value.strip()
    
    # 处理 datetime/Timestamp 对象
    if hasattr(value, 'strftime'):
        try:
            return value.strftime('%Y-%m-%d')
        except:
            pass
    
    # 尝试解析字符串日期
    if isinstance(value, str):
        import re
        text = value.strip()
        
        # 中文格式：2024年2月24日 -> 2024-02-24
        if match := re.match(r'(\d{4})年(\d{1,2})月(\d{1,2})日', text):
            return f"{match.group(1)}-{match.group(2):0>2}-{match.group(3):0>2}"
        
        # 斜杠/点号格式：2024/2/24 或 2024.2.24 -> 2024-02-24
        if match := re.match(r'(\d{4})[/.](\d{1,2})[/.](\d{1,2})', text):
            return f"{match.group(1)}-{match.group(2):0>2}-{match.group(3):0>2}"
    
    # 降级到通用转换
    return _convert_to_sqlite_type(value)


def _convert_amount_value(value: Any) -> float:
    """清理金额字段（去除货币符号和千位分隔符）
    
    支持格式：
    - 纯数字：1234.56
    - 带货币符号：¥1,234.56、$1,000、€500
    - 千位分隔符：1,234,567.89
    
    Args:
        value: 任意类型的值
        
    Returns:
        float: 清理后的数字，或 None
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    
    # 已是数字（快速路径）
    if isinstance(value, (int, float)):
        return float(value)
    
    # 处理字符串
    if isinstance(value, str):
        import re
        # 去除货币符号(¥$€)、千位分隔符(,)、空格
        cleaned = re.sub(r'[¥$€,\s]', '', value.strip())
        try:
            return float(cleaned)
        except ValueError:
            pass
    
    # 降级到通用转换
    return _convert_to_sqlite_type(value)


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
    
    # 处理pandas Timestamp和datetime对象（精确到日）
    if hasattr(value, 'strftime'):
        try:
            return value.strftime('%Y-%m-%d')
        except (AttributeError, ValueError):
            return str(value)[:10]
    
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
    
    # 第三步：检测与数据库重复（查询完整记录用于XCurve可视化）
    db_dup_cache = {}
    for idx, canonical in row_canonical_map.items():
        if canonical in db_dup_cache:
            existing_rows = db_dup_cache[canonical]
        else:
            cursor.execute(f"SELECT * FROM {table} WHERE canonical_smiles = ?", (canonical,))
            cols = [d[0] for d in cursor.description]
            existing_rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
            db_dup_cache[canonical] = existing_rows

        if existing_rows:
            smiles_col = 'SMILES' if 'SMILES' in df.columns else 'smiles'
            raw_smi = str(df.iloc[idx].get(smiles_col, 'N/A')).strip()
            result['duplicate_with_db'].append({
                'row': idx + 2,
                'smiles': raw_smi,
                'canonical_smiles': canonical,
                'existing_records': existing_rows,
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


def _show_duplicate_preview(validation_result: dict, file_path: str, table: str, prescan_token: str = None) -> ToolResponse:
    """显示重复检测预览（使用XCurve可视化，与表单插入重复检测一致）"""
    import json as _json
    import os
    import re

    try:
        from xcurve_protocol import build_multi_component_response, OutputMode
        use_xcurve = True
    except ImportError:
        use_xcurve = False

    invalid_count = len(validation_result['invalid_rows'])
    excel_dup_count = len(validation_result.get('duplicate_within_excel', []))
    db_dup_count = len(validation_result.get('duplicate_with_db', []))

    if not use_xcurve:
        return _show_duplicate_preview_fallback(
            validation_result, file_path, table, prescan_token,
            invalid_count, excel_dup_count, db_dup_count,
        )

    components = []

    # ── 1. 标题 + 统计 ──
    import os as _os
    title_md = f"## 📊 Excel数据预扫描结果\n\n"
    title_md += f"**文件**: {_os.path.basename(file_path)}  \n"
    title_md += f"**表**: {table}  \n"
    title_md += f"**总行数**: {validation_result['total_rows']} 行  \n\n"
    title_md += "**检测结果**：\n"
    if invalid_count > 0:
        title_md += f"- ❌ 无效记录: {invalid_count} 条\n"
    if excel_dup_count > 0:
        title_md += f"- ⚠️ Excel内部重复: {excel_dup_count} 个SMILES\n"
    if db_dup_count > 0:
        title_md += f"- ⚠️ 与数据库重复: {db_dup_count} 行\n"
    if invalid_count == 0 and excel_dup_count == 0 and db_dup_count == 0:
        title_md += "- ✅ 全部有效，无重复\n"
    components.append({"description": title_md, "type": "markdown", "data": {}})

    # ── 2. 无效行 ──
    if validation_result['invalid_rows']:
        inv_md = "### ❌ 无效记录\n\n"
        for inv in validation_result['invalid_rows'][:5]:
            inv_md += f"- 第{inv['row']}行: {inv['error']}\n"
        if len(validation_result['invalid_rows']) > 5:
            inv_md += f"\n... 还有 {len(validation_result['invalid_rows']) - 5} 条无效记录\n"
        components.append({"description": inv_md, "type": "markdown", "data": {}})

    # ── 3. Excel内部重复 ──
    if validation_result.get('duplicate_within_excel'):
        edup_md = "### ⚠️ Excel内部重复SMILES\n\n"
        for dup in validation_result['duplicate_within_excel']:
            rows_str = "、".join([f"第{r}行" for r in dup['rows']])
            edup_md += f"- SMILES: `{dup['canonical_smiles']}` → 出现在: {rows_str} (共{dup['count']}次)\n"
        components.append({"description": edup_md, "type": "markdown", "data": {}})

    # ── 4. 与数据库重复（XCurve表格，按SMILES分组） ──
    db_dups = validation_result.get('duplicate_with_db', [])
    if db_dups:
        groups = {}
        for dup in db_dups:
            cs = dup['canonical_smiles']
            if cs not in groups:
                groups[cs] = {
                    'smiles': dup['smiles'],
                    'canonical': cs,
                    'excel_rows': [],
                    'records': dup.get('existing_records', []),
                }
            groups[cs]['excel_rows'].append(dup['row'])

        for gidx, (cs, grp) in enumerate(groups.items(), 1):
            rows_str = "、".join([f"第{r}行" for r in grp['excel_rows']])
            records = grp['records']
            smi = grp['smiles']

            grp_md = f"### 🧪 重复分子 {gidx}: `{smi}`\n\n"
            if smi != cs:
                grp_md += f"标准化: `{cs}`  \n"
            grp_md += f"Excel行: {rows_str}  \n"
            grp_md += f"已存在 **{len(records)}** 条记录  \n\n"

            if records:
                all_fields = list(records[0].keys())
                non_canonical = [f for f in all_fields if f != 'canonical_smiles']

                if 'smiles' in non_canonical:
                    si = non_canonical.index('smiles')
                    display_fields = ['Row'] + non_canonical[:si + 1] + ['Structure'] + non_canonical[si + 1:]
                else:
                    display_fields = ['Row'] + non_canonical

                grp_md += "| " + " | ".join(display_fields) + " |\n"
                grp_md += "|" + "|".join(["---"] * len(display_fields)) + "|\n"

                for ridx, rec in enumerate(records):
                    vals = [str(ridx + 1)]
                    for field in non_canonical:
                        if field == 'smiles':
                            rsmi = rec.get('smiles', 'N/A')
                            if rsmi and rsmi != 'N/A':
                                vals.append(f"`{rsmi}`")
                                rcs = rec.get('canonical_smiles', rsmi)
                                vals.append(
                                    f'```data {{"data_type": "smiles", "content": {{"value": "{rcs}", "ui_size": "Medium"}}}}```'
                                    if rcs and rcs != 'N/A' else 'N/A'
                                )
                            else:
                                vals.extend(['N/A', 'N/A'])
                        elif field == 'is_deal':
                            vals.append('✅' if rec.get(field) == 1 else '❌')
                        elif field == 'synthesis_status':
                            _sv = rec.get(field, 'N/A')
                            vals.append('✅' if _sv == '已完成' else ('⏳' if _sv == '未合成' else 'N/A'))
                        elif field in FILE_FIELDS:
                            fj = rec.get(field, '[]')
                            try:
                                fl = _json.loads(fj) if isinstance(fj, str) else fj
                                if fl and len(fl) > 0:
                                    rid = rec.get('id', '')
                                    uuid_pat = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                                    links = []
                                    for fname in fl:
                                        fpath = _find_file_in_nfs(fname, rid)
                                        dn = os.path.basename(fname)
                                        m = re.search(uuid_pat, dn)
                                        if m:
                                            dn = dn[:m.start()] + m.group(1)
                                        if fpath:
                                            links.append(f'```data {{"data_type":"file_link","content":{{"label":"{dn}","link":"{fpath}","view":"outer"}}}}```')
                                        else:
                                            links.append(f"❌ {dn}")
                                    vals.append("<br>".join(links))
                                else:
                                    vals.append('[]')
                            except Exception:
                                vals.append('[]')
                        elif field == 'quotation_amount':
                            v = rec.get(field)
                            vals.append(f"¥{v:,.1f}" if isinstance(v, (int, float)) and v else 'N/A')
                        else:
                            v = rec.get(field, 'N/A')
                            if v is None or v == '':
                                vals.append('N/A')
                            elif isinstance(v, float):
                                vals.append(f"{v:.1f}")
                            else:
                                vs = str(v)
                                if field in TIME_DISPLAY_FIELDS and len(vs) >= 10:
                                    vs = vs[:10]
                                elif len(vs) > 30:
                                    vs = vs[:27] + "..."
                                vals.append(vs)
                    grp_md += "| " + " | ".join(vals) + " |\n"

            components.append({"description": grp_md, "type": "markdown", "data": {}})

            # 📥 分组 Excel 下载
            try:
                export_result = _export_query_to_excel(records, all_fields, table)
                if export_result:
                    export_path, _ = export_result
                    components.append({
                        "description": "",
                        "type": "file_link",
                        "data": {
                            "label": f"📥 下载Excel ({len(records)}条记录)",
                            "link": export_path,
                            "view": "outer"
                        }
                    })
            except Exception as e:
                logger.warning(f"[EXCEL_PRESCAN] 重复预览导出失败: {e}")

            # 📦 附件打包下载
            try:
                zip_result = _export_attachments_zip(records)
                if zip_result:
                    zip_path, _, file_count = zip_result
                    components.append({
                        "description": "",
                        "type": "file_link",
                        "data": {
                            "label": f"📦 下载附件 ({file_count}个文件)",
                            "link": zip_path,
                            "view": "outer"
                        }
                    })
            except Exception as e:
                logger.warning(f"[EXCEL_PRESCAN] 附件zip导出失败: {e}")

    # ── 5. 操作提示 ──
    action_md = "\n---\n\n❓ **如何处理？**\n\n"
    action_md += "- **跳过重复行**（推荐）：只导入不重复的记录\n"
    action_md += "- **允许插入重复行**：将所有记录（包括重复）导入\n\n"
    action_md += "请回复 **跳过重复** 或 **允许重复**\n"
    components.append({"description": action_md, "type": "markdown", "data": {}})

    return build_multi_component_response(
        components=components,
        prefix_text=f"📊 Excel预扫描完成 — {db_dup_count} 行与数据库重复",
        output_mode=OutputMode.RESPONSE,
    )


def _show_duplicate_preview_fallback(
    validation_result, file_path, table, prescan_token,
    invalid_count, excel_dup_count, db_dup_count,
) -> ToolResponse:
    """XCurve不可用时的纯文本回退"""
    msg = f"📊 Excel数据预扫描结果\n\n"
    msg += f"文件: {file_path}\n表: {table}\n总行数: {validation_result['total_rows']} 行\n\n"
    if invalid_count > 0:
        msg += f"  ❌ 无效记录: {invalid_count} 条\n"
    if db_dup_count > 0:
        msg += f"  ⚠️  与数据库重复: {db_dup_count} 行\n"
    for dup in validation_result.get('duplicate_with_db', [])[:5]:
        recs = dup.get('existing_records', [])
        msg += f"第{dup['row']}行: `{dup['smiles']}` — 已存在 {len(recs)} 条记录\n"
    msg += "\n请回复 **跳过重复** 或 **允许重复**\n"
    return _success_response(msg)


def insert_from_excel(table: str, file_path: str, handle_duplicates: str = None, attachments_dir: str = None, _prescan_token: str = None) -> ToolResponse:
    """从Excel文件批量插入记录（支持重复检测预扫描 + 自动文件归档）
    
    Args:
        table: 表名，如 "quotation_records"
        file_path: Excel文件路径（相对路径或绝对路径）
                   Excel第一行必须是字段名（支持字段别名）
        handle_duplicates: 如何处理重复SMILES
                          - None: 检测到重复时返回预览，要求用户确认（默认）
                          - "skip": 跳过重复行
                          - "allow": 允许插入重复行（同一分子的不同报价）
        attachments_dir: 【可选】附件临时目录路径
                        如果指定，系统会自动从该目录匹配并归档文件
                        例如："/opt/nfs-share/upload-batch-20260226/"
                        支持子目录结构：Excel中可写 "客户A/报价.pdf"
        _prescan_token: 【内部参数】预扫描令牌，用于防止重复预扫描
        
    Returns:
        ToolResponse: 操作结果，包含成功和失败的条数
                     如果指定了attachments_dir，还会包含文件归档统计信息
        
    示例：
        # 基础用法：仅导入数据（现有行为）
        insert_from_excel(table="quotation_records", file_path="data.xlsx")
        
        # 高级用法：导入数据 + 自动归档文件
        insert_from_excel(
            table="quotation_records",
            file_path="data.xlsx",
            attachments_dir="/opt/nfs-share/upload-batch-20260226/"
        )
        
        # 处理重复SMILES
        insert_from_excel(table="quotation_records", file_path="data.xlsx", handle_duplicates="skip")
        
    特殊说明：
        - SMILES字段会自动校验合法性，无效的SMILES会被拒绝并记录错误
        - 默认会预扫描检测重复，发现重复时返回预览信息
        - 用户确认处理方式后，再次调用并指定handle_duplicates参数执行导入
        - Excel中的原始SMILES会在导入前进行标准化处理
        - 如果指定attachments_dir，文件归档失败不影响数据导入（降级策略）
    """
    # 记录开始日志
    logger.info(f"[EXCEL_IMPORT] 开始导入: 表={table}, 文件={file_path}, handle_duplicates={handle_duplicates}")
    
    backup_file = None
    try:
        # 🆕 自动推断attachments_dir（如果未指定且Excel在projects目录中）
        if not attachments_dir and file_path:
            if '/projects/' in file_path or '\\projects\\' in file_path:
                excel_dir = os.path.dirname(os.path.abspath(file_path))
                if os.path.exists(excel_dir):
                    attachments_dir = excel_dir
                    logger.info(f"[EXCEL_IMPORT] 🔍 自动推断附件目录: {attachments_dir}")
        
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
            real = os.path.realpath(file_path)
            if ".." in os.path.normpath(file_path):
                return _error_response("❌ 非法路径：不允许包含路径遍历符号")
            resolved_path = real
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
            # 快速检查：本轮是否已经做过预扫描（避免 LLM 同轮重复调用导致响应缓慢）
            from xcs_genius.core import operation_guard as _og
            _guard_key = f"excel_prescan:{table}"
            _sess = _og._get_session()
            if _guard_key in _sess['guards'] and _sess['guards'][_guard_key]['turn_id'] == _sess['turn_id']:
                logger.info("[EXCEL_IMPORT] 本轮已完成预扫描，跳过重复执行，等待用户确认")
                return _error_response(
                    "⏳ 预扫描已完成，等待用户确认中。\n\n"
                    "你已经向用户展示了预扫描结果，现在必须停止调用工具，等待用户回复。\n"
                    "用户将回复「跳过重复」或「允许重复」，届时再调用 insert_from_excel。\n"
                    "**⚠️ 请立即停止，不要再调用任何工具。**"
                )
            
            # 🔧 防重复预扫描机制: 生成文件内容哈希令牌
            import hashlib
            file_content_hash = hashlib.md5(
                f"{resolved_path}:{df.to_json()}:{table}".encode()
            ).hexdigest()[:16]  # 使用前16位作为令牌
            
            # 🚨 检查是否是重复预扫描
            if _prescan_token == file_content_hash:
                logger.warning("[EXCEL_IMPORT] ⚠️ 检测到重复预扫描，拒绝执行")
                error_msg = (
                    "⚠️ 检测到重复预扫描!\n\n"
                    "您刚刚已经看过此文件的预扫描结果。\n"
                    "请根据上次的预扫描结果，选择处理方式:\n\n"
                    f"  • 跳过重复: insert_from_excel(table=\"{table}\", file_path=\"{resolved_path}\", handle_duplicates=\"skip\")\n"
                    f"  • 允许重复: insert_from_excel(table=\"{table}\", file_path=\"{resolved_path}\", handle_duplicates=\"allow\")\n"
                    f"  • 覆盖已存在: insert_from_excel(table=\"{table}\", file_path=\"{resolved_path}\", handle_duplicates=\"overwrite\")\n\n"
                    "❌ **请不要遗漏 `handle_duplicates` 参数!**\n"
                )
                return _error_response(error_msg)
            
            logger.info("[EXCEL_IMPORT] 执行预扫描，检测重复SMILES")
            validation_result = _prescan_excel_for_duplicates(df, table)
            
            # 检查是否有任何问题
            has_invalid = len(validation_result['invalid_rows']) > 0
            has_excel_dup = len(validation_result.get('duplicate_within_excel', [])) > 0
            has_db_dup = len(validation_result.get('duplicate_with_db', [])) > 0
            
            # 如果有任何问题，返回预览让用户确认
            if has_invalid or has_excel_dup or has_db_dup:
                from xcs_genius.core import operation_guard
                operation_guard.register(f"excel_prescan:{table}")
                return _show_duplicate_preview(validation_result, resolved_path, table, prescan_token=file_content_hash)
            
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
        
        # 🆕 准备文件归档数据结构（用于批量归档）
        pending_archives = []  # 格式: [{'record_id': '...', 'files': {...}}, ...]
        inserted_ids = []  # 🆕 收集成功插入的记录ID（用于自动展示）
        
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
                        
                        # 🆕 文件字段特殊处理（转为JSON数组格式）
                        if field in FILE_FIELDS:
                            import json
                            if pd.isna(value) or value == "":
                                data[field] = "[]"  # 空值 → 空数组
                            else:
                                # 支持中英文逗号分隔的多文件,转为JSON数组格式
                                import re
                                files_list = [f.strip() for f in re.split(r'[,，]', str(value)) if f.strip()]
                                data[field] = json.dumps(files_list, ensure_ascii=False)
                                logger.info(f"[EXCEL_IMPORT] 行{idx+2} 文件字段 {field}: {files_list}")
                        else:
                            # ⭐ Phase 9: 特殊字段智能转换（优先处理）
                            if field == 'is_deal':
                                # 成交状态：支持 是/否、yes/no、true/false、0/1
                                data[field] = _convert_is_deal_value(value)
                            elif field in ['quotation_date', 'deal_date', 'create_time']:
                                # 日期字段：统一为 YYYY-MM-DD 格式
                                data[field] = _convert_date_value(value)
                            elif field == 'quotation_amount':
                                # 金额字段：去除货币符号和千位分隔符
                                data[field] = _convert_amount_value(value)
                            else:
                                # 其他字段：使用通用转换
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
                            f"  smiles: `{resolved_data.get('smiles', 'N/A')}`\n"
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
                            f"  smiles: `{original}`\n"
                            f"  canonical_smiles: `{canonical}`\n"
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
                    
                    # 🆕 收集成功插入的记录ID（用于自动展示）
                    if 'id' in complete_data:
                        inserted_ids.append(complete_data['id'])
                    
                    # 🆕 如果指定了attachments_dir，收集文件归档信息
                    if attachments_dir:
                        import json
                        files_to_archive = {}
                        
                        for field in FILE_FIELDS:
                            if field in complete_data:
                                # complete_data[field] 是JSON字符串: '["file1.pdf", "file2.doc"]'
                                try:
                                    field_value = complete_data[field]
                                    if isinstance(field_value, str) and field_value != "[]":
                                        files_list = json.loads(field_value)
                                        if files_list:  # 非空列表
                                            files_to_archive[field] = files_list
                                except:
                                    pass  # 解析失败，跳过
                        
                        if files_to_archive:
                            pending_archives.append({
                                'record_id': complete_data['id'],  # 已生成的record_id
                                'files': files_to_archive
                            })
                            logger.debug(
                                f"[EXCEL_IMPORT] 记录归档任务: "
                                f"record_id={complete_data['id']}, "
                                f"files={list(files_to_archive.keys())}"
                            )
                    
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
        
        # 🆕 第2阶段：批量归档文件（仅当指定了attachments_dir且有待归档文件）
        archive_stats = None
        if attachments_dir and pending_archives:
            logger.info(f"[EXCEL_IMPORT] 开始批量归档文件...")
            logger.info(f"[EXCEL_IMPORT] 附件目录: {attachments_dir}")
            logger.info(f"[EXCEL_IMPORT] 待归档记录数: {len(pending_archives)}")
            
            try:
                archive_stats = _batch_archive_files_for_excel(
                    pending_archives=pending_archives,
                    attachments_dir=attachments_dir
                )
                logger.info(f"[EXCEL_IMPORT] 归档完成: {archive_stats}")
                
                # 🆕 第3阶段：更新数据库中的文件名（添加扩展名）
                if archive_stats.get('filename_mapping'):
                    import json
                    conn = _db_manager.get_connection()
                    cursor = conn.cursor()
                    
                    for record_id, fields_mapping in archive_stats['filename_mapping'].items():
                        for field_name, file_mapping in fields_mapping.items():
                            if not file_mapping:
                                continue
                            
                            # 获取当前字段值
                            cursor.execute(f"SELECT {field_name} FROM {table} WHERE id = ?", (record_id,))
                            result = cursor.fetchone()
                            if not result:
                                continue
                            
                            current_value = result[0]
                            try:
                                current_files = json.loads(current_value) if current_value else []
                            except:
                                current_files = []
                            
                            # 更新文件名（Excel中的名称 → 归档后的名称）
                            updated_files = []
                            for f in current_files:
                                updated_name = file_mapping.get(f, f)  # 如果有映射就用新名称
                                updated_files.append(updated_name)
                                if updated_name != f:
                                    logger.info(f"[EXCEL_IMPORT] 更新文件名: {f} → {updated_name} (record={record_id}, field={field_name})")
                            
                            # 写回数据库
                            new_value = json.dumps(updated_files, ensure_ascii=False)
                            cursor.execute(
                                f"UPDATE {table} SET {field_name} = ? WHERE id = ?",
                                (new_value, record_id)
                            )
                    
                    conn.commit()
                    conn.close()
                    logger.info(f"[EXCEL_IMPORT] ✅ 数据库文件名已更新（添加扩展名）")
                    
            except Exception as e:
                logger.error(f"[EXCEL_IMPORT] 批量归档失败: {e}", exc_info=True)
                archive_stats = {
                    'total': 0,
                    'archived': 0,
                    'failed': 0,
                    'error': str(e)
                }
        elif attachments_dir and not pending_archives:
            logger.info(f"[EXCEL_IMPORT] 指定了attachments_dir，但没有待归档文件")
        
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
        
        # 🆕 收集新增记录的ID列表和详细数据(用于自动展示)
        new_record_ids = []
        new_records_formatted = None  # 用于存储格式化后的表格字符串
        
        if inserted_ids:
            # inserted_ids在插入时收集
            new_record_ids = inserted_ids[-success_count:] if success_count > 0 else []
            
            # 🆕 如果记录数<=10,查询详情并生成标准表格
            if new_record_ids and success_count <= 10:
                try:
                    schema = get_schema(table)
                    if schema:
                        fields = list(schema["fields"].keys())
                        
                        conn = _db_manager.get_connection()
                        cursor = conn.cursor()
                        placeholders = ','.join(['?' for _ in new_record_ids])
                        fields_str = ", ".join(fields)
                        query = f"SELECT {fields_str} FROM {table} WHERE id IN ({placeholders}) ORDER BY id DESC"
                        cursor.execute(query, new_record_ids)
                        rows = cursor.fetchall()
                        conn.close()
                        
                        # 使用现有的格式化函数生成标准表格(不含分页信息)
                        formatted_response = _format_general_query_results_with_xcurve(
                            results=rows,
                            fields=fields,
                            table=table,
                            total_count=len(rows),
                            offset=0,
                            conditions=None
                        )
                        
                        # ToolResponse返回的是content列表,提取文本
                        if formatted_response.content and len(formatted_response.content) > 0:
                            # content[0]是dict,包含type和text字段
                            first_content = formatted_response.content[0]
                            if isinstance(first_content, dict) and 'text' in first_content:
                                new_records_formatted = first_content['text']
                            else:
                                # 兼容TextBlock对象
                                new_records_formatted = first_content.text if hasattr(first_content, 'text') else str(first_content)
                            
                            # 移除顶部的"查询结果"标题块,保留表格
                            if '### 📋 数据详情' in new_records_formatted:
                                new_records_formatted = new_records_formatted.split('### 📋 数据详情', 1)[1].strip()
                            
                except Exception as e:
                    logger.warning(f"[EXCEL_IMPORT] 无法生成新增记录表格: {e}")
        
        # 格式化结果 (遵循三段式可视化标准)
        # 1️⃣ 状态头
        result_text = f"✅ Excel批量插入完成 - 成功插入 {success_count} 条记录\n\n"
        
        # 元数据信息(简化)
        result_text += f"**文件**: {file_path.split('/')[-1]}  \n"  # 只显示文件名
        
        # 2️⃣ 数据体 - 新增记录详情表格
        if new_records_formatted:
            result_text += f"\n## 📊 新增记录详情\n\n"
            result_text += new_records_formatted + "\n"
        elif new_record_ids:
            # 如果生成表格失败,降级为ID列表
            result_text += f"\n**新增记录ID**: {', '.join(new_record_ids[:20])}  \n"
            if success_count > 10:
                result_text += f"💡 记录较多({success_count}条),如需查看详情请使用: 查询 {{记录ID}}  \n"
        
        # 3️⃣ 收尾块 (Footer Block)
        result_text += f"\n📋 已成功导入 {success_count} 条记录"
        
        # 附件归档统计(简化)
        if archive_stats and archive_stats['total'] > 0:
            result_text += f", 归档 {archive_stats['archived']}/{archive_stats['total']} 个附件"
            if archive_stats['failed'] > 0:
                result_text += f" (⚠️ {archive_stats['failed']}个失败)"
        result_text += "  \n\n"
        
        # 后续操作提示(简化)
        result_text += f"💡 **后续操作**:  \n"
        result_text += f"- 修改记录: 提供记录ID和修改内容  \n"
        result_text += f"- 撤销导入: 回复\"撤销上次操作\"  \n"
        
        # 失败详情(如果有)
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
        # 🆕 P0修复: 处理AgentScope参数序列化Bug
        if isinstance(confirm, str):
            confirm = confirm.lower() in ('true', '1', 'yes')
            logger.warning(f"[UNDO] ⚠️ confirm参数被序列化为字符串，已修复: {confirm}")
        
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
            
            preview += f"\n⚠️ **警告：撤销后，该操作产生的所有数据变更都会丢失！**\n"
            preview += f"数据库将完整恢复到 {last_op['timestamp']} 之前的状态。\n\n"
            preview += "💡 如需执行撤销，请回复：**确认**\n\n"
            preview += "🔔 **待确认操作**: 撤销上次操作"
            
            from xcs_genius.core import operation_guard
            operation_guard.register("undo")
            
            return _success_response(preview)
        
        # 3. 执行撤销
        backup_file = last_op.get('backup_file', 'last_operation_backup.db')
        
        if not os.path.exists(backup_file):
            return _error_response(f"备份文件不存在: {backup_file}\n无法执行撤销操作")
        
        # 恢复备份
        try:
            db_path = "data/xcs_genius.db"
            shutil.copy2(backup_file, db_path)
            
            size_mb = os.path.getsize(db_path) / (1024 * 1024)
            logger.info(f"[UNDO] 已从备份恢复: {backup_file} ({size_mb:.2f}MB)")
            
            # 清除操作记录
            _clear_last_operation()
            
            # 刷新连接池（数据库文件已被替换）
            try:
                _db_manager.close_all()
                _db_manager._init_connection_pool()
                logger.info("[UNDO] 连接池已刷新")
            except Exception as pool_err:
                logger.warning(f"[UNDO] 连接池刷新失败: {pool_err}")
            
            result_text = f"✅ 撤销成功\n\n"
            result_text += f"已撤销操作: {last_op['type']}\n"
            result_text += f"操作时间: {last_op['timestamp']}\n"
            result_text += f"\n数据库已恢复到该操作之前的状态。\n\n"
            result_text += f"🏁 **操作已完成** - 撤销流程已结束"  # ⭐ Phase 12: 新增操作完成标记
            
            return _success_response(result_text)
            
        except Exception as e:
            logger.error(f"[UNDO] 撤销失败: {str(e)}", exc_info=True)
            return _error_response(f"撤销失败: {str(e)}")
        
    except Exception as e:
        logger.error(f"[UNDO] 撤销操作异常: {str(e)}", exc_info=True)
        return _error_response(f"撤销操作失败: {str(e)}")


def check_undo_history() -> ToolResponse:
    """查看上一次操作信息
    
    功能说明：
        显示最近一次数据变更操作的详细信息，包括操作类型、时间、影响范围等。
        如果存在可撤销的操作，会提示如何撤销。
    
    Returns:
        ToolResponse: 操作信息
        
    使用示例：
        check_undo_history()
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
        
        info += f"\n💡 如需撤销此操作，请直接调用 undo_last_operation(confirm=False)"
        
        return _success_response(info)
        
    except Exception as e:
        logger.error(f"[OPERATION] 查询操作信息失败: {str(e)}")
        return _error_response(f"查询操作信息失败: {str(e)}")
