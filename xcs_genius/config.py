# -*- coding: utf-8 -*-
"""配置管理模块"""
import os
from dotenv import load_dotenv
from typing import List

load_dotenv()


class Settings:
    """应用配置"""
    
    # API服务器配置
    API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
    API_PORT: int = int(os.getenv("API_PORT", "8000"))
    API_TOKENS: List[str] = os.getenv("API_TOKENS", "default-token").split(",")
    
    # 后端服务器外部访问地址（用于生成文件下载URL）
    # 如果不设置，默认使用 http://localhost:8000
    # 生产环境应设置为后端服务器的实际可访问地址，例如：http://10.254.61.194:8000
    BACKEND_URL: str = os.getenv("BACKEND_URL", f"http://localhost:{int(os.getenv('API_PORT', '8000'))}")
    
    # OpenAI配置
    OPENAI_API_KEY: str = os.getenv("OpenAI_API_KEY", "")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://openai-oneapi.atompai.com/v1")
    OPENAI_MODEL_NAME: str = os.getenv("OPENAI_MODEL_NAME", "gpt-5")
    
    # AgentScope Studio
    STUDIO_URL: str = os.getenv("STUDIO_URL", "http://localhost:3000")
    ENABLE_STUDIO: bool = os.getenv("ENABLE_STUDIO", "true").lower() == "true"
    
    # 数据库配置
    DB_PATH: str = os.getenv("DB_PATH", "data/xcs_genius.db")
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_TIMEOUT: float = float(os.getenv("DB_TIMEOUT", "30.0"))
    
    # Redis配置（Token持久化）
    REDIS_URL: str = os.getenv("REDIS_URL", "")  # 例如: redis://localhost:6379/0
    
    # 日志配置
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_PATH: str = os.getenv("LOG_PATH", "database_operations.log")
    
    # CORS配置（兼容Starlette 0.52+）
    # 使用具体的源列表，或者在add_middleware时直接传入["*"]
    CORS_ORIGINS: List[str] = os.getenv("CORS_ORIGINS", "*").split(",") if os.getenv("CORS_ORIGINS") != "*" else ["*"]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: List[str] = ["*"]
    CORS_ALLOW_HEADERS: List[str] = ["*"]


settings = Settings()
