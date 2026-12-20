# 台股趨勢預判與選股研究

程式可以建立可重播的資料快照、比較大盤避險策略，並在市場風險卡附上個股觀察名單；進入修復期時，另外顯示該次風險事件以來的價格修復。展示版提供單一入口，從既有快照產生可切換日期與觀察股的簡單頁面；D1 每日盤前運行可用新擷取的盤前資料產生當日快照與頁面，並在決策日 08:30–09:00（台北）且檢查通過時寫入前瞻帳本。第一輪選股的標的池限有足夠流動性的上市非金融普通股。市場策略以 0050 作為可交易的大盤代理；個股卡是指定股票的觀察工具，尚未評估整體選股或復倉績效。完整設計見[研究企劃](../../plans/stock-research.md)。

> **第一次使用請先讀[使用手冊](docs/user-guide.md)**：用白話說明這個系統在做什麼、怎麼打開展示版、怎麼看數字、怎麼取得資料與怎麼做研究，不需要懂股票或程式。

**儲存庫資料範圍：** 版控只追蹤可重播的精簡快照（`data/market-2011-2023`、`data/companies-2022`、`data/companies-6251-2022-case`、`data/companies-conversion-2022-case`、`data/pit-cases-20261208`）、`config/watchlist.csv`、`examples/` 的範例輸入與 `reports/` 的已完成報告；其餘大型原始資料、快取與暫存輸出（如面板個股快照 `data/companies-panel-expanded-2022`、`examples/.twse-raw-cache`）不進版控，可用下方指令重建。展示版頁面可直接開啟 [`reports/display-2022-trial/index.html`](reports/display-2022-trial/index.html)。

## 專案文件

[使用手冊](docs/user-guide.md) · [產品需求與驗收](docs/PRD.md) · [技術架構與審查](docs/architecture.md) · [可行性評估與開發計畫](docs/development-plan.md) · [展示版 QA](docs/display-qa-20261219.md) · [台股觀察室 R0–R1.1 QA](docs/observatory-qa-20261220.md) · [每日盤前運行 QA](docs/daily-qa-20261219.md) · [前瞻帳本規格](docs/forward-ledger-design.md) · [成本與帳本 QA](docs/cost-model-qa-20261217.md) · [專案規則](AGENTS.md) · [接手記憶](MEMORY.md)

## 執行

在 `projects/stock-research/` 執行：

```sh
uv sync
uv run pytest
uv run stock-research sync --start 2011-01-01 --end 2023-12-31 \
  --audit-month 2020-03 --audit-month 2022-10 --output data/market-2011-2023
uv run stock-research backtest --snapshot data/market-2011-2023 \
  --start 2019-01-01 --end 2023-12-31 --output reports/market-2019-2023
uv run stock-research card --snapshot data/market-2011-2023 --date 2022-10-12
```

`--audit-month` 可重複指定，依證交所月資料核對各日期的加權 OHLC、加權報酬指數與 0050 日行情。`sync` 和 `backtest` 要求新的輸出目錄，避免覆蓋舊結果。快照下的 `manifest.json` 記錄資料來源、覆蓋範圍、抓取時間與檔案雜湊。回測輸出 `summary.md`、`daily.csv` 和 `run.json`；CSV 內有決策狀態、目標與實際部位、交易成本和每日淨值。`--delay 1` 可另跑延後一個台股交易日執行的情境。

## 展示版試用（D0，既有快照）

依 2026-12-19 核准的交付順序，先用既有快照交付單一入口與簡單頁面；不改交易規則、不新增估值或排名，也不代表每日自動更新。展示版用標準庫產生自包含 HTML，不需額外服務或前端相依：

```sh
uv run --locked --offline stock-research display \
  --snapshot data/market-2011-2023 \
  --companies data/companies-2022 \
  --evidence examples/company-evidence-2022.csv \
  --date 2022-10-12 --date 2022-11-16 \
  --output reports/display-2022-trial
open reports/display-2022-trial/index.html
```

