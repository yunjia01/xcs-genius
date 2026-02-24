#!/bin/bash
# XCS Genius Quick Start Script

set -e

echo "🚀 XCS Genius Quick Start"
echo "=========================="
echo ""

# Check Python version
echo "📋 Checking Python version..."
python_version=$(python3 --version 2>&1 | awk '{print $2}')
echo "✅ Python $python_version detected"
echo ""

# Create virtual environment
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi
echo ""

# Activate virtual environment
echo "🔧 Activating virtual environment..."
source venv/bin/activate
echo "✅ Virtual environment activated"
echo ""

# Install dependencies
echo "📥 Installing dependencies..."
pip install --upgrade pip > /dev/null 2>&1
pip install -r requirements.txt > /dev/null 2>&1
echo "✅ Dependencies installed"
echo ""

# Check for .env file
if [ ! -f ".env" ]; then
    echo "⚠️  No .env file found!"
    echo "📝 Creating .env from template..."
    cp .env.example .env
    echo ""
    echo "⚠️  IMPORTANT: Please edit .env file with your configuration!"
    echo "   Required settings:"
    echo "   - OPENAI_API_KEY"
    echo "   - OPENAI_BASE_URL"
    echo "   - OPENAI_MODEL_NAME"
    echo ""
    echo "   Run: nano .env"
    echo ""
    read -p "Press Enter after editing .env file..."
else
    echo "✅ .env file found"
fi
echo ""

# Create necessary directories
echo "📁 Creating directories..."
mkdir -p data logs
echo "✅ Directories created"
echo ""

# Initialize database (if needed)
if [ ! -f "data/xcs_genius.db" ]; then
    echo "🗄️  Initializing database..."
    echo "   (Database will be created automatically on first run)"
fi
echo ""

echo "🎉 Setup complete!"
echo ""
echo "To start the server, run:"
echo "  source venv/bin/activate"
echo "  python -m xcs_genius.server"
echo ""
echo "Or use the start script:"
echo "  ./scripts/start.sh"
echo ""
