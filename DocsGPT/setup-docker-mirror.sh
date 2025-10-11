#!/bin/bash

# Docker镜像加速器配置脚本 - 创建时间：2025-01-18
# 功能：配置Docker镜像加速器，提高镜像下载速度
# 支持：阿里云、腾讯云、网易云等国内镜像源

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${GREEN}=== Docker镜像加速器配置脚本 ===${NC}"

# 检查Docker是否运行
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}Docker未运行，请先启动Docker${NC}"
    exit 1
fi

# 检查操作系统
OS="$(uname -s)"
case "${OS}" in
    Linux*)     MACHINE=Linux;;
    Darwin*)    MACHINE=Mac;;
    *)          MACHINE="UNKNOWN:${OS}"
esac

echo -e "${YELLOW}检测到操作系统：${MACHINE}${NC}"

# 镜像源列表
MIRRORS=(
    "https://docker.mirrors.ustc.edu.cn"
    "https://hub-mirror.c.163.com"
    "https://mirror.baidubce.com"
    "https://ccr.ccs.tencentyun.com"
)

if [ "$MACHINE" = "Mac" ]; then
    echo -e "${YELLOW}检测到macOS系统${NC}"
    echo -e "${BLUE}macOS用户请手动配置Docker Desktop镜像加速器：${NC}"
    echo -e "1. 打开Docker Desktop"
    echo -e "2. 点击设置图标（齿轮）"
    echo -e "3. 选择 Docker Engine"
    echo -e "4. 在JSON配置中添加以下内容："
    echo -e "${GREEN}"
    cat << 'EOF'
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://hub-mirror.c.163.com",
    "https://mirror.baidubce.com"
  ]
}
EOF
    echo -e "${NC}"
    echo -e "5. 点击 Apply & Restart"
    echo -e ""
    echo -e "${BLUE}配置完成后，请重新运行DocsGPT部署脚本${NC}"

elif [ "$MACHINE" = "Linux" ]; then
    echo -e "${YELLOW}配置Linux系统Docker镜像加速器...${NC}"

    # 检查是否有sudo权限
    if ! sudo -n true 2>/dev/null; then
        echo -e "${RED}需要sudo权限来配置Docker镜像加速器${NC}"
        echo -e "${YELLOW}请输入sudo密码：${NC}"
    fi

    # 创建docker配置目录
    sudo mkdir -p /etc/docker

    # 备份原配置
    if [ -f /etc/docker/daemon.json ]; then
        sudo cp /etc/docker/daemon.json /etc/docker/daemon.json.backup.$(date +%Y%m%d_%H%M%S)
        echo -e "${YELLOW}已备份原配置文件${NC}"
    fi

    # 创建新配置
    echo -e "${YELLOW}创建Docker配置文件...${NC}"
    sudo tee /etc/docker/daemon.json > /dev/null << 'EOF'
{
  "registry-mirrors": [
    "https://docker.mirrors.ustc.edu.cn",
    "https://hub-mirror.c.163.com",
    "https://mirror.baidubce.com",
    "https://ccr.ccs.tencentyun.com"
  ],
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "10m",
    "max-file": "3"
  },
  "storage-driver": "overlay2"
}
EOF

    echo -e "${GREEN}配置文件已创建${NC}"

    # 重启Docker服务
    echo -e "${YELLOW}重启Docker服务...${NC}"
    sudo systemctl daemon-reload
    sudo systemctl restart docker

    # 等待Docker服务启动
    sleep 5

    # 检查服务状态
    if sudo systemctl is-active --quiet docker; then
        echo -e "${GREEN}Docker服务重启成功${NC}"

        # 验证镜像加速器配置
        echo -e "${YELLOW}验证镜像加速器配置...${NC}"
        if docker info | grep -A 10 'Registry Mirrors' | grep -q 'docker.mirrors.ustc.edu.cn'; then
            echo -e "${GREEN}镜像加速器配置成功！${NC}"
        else
            echo -e "${YELLOW}镜像加速器可能未生效，请检查配置${NC}"
        fi
    else
        echo -e "${RED}Docker服务重启失败${NC}"
        echo -e "${YELLOW}请检查Docker配置文件：/etc/docker/daemon.json${NC}"
        exit 1
    fi

else
    echo -e "${RED}不支持的操作系统：${MACHINE}${NC}"
    exit 1
fi

echo -e "${GREEN}=== 镜像加速器配置完成 ===${NC}"
echo -e "${BLUE}现在可以运行DocsGPT部署脚本了${NC}"
echo -e "${YELLOW}验证配置命令：docker info | grep -A 10 'Registry Mirrors'${NC}"
