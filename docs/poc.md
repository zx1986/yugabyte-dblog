### DBLog 演算法實作 POC 初始規格書 (Spec)

#### 1. 專案概述
*   **目標**：使用 Python 實作符合 DBLog (Watermark-Based CDC) 核心演算法的應用程式。
*   **上游 (Source)**：IBM DB2 (需模擬或啟用交易日誌擷取)。
*   **下游 (Sink)**：YugabyteDB (接收合併後的全量與增量資料)。
*   **核心機制**：在不鎖定 DB2 資料表的情況下，透過寫入水印 (Watermarks) 來無縫交織「全量分塊查詢 (Chunk Selects)」與「即時變更日誌 (CDC Logs)」，保證歷史順序不被破壞且資料最終一致。

#### 2. 系統先決條件與基礎設施設定
AI Agent 開發前需確保以下依賴條件：
*   **上游 DB2 設定**：
    *   必須具備擷取交易日誌的機制 (例如讀取 LSN, Log-Sequence-Number)，日誌事件需包含：`create`, `update`, `delete` 以及對應的欄位值。
    *   目標資料表**必須設定主鍵 (Primary Key)**，以利執行有效率的範圍掃描 (Range Scan) 來分塊。
    *   需要在 DB2 中建立一個獨立 Namespace 的**水印資料表 (Watermark Table)**，裡面只需一筆記錄，用於更新 UUID 以產生交易日誌。
*   **中介狀態儲存 (State Store)**：
    *   需要一個狀態儲存機制（正式環境建議使用 Zookeeper，POC 階段可使用簡單的 KV Store 或檔案）。用於記錄「最後完成的分塊位置」，以便應用程式中斷後可以從斷點恢復。
    *   若有多個 Agent 實體，需依賴此組件進行 Leader Election (Active-Passive 架構)。

#### 3. 核心模組設計
請實作以下四個 Python 核心模組：
1.  **日誌擷取器 (Log Consumer)**：持續接收 DB2 的日誌，不可長時間停頓。將接收到的日誌轉換為標準化格式，存入輸出緩衝區 (Output Buffer)。
2.  **分塊讀取器 (Chunk Selector)**：根據主鍵將 DB2 目標資料表切分為多個 Chunks（例如：`SELECT * FROM table WHERE pk > last_pk LIMIT chunk_size`）。
3.  **水印管理器 (Watermark Manager)**：負責產生 UUID，並對 DB2 的水印資料表發出 `UPDATE` 語句，藉此在 DB2 日誌流中刻劃出「低水印 (Low Watermark)」與「高水印 (High Watermark)」事件。
4.  **合併輸出模組 (Output Writer)**：負責將 Output Buffer 中的資料，按照順序（先寫入高水印前的日誌，再寫入過濾後的分塊資料，最後是高水印後的日誌）寫入下游的 YugabyteDB。

#### 4. 核心演算法流程 (對應 DBLog Algorithm 1)
這是 Python App 最核心的邏輯迴圈，請嚴格按照以下步驟實作：
1.  **暫停日誌處理**：短暫停止把新的日誌事件放進輸出緩衝區 (Pause log event processing)。
2.  **產生低水印**：產生一個新的 UUID，更新至 DB2 水印資料表 (Update watermark table set value = low_uuid)。
3.  **讀取分塊**：對 DB2 執行 `SELECT` 讀取下一個 Chunk，並將資料暫存在 Python 記憶體中。
4.  **產生高水印**：再產生一個 UUID，更新至 DB2 水印資料表 (Update watermark table set value = high_uuid)。
5.  **恢復日誌處理與觀測**：
    *   恢復處理 DB2 日誌。
    *   當在日誌流中讀到「低水印」事件時，將內部狀態設為 `in_window = True`。
6.  **剔除衝突資料 (Stale-row suppression)**：
    *   在 `in_window` 期間，若日誌流中出現了某些主鍵的變更事件 (CDC event)，檢查這些主鍵是否存在於記憶體中的 Chunk。
    *   若存在，**將該筆資料從記憶體 Chunk 中刪除** (因為日誌代表了最新狀態，不能被舊的 Select 結果覆蓋)。
7.  **合併輸出**：
    *   當在日誌流中讀到「高水印」事件時，代表視窗結束。
    *   將記憶體中剩餘（未被剔除）的 Chunk 資料，附加到 Output Buffer 中。
    *   恢復正常的日誌處理與轉發，並準備進入下一個 Chunk 的抓取迴圈。

#### 5. 邊界條件與除錯檢查 (Failure Modes)
開發時需實作以下檢查機制，確保資料最終一致性：
*   **CDC 遺漏檢查**：確保讀取日誌的區間沒有遺漏，否則舊的分塊資料可能會覆蓋新的真實變更。
*   **主鍵與範圍驗證**：確保所有的目標資料都在 Chunk 計畫涵蓋的範圍內 (Scope ownership)。
*   **防禦性重試 (Retry)**：如果程式中斷，下一次啟動必須讀取 State Store，從尚未確認完成的 Chunk 重新開始執行。

ref: https://arxiv.org/pdf/2010.12597v1
