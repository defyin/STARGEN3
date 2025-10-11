# DocsGPT 部署解决方案

## 问题分析
您遇到的问题主要是Docker镜像下载速度慢导致的部署失败。

## 解决方案

### 方案1：配置Docker镜像加速器（推荐）

#### Linux系统：
```bash
# 1. 创建Docker配置目录
sudo mkdir -p /etc/docker

# 2. 创建daemon.json配置文件
sudo tee /etc/docker/daemon.json > /dev/null << 'EOF'
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://hub-mirror.c.163.com",
    "https://mirror.baidubce.com"
  ]
}
EOF

# 3. 重启Docker服务
sudo systemctl daemon-reload
sudo systemctl restart docker

# 4. 验证配置
docker info | grep -A 10 'Registry Mirrors'
```

#### macOS系统：
1. 打开Docker Desktop
2. 点击设置图标（齿轮）
3. 选择 Docker Engine
4. 在JSON配置中添加：
```json
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://hub-mirror.c.163.com",
    "https://mirror.baidubce.com"
  ]
}
```
5. 点击 Apply & Restart

### 方案2：使用简化部署配置

配置完镜像加速器后，使用我创建的简化部署：

```bash
cd DocsGPT
./quick-deploy.sh
```

### 方案3：直接使用官方脚本（配置加速器后）

```bash
cd DocsGPT
./setup.sh
# 选择选项1：Use DocsGPT Public API Endpoint
```

## 部署后验证

1. 检查服务状态：
```bash
docker compose -f docker-compose-simple.yaml ps
```

2. 查看日志：
```bash
docker compose -f docker-compose-simple.yaml logs -f
```

3. 访问应用：
- 前端：http://localhost:5173
- 后端API：http://localhost:7091

## 常见问题

### 1. 端口冲突
如果端口被占用，修改docker-compose文件中的端口映射：
```yaml
ports:
  - "5174:5173"  # 改为其他端口
```

### 2. 内存不足
确保系统有至少4GB可用内存

### 3. 磁盘空间不足
Docker镜像需要约6GB空间

## 停止服务

```bash
# 停止简化部署
docker compose -f docker-compose-simple.yaml down

# 停止官方部署
docker compose --env-file .env -f deployment/docker-compose-hub.yaml down
```

## 清理资源

```bash
# 清理未使用的镜像
docker image prune -f

# 清理所有未使用的资源
docker system prune -f
```
