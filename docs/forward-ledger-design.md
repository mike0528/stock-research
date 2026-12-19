# 前瞻預測帳本規格與小樣本實作｜2026-12-17

**狀態：** 規格草案與小樣本程式／測試完成；2026-12-19 已接入 D1 `stock-research daily` 的每日盤前固定規則寫入（見下方「每日固定規則接入」），但尚未接本機排程、尚未提供 5／20／60 日結算 CLI 與失敗通知，也未用於正式選股、估值或復倉回測。這是[附案比較](tw-gravity-momentum-plan-review.md)建議優先吸收的部分，不能補證舊期間的歷史資料版本，也不能把事後結果回寫成當時已知。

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

## 每日固定規則接入（D1，2026-12-19）

`stock-research daily` 會在**決策日當天 08:30（含）至 09:00（不含）台北時間**且市場／觀察股截止、費半新鮮度等檢查全部通過時，追加一筆固定規則決策：

- `prediction_id = daily-fixed-base-<YYYY-MM-DD>`；`mode=fixed`、`scenario_id=base`、`rule_set=market-risk-v1`、`rule_version=2026-12-19`。
- `decision_at` 為決策日 08:30+08；`data_cutoff` 取台股前一交易日 13:30（台北）與費半可用時點（紐約 16:00 換算）的較晚者，且不得晚於 `decision_at`；`recorded_at` 是實際寫入當下時鐘，須與決策日同一台北日、不早於 08:30、早於 09:00。
- `predictions`：`MARKET`／`market_state_and_target` 記市場狀態、目標部位、本地與費半對照狀態；每檔觀察股記 `observation=保留觀察`。
- `benchmark`：`0050_buy_hold`（`market_proxy`，同期買進持有、價格報酬未計成本）；`horizons=[5,20,60]`；`evaluation` 為 `entry_basis=decision_session_close`、`return_basis=price_only`、`cost_model=null`（僅訊號追蹤）。
- `parameters` 記決策時點、時區、回看日數、觀察股、費半來源 `FinMind USStockPrice ^SOX`、證據檔雜湊、擷取時間與市場資料截止日。
- 同一 `prediction_id` 已存在時不重複寫入、不覆寫；檢查未通過、早於 08:30 或非決策日執行只產生頁面並記錄未寫入原因。決策日早於今天或同日 09:00 後直接拒絕，不補寫成盤前紀錄。
- 尚未接入排程、通知與 5／20／60 日結算；`outcomes.jsonl` 仍由後續結算流程另行追加。真實預覽與 QA 見[每日盤前運行 QA](daily-qa-20261219.md)。

## 尚未包含與下一步

- 尚未接上本機排程與失敗通知；目前由使用者手動執行 `stock-research daily`。
- 尚未提供每日 5／20／60 日結算 CLI、pending 摘要或把實際收盤序列接回 `outcomes.jsonl`。
- 尚未處理完整公司行動、股利發放日、還原／總報酬序列、停復牌與下市事件來源；`unavailable` 只標示缺價原因，不假設退出價格。
- 尚未支援多個同時點基準、Rank IC／ICIR 或因子貢獻診斷；這些要等有足夠前瞻樣本，且只是診斷，不是因果歸因。
- 尚未處理結果修訂版本；`unavailable` 在後續資料修正後若要重評，需另訂新版本規則，不可覆寫舊列。
- 待使用者確認是否接入本機排程、通知方式與每日結算；在此之前不啟動正式估值、選股回測或保留期。
