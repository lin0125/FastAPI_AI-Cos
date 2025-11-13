from __future__ import annotations

import os
import glob
import pickle
import logging
import configparser
from typing import List, Dict, Optional, Tuple

import numpy as np
from fastapi import FastAPI, HTTPException, Depends, Header, Security
from fastapi.security.api_key import APIKeyHeader
from pydantic import BaseModel, Field

# ============================
# 日誌設定
# ============================

logger = logging.getLogger("model_service")
logger.setLevel(logging.INFO)
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s"))
logger.addHandler(_handler)

# ============================
# 設定讀取：config.ini + 環境變數
# ============================

CONFIG_PATH = os.environ.get("MODEL_SERVICE_CONFIG", "config.ini")
config = configparser.ConfigParser()
if os.path.exists(CONFIG_PATH):
    config.read(CONFIG_PATH)
    logger.info(f"Loaded config from {CONFIG_PATH}")
else:
    logger.warning(f"Config file {CONFIG_PATH} not found, using defaults.")


def cfg(section: str, key: str, default: Optional[str] = None) -> Optional[str]:
    try:
        return config.get(section, key)
    except Exception:
        return default


BASE_DIR = cfg("model", "base_dir", ".")
ACTIVE_FILE_REL = cfg("model", "active_file", "ACTIVE.txt")
ACTIVE_FILE_PATH = os.path.join(BASE_DIR, ACTIVE_FILE_REL)

RT_MODEL_SUBDIR = cfg("rt_model", "dir", "rt_model")
PW_MODEL_SUBDIR = cfg("pw_model", "dir", "pw_model")

RT_MODEL_DIR = os.path.join(BASE_DIR, RT_MODEL_SUBDIR)
PW_MODEL_DIR = os.path.join(BASE_DIR, PW_MODEL_SUBDIR)

ALLOWED_EXTS = (".pkl", ".pickle")

# Token：預測 API 與 Admin API
AUTH_TOKEN = os.environ.get("MODEL_SERVICE_TOKEN") or cfg("auth", "token", None)
ADMIN_TOKEN = os.environ.get("MODEL_ADMIN_TOKEN") or cfg("auth", "admin_token", None)

# ============================
# ACTIVE.txt 解析與寫入
# 格式(每行)：kind,subdir,filename
# 例如：
# rt,rt_model,rt_v2.pkl
# pw,pw_model,pw_v1.pkl
# ============================

def parse_active_file(path: str) -> Dict[str, Tuple[str, str]]:
    """
    回傳 mapping:
      kind -> (subdir, filename)
    kind 通常是 "rt" / "pw"
    """
    mapping: Dict[str, Tuple[str, str]] = {}
    if not os.path.exists(path):
        logger.warning(f"ACTIVE file not found: {path}")
        return mapping

    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split(",")]
                if len(parts) < 3:
                    logger.warning(f"Invalid ACTIVE line (ignored): {line}")
                    continue
                kind, subdir, fname = parts[0].lower(), parts[1], parts[2]
                mapping[kind] = (subdir, fname)
    except Exception as e:
        logger.error(f"Failed to parse ACTIVE file {path}: {e}")

    return mapping


def write_active_mapping(path: str, mapping: Dict[str, Tuple[str, str]]):
    """
    將 mapping 寫回 ACTIVE.txt。
    mapping: kind -> (subdir, filename)
    寫入格式：
      kind,subdir,filename
    """
    lines: List[str] = []
    for kind, (subdir, fname) in mapping.items():
        lines.append(f"{kind},{subdir},{fname}")

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    logger.info(f"[ADMIN] ACTIVE file updated: {path}")
    logger.info(f"[ADMIN] ACTIVE content: {lines}")


