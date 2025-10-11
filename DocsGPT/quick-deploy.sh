#!/bin/bash

# 快速部署脚本 - 创建时间：2025-01-18
# 功能：提供更快速的DocsGPT部署方案，避免大镜像下载问题
# 依赖：Docker, Docker Compose

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${GREEN}DocsGPT 快速部署脚本${NC}"
echo -e "${YELLOW}正在检查Docker状态...${NC}"

# 检查Docker是否运行
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}Docker未运行，请先启动Docker${NC}"
    exit 1
fi

echo -e "${GREEN}Docker状态正常${NC}"

# 创建简化的docker-compose文件
echo -e "${YELLOW}创建简化的部署配置...${NC}"

cat > docker-compose-simple.yaml << 'EOF'
name: docsgpt-simple
services:
  frontend:
    image: arc53/docsgpt-fe:latest  # 使用latest标签，通常更小
    environment:
      - VITE_API_HOST=http://localhost:7091
      - VITE_API_STREAMING=true
    ports:
      - "5173:5173"
    depends_on:
      - backend

  backend:
    image: arc53/docsgpt:latest  # 使用latest标签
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

  worker:
    image: arc53/docsgpt:latest
    command: celery -A application.app.celery worker -l INFO -B
    environment:
      - API_KEY=${API_KEY:-docsgpt-api-key}
      - EMBEDDINGS_KEY=${API_KEY:-docsgpt-api-key}
      - LLM_PROVIDER=${LLM_PROVIDER:-docsgpt}
      - LLM_NAME=${LLM_NAME:-gpt-3.5-turbo}
      - CELERY_BROKER_URL=redis://redis:6379/0
      - CELERY_RESULT_BACKEND=redis://redis:6379/1
      - MONGO_URI=mongodb://mongo:27017/docsgpt
      - API_URL=http://backend:7091
      - CACHE_REDIS_URL=redis://redis:6379/2
    volumes:
      - docsgpt_data:/app/application/indexes
    depends_on:
      - redis
      - mongo

  redis:
    image: redis:7-alpine  # 使用alpine版本，更小
    ports:
      - "6379:6379"

  mongo:
    image: mongo:7  # 使用较新版本
    ports:
      - "27017:27017"
    volumes:
      - mongodb_data:/data/db

volumes:
  docsgpt_data:
  mongodb_data:
EOF

echo -e "${GREEN}配置文件创建完成${NC}"

# 尝试拉取镜像
echo -e "${YELLOW}开始拉取Docker镜像...${NC}"
echo -e "${YELLOW}提示：如果下载速度慢，可以配置Docker镜像加速器${NC}"

# 先拉取小的镜像
docker pull redis:7-alpine
docker pull mongo:7

# 拉取主要镜像
echo -e "${YELLOW}拉取DocsGPT镜像（可能需要一些时间）...${NC}"
docker pull arc53/docsgpt:latest &
docker pull arc53/docsgpt-fe:latest &

# 等待拉取完成
wait

echo -e "${GREEN}镜像拉取完成${NC}"

# 启动服务
echo -e "${YELLOW}启动DocsGPT服务...${NC}"
docker compose -f docker-compose-simple.yaml --env-file .env up -d

# 检查服务状态
sleep 10
echo -e "${YELLOW}检查服务状态...${NC}"
docker compose -f docker-compose-simple.yaml ps

echo -e "${GREEN}部署完成！${NC}"
echo -e "${GREEN}访问地址：http://localhost:5173${NC}"
echo -e "${YELLOW}停止服务：docker compose -f docker-compose-simple.yaml down${NC}"
echo -e "${YELLOW}查看日志：docker compose -f docker-compose-simple.yaml logs -f${NC}"
EOF

chmod +x quick-deploy.sh
