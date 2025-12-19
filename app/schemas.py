from typing import List, Optional, Dict
from pydantic import BaseModel

class ModelMeta(BaseModel):
    """回傳給前端/後端的單一模型資訊"""
    id: int
    name: str
    version: str
    category: str
    is_active: bool = False  # 用來標記該模型是否正在運作中

class RuntimeStatusResponse(BaseModel):
    """系統狀態總覽"""
    service_status: str
    # 關鍵：同時回傳 RT 與 PW 插槽的狀態
    active_slots: Dict[str, Optional[ModelMeta]]

class ModelInventoryResponse(BaseModel):
    """模型清單 (已分類)"""
    rt_candidates: List[ModelMeta]
    pw_candidates: List[ModelMeta]

class SwitchModelRequest(BaseModel):
    """切換請求"""
    rt_model_id: Optional[int] = None
    pw_model_id: Optional[int] = None