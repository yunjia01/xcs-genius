# -*- coding: utf-8 -*-
"""FastAPI服务器 - 化学分子报价管理系统API"""
import logging
import asyncio
import os
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from xcs_genius.config import settings
from xcs_genius.api.models import ChatMessagesCurveRequest
from xcs_genius.api.handler import extract_latest_user_message, load_conversation_history
from xcs_genius.api.stream_handler import stream_quotation_agent_response
from xcs_genius.agent.quotation_agent import QuotationAgent

# 🆕 上下文变量: 当前会话的预览缓存（从 shared_state 导入，避免循环导入）
from xcs_genius.core.shared_state import current_session_preview_cache

# 配置日志
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# 🆕 减少第三方库的日志输出（简化终端显示）
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("agentscope").setLevel(logging.WARNING)


# ============================================================================
# Agent会话管理（修复并发安全问题）
# ============================================================================
from asyncio import Lock
from typing import Dict
from time import time

class AgentSession:
    """Agent会话封装
    
    每个会话独立拥有：
    - Agent实例
    - 创建时间
    - 最后活跃时间
    - 🆕 会话级预览缓存 (隔离不同会话的操作缓存)
    """
    def __init__(self, agent, context_path: Optional[str] = None):
        self.agent = agent
        self.context_path = context_path
        self.created_at = time()
        self.last_active = time()
        self.lock = Lock()  # 会话级锁
        
        # 🆕 会话级预览缓存: 存储update/delete等操作的预览参数
        # 格式: {cache_key: {'data': {...}, 'timestamp': float, 'operation': str}}
        # 每个会话独立维护，避免跨会话污染
        self.preview_cache: Dict[str, Dict] = {}
    
    def touch(self):
        """更新最后活跃时间"""
        self.last_active = time()

class AgentSessionManager:
    """Agent会话管理器
    
    功能：
    1. 基于session_id管理独立的Agent实例
    2. 自动清理过期会话
    3. 并发安全保护
    """
    def __init__(self, max_idle_time: int = 3600):
        self.sessions: Dict[str, AgentSession] = {}
        self.max_idle_time = max_idle_time
        self._lock = Lock()
    
    async def get_or_create_session(self, session_id: str, context_path: Optional[str] = None) -> AgentSession:
        """获取或创建会话
        
        Args:
            session_id: 会话ID（通常是message_id或workflow_id）
            context_path: 上下文路径
            
        Returns:
            AgentSession实例
        """
        async with self._lock:
            # 清理过期会话
            await self._cleanup_expired()
            
            # 获取或创建
            if session_id not in self.sessions:
                logger.info(f"[SESSION] 创建新会话: {session_id}")
                agent = QuotationAgent(context_path=context_path)
                self.sessions[session_id] = AgentSession(agent, context_path)
            else:
                logger.info(f"[SESSION] 复用现有会话: {session_id}")
                self.sessions[session_id].touch()
            
            return self.sessions[session_id]
    
    async def _cleanup_expired(self):
        """清理过期会话"""
        current_time = time()
        expired_ids = []
        
        for session_id, session in self.sessions.items():
            if current_time - session.last_active > self.max_idle_time:
                expired_ids.append(session_id)
        
        if expired_ids:
            for session_id in expired_ids:
                del self.sessions[session_id]
            logger.info(f"[SESSION] 清理了 {len(expired_ids)} 个过期会话")
    
    def get_stats(self) -> dict:
        """获取会话统计信息"""
        return {
            "total_sessions": len(self.sessions),
            "active_sessions": sum(1 for s in self.sessions.values() if time() - s.last_active < 300)
        }

# 全局会话管理器
_session_manager = AgentSessionManager(max_idle_time=3600)


# ============================================================================
# 消息预处理工具函数
# ============================================================================

import re

