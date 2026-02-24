# -*- coding: utf-8 -*-
"""Token持久化存储 - 支持Redis和本地JSON备份

功能：
1. Token映射的持久化存储
2. 支持Redis（生产环境）
3. 支持本地JSON（开发环境/备份）
4. 自动故障转移
"""
import json
import logging
from pathlib import Path
from typing import Dict, Optional
from time import time

logger = logging.getLogger(__name__)


class TokenStore:
    """Token存储抽象基类"""
    
    def set(self, key: str, value: dict, ttl: Optional[int] = None) -> bool:
        """存储Token映射"""
        raise NotImplementedError
    
    def get(self, key: str) -> Optional[dict]:
        """获取Token映射"""
        raise NotImplementedError
    
    def delete(self, key: str) -> bool:
        """删除Token映射"""
        raise NotImplementedError
    
    def exists(self, key: str) -> bool:
        """检查Token是否存在"""
        raise NotImplementedError


class RedisTokenStore(TokenStore):
    """Redis Token存储（生产环境推荐）"""
    
    def __init__(self, redis_client):
        """初始化Redis存储
        
        Args:
            redis_client: Redis客户端实例
        """
        self.redis = redis_client
        self._test_connection()
    
    def _test_connection(self):
        """测试Redis连接"""
        try:
            self.redis.ping()
            logger.info("[TOKEN_STORE] ✅ Redis连接正常")
        except Exception as e:
            logger.error(f"[TOKEN_STORE] ❌ Redis连接失败: {e}")
            raise
    
    def set(self, key: str, value: dict, ttl: Optional[int] = None) -> bool:
        """存储Token映射到Redis
        
        Args:
            key: Token键（如 "token:SMILES_xxxxxxxx"）
            value: 映射数据 {"original": "CCO", "canonical": "CCO"}
            ttl: 过期时间（秒），None表示永不过期
        """
        try:
            serialized = json.dumps(value, ensure_ascii=False)
            if ttl:
                self.redis.setex(key, ttl, serialized)
            else:
                self.redis.set(key, serialized)
            return True
        except Exception as e:
            logger.error(f"[TOKEN_STORE] Redis写入失败 {key}: {e}")
            return False
    
    def get(self, key: str) -> Optional[dict]:
        """从Redis获取Token映射"""
        try:
            value = self.redis.get(key)
            if value:
                return json.loads(value)
            return None
        except Exception as e:
            logger.error(f"[TOKEN_STORE] Redis读取失败 {key}: {e}")
            return None
    
    def delete(self, key: str) -> bool:
        """从Redis删除Token"""
        try:
            self.redis.delete(key)
            return True
        except Exception as e:
            logger.error(f"[TOKEN_STORE] Redis删除失败 {key}: {e}")
            return False
    
    def exists(self, key: str) -> bool:
        """检查Token是否存在于Redis"""
        try:
            return self.redis.exists(key) > 0
        except Exception as e:
            logger.error(f"[TOKEN_STORE] Redis存在性检查失败 {key}: {e}")
            return False