def resolve_model_path(kind: str) -> str:
    """
    一個 ACTIVE 控制兩個模型：
    1. 讀 ACTIVE.txt → 找 kind 對應的 (subdir, filename)
    2. 若沒有，fallback:
       - 用預設資料夾 (rt_model / pw_model)
       - 在資料夾找所有允許的副檔名 → 選檔名排序最後一個
    """
    kind = kind.lower()
    active = parse_active_file(ACTIVE_FILE_PATH)

    base_dir = BASE_DIR

    if kind in active:
        subdir, fname = active[kind]
        model_dir = os.path.join(base_dir, subdir)
        fullpath = os.path.join(model_dir, fname)
        if os.path.exists(fullpath):
            logger.info(f"Using ACTIVE mapping for {kind}: {fullpath}")
            return fullpath
        else:
            logger.warning(
                f"ACTIVE mapping for {kind} points to missing file: {fullpath}, fallback to latest in dir."
            )
            # 若 ACTIVE 指到不存在，就 fallback

    # fallback：依 kind 選預設資料夾
    if kind == "rt":
        model_dir = RT_MODEL_DIR
    elif kind == "pw":
        model_dir = PW_MODEL_DIR
    else:
        raise ValueError(f"Unknown model kind: {kind}")

    if not os.path.isdir(model_dir):
        raise FileNotFoundError(f"Model dir not found: {model_dir}")

    candidates: List[str] = []
    for ext in ALLOWED_EXTS:
        pattern = os.path.join(model_dir, f"*{ext}")
        candidates.extend(glob.glob(pattern))

    if not candidates:
        raise FileNotFoundError(
            f"No model files with extensions {ALLOWED_EXTS} found in {model_dir}"
        )

    candidates.sort()
    latest = candidates[-1]
    logger.info(f"No ACTIVE mapping for {kind}, using latest in dir: {latest}")
    return latest


def list_models_for_dir(subdir: str) -> List[str]:
    """
    列出某個子資料夾下所有模型檔名（不含路徑）
    """
    model_dir = os.path.join(BASE_DIR, subdir)
    if not os.path.isdir(model_dir):
        return []
    result: List[str] = []
    for ext in ALLOWED_EXTS:
        result.extend([
            os.path.basename(p)
            for p in glob.glob(os.path.join(model_dir, f"*{ext}"))
        ])
    result.sort()
    return result

# ============================
# 模型載入與快取
# ============================

RT_MODEL = None
PW_MODEL = None
RT_MODEL_PATH: Optional[str] = None
PW_MODEL_PATH: Optional[str] = None


def load_model(kind: str):
    path = resolve_model_path(kind)
    logger.info(f"Loading {kind} model from: {path}")
    with open(path, "rb") as f:
        model = pickle.load(f)
    return model, path


def bootstrap_models():
    global RT_MODEL, PW_MODEL, RT_MODEL_PATH, PW_MODEL_PATH
    RT_MODEL, RT_MODEL_PATH = load_model("rt")
    PW_MODEL, PW_MODEL_PATH = load_model("pw")
    logger.info(f"RT model loaded: {RT_MODEL_PATH}")
    logger.info(f"PW model loaded: {PW_MODEL_PATH}")


# ============================
# 認證：一般 vs Admin
# ============================

def verify_token(x_api_token: str = Header(default=None)):
    """
    一般預測 API 的簡單 header token 驗證。
    若未設定 AUTH_TOKEN，則認為不啟用驗證。
    """
    if not AUTH_TOKEN:
        return
    if not x_api_token or x_api_token != AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing API token")


api_key_header = APIKeyHeader(name="X-Admin-Token", auto_error=False)

def verify_admin(api_key: str = Security(api_key_header)):
    """
    Admin API 的驗證：
    必須設定 ADMIN_TOKEN，且 header X-Admin-Token 必須相符。
    """
    if not ADMIN_TOKEN:
        raise HTTPException(status_code=500, detail="Admin token not configured!")
    if not api_key or api_key != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Admin privilege required.")
    return True


# ============================
# FastAPI App 初始化
# ============================

app = FastAPI(
    title="Standalone Chiller Model Service (ACTIVE x1)",
    version="1.0.0",
    description=(
        "一個 ACTIVE.txt 控制 RT/PW 兩顆模型的推論服務。\n"
        "ACTIVE 格式：kind,subdir,filename ；例如：rt,rt_model,rt_v2.pkl"
    ),
)

@app.on_event("startup")
def on_startup():
    bootstrap_models()


# ============================
# Pydantic 資料模型
# ============================

class PredictRequest(BaseModel):
    features: List[List[float]] = Field(
        ..., description="每一筆樣本的 feature vector（數值陣列）"
    )


class PredictResponse(BaseModel):
    predictions: List[float]


class SetActiveModelRequest(BaseModel):
    kind: str = Field(..., description="'rt' 或 'pw'")
    filename: str = Field(..., description="要設為 ACTIVE 的模型檔名（例如 rt_v3.pkl）")
    subdir: Optional[str] = Field(
        None,
        description="可選：模型所在子資料夾；未給時會沿用舊的設定或預設 rt_model/pw_model"
    )


class ListModelsResponse(BaseModel):
    kind: str
    dir: str
    active: Optional[str]
    models: List[str]


# ============================
# 工具：實際呼叫模型
# ============================

