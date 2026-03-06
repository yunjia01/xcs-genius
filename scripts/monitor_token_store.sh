#!/bin/bash
# -*- coding: utf-8 -*-
#
# Token存储监控脚本
# 
# 功能：
# 1. 监控token_store.json文件大小
# 2. 统计Token数量
# 3. 检查文件健康状态
# 4. 提供清理建议
#
# 使用方法：
#   ./monitor_token_store.sh
#
# 定时任务（每小时执行一次）：
#   crontab -e
#   0 * * * * /home/fan/XCS_Genius/scripts/monitor_token_store.sh >> /tmp/token_monitor.log 2>&1

TOKEN_FILE="/home/fan/XCS_Genius/data/token_store.json"
MAX_SIZE_MB=10  # 警戒阈值 10MB
WARN_SIZE_MB=5  # 警告阈值 5MB

echo "================================================================"
echo "Token存储监控 - $(date '+%Y-%m-%d %H:%M:%S')"
echo "================================================================"

# 检查文件是否存在
if [ ! -f "$TOKEN_FILE" ]; then
    echo "❌ 错误：Token文件不存在"
    echo "   路径: $TOKEN_FILE"
    echo "   建议: 启动服务后文件会自动创建"
    exit 1
fi

# 获取文件大小（MB）
SIZE_BYTES=$(stat -f%z "$TOKEN_FILE" 2>/dev/null || stat -c%s "$TOKEN_FILE" 2>/dev/null)
SIZE_MB=$((SIZE_BYTES / 1024 / 1024))
SIZE_KB=$((SIZE_BYTES / 1024))

echo "📁 文件信息:"
echo "   路径: $TOKEN_FILE"
echo "   大小: ${SIZE_KB} KB (${SIZE_MB} MB)"

# 获取Token数量
if command -v python3 &> /dev/null; then
    TOKEN_COUNT=$(python3 -c "
import json
try:
    with open('$TOKEN_FILE', 'r') as f:
        data = json.load(f)
        tokens = [k for k in data.keys() if k.startswith('token:')]
        canonicals = [k for k in data.keys() if k.startswith('canonical:')]
        print(f'{len(tokens)}')
except Exception as e:
    print('0')
" 2>/dev/null)

    CANONICAL_COUNT=$(python3 -c "
import json
try:
    with open('$TOKEN_FILE', 'r') as f:
        data = json.load(f)
        canonicals = [k for k in data.keys() if k.startswith('canonical:')]
        print(f'{len(canonicals)}')
except Exception as e:
    print('0')
" 2>/dev/null)

    echo "📊 Token统计:"
    echo "   Token数量: $TOKEN_COUNT"
    echo "   分子数量: $CANONICAL_COUNT"
else
    echo "⚠️ 警告: 未安装python3，无法统计Token数量"
    TOKEN_COUNT=0
fi

# 检查JSON格式
if command -v python3 &> /dev/null; then
    if python3 -c "import json; json.load(open('$TOKEN_FILE'))" &> /dev/null; then
        echo "✅ JSON格式: 正常"
    else
        echo "❌ JSON格式: 损坏"
        echo "   建议: 从备份恢复或删除文件重新开始"
    fi
fi

# 文件权限检查
PERM=$(stat -f%Lp "$TOKEN_FILE" 2>/dev/null || stat -c%a "$TOKEN_FILE" 2>/dev/null)
echo "🔐 文件权限: $PERM"

# 健康状态评估
echo ""
echo "🏥 健康状态:"

if [ $SIZE_MB -ge $MAX_SIZE_MB ]; then
    echo "   ❌ 文件大小超过 ${MAX_SIZE_MB}MB 警戒线"
    echo "   建议:"
    echo "     1. 考虑升级到Redis持久化"
    echo "     2. 或清理旧Token（删除文件，系统会重新生成）"
elif [ $SIZE_MB -ge $WARN_SIZE_MB ]; then
    echo "   ⚠️ 文件大小接近 ${WARN_SIZE_MB}MB 警告线"
    echo "   建议: 持续监控，考虑升级到Redis"
else
    echo "   ✅ 文件大小正常"
fi

if [ "$TOKEN_COUNT" -gt 1000 ]; then
    echo "   ⚠️ Token数量较多 ($TOKEN_COUNT > 1000)"
    echo "   建议: 考虑使用Redis提升性能"
elif [ "$TOKEN_COUNT" -gt 0 ]; then
    echo "   ✅ Token数量正常 ($TOKEN_COUNT)"
else
    echo "   ℹ️ Token数量为0或无法统计"
fi

# 备份建议
BACKUP_FILE="/home/fan/XCS_Genius/data/token_store_$(date +%Y%m%d).json.bak"
if [ ! -f "$BACKUP_FILE" ]; then
    echo ""
    echo "💾 备份提示:"
    echo "   今日尚未备份，建议执行："
    echo "   cp $TOKEN_FILE $BACKUP_FILE"
fi

# 清理旧备份（保留最近7天）
OLD_BACKUPS=$(find /home/fan/XCS_Genius/data/ -name "token_store_*.json.bak" -mtime +7 2>/dev/null | wc -l)
if [ "$OLD_BACKUPS" -gt 0 ]; then
    echo ""
    echo "🧹 清理建议:"
    echo "   发现 $OLD_BACKUPS 个超过7天的旧备份"
    echo "   建议清理："
    echo "   find /home/fan/XCS_Genius/data/ -name 'token_store_*.json.bak' -mtime +7 -delete"
fi

echo "================================================================"
