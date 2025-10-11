# MongoDB 安装和配置指南

## 🎯 概述

DocsGPT用户管理系统需要MongoDB数据库来存储用户信息。本指南提供多种安装方式。

## 🐳 方式一：Docker安装（推荐）

### 1. 安装Docker

**Ubuntu/Debian:**
```bash
# 更新包索引
sudo apt update

# 安装必要的包
sudo apt install apt-transport-https ca-certificates curl gnupg lsb-release

# 添加Docker官方GPG密钥
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg

# 添加Docker仓库
echo "deb [arch=amd64 signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

# 安装Docker
sudo apt update
sudo apt install docker-ce docker-ce-cli containerd.io

# 启动Docker服务
sudo systemctl start docker
sudo systemctl enable docker

# 将当前用户添加到docker组
sudo usermod -aG docker $USER
```

**CentOS/RHEL:**
```bash
# 安装Docker
sudo yum install -y yum-utils
sudo yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
sudo yum install docker-ce docker-ce-cli containerd.io
sudo systemctl start docker
sudo systemctl enable docker
sudo usermod -aG docker $USER
```

### 2. 启动MongoDB容器

```bash
# 创建MongoDB数据目录
mkdir -p ~/mongodb-data

# 启动MongoDB容器
docker run -d \
  --name docsgpt-mongodb \
  -p 27017:27017 \
  -v ~/mongodb-data:/data/db \
  -e MONGO_INITDB_ROOT_USERNAME=admin \
  -e MONGO_INITDB_ROOT_PASSWORD=password123 \
  mongo:latest

# 检查容器状态
docker ps

# 查看日志
docker logs docsgpt-mongodb
```

### 3. 更新DocsGPT配置

修改 `application/core/settings.py`:
```python
MONGO_URI = "mongodb://admin:password123@localhost:27017/docsgpt?authSource=admin"
```

## 📦 方式二：系统包安装

### Ubuntu/Debian

```bash
# 导入MongoDB公钥
wget -qO - https://www.mongodb.org/static/pgp/server-7.0.asc | sudo apt-key add -

# 添加MongoDB仓库
echo "deb [ arch=amd64,arm64 ] https://repo.mongodb.org/apt/ubuntu focal/mongodb-org/7.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-7.0.list

# 更新包列表
sudo apt update

# 安装MongoDB
sudo apt install -y mongodb-org

# 启动MongoDB服务
sudo systemctl start mongod
sudo systemctl enable mongod

# 检查服务状态
sudo systemctl status mongod
```

### CentOS/RHEL

```bash
# 创建MongoDB仓库文件
sudo tee /etc/yum.repos.d/mongodb-org-7.0.repo << EOF
[mongodb-org-7.0]
name=MongoDB Repository
baseurl=https://repo.mongodb.org/yum/redhat/\$releasever/mongodb-org/7.0/x86_64/
gpgcheck=1
enabled=1
gpgkey=https://www.mongodb.org/static/pgp/server-7.0.asc
EOF

# 安装MongoDB
sudo yum install -y mongodb-org

# 启动MongoDB服务
sudo systemctl start mongod
sudo systemctl enable mongod
```

### macOS

```bash
# 使用Homebrew安装
brew tap mongodb/brew
brew install mongodb-community

# 启动MongoDB服务
brew services start mongodb-community
```

## 🔧 MongoDB配置

### 1. 基本配置

编辑配置文件 `/etc/mongod.conf`:
```yaml
# 网络配置
net:
  port: 27017
  bindIp: 127.0.0.1

# 存储配置
storage:
  dbPath: /var/lib/mongodb
  journal:
    enabled: true

# 系统日志
systemLog:
  destination: file
  logAppend: true
  path: /var/log/mongodb/mongod.log

# 进程管理
processManagement:
  fork: true
  pidFilePath: /var/run/mongodb/mongod.pid
```

### 2. 安全配置（生产环境）

```yaml
# 启用认证
security:
  authorization: enabled
```

创建管理员用户：
```bash
# 连接到MongoDB
mongo

# 切换到admin数据库
use admin

# 创建管理员用户
db.createUser({
  user: "admin",
  pwd: "your-secure-password",
  roles: ["userAdminAnyDatabase", "dbAdminAnyDatabase", "readWriteAnyDatabase"]
})

# 退出
exit
```

## 🧪 验证安装

### 1. 测试连接

```bash
# 使用mongo shell连接
mongo

# 或使用mongosh (新版本)
mongosh

# 显示数据库
show dbs

# 退出
exit
```

### 2. 运行DocsGPT初始化

```bash
cd DocsGPT
python setup_user_system.py
```

应该看到：
```
✅ MongoDB连接成功
✅ 用户系统初始化成功
```

## 🔍 故障排除

### 常见问题

**1. 连接被拒绝**
```bash
# 检查MongoDB服务状态
sudo systemctl status mongod

# 重启服务
sudo systemctl restart mongod

# 查看日志
sudo tail -f /var/log/mongodb/mongod.log
```

**2. 权限问题**
```bash
# 检查数据目录权限
sudo chown -R mongodb:mongodb /var/lib/mongodb
sudo chown mongodb:mongodb /tmp/mongodb-27017.sock
```

**3. 端口占用**
```bash
# 检查端口使用情况
sudo netstat -tlnp | grep :27017
sudo lsof -i :27017
```

**4. Docker容器问题**
```bash
# 查看容器日志
docker logs docsgpt-mongodb

# 重启容器
docker restart docsgpt-mongodb

# 进入容器
docker exec -it docsgpt-mongodb mongo
```

### 配置验证

创建测试脚本 `test_mongodb.py`:
```python
from pymongo import MongoClient
import sys

try:
    # 连接MongoDB
    client = MongoClient('mongodb://localhost:27017/')
    
    # 测试连接
    client.admin.command('ping')
    print("✅ MongoDB连接成功")
    
    # 列出数据库
    dbs = client.list_database_names()
    print(f"📋 可用数据库: {dbs}")
    
    # 测试写入
    db = client['test_db']
    collection = db['test_collection']
    result = collection.insert_one({"test": "data"})
    print(f"✅ 写入测试成功: {result.inserted_id}")
    
    # 清理测试数据
    collection.delete_one({"test": "data"})
    client.drop_database('test_db')
    print("✅ 清理完成")
    
except Exception as e:
    print(f"❌ MongoDB连接失败: {e}")
    sys.exit(1)
```

运行测试：
```bash
python test_mongodb.py
```

## 🚀 启动完整系统

MongoDB安装完成后：

1. **初始化用户系统**:
   ```bash
   cd DocsGPT
   python setup_user_system.py
   ```

2. **启动DocsGPT**:
   ```bash
   # 后端
   python application/app.py
   
   # 前端 (新终端)
   cd frontend
   npm install
   npm run dev
   ```

3. **访问系统**:
   - 前端: http://localhost:3000
   - 登录页面: http://localhost:3000/login
   - 默认管理员: admin/admin

## 📚 参考资源

- [MongoDB官方文档](https://docs.mongodb.com/)
- [Docker官方文档](https://docs.docker.com/)
- [PyMongo文档](https://pymongo.readthedocs.io/)

---

**需要帮助？**
- 检查MongoDB服务状态
- 查看错误日志
- 验证网络连接
- 确认防火墙设置