- 頁面可切換日期與觀察股，顯示市場狀態、股票目標部位上限、股價／流動性壓力、營運／財務因子、證據來源與公告日、台股／費半資料截止時間，以及修復期的價格修復觀察。即使目標部位為 0%，仍保留觀察名單與個股風險；未知、證據逾期與資料不足照實顯示。
- 固定試用 2022-10-12（最高風險、0% 目標、保留 1216／2330）與 2022-11-16（修復、50% 目標、價格修復觀察）。頁面會列快照覆蓋、來源 URL／擷取時間／SHA-256、程式雜湊與展示版限制；詳細結果與檢查見[展示版 QA](docs/display-qa-20261219.md)。
- 輸出目錄含 `index.html`、`display.json` 與 `manifest.json`，採不可覆寫發布；重跑請指定新目錄。`--companies` 可省略（只顯示市場卡），`--stock` 可指定觀察股子集；`--evidence` 須搭配 `--companies`。
- 這是既有歷史快照的重播，不是 2022 年盤前即時封存，也不含每日更新、排程、前瞻帳本寫入或策略驗收；2024–2025 保留期未開啟。

## 台股觀察室（R1.1 五分頁唯讀互動版）

`observe` 把既有展示包變成可直接離線開啟的互動頁，操作方式對齊 AntiGravity V2：左側「控制中心」（決策日期、實驗資金試算、自選股設定、說明與資料）＋上方快速檢視個股＋五個分頁（市場體制與總經脈動／產業動能移轉場／雙層選股與建議配置／個股深度透視 (X-Ray)／歷史推估與即時印證中心）。它只讀既有快照與觀察清單 CSV，不連網、不重算交易規則、不寫入前瞻帳本或私人帳戶，也不需要新增套件。

```sh
uv run --locked --offline stock-research observe \
  --snapshot data/market-2011-2023 \
  --companies data/companies-panel-expanded-2022 \
  --evidence examples/company-evidence-2022.csv \
  --watchlist config/watchlist.csv \
  --date 2022-10-12 --date 2022-11-16 \
  --output reports/observatory-2022-trial-v1.1
open reports/observatory-2022-trial-v1.1/index.html
```

- 產物含 `index.html`、`observatory.json` 與 `manifest.json`，沿用不可覆寫發布；重跑請指定新目錄。實際試用版：[`reports/observatory-2022-trial-v1.1/index.html`](reports/observatory-2022-trial-v1.1/index.html)；R1 初版保留在 `reports/observatory-2022-trial/`。
- 觀察池由 `config/watchlist.csv` 提供（59 檔；欄位 `code,name,group,segment,my_watchlist`，預設自選 10 檔）。`--watchlist` 須搭配 `--companies`；CSV 即觀察範圍，股票須在個股快照內。頁面第 3 分頁可用 ☆ 切換自選（存瀏覽器 localStorage）、匯出 CSV 或恢復預設；永久修改編輯 CSV 後重跑即可。
- 固定案例同 D0：2022-10-12 最高風險／0%、1216 低／2330 中；2022-11-16 修復／50%、1216 低／2330 高，並在 2330 圖上標出 2022-09-27 風險事件起日。
- 新增衍生資料：大盤收盤與 MA20／MA60（`market_series`）、個股 20／60 日報酬與站上 MA20／MA60（`metrics`）、產業中位數報酬與站上 MA20 比例（`industry`）；皆只用截止日前已裁切收盤序列，不足回空值。
- 圖表只畫到決策日前一交易日（含）以前的收盤與成交金額；因快照沒有完整開高低與成交股數，仍是**收盤折線圖＋均線＋成交金額柱狀圖，不是 K 線圖**。K 線、布林、RSI／MACD、月營收年增率、公允價值帶與六格總經欄位明確標「尚未接入」，不填估計值；第 2 分頁不是 AntiGravity 動能分數；實驗室只做「資金 × 市場上限」算術，個股配置與張數尚未放行。
- 說明詞庫集中於 `src/stock_research/help_content.py`（28 則名詞卡、6 則頁面說明、4 步導覽、4 個外部來源）；第 1 分頁大盤圖、第 2 分頁產業與第 3 分頁實驗室試算屬 R1.1。私人帳戶與回饋送出屬 R2。
- 實作、R0 盤點、角色／資料界線、171 項測試、80 項 Chrome headless 互動檢查與已知缺口見[台股觀察室 R0–R1.1 QA](docs/observatory-qa-20261220.md)。仍非即時行情、非選股排名、非估值、非交易建議；2024–2025 保留期未開啟。

