from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.database import get_db
from app.models import LocalModelLibrary, LocalInferenceState
from app.schemas import (
    RuntimeStatusResponse, ModelInventoryResponse, SwitchModelRequest, ModelMeta
)
from app.services.registry import MODEL_REGISTRY

router = APIRouter(prefix="/api/models", tags=["Runtime Control"])

@router.get("/status", response_model=RuntimeStatusResponse)
async def get_status():
    """
    [Spring Boot -> Python] 確認目前運作中的 RT/PW 模型
    """
    slots = {}
    for kind in ["rt", "pw"]:
        meta = MODEL_REGISTRY.meta.get(kind)
        if meta:
            slots[kind] = ModelMeta(**meta, is_active=True)
        else:
            slots[kind] = None
            
    return RuntimeStatusResponse(service_status="running", active_slots=slots)

@router.get("/inventory", response_model=ModelInventoryResponse)
async def get_inventory(db: AsyncSession = Depends(get_db)):
    """
    [Spring Boot -> Python] 取得下拉選單用的模型列表
    """
    # 只列出下載完成 (READY) 的模型
    stmt = select(LocalModelLibrary).where(LocalModelLibrary.download_status == 'READY')
    result = await db.execute(stmt)
    models = result.scalars().all()
    
    # 取得當前 Active 的 ID，方便前端標記
    cur_rt_id = MODEL_REGISTRY.meta.get("rt", {}).get("id")
    cur_pw_id = MODEL_REGISTRY.meta.get("pw", {}).get("id")

    rt_list = []
    pw_list = []

    for m in models:
        meta = ModelMeta(
            id=m.id, name=m.name, version=m.version, category=m.category,
            is_active=False
        )
        
        # 分類並標記 Active 狀態
        if m.category == "RT":
            if m.id == cur_rt_id: meta.is_active = True
            rt_list.append(meta)
        elif m.category == "PW":
            if m.id == cur_pw_id: meta.is_active = True
            pw_list.append(meta)
            
    return ModelInventoryResponse(rt_candidates=rt_list, pw_candidates=pw_list)

@router.post("/active", response_model=RuntimeStatusResponse)
async def switch_active(req: SwitchModelRequest, db: AsyncSession = Depends(get_db)):
    """
    [Spring Boot -> Python] 切換模型指令
    1. 更新 PostgreSQL
    2. 觸發 Python 熱重載
    """
    # 1. 取得或建立狀態紀錄
    stmt = select(LocalInferenceState).where(LocalInferenceState.id == 1)
    result = await db.execute(stmt)
    state = result.scalars().first()
    
    if not state:
        state = LocalInferenceState(id=1)
        db.add(state)
        
    # 2. 更新指定的插槽 (若為 None 則不變動)
    if req.rt_model_id is not None:
        state.selected_rt_model_id = req.rt_model_id
    
    if req.pw_model_id is not None:
        state.selected_pw_model_id = req.pw_model_id
        
    await db.commit()
    
    # 3. 立即熱重載
    await MODEL_REGISTRY.reload_state(db)
    
    return await get_status()