def clean_uuid_from_message(message: str) -> str:
    """从用户消息中去除文件路径的UUID后缀，提升可读性
    
    例如：
        输入：/opt/nfs-share/projects/.../报价1_7508abc6-79b8-4eb3-8984-a5738e50b39f.doc
        输出：/opt/nfs-share/projects/.../报价1.doc
    
    Args:
        message: 原始用户消息
    
    Returns:
        str: 清理后的消息
    """
    # UUID后缀模式：_[8-4-4-4-12]
    uuid_pattern = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)'
    
    # 替换：保留扩展名，去除UUID
    cleaned = re.sub(uuid_pattern, r'\1', message)
    
    return cleaned


# ============================================================================
# 会话状态缓存（方案B：解决LLM confirm参数丢失问题）
# ============================================================================

from time import time
import json

# 全局缓存字典：存储预览操作的参数 (⚠️ 已废弃,保留用于向后兼容)
# 格式: {cache_key: {'data': {...}, 'timestamp': ..., 'operation': '...'}}
# 🆕 请使用 current_session_preview_cache 获取当前会话的缓存
session_preview_cache = {}  # ← 全局缓存,存在跨会话污染问题!已废弃!

# 缓存配置
CACHE_TTL = 3600  # 缓存有效期：1小时（3600秒）
MAX_CACHE_SIZE = 1000  # 最大缓存条目数


def generate_cache_key(context_path: str, table: str, identifier: str, operation: str) -> str:
    """生成缓存键
    
    缓存键格式: "context_path:table:identifier:operation"
    
    Args:
        context_path: 会话上下文路径（例如：/opt/nfs-share/uuid）
        table: 表名
        identifier: 记录标识（record_id 或 conditions的字符串表示）
        operation: 操作类型（update/delete）
    
    Returns:
        缓存键字符串
    """
    # 如果identifier是dict，规范化为JSON（排序键，确保稳定性）
    if isinstance(identifier, dict):
        identifier = json.dumps(identifier, sort_keys=True, ensure_ascii=False)
    
    return f"{context_path}:{table}:{identifier}:{operation}"


def cleanup_expired_cache():
    """清理过期缓存（定期调用）
    
    清理策略：
    1. 删除超过TTL的过期缓存
    2. 如果缓存总数超过MAX_CACHE_SIZE，删除最老的条目
    """
    current_time = time()
    
    # 1. 清理过期缓存
    expired_keys = [
        key for key, value in session_preview_cache.items()
        if current_time - value.get('timestamp', 0) > CACHE_TTL
    ]
    
    if expired_keys:
        for key in expired_keys:
            del session_preview_cache[key]
        logger.info(f"[CACHE_CLEANUP] 清理了 {len(expired_keys)} 个过期缓存")
    
    # 2. 清理超出容量的旧缓存
    if len(session_preview_cache) > MAX_CACHE_SIZE:
        sorted_items = sorted(
            session_preview_cache.items(),
            key=lambda x: x[1].get('timestamp', 0)
        )
        to_remove = len(session_preview_cache) - MAX_CACHE_SIZE
        for key, _ in sorted_items[:to_remove]:
            del session_preview_cache[key]
        logger.info(f"[CACHE_CLEANUP] 清理了 {to_remove} 个旧缓存（超过容量限制）")


def _cleanup_expired_exports(max_age_seconds: int = 86400):
    """清理超过 max_age_seconds 的查询导出文件（默认24小时）"""
    import time
    export_dir = Path("/opt/nfs-share/exports")
    if not export_dir.exists():
        return
    now = time.time()
    removed = 0
    for pattern in ["export_*.xlsx", "attachments_*.zip"]:
        for f in export_dir.glob(pattern):
            try:
                if now - f.stat().st_mtime > max_age_seconds:
                    f.unlink()
                    removed += 1
            except Exception:
                pass
    if removed:
        logger.info(f"[EXPORT_CLEANUP] 已清理 {removed} 个过期导出文件")


async def periodic_cache_cleanup():
    """定期清理缓存的后台任务（每5分钟执行一次）"""
    while True:
        await asyncio.sleep(300)  # 5分钟
        try:
            cleanup_expired_cache()
            from xcs_genius.core import operation_guard
            operation_guard.cleanup()
            from xcs_genius.core.smart_insert import cleanup_pending_duplicates
            cleanup_pending_duplicates()
            _cleanup_expired_exports()
        except Exception as e:
            logger.error(f"[CACHE_CLEANUP] 清理任务失败: {e}")