## 每日盤前運行（D1 最小切片，尚未排程）

`daily` 用 FinMind 擷取決策日盤前的新資料（台股、報酬指數、0050、費半 `^SOX` 與觀察股），檢查休市日、截止、缺漏、重複與費半新鮮度，建立新的不可覆寫快照，沿用既有規則產生每日頁面；只有決策日當天 08:30–09:00（台北）且全部檢查通過時，才追加一筆固定規則前瞻帳本決策。尚未接本機排程、失敗通知與 5／20／60 日結算。

```sh
uv run --locked --offline stock-research daily \
  --date 2026-12-21 \
  --evidence examples/company-evidence-2022.csv \
  --output reports/daily-2026-12-21-preview
open reports/daily-2026-12-21-preview/index.html
```

- 快照預設寫到 `data/daily/<決策日>-<執行時間>-market` 與 `-companies`，帳本預設在 `data/forward-ledger/decisions.jsonl`；`--stock` 可換觀察股（預設 1216、2330），`--snapshot-root`／`--ledger-dir` 可改位置。這些本機資料與 `reports/*` 預設不進版控。
- 若 FinMind 免費層限流（HTTP 402），可在專案根目錄 `.env` 放 `FINMIND_TOKEN=...`（已 gitignore）；token 只附加在實際請求 URL，不寫入快照、帳本、頁面或錯誤訊息。未設定時行為不變。
- 頁面除市場風險卡與個股觀察卡外，另列決策日、本次執行時間、資料截止、台股／0050／費半／觀察股截止、檢查結果與前瞻帳本狀態。失敗或過期不沿用舊值：行情截止落後、含決策日資料、重複日期或下載失敗直接拒絕；費半超過 7 天列警告、市場狀態「資料不足」且不寫帳本。
- **時間限制**：決策日早於今天、當日 09:00 後或非交易日直接拒絕；08:30 前或非決策日執行只產生預覽頁，不寫帳本。2026-12-19（六）實跑 2026-12-21 決策日得到最高風險、目標 0%、資料截止 2026-12-19 05:00（台北，費半 12-18 收盤），檢查通過但帳本狀態為未寫入（僅預覽）；真正首次寫入須等 2026-12-21 08:30–09:00 執行。細節、來源差異與已知限制見[每日盤前運行 QA](docs/daily-qa-20261219.md)。
- 這是 D1 最小切片：每日運行通過不等於策略有效；不新增估值、混合排名或復倉訊號，也不開啟 2024–2025 保留期。

## 實驗 01：台股價格基準與費半增益

以下為第一輪執行前固定的參數，尚未最佳化：

