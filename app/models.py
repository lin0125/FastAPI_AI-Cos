from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.sql import func
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class LocalModelLibrary(Base):
    """
    模型倉庫表：儲存所有從雲端同步下來的模型資訊
    """
    __tablename__ = "local_model_library"
    
    id = Column(Integer, primary_key=True, index=True)
    cloud_model_id = Column(Integer, nullable=False)  # 雲端 ID
    name = Column(String(100))
    version = Column(String(50))
    category = Column(String(10), nullable=False)     # 'RT' 或 'PW'
    file_path = Column(String(255), nullable=False)   # 檔案路徑
    download_status = Column(String(20), default="READY") 
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class LocalInferenceState(Base):
    """
    狀態表 (Singleton)：紀錄目前系統「想要」執行哪個模型
    """
    __tablename__ = "local_inference_state"

    id = Column(Integer, primary_key=True) # 固定為 1
    
    # 雙軌並行：RT 與 PW 各自有獨立的指標
    selected_rt_model_id = Column(Integer, nullable=True)
    selected_pw_model_id = Column(Integer, nullable=True)
    
    last_updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())