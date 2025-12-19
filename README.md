
---

# Edge AI Model Service (Dual-Pipeline / Hybrid Arch)

**專案版本**: v2.0.0
**技術堆疊**: Python 3.9+, FastAPI, SQLAlchemy (Async), PostgreSQL (asyncpg), SQLite (aiosqlite)

## 📖 專案簡介 (Introduction)

本微服務是冰水主機系統的核心推論引擎，負責管理與執行 AI 模型預測。系統採用 **雙軌並行 (Dual-Pipeline)** 架構，同時運作兩類模型：

1. **RT (Real-Time)**: 用於即時控制優化。
2. **PW (Performance Baseline)**: 用於基準性能預測。

### 核心特性

* **無狀態設計 (Stateless Logic)**: 透過資料庫 (PostgreSQL) 管理「目標狀態 (Desired State)」，服務本身不保存狀態。
* **熱重載 (Hot-Reload)**: 支援在不重啟服務的情況下，動態切換記憶體中的模型版本。
* **混合模式 (Hybrid Mode)**: 支援 **Production (真實 DB + 實體模型)** 與 **Simulation (記憶體 DB + 模擬模型)** 兩種運行模式，方便本機開發。

---

## 🏗️ 專案結構 (Project Structure)

```text
edge_ai_service/
├── app/
│   ├── main.py             # 程式入口 (生命週期管理, 假資料注入)
│   ├── database.py         # 資料庫連線 (自動切換 Postgres/SQLite)
│   ├── models.py           # ORM 資料表定義
│   ├── schemas.py          # API Pydantic 資料格式
│   ├── services/
│   │   └── registry.py     # [核心] 模型載入、快取與 Mock 邏輯
│   └── routers/
│       └── runtime.py      # API 路由 (給 Spring Boot 呼叫)
├── requirements.txt        # Python 依賴清單
├── .env                    # 環境變數 (不應推上 Git)
└── .gitignore              # Git 忽略清單

```

---

## 🚀 安裝與設定 (Installation)

### 1. 建立虛擬環境

建議使用獨立的 Python 虛擬環境以避免依賴衝突。

```bash
# 建立 venv
python -m venv venv

# 啟用 (Windows)
venv\Scripts\activate

# 啟用 (Mac/Linux)
source venv/bin/activate

```

### 2. 安裝套件

```bash
pip install -r requirements.txt

```

### 3. 設定環境變數

請在專案根目錄建立 `.env` 檔案：

```ini
# --- 資料庫設定 (Production 模式用) ---
DB_USER=postgres
DB_PASS=yourpassword
DB_HOST=localhost
DB_PORT=5432
DB_NAME=edge_db

# --- 開發模式開關 (預設皆為 false) ---
# TEST_MODE=true  -> 使用記憶體 SQLite，不連線 Postgres
# MOCK_MODE=true  -> 使用假模型物件，不讀取實體 .pkl 檔案

```

---

## 🛠️ 啟動模式 (Run Modes)

本服務支援兩種啟動方式，適用於不同場景。

### 模式 A：正式環境 (Production)

連接真實 PostgreSQL 資料庫，並讀取硬碟中的實體 `.pkl` 模型檔。

1. 確認 `.env` 中 `TEST_MODE` 與 `MOCK_MODE` 為 `false` (或註解掉)。
2. 啟動服務：
```bash
python -m app.main

```



### 模式 B：全模擬環境 (Simulation / Dry Run)

**適用場景**：沒有安裝資料庫、沒有模型檔案，只想測試 API 邏輯與前端介接。

1. 透過環境變數啟動：
* **Windows (CMD)**:
```cmd
set TEST_MODE=true && set MOCK_MODE=true && python -m app.main

```


* **Mac/Linux**:
```bash
TEST_MODE=true MOCK_MODE=true python -m app.main

```




2. 系統會自動：
* 使用 In-Memory SQLite。
* 自動塞入假的模型清單資料 (Seeding)。
* API 呼叫時回傳 Mock 成功訊息。



---

## 🔌 API 規格 (API Reference)

Swagger UI 文件位址：`http://localhost:8000/docs`

### 1. 取得模型庫存 (Inventory)

取得所有已下載完成 (`status='READY'`) 的模型，供前端顯示下拉選單。

* **GET** `/api/models/inventory`
* **Response**:
```json
{
  "rt_candidates": [
    { "id": 1, "name": "RT_v1", "version": "1.0", "category": "RT", "is_active": true },
    { "id": 2, "name": "RT_v2", "version": "2.0", "category": "RT", "is_active": false }
  ],
  "pw_candidates": [ ... ]
}

```



### 2. 查詢當前狀態 (Status)

確認記憶體中實際運作的模型版本。

* **GET** `/api/models/status`
* **Response**:
```json
{
  "service_status": "running",
  "active_slots": {
    "rt": { "id": 1, "name": "RT_v1", ... },
    "pw": { "id": 3, "name": "PW_Base", ... }
  }
}

```



### 3. 切換模型 (Switch Active Model)

更新資料庫指標並觸發熱重載。支援單獨切換 RT 或 PW。

* **POST** `/api/models/active`
* **Payload** (ID 為 `inventory` API 回傳的 `id`):
```json
{
  "rt_model_id": 2,   // 若不切換則傳 null
  "pw_model_id": null
}

```



---

## 👨‍💻 開發者指南 (Developer Guide)

### 如何修改資料庫結構？

1. 修改 `app/models.py` 中的 Class 定義。
2. **注意**：目前 `main.py` 在啟動時會執行 `Base.metadata.create_all`，這只會建立新表，不會修改舊表。
3. 若需修改現有欄位，請使用 Alembic 進行遷移，或手動修改資料庫。

### 如何新增新的模型類型？

1. 在 `app/services/registry.py` 的 `__init__` 中新增插槽 (例如 `self.models['ch'] = None`)。
2. 在 `app/schemas.py` 更新 Response 物件。
3. 在 `app/routers/runtime.py` 處理新的類型邏輯。

