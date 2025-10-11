#!/bin/bash

# DocsGPT 简化部署脚本 - 创建时间：2025-01-18
# 功能：使用官方预构建镜像快速部署DocsGPT
# 依赖：Docker, Docker Compose

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${GREEN}=== DocsGPT 简化部署脚本 ===${NC}"

# 检查Docker状态
echo -e "${YELLOW}检查Docker状态...${NC}"
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}Docker未运行，请先启动Docker${NC}"
    exit 1
fi

echo -e "${GREEN}Docker状态正常${NC}"

# 停止现有服务
echo -e "${YELLOW}停止现有服务...${NC}"
docker compose down 2>/dev/null || true
docker compose --env-file .env -f deployment/docker-compose-hub.yaml down 2>/dev/null || true

# 清理未完成的下载
echo -e "${YELLOW}清理Docker缓存...${NC}"
docker system prune -f

# 创建简化的docker-compose文件
echo -e "${YELLOW}创建简化部署配置...${NC}"

cat > docker-compose-simple.yaml << 'EOF'
name: docsgpt-simple
services:
  backend:
    image: arc53/docsgpt:latest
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
    restart: unless-stopped

  frontend:
    image: arc53/docsgpt-fe:latest
    environment:
      - VITE_API_HOST=http://localhost:7091
      - VITE_API_STREAMING=true
    ports:
      - "5173:5173"
    depends_on:
      - backend
    restart: unless-stopped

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
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    command: redis-server --maxmemory 256mb --maxmemory-policy allkeys-lru
    restart: unless-stopped

  mongo:
    image: mongo:7
    ports:
      - "27017:27017"
    volumes:
      - mongodb_data:/data/db
    command: mongod --wiredTigerCacheSizeGB 0.5
    restart: unless-stopped

volumes:
  docsgpt_data:
  mongodb_data:
EOF

# 分步下载镜像以避免超时
echo -e "${YELLOW}开始分步下载Docker镜像...${NC}"

images=(
    "redis:7-alpine"
    "mongo:7"
    "arc53/docsgpt-fe:latest"
    "arc53/docsgpt:latest"
)

for image in "${images[@]}"; do
    echo -e "${BLUE}下载镜像: $image${NC}"
    if ! docker pull "$image"; then
        echo -e "${RED}下载镜像 $image 失败，尝试重试...${NC}"
        docker pull "$image" || {
            echo -e "${RED}镜像 $image 下载失败，请检查网络连接${NC}"
            exit 1
        }
    fi
    echo -e "${GREEN}镜像 $image 下载完成${NC}"
done

echo -e "${GREEN}所有镜像下载完成${NC}"

# 启动服务
echo -e "${YELLOW}启动DocsGPT服务...${NC}"
docker compose -f docker-compose-simple.yaml --env-file .env up -d

# 等待服务启动
echo -e "${YELLOW}等待服务启动...${NC}"
sleep 20

# 检查服务状态
echo -e "${YELLOW}检查服务状态...${NC}"
docker compose -f docker-compose-simple.yaml ps

# 检查服务健康状态
echo -e "${YELLOW}检查服务健康状态...${NC}"
sleep 10

# 测试后端API
if curl -s http://localhost:7091/api/health > /dev/null 2>&1; then
    echo -e "${GREEN}后端API正常运行${NC}"
else
    echo -e "${YELLOW}后端API可能还在启动中...${NC}"
fi

# 测试前端
if curl -s http://localhost:5173 > /dev/null 2>&1; then
    echo -e "${GREEN}前端服务正常运行${NC}"
else
    echo -e "${YELLOW}前端服务可能还在启动中...${NC}"
fi

echo -e "${GREEN}=== 部署完成！ ===${NC}"
echo -e "${GREEN}前端访问地址：http://localhost:5173${NC}"
echo -e "${GREEN}后端API地址：http://localhost:7091${NC}"
echo -e ""
echo -e "${YELLOW}常用命令：${NC}"
echo -e "查看日志：${BLUE}docker compose -f docker-compose-simple.yaml logs -f${NC}"
echo -e "停止服务：${BLUE}docker compose -f docker-compose-simple.yaml down${NC}"
echo -e "重启服务：${BLUE}docker compose -f docker-compose-simple.yaml restart${NC}"
echo -e "查看服务状态：${BLUE}docker compose -f docker-compose-simple.yaml ps${NC}"
echo -e ""
echo -e "${BLUE}如果服务无法访问，请等待1-2分钟让服务完全启动${NC}"
EOF

chmod +x simple-deploy.sh
