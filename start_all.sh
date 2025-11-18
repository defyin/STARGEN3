#!/usr/bin/env bash
# DocsGPT 一键启动脚本
# 功能：统一启动后端、Celery Worker 和前端开发服务器

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$SCRIPT_DIR/DocsGPT"
VENV_DIR="$APP_DIR/.venv"
LOG_DIR="$APP_DIR/logs"
MONGO_CONTAINER_NAME="${MONGO_CONTAINER_NAME:-docsgpt-mongodb}"
MONGO_IMAGE="${MONGO_IMAGE:-mongo:7}"
MONGO_DATA_DIR="${MONGO_DATA_DIR:-$SCRIPT_DIR/mongodb-data}"
MONGO_PORT="${MONGO_PORT:-27017}"

mkdir -p "$LOG_DIR"

info()  { printf '\033[1;32m[INFO]\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m[WARN]\033[0m %s\n' "$*"; }
error() { printf '\033[1;31m[ERROR]\033[0m %s\n' "$*"; }

if [[ ! -d "$APP_DIR" ]]; then
  error "未找到 DocsGPT 目录: $APP_DIR"
  exit 1
fi

if [[ ! -d "$VENV_DIR" ]]; then
  error "未找到虚拟环境: $VENV_DIR。请先执行 'python -m venv .venv' 并安装依赖。"
  exit 1
fi

PYTHON_BIN="$VENV_DIR/bin/python"
CELERY_BIN="$VENV_DIR/bin/celery"
NPM_BIN="$(command -v npm || true)"
DOCKER_BIN="$(command -v docker || true)"

if [[ ! -x "$PYTHON_BIN" ]]; then
  error "虚拟环境中的 Python 不可执行: $PYTHON_BIN"
  exit 1
fi

if [[ ! -x "$CELERY_BIN" ]]; then
  error "未找到 Celery，可执行文件应位于: $CELERY_BIN"
  exit 1
fi

# 导出 .env 中的配置供 Python/Celery 使用
ROOT_ENV_FILE="$SCRIPT_DIR/.env"
LEGACY_APP_ENV_FILE="$APP_DIR/.env"

if [[ -f "$ROOT_ENV_FILE" ]]; then
  info "加载环境变量: $ROOT_ENV_FILE"
  set -a
  # shellcheck source=/dev/null
  source "$ROOT_ENV_FILE"
  set +a
elif [[ -f "$LEGACY_APP_ENV_FILE" ]]; then
  warn "检测到旧版 DocsGPT/.env，将优先使用该文件；建议迁移到仓库根目录的 .env"
  set -a
  # shellcheck source=/dev/null
  source "$LEGACY_APP_ENV_FILE"
  set +a
else
  warn "未找到 .env 文件，使用默认环境变量"
fi

PYTHONPATH_PREFIX="$SCRIPT_DIR"
if [[ -n "${PYTHONPATH:-}" ]]; then
  PYTHONPATH_PREFIX="$PYTHONPATH_PREFIX:$PYTHONPATH"
fi
export PYTHONPATH="$PYTHONPATH_PREFIX"

MONGO_URI="${MONGO_URI:-mongodb://localhost:27017/docsgpt}"

start_mongo() {
  if [[ -z "$DOCKER_BIN" ]]; then
    warn "未检测到 docker，跳过 MongoDB 自动启动"
    return 1
  fi

  if [[ ! -x "$DOCKER_BIN" ]]; then
    warn "docker 命令不可用: $DOCKER_BIN"
    return 1
  fi

  if ! "$DOCKER_BIN" info >/dev/null 2>&1; then
    warn "docker 服务不可用，跳过 MongoDB 自动启动"
    return 1
  fi

  mkdir -p "$MONGO_DATA_DIR"

  if "$DOCKER_BIN" ps -a --format '{{.Names}}' | grep -Fxq "$MONGO_CONTAINER_NAME"; then
    if "$DOCKER_BIN" ps --format '{{.Names}}' | grep -Fxq "$MONGO_CONTAINER_NAME"; then
      info "MongoDB 容器 $MONGO_CONTAINER_NAME 已在运行"
    else
      info "启动已存在的 MongoDB 容器: $MONGO_CONTAINER_NAME"
      if "$DOCKER_BIN" start "$MONGO_CONTAINER_NAME" >/dev/null; then
        info "MongoDB 容器启动成功"
      else
        warn "无法启动现有 MongoDB 容器"
        return 1
      fi
    fi
  else
    info "创建并启动 MongoDB 容器: $MONGO_CONTAINER_NAME (镜像: $MONGO_IMAGE)"
    if "$DOCKER_BIN" run -d --restart unless-stopped \
        --name "$MONGO_CONTAINER_NAME" \
        -p "${MONGO_PORT}:27017" \
        -v "$MONGO_DATA_DIR:/data/db" \
        "$MONGO_IMAGE" --bind_ip_all >/dev/null; then
      info "MongoDB 容器创建成功"
    else
      warn "创建 MongoDB 容器失败"
      return 1
    fi
  fi

  sleep 2
  return 0
}

