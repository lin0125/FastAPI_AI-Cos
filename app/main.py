from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.database import AsyncSessionLocal, engine, Base
from app.services.registry import MODEL_REGISTRY
from app.routers import runtime

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    生命週期管理：
    1. 啟動時建立資料表 (開發用，正式環境建議用 Alembic)
    2. 啟動時立即同步一次模型狀態
    """
    # 開發便利：自動建表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    # 服務啟動：載入模型
    async with AsyncSessionLocal() as db:
        print(">>> System Startup: Syncing models from PostgreSQL...")
        await MODEL_REGISTRY.reload_state(db)
        
    yield
    print(">>> System Shutdown.")

app = FastAPI(
    title="Dual-Pipeline AI Service (PostgreSQL)",
    version="2.0.0",
    lifespan=lifespan
)

# 註冊路由
app.include_router(runtime.router)

if __name__ == "__main__":
    import uvicorn
    # 啟動 Server
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)