#!/bin/bash
# Start XCS Genius Server

cd "$(dirname "$0")/.."

# Activate virtual environment
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Start server from project root (correct way)
echo "🚀 Starting XCS Genius Server..."
python run_server.py