stop_if_running() {
  local pattern="$1"
  local description="$2"
  if pgrep -f "$pattern" >/dev/null 2>&1; then
    info "检测到正在运行的 $description，尝试停止"
    pkill -f "$pattern" || warn "无法停止 $description"
    sleep 1
  fi
}

if start_mongo; then
  info "MongoDB 服务已准备就绪 (容器: $MONGO_CONTAINER_NAME)"
else
  warn "未能自动启动 MongoDB，请确认容器或服务状态"
fi

info "检测 MongoDB 连通性 ($MONGO_URI)"
if ! "$PYTHON_BIN" - <<'PY'
import os
import sys
from pymongo import MongoClient
from pymongo.errors import PyMongoError

uri = os.environ.get("MONGO_URI", "mongodb://localhost:27017/docsgpt")
try:
    MongoClient(uri, serverSelectionTimeoutMS=2000).admin.command("ping")
except PyMongoError as exc:
    print(exc)
    sys.exit(1)
PY
then
  warn "无法连接 MongoDB，请确认服务已启动 (URI: $MONGO_URI)。脚本将继续执行。"
else
  info "MongoDB 连接正常"
fi

stop_if_running "python -m application.app" "后端服务"
stop_if_running "celery -A application.app.celery" "Celery Worker"
stop_if_running "npm run dev" "前端开发服务器"

start_backend() {
  info "启动后端服务 (Flask)"
  (cd "$APP_DIR" && nohup "$PYTHON_BIN" -m application.app \
      >> "$LOG_DIR/backend.log" 2>&1 & echo $! > "$LOG_DIR/backend.pid")
  info "后端日志: $LOG_DIR/backend.log"
}

start_celery() {
  info "启动 Celery Worker"
  (cd "$APP_DIR" && nohup "$CELERY_BIN" -A application.app.celery worker --loglevel=info \
      >> "$LOG_DIR/celery.log" 2>&1 & echo $! > "$LOG_DIR/celery.pid")
  info "Celery 日志: $LOG_DIR/celery.log"
}

start_frontend() {
  if [[ -z "$NPM_BIN" ]]; then
    warn "未检测到 npm，跳过前端启动"
    return
  fi

  local frontend_dir="$APP_DIR/frontend"
  if [[ ! -d "$frontend_dir" ]]; then
    warn "未找到前端目录: $frontend_dir"
    return
  fi

  info "启动前端开发服务器"
  (cd "$frontend_dir" && nohup "$NPM_BIN" run dev -- --host \
      >> "$LOG_DIR/frontend.log" 2>&1 & echo $! > "$LOG_DIR/frontend.pid")
  info "前端日志: $LOG_DIR/frontend.log"
}

start_backend
start_celery
start_frontend

info "DocsGPT 服务启动完成"
info "后端 PID:   \
$(cat "$LOG_DIR/backend.pid" 2>/dev/null || echo "未获取")"
info "Celery PID: \ \
$(cat "$LOG_DIR/celery.pid" 2>/dev/null || echo "未获取")"
if [[ -f "$LOG_DIR/frontend.pid" ]]; then
  info "前端 PID:   $(cat "$LOG_DIR/frontend.pid")"
fi

info "如需停止服务，可执行: pkill -f 'python -m application.app'; pkill -f 'celery -A application.app.celery'; pkill -f 'npm run dev'"