def ensure_workspace_directories(context_path: str) -> None:
    """确保工作空间目录结构存在
    
    自动创建context_path下的必要子目录：
    - images/attachments/：存放报价文件附件
    
    Args:
        context_path: 上下文目录路径（如 /opt/nfs-share/xxx）
    """
    try:
        # 创建主目录
        base_path = Path(context_path)
        base_path.mkdir(parents=True, exist_ok=True)
        
        # 创建images/attachments子目录
        attachments_path = base_path / "images" / "attachments"
        attachments_path.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"[WORKSPACE] ✅ 目录结构已就绪: {context_path}")
        logger.debug(f"[WORKSPACE] - 主目录: {base_path}")
        logger.debug(f"[WORKSPACE] - 附件目录: {attachments_path}")
        
    except Exception as e:
        logger.error(f"[WORKSPACE] ❌ 创建目录失败: {e}")
        raise


async def get_agent(context_path: Optional[str] = None, session_id: Optional[str] = None):
    """获取Agent实例（使用会话管理器，确保并发安全）
    
    Args:
        context_path: 上下文目录路径（可选）
        session_id: 会话ID（用于隔离并发请求）
        
    Returns:
        QuotationAgent实例 + 设置当前会话的预览缓存到context
    """
    # 如果没有提供session_id，创建临时Agent（不缓存）
    if not session_id:
        logger.info("[SERVER] 创建临时Agent实例（无会话ID）")
        if context_path:
            ensure_workspace_directories(context_path)
        
        # 🆕 为临时会话创建独立缓存
        temp_cache = {}
        current_session_preview_cache.set(temp_cache)
        logger.debug("[SESSION_CACHE] ✅ 临时会话缓存已设置")
        
        return QuotationAgent(context_path=context_path)
    
    # 使用会话管理器获取或创建Agent
    session = await _session_manager.get_or_create_session(session_id, context_path)
    
    # 🆕 设置当前会话的预览缓存到context变量
    # 这样tools.py中的函数可以通过current_session_preview_cache.get()访问
    current_session_preview_cache.set(session.preview_cache)
    logger.debug(f"[SESSION_CACHE] ✅ 会话 {session_id[:8]}... 的缓存已设置 (当前缓存项数: {len(session.preview_cache)})")
    
    # 确保工作空间目录存在
    if context_path:
        ensure_workspace_directories(context_path)
    
    return session.agent


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动
    logger.info("=" * 60)
    logger.info("🚀 React Database API 启动中...")
    logger.info("=" * 60)
    logger.info(f"📡 服务地址: http://{settings.API_HOST}:{settings.API_PORT}")
    logger.info(f"📚 API文档: http://{settings.API_HOST}:{settings.API_PORT}/docs")
    logger.info(f"🔑 认证Token数量: {len(settings.API_TOKENS)}")
    logger.info(f"🤖 模型: {settings.OPENAI_MODEL_NAME}")
    logger.info(f"🌐 API服务器: {settings.OPENAI_BASE_URL}")
    
    if settings.ENABLE_STUDIO:
        logger.info(f"📊 AgentScope Studio: {settings.STUDIO_URL}")
    
    logger.info("=" * 60)
    
    # 预初始化会话管理器（检查）
    try:
        stats = _session_manager.get_stats()
        logger.info(f"✅ 会话管理器已就绪: {stats}")
    except Exception as e:
        logger.warning(f"⚠️ 会话管理器检查失败: {e}")
    
    # 启动缓存清理任务
    cleanup_task = asyncio.create_task(periodic_cache_cleanup())
    logger.info("✅ 缓存清理任务已启动")
    
    yield
    
    # 关闭
    logger.info("🛑 React Database API 关闭中...")
    
    # 取消清理任务
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass
    logger.info("✅ 缓存清理任务已停止")
    
    # 清理资源
    try:
        from xcs_genius.core.tools import _db_manager
        _db_manager.close_all()
        logger.info("✅ 数据库连接已关闭")
    except Exception as e:
        logger.warning(f"⚠️ 数据库关闭异常: {e}")