class JSONTokenStore(TokenStore):
    """JSON文件Token存储（开发环境/备份）
    
    特点：
    - 简单可靠，无需额外依赖
    - 适合低并发场景
    - 可作为Redis的备份
    """
    
    def __init__(self, file_path: str = "data/token_store.json"):
        """初始化JSON存储
        
        Args:
            file_path: JSON文件路径
        """
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._load()
        logger.info(f"[TOKEN_STORE] ✅ JSON存储已加载: {self.file_path}")
    
    def _load(self):
        """从文件加载数据"""
        if self.file_path.exists():
            try:
                with open(self.file_path, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
                logger.info(f"[TOKEN_STORE] 加载了 {len(self.data)} 个Token映射")
            except Exception as e:
                logger.error(f"[TOKEN_STORE] 加载失败: {e}")
                self.data = {}
        else:
            self.data = {}
    
    def _save(self):
        """保存数据到文件"""
        try:
            # 原子写入（先写临时文件，再重命名）
            temp_path = self.file_path.with_suffix('.tmp')
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            temp_path.replace(self.file_path)
            return True
        except Exception as e:
            logger.error(f"[TOKEN_STORE] 保存失败: {e}")
            return False
    
    def set(self, key: str, value: dict, ttl: Optional[int] = None) -> bool:
        """存储Token映射到JSON"""
        try:
            # 添加过期时间
            if ttl:
                value['_expires_at'] = time() + ttl
            self.data[key] = value
            return self._save()
        except Exception as e:
            logger.error(f"[TOKEN_STORE] JSON写入失败 {key}: {e}")
            return False
    
    def get(self, key: str) -> Optional[dict]:
        """从JSON获取Token映射"""
        try:
            value = self.data.get(key)
            if value:
                # 检查是否过期
                expires_at = value.get('_expires_at')
                if expires_at and time() > expires_at:
                    self.delete(key)
                    return None
                # 移除内部字段
                return {k: v for k, v in value.items() if not k.startswith('_')}
            return None
        except Exception as e:
            logger.error(f"[TOKEN_STORE] JSON读取失败 {key}: {e}")
            return None
    
    def delete(self, key: str) -> bool:
        """从JSON删除Token"""
        try:
            if key in self.data:
                del self.data[key]
                return self._save()
            return True
        except Exception as e:
            logger.error(f"[TOKEN_STORE] JSON删除失败 {key}: {e}")
            return False
    
    def exists(self, key: str) -> bool:
        """检查Token是否存在于JSON"""
        return key in self.data


class HybridTokenStore(TokenStore):
    """混合Token存储（Redis + JSON备份）
    
    策略：
    1. 优先使用Redis（高性能）
    2. Redis故障时回退到JSON
    3. 定期将Redis数据备份到JSON
    """
    
    def __init__(self, redis_client=None, json_path: str = "data/token_store.json"):
        """初始化混合存储
        
        Args:
            redis_client: Redis客户端（可选）
            json_path: JSON备份路径
        """
        self.json_store = JSONTokenStore(json_path)
        
        if redis_client:
            try:
                self.redis_store = RedisTokenStore(redis_client)
                logger.info("[TOKEN_STORE] ✅ 混合存储模式（Redis + JSON备份）")
            except Exception as e:
                logger.warning(f"[TOKEN_STORE] Redis不可用，使用纯JSON模式: {e}")
                self.redis_store = None
        else:
            logger.info("[TOKEN_STORE] ✅ 纯JSON存储模式")
            self.redis_store = None
    
    def set(self, key: str, value: dict, ttl: Optional[int] = None) -> bool:
        """同时写入Redis和JSON"""
        redis_ok = False
        json_ok = False
        
        if self.redis_store:
            redis_ok = self.redis_store.set(key, value, ttl)
        
        json_ok = self.json_store.set(key, value, ttl)
        
        return redis_ok or json_ok
    
    def get(self, key: str) -> Optional[dict]:
        """优先从Redis读取，失败则从JSON读取"""
        if self.redis_store:
            value = self.redis_store.get(key)
            if value:
                return value
        
        return self.json_store.get(key)
    
    def delete(self, key: str) -> bool:
        """同时从Redis和JSON删除"""
        redis_ok = False
        json_ok = False
        
        if self.redis_store:
            redis_ok = self.redis_store.delete(key)
        
        json_ok = self.json_store.delete(key)
        
        return redis_ok or json_ok
    
    def exists(self, key: str) -> bool:
        """检查Redis或JSON中是否存在"""
        if self.redis_store and self.redis_store.exists(key):
            return True
        
        return self.json_store.exists(key)


def create_token_store(redis_url: Optional[str] = None) -> TokenStore:
    """工厂函数：创建Token存储实例
    
    Args:
        redis_url: Redis连接URL（可选）
                  格式: redis://localhost:6379/0
    
    Returns:
        TokenStore实例
    """
    if redis_url:
        try:
            import redis
            redis_client = redis.from_url(redis_url, decode_responses=True)
            return HybridTokenStore(redis_client=redis_client)
        except ImportError:
            logger.warning("[TOKEN_STORE] Redis库未安装，使用纯JSON模式")
            return JSONTokenStore()
        except Exception as e:
            logger.error(f"[TOKEN_STORE] Redis连接失败: {e}，使用纯JSON模式")
            return JSONTokenStore()
    else:
        logger.info("[TOKEN_STORE] 使用纯JSON存储（未配置Redis）")
        return JSONTokenStore()
