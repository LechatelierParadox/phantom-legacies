#!/bin/bash
set -e

echo "=== Phantom Legacies Pipeline Setup ==="

# Check Python 3.10+
if ! command -v python3 &> /dev/null; then
    echo "ERROR: python3 not found. Install Python 3.10+."
    exit 1
fi

PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "Python: $PY_VERSION"

# Create virtual environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate
echo "Activated venv"

# Install Python dependencies
echo "Installing Python dependencies..."
pip install -r requirements.txt --quiet

# Create directories
mkdir -p renders music-library public/jobs

# Check for .env
if [ ! -f ".env" ]; then
    echo ""
    echo "WARNING: No .env file found."
    echo "  cp .env.example .env"
    echo "  Then fill in your API keys."
fi

# Check Docker (for renderer)
if command -v docker &> /dev/null; then
    echo "Docker: $(docker --version | head -1)"
    echo ""
    echo "To start the render server:"
    echo "  cd renderer && docker compose up -d"
else
    echo ""
    echo "WARNING: Docker not found. Required for the Remotion render server."
    echo "  Install: https://docs.docker.com/get-docker/"
fi

# Check ffmpeg
if command -v ffmpeg &> /dev/null; then
    echo "ffmpeg: found"
else
    echo "WARNING: ffmpeg not found. Required for video processing."
fi

echo ""
echo "Setup complete. Next steps:"
echo "  1. cp .env.example .env && edit .env with your API keys"
echo "  2. cd renderer && docker compose up -d"
echo "  3. python3 scripts/pipeline.py --topic 'What if Rome never fell?'"