def run_model(model, features: List[List[float]]) -> List[float]:
    if model is None:
        raise RuntimeError("Model not loaded")

    arr = np.asarray(features, dtype=float)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)

    try:
        y = model.predict(arr)
    except Exception as e:
        raise RuntimeError(f"Model predict failed: {e}")

    y = np.asarray(y).ravel()
    return [float(v) for v in y]


# ============================
# 一般 API
# ============================

@app.get("/health")
def health():
    return {
        "status": "ok",
        "rt_model_path": RT_MODEL_PATH,
        "pw_model_path": PW_MODEL_PATH,
        "active_file": ACTIVE_FILE_PATH,
    }


@app.post("/predict/rt", response_model=PredictResponse, dependencies=[Depends(verify_token)])
def predict_rt(body: PredictRequest):
    try:
        preds = run_model(RT_MODEL, body.features)
        return PredictResponse(predictions=preds)
    except Exception as e:
        logger.error(f"RT prediction error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/predict/pw", response_model=PredictResponse, dependencies=[Depends(verify_token)])
def predict_pw(body: PredictRequest):
    try:
        preds = run_model(PW_MODEL, body.features)
        return PredictResponse(predictions=preds)
    except Exception as e:
        logger.error(f"PW prediction error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================
# Admin API：list / set / reload
# ============================

@app.get("/admin/list-models", response_model=List[ListModelsResponse], dependencies=[Depends(verify_admin)])
def admin_list_models():
    """
    列出 RT/PW 兩個 kind 的：
    - 目錄(dir)
    - ACTIVE 模型檔名(active)
    - 底下所有模型檔(models)
    """
    active_map = parse_active_file(ACTIVE_FILE_PATH)

    result: List[ListModelsResponse] = []

    for kind, default_subdir in [("rt", RT_MODEL_SUBDIR), ("pw", PW_MODEL_SUBDIR)]:
        # ACTIVE 中有就用 ACTIVE 設定的資料夾，沒有就用預設
        if kind in active_map:
            subdir, active_fname = active_map[kind]
        else:
            subdir, active_fname = default_subdir, None

        models = list_models_for_dir(subdir)
        result.append(
            ListModelsResponse(
                kind=kind,
                dir=subdir,
                active=active_fname,
                models=models,
            )
        )

    return result


@app.post("/admin/set-active-model", dependencies=[Depends(verify_admin)])
def admin_set_active_model(req: SetActiveModelRequest):
    """
    設定某個 kind('rt'/'pw') 要使用哪個模型檔：
    - 檢查該檔是否存在於指定 subdir
    - 更新 ACTIVE.txt 中對應 kind 的 mapping
    - 重新載入模型
    """
    kind = req.kind.lower()
    if kind not in ("rt", "pw"):
        raise HTTPException(status_code=400, detail="kind 必須為 'rt' 或 'pw'")

    # 先讀舊 ACTIVE
    mapping = parse_active_file(ACTIVE_FILE_PATH)

    # 沒有舊 mapping 就用預設 subdir
    if kind in mapping:
        old_subdir, _ = mapping[kind]
        subdir = req.subdir or old_subdir
    else:
        subdir = req.subdir or (RT_MODEL_SUBDIR if kind == "rt" else PW_MODEL_SUBDIR)

    # 檢查檔案存在
    model_dir = os.path.join(BASE_DIR, subdir)
    fullpath = os.path.join(model_dir, req.filename)
    if not os.path.exists(fullpath):
        raise HTTPException(status_code=404, detail=f"Model file not found: {fullpath}")

    # 更新 mapping 並寫回 ACTIVE.txt
    mapping[kind] = (subdir, req.filename)
    write_active_mapping(ACTIVE_FILE_PATH, mapping)

    # 重新載入模型
    bootstrap_models()

    return {
        "status": "success",
        "kind": kind,
        "dir": subdir,
        "filename": req.filename,
        "active_file": ACTIVE_FILE_PATH,
        "rt_model_path": RT_MODEL_PATH,
        "pw_model_path": PW_MODEL_PATH,
    }


@app.post("/admin/reload-models", dependencies=[Depends(verify_admin)])
def admin_reload_models():
    """
    重新讀取 ACTIVE.txt，並 reload RT/PW 模型。
    """
    bootstrap_models()
    return {
        "status": "success",
        "rt_model_path": RT_MODEL_PATH,
        "pw_model_path": PW_MODEL_PATH,
        "active_file": ACTIVE_FILE_PATH,
    }


# ============================
# 本機測試入口
# ============================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "model_service:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
