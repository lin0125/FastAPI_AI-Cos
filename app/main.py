from contextlib import asynccontextmanager
from fastapi import FastAPI
from sqlalchemy import select

# --- 修正開始 ---
# Base 應該從 app.models 匯入，而不是 app.database
from app.database import AsyncSessionLocal, engine, TEST_MODE
from app.models import Base, LocalModelLibrary, LocalInferenceState
# --- 修正結束 ---

from app.services.registry import MODEL_REGISTRY
from app.routers import runtime

# 一個專門用來塞假資料的函式
async def seed_test_data(db):
    # 1. 檢查有沒有資料，有就跳過
    result = await db.execute(select(LocalModelLibrary))
    if result.scalars().first():
        return

    print("🌱 Seeding dummy data for testing...")
    
    # 2. 建立假的模型資料
    mock_models = [
        LocalModelLibrary(
            id=1, cloud_model_id=101, name="RT_Mock_v1", version="v1.0",
            category="RT", file_path="mock_path_1", download_status="READY"
        ),
        LocalModelLibrary(
            id=2, cloud_model_id=102, name="RT_Mock_v2", version="v2.0",
            category="RT", file_path="mock_path_2", download_status="READY"
        ),
        LocalModelLibrary(
            id=3, cloud_model_id=201, name="PW_Mock_v1", version="v1.0",
            category="PW", file_path="mock_path_3", download_status="READY"
        )
    ]
    db.add_all(mock_models)
    
    # 3. 建立初始狀態 (指向 ID 1 和 3)
    initial_state = LocalInferenceState(
        id=1, selected_rt_model_id=1, selected_pw_model_id=3
    )
    db.add(initial_state)
    
    await db.commit()
    print("✅ Dummy data seeded!")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. 自動建立資料表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async with AsyncSessionLocal() as db:
        # 2. 如果是測試模式，就自動塞假資料
        if TEST_MODE:
            await seed_test_data(db)

        # 3. 載入模型 (Registry 需開啟 MOCK_MODE = True)
        print(">>> System Startup: Syncing models...")
        await MODEL_REGISTRY.reload_state(db)
        
    yield
    print(">>> System Shutdown.")

app = FastAPI(title="Edge AI Service (Simulation Mode)", lifespan=lifespan)
app.include_router(runtime.router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
