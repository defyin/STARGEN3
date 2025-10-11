#!/bin/bash

# DocsGPT 轻量级部署脚本 - 创建时间：2025-01-18
# 功能：使用更小的镜像和本地构建方式部署DocsGPT
# 依赖：Docker, Docker Compose

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${GREEN}=== DocsGPT 轻量级部署脚本 ===${NC}"
echo -e "${BLUE}解决大镜像下载慢的问题${NC}"

# 检查Docker状态
echo -e "${YELLOW}检查Docker状态...${NC}"
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}Docker未运行，请先启动Docker${NC}"
    exit 1
fi

echo -e "${GREEN}Docker状态正常${NC}"

# 停止现有服务
echo -e "${YELLOW}停止现有服务...${NC}"
docker compose --env-file .env -f deployment/docker-compose-hub.yaml down 2>/dev/null || true

# 创建轻量级配置
echo -e "${YELLOW}创建轻量级部署配置...${NC}"

cat > docker-compose-light.yaml << 'EOF'
name: docsgpt-light
services:
  # 使用官方Python镜像本地构建后端
  backend:
    build:
      context: ./application
      dockerfile: Dockerfile.light
    environment:
      - API_KEY=${API_KEY:-docsgpt-api-key}
      - EMBEDDINGS_KEY=${API_KEY:-docsgpt-api-key}
      - LLM_PROVIDER=${LLM_PROVIDER:-docsgpt}
      - LLM_NAME=${LLM_NAME:-gpt-3.5-turbo}
      - CELERY_BROKER_URL=redis://redis:6379/0
      - CELERY_RESULT_BACKEND=redis://redis:6379/1
      - MONGO_URI=mongodb://mongo:27017/docsgpt
      - CACHE_REDIS_URL=redis://redis:6379/2
    ports:
      - "7091:7091"
    volumes:
      - docsgpt_data:/app/application/indexes
    depends_on:
      - redis
      - mongo

  # 使用官方Node镜像本地构建前端
  frontend:
    build:
      context: ./frontend
      dockerfile: Dockerfile.light
    environment:
      - VITE_API_HOST=http://localhost:7091
      - VITE_API_STREAMING=true
    ports:
      - "5173:5173"
    depends_on:
      - backend

  # 轻量级Redis
  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    command: redis-server --maxmemory 256mb --maxmemory-policy allkeys-lru

  # 轻量级MongoDB
  mongo:
    image: mongo:7
    ports:
      - "27017:27017"
    volumes:
      - mongodb_data:/data/db
    command: mongod --wiredTigerCacheSizeGB 0.5

volumes:
  docsgpt_data:
  mongodb_data:
EOF

# 创建轻量级后端Dockerfile
echo -e "${YELLOW}创建轻量级后端Dockerfile...${NC}"
mkdir -p application
cat > application/Dockerfile.light << 'EOF'
# 使用官方Python 3.11镜像（比3.12更稳定）
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# 复制requirements文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY . .

# 暴露端口
EXPOSE 7091

# 启动命令
CMD ["python", "app.py"]
EOF

# 创建轻量级前端Dockerfile
echo -e "${YELLOW}创建轻量级前端Dockerfile...${NC}"
mkdir -p frontend
cat > frontend/Dockerfile.light << 'EOF'
# 使用官方Node.js镜像
FROM node:18-alpine

# 设置工作目录
WORKDIR /app

# 复制package文件
COPY package*.json ./

# 安装依赖
RUN npm ci --only=production

# 复制源代码
COPY . .

# 构建应用
RUN npm run build

# 暴露端口
EXPOSE 5173

# 启动命令
CMD ["npm", "run", "preview", "--", "--host", "0.0.0.0"]
EOF

# 检查是否存在源代码
if [ ! -f "application/app.py" ]; then
    echo -e "${RED}错误：未找到应用源代码${NC}"
    echo -e "${YELLOW}请确保您在DocsGPT项目根目录中运行此脚本${NC}"
    exit 1
fi

# 构建并启动服务
echo -e "${YELLOW}开始构建和启动服务...${NC}"
echo -e "${BLUE}这将使用本地构建，避免下载大镜像${NC}"

# 构建镜像
docker compose -f docker-compose-light.yaml build --no-cache

# 启动服务
docker compose -f docker-compose-light.yaml --env-file .env up -d

# 等待服务启动
echo -e "${YELLOW}等待服务启动...${NC}"
sleep 15

# 检查服务状态
echo -e "${YELLOW}检查服务状态...${NC}"
docker compose -f docker-compose-light.yaml ps

echo -e "${GREEN}=== 部署完成！ ===${NC}"
echo -e "${GREEN}前端访问地址：http://localhost:5173${NC}"
echo -e "${GREEN}后端API地址：http://localhost:7091${NC}"
echo -e ""
echo -e "${YELLOW}常用命令：${NC}"
echo -e "查看日志：${BLUE}docker compose -f docker-compose-light.yaml logs -f${NC}"
echo -e "停止服务：${BLUE}docker compose -f docker-compose-light.yaml down${NC}"
echo -e "重启服务：${BLUE}docker compose -f docker-compose-light.yaml restart${NC}"
EOF

chmod +x lightweight-deploy.sh
