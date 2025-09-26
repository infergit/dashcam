from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.api import events, videos, export, scanner, admin

app = FastAPI(title="Tesla DashCam Viewer API", version="1.0.0")

# CORS配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 路由注册
app.include_router(events.router, prefix="/api")
app.include_router(videos.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(scanner.router, prefix="/api")
app.include_router(admin.router, prefix="/api")

# 静态文件服务
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.on_event("startup")
async def startup_event():
    """应用启动事件"""
    from app.services.usb_monitor import usb_monitor
    usb_monitor.start_monitoring()
    print("🔄 USB监控已启动，等待特斯拉行车记录仪插入...")

@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭事件"""
    from app.services.usb_monitor import usb_monitor
    usb_monitor.stop_monitoring()
    print("⏹️ USB监控已停止")

@app.get("/")
async def root():
    return {"message": "Tesla DashCam Viewer API", "usb_monitoring": True}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)