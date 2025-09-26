#!/bin/bash

echo "启动 Tesla DashCam Viewer..."

# 检查Python环境
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 Python3"
    exit 1
fi

# 检查Node.js环境
if ! command -v node &> /dev/null; then
    echo "错误: 未找到 Node.js"
    exit 1
fi

# 启动后端
echo "正在启动后端服务..."
cd backend
if [ ! -d "venv" ]; then
    echo "创建虚拟环境..."
    python3 -m venv venv
fi

source venv/bin/activate
pip install -r requirements.txt

# 初始化数据库
echo "初始化数据库..."
python init_data.py

# 启动FastAPI服务
echo "启动 FastAPI 服务 (端口 8000)..."
python main.py &
BACKEND_PID=$!

cd ..

# 启动前端
echo "正在启动前端服务..."
cd frontend

if [ ! -d "node_modules" ]; then
    echo "安装前端依赖..."
    npm install
fi

echo "启动 Vue 开发服务器 (端口 3000)..."
npm run dev &
FRONTEND_PID=$!

echo "服务启动完成!"
echo "前端地址: http://localhost:3000"
echo "后端API: http://localhost:8000"
echo "按 Ctrl+C 停止所有服务"

# 等待用户中断
trap "kill $BACKEND_PID $FRONTEND_PID; exit" SIGINT
wait