# 创建FastAPI应用
app = FastAPI(
    title="React Database API",
    description="化学分子报价管理系统 - RESTful API服务器（对齐XCurve协议）",
    version="1.0.0",
    lifespan=lifespan
)

# 添加CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许所有源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 422 详细错误日志
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    logger.error(f"[422] 请求验证失败: {errors}")
    return JSONResponse(status_code=422, content={"detail": errors})


# ==================== API端点 ====================
# 注意：已移除Token认证机制，API可公开访问

@app.get("/")
async def root():
    """根路径 - API信息"""
    return {
        "name": "React Database API",
        "version": "1.0.0",
        "description": "化学分子报价管理系统API服务器",
        "endpoints": {
            "health": "/health - 健康检查",
            "chat": "/chat_messages_curve - 对话接口（Curve协议）",
            "docs": "/docs - API文档"
        },
        "status": "running"
    }


@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "service": "React Database API",
        "model": settings.OPENAI_MODEL_NAME,
        "studio_enabled": settings.ENABLE_STUDIO
    }


@app.get("/api/download/{filename}")
async def download_file(filename: str, context_link: str, record_id: Optional[str] = None):
    """文件下载端点（支持智能路径查找，增强安全性）
    
    支持三种路径结构：
    0. 全局附件：/opt/nfs-share/attachments/{record_id}/filename*（优先，跨会话）
    1. VAST标准：context_link/images/attachments/filename
    2. 前端projects：/opt/nfs-share/projects/*/filename*
    
    Args:
        filename: 要下载的文件名（URL编码格式）
        context_link: 上下文目录路径
        record_id: 记录ID（可选），用于查找全局附件目录
        
    Returns:
        FileResponse: 文件流
        
    Example:
        GET /api/download/quotation.pdf?context_link=/data
        GET /api/download/quotation.pdf?record_id=202602110001&context_link=/data
        GET /api/download/%E6%8A%A5%E4%BB%B7.pdf?context_link=/data （中文文件名）
    
    安全性：
        - 严格的文件名验证（防止路径遍历、glob注入等）
        - 文件类型白名单
        - NFS目录白名单
        - 软链接防护
    """
    from pathlib import Path
    from fastapi.responses import FileResponse
    import mimetypes
    import glob
    import re
    from urllib.parse import unquote
    
    try:
        # ⭐ URL解码文件名（处理中文和特殊字符）
        decoded_filename = unquote(filename)
        
        # 🔒 严格的安全性检查（增强版）
        def is_safe_filename(fname: str) -> bool:
            """
            严格验证文件名安全性
            
            防护：
            1. 路径遍历（..、多种编码形式）
            2. 绝对路径（/、C:等）
            3. NULL字节注入
            4. glob特殊字符（*、?、[]）
            5. 文件扩展名白名单
            """
            # 1. NULL字节检查
            if '\x00' in fname:
                return False
            
            # 2. 路径遍历模式（多种形式）
            dangerous_patterns = [
                r'\.\.',           # ..
                r'%2e%2e',         # .. (URL编码)
                r'%252e%252e',     # .. (双重编码)
                r'\.\./',          # ../
                r'\.\.\%',         # ..%
            ]
            
            fname_lower = fname.lower()
            for pattern in dangerous_patterns:
                if re.search(pattern, fname_lower, re.IGNORECASE):
                    return False
            
            # 3. 绝对路径检查
            if fname.startswith('/') or fname.startswith('\\'):
                return False
            if len(fname) > 1 and fname[1] == ':':  # Windows盘符
                return False
            
            # 4. glob特殊字符检查
            glob_chars = ['*', '?', '[', ']']
            if any(char in fname for char in glob_chars):
                return False
            
            # 5. 规范化后再检查
            try:
                normalized = Path(fname).resolve()
                if '..' in normalized.parts:
                    return False
            except:
                return False
            
            # 6. 文件名白名单字符（字母、数字、中文、-_.）
            if not re.match(r'^[a-zA-Z0-9._\u4e00-\u9fa5\-]+$', fname):
                return False
            
            # 7. 文件扩展名白名单
            ALLOWED_EXTENSIONS = {
                '.pdf', '.doc', '.docx', '.txt', '.rtf',
                '.xls', '.xlsx', '.csv', '.ppt', '.pptx',
                '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.svg', '.webp',
                '.cdxml', '.mol', '.sdf', '.cml',
                '.zip'
            }
            ext = Path(fname).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                return False
            
            return True
        
        # 执行安全检查
        if not is_safe_filename(decoded_filename):
            logger.warning(f"[DOWNLOAD] 不安全的文件名（安全检查失败）: {decoded_filename}")
            raise HTTPException(status_code=400, detail="非法文件名")
        
        # 🔒 转义glob特殊字符（防止glob注入）
        def escape_glob_chars(s: str) -> str:
            """转义字符串中的glob特殊字符"""
            for char in ['[', ']', '?', '*']:
                s = s.replace(char, f'[{char}]')
            return s
        
        # ⭐ 智能查找文件（支持多种路径结构）
        file_path = None
        base_name = Path(decoded_filename).stem
        extension = Path(decoded_filename).suffix
        
        # 🔒 转义文件名组件（防止glob注入）
        base_name_safe = escape_glob_chars(base_name)
        extension_safe = escape_glob_chars(extension)
        
        # 方式0：全局附件目录（优先，支持跨会话）
        if record_id:
            global_attach_dir = Path("/opt/nfs-share/attachments") / record_id
            
            # 0.1 精确匹配
            global_path = global_attach_dir / decoded_filename
            if global_path.exists() and global_path.is_file():
                file_path = global_path
                logger.info(f"[DOWNLOAD] ✅ 找到文件（全局附件，精确）: {file_path}")
            
            # 0.2 模糊匹配（支持UUID重命名，防注入）
            if not file_path and global_attach_dir.exists() and global_attach_dir.is_dir():
                pattern = f"{base_name_safe}*{extension_safe}"
                matches = list(global_attach_dir.glob(pattern))
                if matches:
                    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                    file_path = matches[0]
                    logger.info(f"[DOWNLOAD] ✅ 找到文件（全局附件，模糊）: {file_path}")
        
        # 方式1：VAST标准路径
        if not file_path:
            standard_path = Path(context_link) / "images" / "attachments" / decoded_filename
            if standard_path.exists() and standard_path.is_file():
                file_path = standard_path
                logger.info(f"[DOWNLOAD] ✅ 找到文件（VAST标准）: {file_path}")
        
        # 方式2：前端projects目录（防注入版本）
        if not file_path:
            nfs_root = "/opt/nfs-share"
            projects_dir = Path(nfs_root) / "projects"
            
            if projects_dir.exists():
                # 精确匹配（转义后，防注入）
                filename_safe = escape_glob_chars(decoded_filename)
                pattern1 = f"{projects_dir}/*/{filename_safe}"
                matches = glob.glob(pattern1)
                if matches:
                    file_path = Path(matches[0])
                    logger.info(f"[DOWNLOAD] ✅ 找到文件（前端projects，精确）: {file_path}")
                
                # UUID后缀匹配（转义后，防注入）
                if not matches:
                    pattern2 = f"{projects_dir}/*/{base_name_safe}_*{extension_safe}"
                    matches = glob.glob(pattern2)
                    if matches:
                        matches.sort(key=os.path.getmtime, reverse=True)
                        file_path = Path(matches[0])
                        logger.info(f"[DOWNLOAD] ✅ 找到文件（前端projects，UUID）: {file_path}")
        
        # 方式3：直接路径（如果filename本身是完整路径，已通过安全检查）
        if not file_path:
            direct_path = Path(decoded_filename)
            if direct_path.exists() and direct_path.is_file():
                file_path = direct_path
                logger.info(f"[DOWNLOAD] ✅ 找到文件（直接路径）: {file_path}")
        
        # 检查文件是否找到
        if not file_path or not file_path.exists():
            logger.warning(f"[DOWNLOAD] 文件不存在: {decoded_filename} (context: {context_link}, record_id: {record_id})")
            raise HTTPException(status_code=404, detail=f"文件不存在: {decoded_filename}")
        
        # 🔒 增强安全性检查
        # 1. 确保是文件而非目录
        if not file_path.is_file():
            logger.error(f"[DOWNLOAD] 访问被拒绝（非文件）: {file_path}")
            raise HTTPException(status_code=403, detail="访问被拒绝")
        
        # 2. 检测符号链接（防止攻击者创建恶意软链接）
        if file_path.is_symlink():
            # 跟踪符号链接的实际目标
            real_target = file_path.resolve()
            logger.warning(f"[DOWNLOAD] 检测到符号链接: {file_path} -> {real_target}")
            
            # 确保目标文件存在且在安全范围内
            if not real_target.exists() or not real_target.is_file():
                logger.error(f"[DOWNLOAD] 符号链接目标无效: {real_target}")
                raise HTTPException(status_code=403, detail="访问被拒绝")
            
            file_path = real_target  # 使用实际目标进行后续检查
        
        # 3. NFS目录白名单（严格限制）
        ALLOWED_NFS_ROOTS = [
            Path("/opt/nfs-share/attachments"),     # 全局附件
            Path("/opt/nfs-share/projects"),         # 前端项目
            Path("/opt/nfs-share/exports"),          # 查询导出
            Path(context_link) / "images" / "attachments",  # VAST标准
        ]
        
        file_path_resolved = file_path.resolve()
        is_in_safe_dir = False
        
        for allowed_root in ALLOWED_NFS_ROOTS:
            try:
                allowed_root_resolved = allowed_root.resolve()
                if str(file_path_resolved).startswith(str(allowed_root_resolved)):
                    is_in_safe_dir = True
                    logger.debug(f"[DOWNLOAD] 文件在安全目录: {allowed_root}")
                    break
            except Exception as e:
                logger.debug(f"[DOWNLOAD] 跳过无效的安全根目录 {allowed_root}: {e}")
                continue
        
        if not is_in_safe_dir:
            logger.error(f"[DOWNLOAD] 访问被拒绝（不在白名单目录）: {file_path_resolved}")
            raise HTTPException(status_code=403, detail="访问被拒绝")
        
        # 获取MIME类型
        mime_type, _ = mimetypes.guess_type(str(file_path))
        if mime_type is None:
            mime_type = "application/octet-stream"
        
        logger.info(f"[DOWNLOAD] ✅ 文件下载成功: {decoded_filename}")
        
        return FileResponse(
            path=str(file_path),
            media_type=mime_type,
            filename=decoded_filename  # 使用原始文件名
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[DOWNLOAD] 下载失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"下载失败: {str(e)}")