- **時間與資料窗**：2011 起用於指標暖機；2012–2018 是基準檢查範圍，2019–2023 是第一輪驗證區間。2024–2025 不列入此輪判讀；之後可另做封存測試。台股交易日 08:30 台灣時間決策。台股訊號用上一交易日收盤，費半歷史收盤保守地按紐約時間 16:00 才可使用（遇提早收盤也沿用這個較晚的時點）。資料商未提供各筆初次傳送的時分與歷史更正版本，這是研究時間代理。08:30 後的數據只能作為事後結果。
- **只看台股**：加權指數距近 60 個收盤高點跌幅達 12% 為最高壓力；跌幅達 6% 且低於 60 日均線為升溫。
- **加入費半**：沿用前項；當費半近五個美股交易日跌幅達 7%，且台股已距 60 日高點跌至少 4%，把當日壓力提高一級。費半最新資料距決策超過七天視為不可用。另保留「費半距近 252 日高點跌 30% 且台股在 240 日均線下」為 Google 規則的固定對照。
- **狀態與部位**：常態 100%、升溫 50%、最高風險 0%、修復 50%。最高風險連續三個交易日原始壓力回到常態才進修復，修復後再連續三日常態才恢復滿倉。做一個同樣訊號、最高風險留 25% 的對照。資料不足不生成新的目標。
- **結果定義**：預警標籤是未來 20 個台股交易日（含決策日）中，最低加權報酬指數收盤是否比前一交易日收盤低至少 8%；觀察窗超過回測終日的標籤不計。每日標籤會重疊，因此不能把命中日數當成獨立事件。隔夜傳導另以加權價格指數的前收至開盤及開盤至收盤檢查，投資效果用 0050 成交模擬衡量。
- **成交**：模擬資金 NT$1,000 萬，依盤前參考價決定委託張數、以開盤價評估成交及資金可負擔張數。一般盤前參考價採前收，除息與分割日採事件的參考價。單日成交上限為前 20 筆有成交日的成交金額中位數之 1%。手續費單邊 14.25 bp，最低 NT$20；賣出 ETF 稅 10 bp；滑價單邊 10 bp，均為實驗成本假設。缺開盤資料、整日單一價或接近不利方向的開盤漲跌幅限制時暫不成交。日線無法判定開盤委託簿與排隊次序，這些是保守情境假設，不是逐筆成交重播。
- **公司行動**：使用未還原價格成交。持有部位在除息日先記應收款，發放日後的下一交易日轉可用現金；分割調整持股數。期末按收盤、市值及應收款計算，未強制清算。未計個人股利所得稅、閒置現金利息。

