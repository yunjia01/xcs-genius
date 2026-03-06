# -*- coding: utf-8 -*-
"""操作守卫 - 服务端强制的"先预览后执行"状态机

所有破坏性操作（更新/删除/插入/Excel导入/撤销）都必须经过两阶段确认：
  1. 预览阶段：生成预览/预扫描 → register()
  2. 执行阶段：用户确认后执行 → validate()

核心防护：即使 LLM 直接传入 confirm=True 或 handle_duplicates="allow"，
服务端也会检查是否有对应的预览记录，若没有则强制降级为预览模式。

安全机制：
  - 基于 turn_id（请求轮次）而非时间间隔
  - 预览和执行必须来自不同的用户请求轮次
  - 防止 LLM 在同一轮中连续调用 preview + confirm
  - TTL 自动过期，防止僵尸记录
  - 会话隔离：每个 session 拥有独立的 guards 和 turn_id
"""
import time
import threading
import logging
from contextvars import ContextVar

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_sessions: dict = {}  # {session_id: {'guards': {}, 'turn_id': 0}}
_TTL: int = 300  # 5 minutes

_current_session_id: ContextVar[str] = ContextVar('guard_session', default='__default__')


def set_session(session_id: str):
    """设置当前请求的会话上下文（在 stream_handler 处理请求开始时调用）"""
    _current_session_id.set(session_id)
    with _lock:
        if session_id not in _sessions:
            _sessions[session_id] = {'guards': {}, 'turn_id': 0}
    logger.debug(f"[OP_GUARD] 会话上下文: {session_id}")


def _get_session() -> dict:
    """获取当前会话的 guard 存储"""
    sid = _current_session_id.get()
    with _lock:
        if sid not in _sessions:
            _sessions[sid] = {'guards': {}, 'turn_id': 0}
        return _sessions[sid]


def new_turn():
    """每次用户发送新消息时调用，递增当前会话的轮次计数器"""
    sess = _get_session()
    with _lock:
        sess['turn_id'] += 1
    logger.info(f"[OP_GUARD] 新轮次: {sess['turn_id']} (session={_current_session_id.get()})")


def register(key: str):
    """注册预览完成（由 tools.py 在生成预览/预扫描结果时调用）"""
    sess = _get_session()
    with _lock:
        sess['guards'][key] = {
            'timestamp': time.time(),
            'turn_id': sess['turn_id'],
        }
    logger.info(f"[OP_GUARD] ✅ 已注册: {key} (turn={sess['turn_id']})")


def validate(key: str) -> bool:
    """校验预览是否存在且来自之前的轮次（由 protected_tools.py 在确认时调用）

    Returns:
        True  - 校验通过，允许执行
        False - 校验失败，应降级为预览模式
    """
    sess = _get_session()
    with _lock:
        guards = sess['guards']
        turn_id = sess['turn_id']

        if key not in guards:
            logger.warning(f"[OP_GUARD] ❌ 无预览记录: {key}")
            return False
        entry = guards[key]
        elapsed = time.time() - entry['timestamp']
        if elapsed > _TTL:
            del guards[key]
            logger.warning(f"[OP_GUARD] ❌ 预览已过期 ({elapsed:.0f}s): {key}")
            return False
        if turn_id <= entry['turn_id']:
            logger.warning(
                f"[OP_GUARD] ⚠️ 同轮次阻止: {key} "
                f"(注册轮次={entry['turn_id']}, 当前轮次={turn_id})"
            )
            return False
        logger.info(
            f"[OP_GUARD] ✅ 校验通过: {key} "
            f"(轮次间隔={turn_id - entry['turn_id']})"
        )
        return True


def is_registered_this_turn(key: str) -> bool:
    """检查指定 key 是否在当前轮次已注册过（用于防止同轮重复预览）"""
    sess = _get_session()
    with _lock:
        guards = sess['guards']
        if key not in guards:
            return False
        return guards[key]['turn_id'] == sess['turn_id']


def consume(key: str) -> bool:
    """校验并消费预览记录（一次性使用）"""
    sess = _get_session()
    with _lock:
        guards = sess['guards']
        turn_id = sess['turn_id']

        if key not in guards:
            logger.warning(f"[OP_GUARD] ❌ 无预览记录(consume): {key}")
            return False
        entry = guards[key]
        elapsed = time.time() - entry['timestamp']
        if elapsed > _TTL:
            del guards[key]
            logger.warning(f"[OP_GUARD] ❌ 预览已过期(consume): {key}")
            return False
        if turn_id <= entry['turn_id']:
            logger.warning(f"[OP_GUARD] ⚠️ 同轮次阻止(consume): {key}")
            return False
        del guards[key]
        logger.info(f"[OP_GUARD] ✅ 已消费: {key}")
        return True


def mark_executed(key: str):
    """标记操作已在当前轮次成功执行（防止同轮重复执行）"""
    sess = _get_session()
    with _lock:
        if 'executed' not in sess:
            sess['executed'] = {}
        sess['executed'][key] = sess['turn_id']
    logger.info(f"[OP_GUARD] 🏁 已标记执行完成: {key} (turn={sess['turn_id']})")


def is_executed(key: str) -> bool:
    """检查操作是否已在当前轮次执行过"""
    sess = _get_session()
    with _lock:
        executed = sess.get('executed', {})
        return executed.get(key) == sess['turn_id']


def cleanup():
    """清理过期条目和空会话（可由定期任务调用）"""
    now = time.time()
    with _lock:
        empty_sessions = []
        for sid, sess in _sessions.items():
            guards = sess['guards']
            expired = [k for k, v in guards.items() if now - v['timestamp'] > _TTL]
            for k in expired:
                del guards[k]
            if expired:
                logger.info(f"[OP_GUARD] 已清理 {len(expired)} 条过期记录 (session={sid})")
            executed = sess.get('executed', {})
            stale = [k for k, t in executed.items() if t < sess['turn_id'] - 1]
            for k in stale:
                del executed[k]
            if not guards and not executed and sid != '__default__':
                empty_sessions.append(sid)
        for sid in empty_sessions:
            del _sessions[sid]
            logger.debug(f"[OP_GUARD] 清理空会话: {sid}")