@app.post("/chat_messages_curve")
async def chat_messages_curve(
    request: ChatMessagesCurveRequest
):
    """处理化学分子报价查询和管理的对话请求（Curve User System Protocol）
    
    这是主要的对话接口，支持：
    - 流式输出（SSE）
    - Curve User System Protocol格式
    - XCurve组件自动渲染（分子结构图等）
    - 对话历史管理
    
    Args:
        request: 请求体（包含message_id, messages等）
    
    Returns:
        StreamingResponse: SSE流式响应
    """
    try:
        logger.info(f"[API] 收到请求 message_id={request.message_id}, 消息数={len(request.messages)}")
        
        # 🔍 详细日志：打印完整请求信息
        logger.info("=" * 80)
        logger.info("[DEBUG] ========== 完整请求信息 ==========")
        logger.info(f"[DEBUG] message_id: {request.message_id}")
        logger.info(f"[DEBUG] context_link: {request.context_link}")
        logger.info(f"[DEBUG] response_mode: {request.response_mode}")
        logger.info(f"[DEBUG] model_provider: {request.model_provider}")
        logger.info(f"[DEBUG] model_name: {request.model_name}")
        logger.info(f"[DEBUG] enable_studio_tracking: {request.enable_studio_tracking}")
        logger.info(f"[DEBUG] show_tool_use: {request.show_tool_use}")
        logger.info(f"[DEBUG] messages ({len(request.messages)} 条):")
        for i, msg in enumerate(request.messages):
            logger.info(f"[DEBUG]   [{i}] role={msg.role}, content={msg.content[:100]}...")
        logger.info("[DEBUG] ====================================")
        logger.info("=" * 80)
        
        # 验证请求
        if not request.messages:
            raise HTTPException(status_code=400, detail="消息列表不能为空")
        
        if request.response_mode != "streaming":
            raise HTTPException(status_code=400, detail="仅支持streaming模式")
        
        # 获取Agent实例（传递session_id用于隔离）
        # 使用对话级稳定标识符，确保 preview_cache 跨请求持久化
        # context_link（项目路径）在同一对话中保持不变
        session_id = request.context_link or request.workflow_id or "_default_session"
        agent = await get_agent(context_path=request.context_link, session_id=session_id)
        
        # 清空记忆（每次请求独立）
        await agent.clear_memory()
        
        # 加载对话历史（除了最后一条消息）
        if len(request.messages) > 1:
            history = [{"role": msg.role, "content": msg.content} for msg in request.messages[:-1]]
            await load_conversation_history(history, agent, max_history_messages=20)
            logger.info(f"[API] 已加载 {len(history)} 条历史消息")
        
        # 提取最新用户消息
        messages_dict = [{"role": msg.role, "content": msg.content} for msg in request.messages]
        latest_message = extract_latest_user_message(messages_dict)
        
        if not latest_message:
            raise HTTPException(status_code=400, detail="未找到用户消息")
        
        # 🆕 ========== 表单提交处理逻辑 ==========
        if request.metadata and "form_data" in request.metadata:
            form_data = request.metadata["form_data"]
            logger.info(f"[FORM_SUBMIT] 检测到表单提交，字段数: {len(form_data)}")
            
            # 将表单数据转换为自然语言消息
            form_message_parts = ["📋 用户通过表单提交了以下数据："]
            for key, value in form_data.items():
                # 处理特殊字段
                if key.lower() in ['smiles', 'canonical_smiles']:
                    form_message_parts.append(f"- {key}: {value}")
                else:
                    form_message_parts.append(f"- {key}: {value}")
            
            form_message = "\n".join(form_message_parts)
            
            # 将表单消息追加到历史，而不是替换当前消息
            # 这样LLM可以看到完整的上下文：用户原始请求 + 表单数据
            latest_message = latest_message + "\n\n" + form_message
            
            logger.info(f"[FORM_SUBMIT] 表单数据已转换为消息（长度: {len(form_message)}）")
            logger.debug(f"[FORM_SUBMIT] 表单消息内容: {form_message[:200]}...")
        # ========================================
        
        # 🆕 预处理：去除文件路径中的UUID后缀（提升LLM输出可读性）
        latest_message = clean_uuid_from_message(latest_message)
        
        logger.info(f"[API] 处理消息: {latest_message[:100]}...")
        
        # 流式返回响应
        return StreamingResponse(
            stream_quotation_agent_response(
                agent=agent,
                user_message=latest_message,
                request_id=request.message_id
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",  # 禁用nginx缓冲
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[API] 处理异常: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"服务器内部错误: {str(e)}")


# ==================== 主函数 ====================

if __name__ == "__main__":
    import uvicorn
    
    # 🔧 修复：直接传递app对象而不是字符串引用（避免重复导入问题）
    uvicorn.run(
        app,  # 直接使用app对象
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=False,  # 生产模式：禁用自动重载以避免频繁文件监控
        log_level=settings.LOG_LEVEL.lower()
    )
