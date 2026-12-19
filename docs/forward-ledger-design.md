# 前瞻預測帳本規格與小樣本實作｜2026-12-17

**狀態：** 規格草案與小樣本程式／測試完成；尚未接入每日盤前排程，也未用於正式選股、估值或復倉回測。這是[附案比較](tw-gravity-momentum-plan-review.md)建議優先吸收的部分，不能補證舊期間的歷史資料版本，也不能把事後結果回寫成當時已知。

## 目的與界線

帳本只保存**盤前已能產生**的判斷與同時點基準，事後結果另表追加。第一版刻意縮小範圍：

- 只記市場狀態、目標持股上限、觀察名單或排序分數等已能由現行規則／卡片輸出的內容；不新增估值、混合分數或動能移轉訊號。
- 固定規則與手動情境分開：固定規則 `mode=fixed`、`scenario_id=base`；手動情境 `mode=manual` 且不得使用 `base`。結算與摘要預設只讀固定規則，手動情境須明確指定。
- 每筆決策固定時區、資料截點、快照雜湊、規則與程式版本、基準及評價口徑。
- 2024–2025 保留期不因建立帳本而開啟；正式選股回測仍須先登記假設與規格。

## 只追加的兩個檔案

小樣本實作使用 `decisions.jsonl` 與 `outcomes.jsonl`，每行是一個帶雜湊鏈的 JSON 物件：

```json
{"payload": {...}, "previous_sha256": "...", "entry_sha256": "..."}
```

- 決策以 `prediction_id` 唯一；重複追加會拒絕。
- 結果以 `(prediction_id, subject, horizon_sessions)` 唯一；同一筆只能追加一次 terminal 結果。
- 讀取時重算整條鏈；本機內容被修改、插入或截斷會失敗。這是**防竄改證據**，不是可信時間戳：`recorded_at` 仍是本機自行填寫，若需更強證明須將每日檔案雜湊另存外部或公證。
- 未到期不寫成可變更的 `pending` 列，而是由「應有結果鍵減去已追加結果」推導；等交易日足夠後才追加 `settled` 或 `unavailable`。因此不需要覆寫舊列。
- 單一寫入者、單機小樣本；尚無多人並發或跨機同步機制。

## 決策紀錄（`decisions.jsonl`）

| 欄位 | 規則 |
| --- | --- |
| `prediction_id` | 唯一字串，建議含規則、情境與決策時間。 |
| `mode`、`scenario_id` | `fixed` 必為 `base`；`manual` 不可為 `base`。 |
| `rule_set`、`rule_version` | 產生此判斷的規則與版本，不可空白。 |
| `decision_at` | 含時區 ISO 時間，換算台北時間須早於 09:00。 |
| `data_cutoff` | 含時區，且不可晚於 `decision_at`；代表這次真正讀到的資料截止。 |
| `recorded_at` | 含時區，須在同一台北日、09:00 前且不早於 `decision_at`；拒絕盤後補寫成盤前紀錄。 |
| `market_snapshot_sha256`、`company_snapshot_sha256`、`code_sha256` | 64 位小寫十六進位雜湊；公司快照可為 `null`。 |
| `parameters` | JSON 物件，保存當時參數。 |
| `benchmark` | 至少含 `id`、`kind`、`description`；第一版一筆決策只登記一個主要基準。 |
| `horizons` | `5`、`20`、`60` 的遞增不重複子集。 |
| `predictions` | 非空陣列；每筆含 `subject`（`MARKET` 或四位普通股代號）、`metric`、`value`，可選 `score`、`rank`。同一決策的 `(subject, metric)` 不可重複。 |
| `evaluation` | 含 `entry_basis`、`return_basis`、`cost_model`；有成本模型時另需 `simulation_notional_twd`。 |

`entry_basis` 第一版支援：

- `decision_session_close`：決策日當盤收盤（現行 B1–B3 的延遲成交口徑）。
- `next_session_close`：下一台股交易日收盤，用於延後一日壓力測試。

