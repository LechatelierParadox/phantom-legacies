# ── Remotion Render Server ─────────────────────────────────────────────────────
# Node 20 + Chromium for headless rendering on Linux (no GPU required)
FROM node:20-bookworm-slim

# Install Chromium + FFmpeg + fonts
RUN apt-get update && apt-get install -y \
    chromium \
    ffmpeg \
    libatk-bridge2.0-0 \
    libdrm2 \
    libgbm1 \
    libasound2 \
    libxss1 \
    libgtk-3-0 \
    libnss3 \
    fonts-noto \
    fonts-noto-cjk \
    fonts-liberation \
    ca-certificates \
    --no-install-recommends \
  && rm -rf /var/lib/apt/lists/*

# Tell Remotion (and Puppeteer) where to find Chromium
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium
ENV PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true

WORKDIR /app

# Install dependencies first (better layer caching)
COPY package.json ./
RUN npm install --no-audit --no-fund

# Copy source
COPY src/ ./src/
COPY server.js ./

# /renders is the shared output volume (mounted at runtime)
RUN mkdir -p /renders

EXPOSE 3001

CMD ["node", "server.js"]