資料來源：[FinMind](https://finmind.github.io/)（加權價格／報酬指數、0050 原始價與公司行動）、[Nasdaq SOX](https://www.nasdaq.com/market-activity/index/sox/historical)（美國收盤）、[臺灣證券交易所](https://www.twse.com.tw/)（抽樣核對）。行情歷史不等於歷史資料發布快照；資料版號與覆蓋缺口須和報告一起閱讀。

## 實驗 02：個股風險因子與修復觀察

沿用上方市場快照；以台積電（2330）和統一（1216）示範兩種不同營運曝險：

```sh
uv run stock-research sync-companies --snapshot data/market-2011-2023 \
  --stock 2330 --stock 1216 --start 2022-04-01 --end 2022-12-31 \
  --output data/companies-2022
uv run stock-research card --snapshot data/market-2011-2023 \
  --companies data/companies-2022 --evidence examples/company-evidence-2022.csv \
  --date 2022-10-12
uv run stock-research card --snapshot data/market-2011-2023 \
  --companies data/companies-2022 --evidence examples/company-evidence-2022.csv \
  --date 2022-11-16
```

- `sync-companies` 依市場快照的台股交易日曆建 Parquet，保留原始回應、個股行情覆蓋及來源雜湊。列出的四位代號是研究觀察股，尚無自動驗證歷史產業與選股資格。平常以原始前收計算日變動；遇除權息或分割用當時參考價，減資、複合事件或無法核對的前收留空。此為價格研究口徑，未模擬個股委託或股利再投入。
- **股價與流動性**：用盤前已知的最近 60 個台股交易日估計台股與費半的兩因子敏感度，至少要有 40 筆配對。費半採相鄰台股盤前決策間新增的美股收盤資訊；缺資料不作零報酬。固定試算台股 −3%、費半 −5%：試算跌幅達 5% 為高、達 2% 為中，其餘為低；若近 5 日成交額中位數低於再前 20 日中位數的 60%，再往上調一級。樣本不足、兩指數過度共線或近期成交資料不齊時列未知。門檻為研究示例，尚未驗證價格分級的預測力。
- **營運衝擊與財務承受力**：`--evidence` 可選，採人工覆核 CSV；欄位及範例見 `examples/company-evidence-2022.csv`。等級按因子各自顯示。只知道公告日的文件保守在次日才可用；營運與財務證據分別超過 365、180 天就列逾期。統一 2022 年第二季報的上傳日依[證交所申報紀錄](https://doc.twse.com.tw/server-java/t57sb01?step=1&co_id=1216&year=111&seamon=2&mtype=A)，財報網址則提供公司公開的 PDF。只有市場價量時，公司基本面顯示未知。
- **修復觀察**：市場模型進入「修復」才加表，從最近一段最高風險前收算到決策日前收，列累計表現、最低點相對起點、從低點反彈與同期相對台股。個股資料斷缺不補值。此表為價格觀察，未產出估值價帶、個股買進或復倉排名。

## 實驗 03：基本面可得時點與流動性標的池

- `src/stock_research/point_in_time.py` 提供 DuckDB `fundamental_facts` 表、追加寫入／讀取及 `facts_as_of`。`period_end` 是數字所屬期間，不是發布日；只有帶時區、可追溯來源的 `available_at` 能進入指定決策時點，時間未知的紀錄一律排除。另保存 `captured_at` 作為取得證據，不與發布時間混用；修正版本按「資料集 × 欄位 × 期間」分開保留，避免月營收累計和財報累計互相覆蓋。已接具名案例 CLI，尚無 MOPS 自動匯入。
- `src/stock_research/universe.py` 提供標的池篩選原型：用決策日前的市場交易日、上市／普通股／產業分類版本及成交額篩選；金融股排除，缺任一回看日成交額或分類時點不明時不納入。成交額中位數門檻、回看長度及有成交日比例均須明確傳入，尚未替使用者定值。
- `examples/pit-availability-2022.csv` 記錄統一 2022 年第二季原始財報上傳及資料值覆核，並列出月營收時間戳缺口。已從新版 MOPS 前端確認歷史查詢路由：`POST /mops/api/t05st10_ifrs`（民國年、月份與公司代號），回應的 `datetime` 是目前查詢服務時間；歷史重大訊息走 `POST /mops/api/t05st01`，其「發言日期／時間」能核對董事會公告，但不能代替財報檔案上傳時間。請見 `examples/mops-pit-query-2022.json` 的請求／回應樣本。目前僅具名案例重播已接入 CLI；尚未具備歷史全體上市／下市名單、完整基本面修訂序列或月營收首發時點，不能用來宣稱已完成全市場 PIT 標的池或選股回測。
- `examples/industry-subcategory-map-2022.csv` 是**人工產業分項對照**，不是 B3 名單或可交易池：3532 台勝科、3016 嘉晶為新增半導體材料代表；1560 中砂、4755 三福化以 B3 既有成分加註。上市資格、20 日中位成交額與 2020 年報業務由 `examples/audit-materials-20261211.py` 核對；年報為 OCR 文字、可能有錯字，現行清單仍有存活者與分類時點偏誤。不回填 B3、不重跑回測。

### 具名案例快照與重播（M2 開發中）

```sh
uv run stock-research sync-pit-cases --facts examples/pit-availability-2022.csv \
  --events examples/pit-events.csv --output data/pit-cases-v1
uv run stock-research pit-case --cases data/pit-cases-v1 --stock 1216 \
  --at 2022-08-11T08:30:00+08:00
uv run stock-research pit-case --cases data/pit-cases-v1 --stock 6251 \
  --at 2022-08-25T08:30:00+08:00
```

僅匯入人工覆核 CSV：統一財報及月營收、定穎下市公告、奇力新停復牌公告。快照複製原始輸入並核對雜湊，輸出路徑不可覆寫；只顯示截止時已公開且可核實時點的數字與事件。**這不是 MOPS 自動匯入、完整資格分類或流動性篩選**，不能據以判斷股票可買賣或屬於歷史標的池。

數值列的 `availability_status` 目前只接受 `verified_original_report`、`verified_source_version` 或 `publication_time_unverified`。前兩者須提供帶時區的 `available_at`；最後一種必須留空，避免意外把資料期或下載時點當公告時點；`available_at` 也不可晚於 `captured_at`。狀態仍是人工覆核聲明，程式無法自行證明原始文件真偽或歷史修訂完整。

指定個股的歷史分類與前置成交額可另行查核：

```sh
uv run stock-research screen-pit-cases --snapshot data/market-2011-2023 \
  --companies data/companies-2022 --listings examples/pit-listings-20221012.csv \
  --stock 1216 --stock 2330 --at 2022-10-12T08:30:00+08:00 \
  --lookback 20 --min-turnover 10000000 --min-ratio 0.8
```

範例以有上傳記錄的原始財報判讀 1216、2330 為上市非金融普通股，僅涵蓋 2022-10-12 一天；`pit-listings-pending.csv` 保留作分類未知時的對照。20 日、1,000 萬元、80% 僅為示範測試值。篩選通過不代表當日可成交。`sync-pit-cases` 新建快照會在暫存區交易式寫入 DuckDB 並保留輸入檔及雜湊，舊版 CSV 快照仍可讀。更多來源、限制與可借用做法見[外部方法與資料覆核](docs/external-methods-review.md)，正式研究候選見[假設登記](HYPOTHESES.md)。

下市案例可先按下列指令建立新的本機行情快照（網路來源），再換入 `--companies data/companies-6251-2022-case`、`--listings examples/pit-listings-6251-2022.csv`、`--stock 6251` 及 `--at 2022-08-12T08:30:00+08:00` 使用上方篩選指令。若目錄已存在不要覆蓋；指定其他新目錄即可。此研究分類僅覆蓋 8/5 至下市前。

```sh
uv run stock-research sync-companies --snapshot data/market-2011-2023 \
  --stock 6251 --start 2022-06-01 --end 2022-09-02 \
  --output data/companies-6251-2022-case
```

下市前後、交易中止及 QA 的事實與限制見 [M2 審核](docs/m2-case-review.md#定穎下市前後與奇力新停復牌具名案例)。

事件快照可選擇性地與篩選器結合，對已知且已生效的停止買賣事件列出排除原因：

```sh
uv run stock-research sync-pit-cases --facts examples/pit-availability-2022.csv \
  --events examples/pit-events.csv --output data/pit-cases-20261208
uv run stock-research screen-pit-cases --snapshot data/market-2011-2023 \
  --companies data/companies-6251-2022-case --cases data/pit-cases-20261208 \
  --listings examples/pit-listings-6251-2022.csv --stock 6251 \
  --at 2022-08-15T08:30:00+08:00 --lookback 20 \
  --min-turnover 10000000 --min-ratio 0.8
```

事件快照只含人工覆核的案例，**沒有停止事件不等於可交易**。若輸出目錄已存在，請保留原快照並指定新目錄。`tests/fixtures/` 與 `docs/` 保存了先前快照的 SHA-256，歷史查核仍可按原連結重跑。

篩選輸出另含 `summary`：分別列 `requested`、`listing_known`、`listing_eligible`、`liquidity_complete`、`liquidity_threshold_pass`、`event_status_known`、`facts_known`、`known_stop`、`screen_pass` 及原因次數。這些階段是**獨立計數**，不能相加當成完整漏斗；`event_status_known` 也不代表已掌握全部停復牌事件。使用 `--cases` 時，每檔 `results[].facts` 會列出當時已知的基本面數值、可得時間、來源與修訂版本。

具名公司行動可另外以持股數重播，僅處理**已知且已生效的換股**，不涉及成交、現金或損益：

```sh
uv run stock-research convert-case --cases data/pit-cases-20261208 \
  --at 2022-08-25T08:30:00+08:00 --position 6251=1000
uv run stock-research convert-case --cases data/pit-cases-20261208 \
  --at 2022-08-15T08:30:00+08:00 --position 6251=1000
```

第一個命令輸出 `3715: 1000` 股並附公告與來源；第二個仍保留 `6251: 1000` 股，標示「尚未生效」。若輸入持股與已生效行動不一致（例如 8/26 仍持有 6251），程式會拒絕，避免把過期持股悄悄轉換。此功能不處理零股、溢價現金、稅費、委託或買賣成交。

流動性篩選會校驗個股快照內 `raw/<代號>-prices.json` 的雜湊，並與有效成交的標準化資料交叉核對。原始來源明列成交量及成交額均為零的日期，列在 `zero_turnover_sessions`、計入回看窗及有成交日比例；來源沒有回應的日期列在 `missing_sessions`，不當作零，該視窗不計中位數與比例。零成交是來源觀察，是否停牌仍須公告佐證；原始行情亦可能是事後修訂資料。

## 明確委託帳戶運算（M3 第一階段）

```sh
uv run stock-research account-replay \
  --snapshot data/market-2011-2023 \
  --companies data/companies-2022 \
  --orders examples/orders-2022-named.csv \
  --cases data/pit-cases-20261208 \
  --initial-cash 1000000 --lookback 20 --fraction 0.01
```

委託檔的成交價是**人工指定的執行價**，不是策略訊號。程式逐日處理現金與持股，計入手續費、證交稅、固定滑價、現金與成交額上限；傳入事件快照時，已知生效的停止買賣會封鎖委託，已核實的換股會在生效日轉換持股且不計成本。三筆示範委託的最終現金 NT$597,340.7475、持股 `2330: 1000`，與手算一致。以上未指定 `--cost-model` 時沿用 `legacy`（賣出稅 0.1%），只為重現舊報告。

證券別成本以 `--cost-model` 明確指定：

| 模型 | 適用 | 手續費 | 賣出稅 | 備註 |
| --- | --- | ---: | ---: | --- |
| `legacy` | 重現既有 B1–B3／0050 | 0.1425% | 0.1% | 不是普通股正式稅率 |
| `stock-standard` | 普通股標準情境 | 0.1425% | 0.3% | 最低手續費 NT$20、滑價 0.1% |
| `stock-discount-60` | 普通股六折手續費情境 | 0.0855% | 0.3% | 折扣是情境，非保證 |

0050 對照會保留相同手續費／滑價並使用 ETF 賣出稅 0.1%。成本模型是每次執行一個排程，尚未支援混合個股與 ETF 的單一帳戶。舊 B3 報告在不加 `--cost-model` 時可逐位元重現；正式普通股比較應明確指定模型，詳[成本與帳本 QA](docs/cost-model-qa-20261217.md)。

不帶委託、只重播既有持股與換股：

```sh
uv run stock-research account-replay \
  --snapshot data/market-2011-2023 \
  --companies data/companies-conversion-2022-case \
  --cases data/pit-cases-20261208 --position 6251=1000 \
  --initial-cash 1000 --lookback 1 --fraction 0.01 \
  --start 2022-08-25 --end 2022-08-26
```

8/25 盤前 1,000 股 6251 轉為 1,000 股 3715，現金不變；8/25 前沒有 6251 當日收盤價時，估值回退到最近一筆已知收盤並列在 `stale_price_positions`，不代表當日可成交。

現金股利按除息日持股計入**應收款**，不是立即入帳現金；供應商欄位沒有發放日，因此 `payment_day=None`，不猜付款日。以 [1216 除息委託](examples/orders-dividend-2022.csv) 重播至 8/05，可見 2022-08-04 的 NT$2,700 應收款。分割按原始 `before/after` 核對比例後調整股數；減資與非現金股利會拒絕並要求人工覆核。這不是選股或績效驗證；尚未處理發放日、減資、開盤撮合或部位上限。詳見 [M3 帳戶審核](docs/m3-account-review.md)。

### 同池等權與動能功能基準（M3 開發中）

```sh
uv run stock-research baseline-replay \
  --snapshot data/market-2011-2023 --companies data/companies-2022 \
  --pool 1216 --pool 2330 --start 2022-08-01 --end 2022-12-30 \
  --weight equal --initial-cash 10000000
uv run stock-research baseline-replay \
  --snapshot data/market-2011-2023 --companies data/companies-2022 \
  --pool 1216 --pool 2330 --start 2022-08-01 --end 2022-12-30 \
  --weight momentum --top 1 --initial-cash 10000000
```

每月第一個台股交易日 08:30 以先前收盤決定目標，當日收盤成交，形成一個交易日的延遲；等權或 60 日動能前 1 名，整張取整，計入手續費、證交稅、滑價、1% 成交額上限與股利應收款。`baseline-replay` 同樣可用 `--cost-model stock-standard` 指定普通股成本；未指定時沿用 `legacy` 重現舊結果。2022-08～12 的功能基準結果為等權 −4.87%、動能 −7.01%、0050 −6.50%。**這不是策略證據**：池只有兩檔具名觀察股、期間五個月，且沒有全市場母體、開盤撮合、品質＋估值或減資；流動性上限也使部分再平衡只部分成交。結果只用來驗證帳戶與比較管線，不得寫成選股建議。規格見 [HYPOTHESES.md](HYPOTHESES.md) 的 B1，細節見 [M3 帳戶審核](docs/m3-account-review.md)。

### 分層代表面板（跨產業功能與集中度檢驗）

```sh
uv run stock-research baseline-replay \
  --snapshot data/market-2011-2023 --companies data/companies-panel-2022 \
  --panel examples/panel-2022.csv \
  --start 2022-01-03 --end 2023-12-29 \
  --weight equal --initial-cash 10000000
uv run stock-research baseline-replay \
  --snapshot data/market-2011-2023 --companies data/companies-panel-2022 \
  --panel examples/panel-2022.csv \
  --start 2022-01-03 --end 2023-12-29 \
  --weight momentum --top 5 --initial-cash 10000000
```

`--panel` 讀取 `code,name,group,segment` 面板檔，先用起始日前 20 個交易日中位成交額篩選（預設 NT$5,000 萬，可用 `--min-turnover` 調整），輸出合格數、排除原因、逐年報酬與期末產業曝險。1 億元口徑兩年結果：等權 +20.42%、動能前 5 名 +28.26%、0050 −1.23%；1,000 萬元口徑為等權 +18.04%、動能 +53.51%，但兩者是不同投資組合（高價股整張與成交額上限造成），不可當成資金縮放比較。面板是**便利分層樣本**，不是歷史母體；沒有 PIT 基本面，品質＋估值尚未執行。規格見 [HYPOTHESES.md](HYPOTHESES.md) 的 B2，細節、集中度與 QA 見 [面板審核](docs/panel-2022-review.md)，全市場資料缺口見 [資料需求](docs/full-market-data-needs.md)。

### 機械式擴充面板

`build-panel` 用證交所現行上市普通股清單與選樣日前 20 個交易日成交金額，排除金融保險與 TDR，上市日期須早於選樣日，每個產業代碼取中位成交額前 N 名且達門檻：

```sh
uv run stock-research build-panel --snapshot data/market-2011-2023 \
  --date 2022-01-03 --lookback 20 --per-industry 4 \
  --min-turnover 50000000 --output examples/panel-2022-per4.csv
```

輸出欄位為 `code,name,group,segment,industry_code,median_turnover`。這是**機械式便利面板**：清單與產業分類都是現行版本，沒有下市公司，不能當歷史母體，也不能用結果反向調整名單。B3 另逐檔探測公司行動，排除減資、股票股利、權息與分割後凍結為 59 檔；規格、偏誤與建構期結果見 [HYPOTHESES.md](HYPOTHESES.md) 的 B3 與[擴充面板審核](docs/panel-expanded-2022-review.md)。

## 前瞻預測帳本（D1 已接每日盤前固定規則寫入；結算與排程尚未接上）

`src/stock_research/forward_ledger.py` 提供只追加的決策／結果帳本，固定盤前時點、時區、快照與規則版本、同時點基準及 5／20／60 日結算；手動情境與固定規則分開，未到期不寫成可修改列。完整契約、限制與小樣本用法見[前瞻帳本規格](docs/forward-ledger-design.md)。D1 `daily` 已在決策日 08:30–09:00（台北）且檢查通過時寫入固定規則決策，但尚未接本機排程、失敗通知與 5／20／60 日結算 CLI，也未用於正式估值、選股或復倉回測；2024–2025 保留期未開啟。
