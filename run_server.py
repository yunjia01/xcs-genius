#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""XCS Genius 服务器启动脚本"""
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, '/home/fan/XCS_Genius')

if __name__ == "__main__":
    from xcs_genius.server import app
    from xcs_genius.config import settings
    import uvicorn
    
    print("=" * 60)
    print("🚀 XCS Genius Server")
    print("=" * 60)
    print(f"📡 Server: http://{settings.API_HOST}:{settings.API_PORT}")
    print(f"📚 Docs: http://{settings.API_HOST}:{settings.API_PORT}/docs")
    print("=" * 60)
    
    uvicorn.run(
        app,
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=False,
        log_level=settings.LOG_LEVEL.lower()
    )
