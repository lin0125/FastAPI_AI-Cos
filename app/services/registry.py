import pickle
import logging
import os
from typing import Dict, Any
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import LocalInferenceState, LocalModelLibrary

# 設定日誌
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("edge_ai_service")

MOCK_MODE = os.getenv("MOCK_MODE", "false").lower() == "true"

class ModelRegistry:
    """
    模型註冊中心：負責管理記憶體中的模型物件
    """
    def __init__(self):
        # 雙軌插槽：記憶體中同時保存 RT 和 PW 模型
        self.models: Dict[str, Any] = {"rt": None, "pw": None}
        self.meta: Dict[str, Dict] = {"rt": None, "pw": None}

    async def reload_state(self, db: AsyncSession):
        """
        熱重載核心：從 DB 讀取最新設定，並載入對應的 Pickle 檔
        """
        logger.info("Checking for model updates...")
        
        # 1. 讀取 Singleton 狀態 (ID=1)
        stmt = select(LocalInferenceState).where(LocalInferenceState.id == 1)
        result = await db.execute(stmt)
        state = result.scalars().first()

        if not state:
            logger.warning("No inference state found in DB.")
            return

        # 2. 檢查 RT 插槽
        current_rt_id = self.meta["rt"]["id"] if self.meta["rt"] else None
        if state.selected_rt_model_id and state.selected_rt_model_id != current_rt_id:
            logger.info(f"[RT] Change detected. Switching to ID {state.selected_rt_model_id}")
            await self._load_model(db, "rt", state.selected_rt_model_id)

        # 3. 檢查 PW 插槽
        current_pw_id = self.meta["pw"]["id"] if self.meta["pw"] else None
        if state.selected_pw_model_id and state.selected_pw_model_id != current_pw_id:
            logger.info(f"[PW] Change detected. Switching to ID {state.selected_pw_model_id}")
            await self._load_model(db, "pw", state.selected_pw_model_id)

    async def _load_model(self, db: AsyncSession, slot: str, model_id: int):
        """內部方法：執行檔案載入"""
        stmt = select(LocalModelLibrary).where(LocalModelLibrary.id == model_id)
        result = await db.execute(stmt)
        entry = result.scalars().first()

        if not entry:
            logger.error(f"Model ID {model_id} not found in Library table.")
            return
        # --- MOCK 修改開始 ---
        if MOCK_MODE:
            logger.warning(f"⚠️ [MOCK MODE] Pretending to load model ID {model_id}...")

            # 我們放一個假字串或空字典進去，而不是真的模型物件
            self.models[slot] = "Mock_Model_Object"

            # 更新 Meta 資訊 (這才是 API 回傳給 Spring Boot 看的重點)
            self.meta[slot] = {
                "id": entry.id,
                "name": entry.name,
                "version": entry.version,
                "category": entry.category,
                "file_path": entry.file_path # 即使檔案不存在也沒關係
            }
            logger.info(f"[{slot.upper()}] Mock Model '{entry.name}' loaded.")
            return
        # --- MOCK 修改結束 ---

        if not os.path.exists(entry.file_path):
            logger.error(f"File missing on disk: {entry.file_path}")
            return

        try:
            logger.info(f"[{slot.upper()}] Loading pickle from: {entry.file_path}")
            with open(entry.file_path, "rb") as f:
                model_obj = pickle.load(f)
            
            # 更新記憶體
            self.models[slot] = model_obj
            self.meta[slot] = {
                "id": entry.id,
                "name": entry.name,
                "version": entry.version,
                "category": entry.category
            }
            logger.info(f"[{slot.upper()}] Model loaded successfully.")
        except Exception as e:
            logger.error(f"[{slot.upper()}] Failed to load pickle: {e}")

# 全域單例
MODEL_REGISTRY = ModelRegistry()