`return_basis` 第一版支援 `price_only` 與 `total_return`。小樣本結算只使用呼叫端提供的序列；`total_return` 必須由外部提供已含息／公司行動調整的總報酬序列，不會把未還原收盤價自動當含息報酬。`cost_model` 可為 `null`（僅訊號追蹤）或 `costs.py` 登記的模型名稱。

## 結果紀錄（`outcomes.jsonl`）

只追加 terminal 狀態：

- `settled`：起訖交易日與標的／基準價格皆可用。
- `unavailable`：已到期限交易日但缺少收盤價（停牌、退出或資料缺漏）；不補零、不假設可成交，`reason` 必須說明。

欄位包含 `prediction_id`、`subject`、`horizon_sessions`、`status`、`settled_at`、`entry_basis`、`return_basis`、`cost_basis`、`start_session`、`end_session`、`signal_return`、`benchmark_return`、`excess_return`、`simulated_return`、`reason`、`price_snapshot_sha256`、`metadata`。

結算與一致性規則：

1. **交易日**：`sessions` 為遞增不重複的台股交易日；`as_of` 須含時區，且若包含當日交易日，台北時間須已過 13:30，否則拒絕使用當日收盤。
2. **期限**：起點為 `entry_basis` 指定的交易日，`horizon=5/20/60` 指起點後第 5／20／60 個交易日收盤，即 `start_index + horizon`。交易日不足時列為 `pending`，不追加結果列。
3. **訊號追蹤與基準**：`signal_return` 為標的起訖價格報酬；`MARKET` 主體以基準序列計算。`benchmark_return` 為同時點基準報酬，`excess_return = signal_return - benchmark_return`。三者都是訊號追蹤口徑，不含交易成本。
4. **模擬成交**：若決策登記 `cost_model`，股票主體另以該成本模型與 `simulation_notional_twd` 做整張、全數投入、無限成交額假設的買進持有模擬，記為 `simulated_return`；`metadata` 保存張數、買賣成本與假設。這不是開盤撮合、委託簿或流動性容量模擬，也不與訊號報酬混用。`MARKET` 主體不計算模擬成交。
5. **一致性**：追加結果時核對決策存在、主體與期限已登記、`entry_basis`／`return_basis`／`cost_basis` 與決策一致，且結果時間不早於決策紀錄時間；事後不得改口徑。
6. **隔離**：`settle_outcomes`、`pending_entries`、`summarize_ledger` 預設只處理 `fixed`；手動情境須另傳 `mode="manual"`。摘要分開列固定與手動，不混成同一績效。

## 小樣本實作與使用

程式在 `src/stock_research/forward_ledger.py`，目前提供：

- `append_decision`、`read_decisions`
- `append_outcome`、`read_outcomes`
- `settle_outcomes`：依決策、交易日、價格與基準序列追加到期結果
- `pending_entries`：列出尚未累積足夠交易日的期限
- `summarize_ledger`：依模式與情境計數

測試在 `tests/test_forward_ledger.py`，涵蓋盤前時點與時區、快照雜湊格式、固定／手動隔離、雜湊鏈竄改偵測、重複拒絕、5／20 日先 pending 後 settled、缺少價格列 `unavailable`、`next_session_close` 起點、口徑不可事後更改，以及 `as_of` 未收盤／未來交易日拒絕。

## 尚未包含與下一步

- 尚未接上每日盤前排程、正式 CLI 寫入入口或既有市場風險卡的實際輸出；目前以合成小樣本驗證契約。
- 尚未處理完整公司行動、股利發放日、還原／總報酬序列、停復牌與下市事件來源；`unavailable` 只標示缺價原因，不假設退出價格。
- 尚未支援多個同時點基準、Rank IC／ICIR 或因子貢獻診斷；這些要等有足夠前瞻樣本，且只是診斷，不是因果歸因。
- 尚未處理結果修訂版本；`unavailable` 在後續資料修正後若要重評，需另訂新版本規則，不可覆寫舊列。
- 待使用者確認是否把此契約接入每日盤前流程、要記錄哪些既有卡片欄位，以及是否同意下一步做成本口徑的正式比較登記；在此之前不啟動正式估值、選股回測或保留期。
