# 外部研究方法與資料來源覆核

2026-12-06｜比較使用者指定的三個參考與公開原件。外部文章的策略成績是各自的研究結果；本案本輪只做資料與工程 QA，沒有重跑或驗證那些績效。

## 哪些做法已採用

| 參考 | 採用方式 | 本案判斷 |
| --- | --- | --- |
| [工程師阿穆：AI 選股實測](https://homuchen.com/posts/ai-stock-picking-taiwan-backtest/) | 採用事前登記、保留失敗研究、把輸入截斷再重算。已寫入本案研究流程；52 週高點距離列為價格動能候選對照，營收驚喜留待初值／修訂可辨識後驗證。 | 次月 11 日或法定財報期限是延遲代理，無法排除事後修訂；最後收盤價也不是通用的下市退出價。文章的合成訊號從 3,330 組選出、未另計開盤滑價，不能直接移植其績效或門檻。 |
| [chengwesley：台灣股票三維財務分析 Skill](https://github.com/chengwesley/taiwan-stock-analysis) | 借三表交叉驗證、資料來源與單位明示的設計；用證交所原始 PDF 重做統一現金核對：第 6 頁資產負債表與第 12 頁現金流量表均為 **94,099,295 千元**，且 80,837,880 + 13,261,415 = 94,099,295。 | Goodinfo 的年度整理頁可作第二來源，但這個 Skill 沒有原始發布時點或改版序列，且未見儲存庫授權；本案未安裝或複製其腳本。現金資本支出優先取原始現金流量表，不用固定資產餘額變動代替。 |
| [FinLab：AI Agent 量化交易實戰](https://finlab.finance/blog/ai-agent-quant-trading-guide) | 借鑑「資格與流動性硬門檻 → 同標的池百分位排序」、同窗 0050 與等權對照、成本／鄰近參數／市場壓力分開評估。多因子排名列為策略比較候選。 | 教學的排名法年化 27.5%、回撤 −44.2%，且自己公布後續三項穩健性檢查皆未過；原段樣本內，也未另算滑價及容量。其[文件](https://studio.finlab.finance/docs/reference/dataframe)說明台股月營收索引是次月 10 日申報期限，季報有公告日對齊，仍須另問盤前時點、原始版本與重編覆蓋。 |

## 公開資料實測及適用範圍

1. **原始財報＋歷史行情可支援一日具名身分。** 統一[證交所原件](https://doc.twse.com.tw/server-java/t57sb01?step=1&co_id=1216&year=111&seamon=2&mtype=A) `202202_1216_AI1.pdf`（2022-08-10 16:41:18 台北）第 1、7、13 頁確認代號、普通股、上市及食品本業。台積電[證交所原件](https://doc.twse.com.tw/server-java/t57sb01?step=1&co_id=2330&year=111&seamon=2&mtype=A) `202202_2330_AI1.pdf`（2022-08-12 13:48:56 台北）第 1、11、29 頁確認代號、TWSE 上市、半導體本業及普通股；原檔 SHA-256 `e1289564f785eb585b9adc468bbde4483fc7e23d2e10a2e468c53bc0a27b7160`。另以[前一交易日分產業行情](../examples/pit-industry-audit-20221011.json)覆核。食品、半導體與非金融是依當時已公開原件判讀的研究分類，交易所日表只作交叉印證；`available_at` 是原件可得時間，並非交易所公布分類的時刻。[具名分類檔](../examples/pit-listings-20221012.csv)僅覆蓋 2022-10-12，區間界線是本次驗收範圍。
2. **FinMind 可補歷史行情及下市清單的交叉印證。** 查 [TWSE 終止上市公司](https://openapi.twse.com.tw/v1/company/suspendListingCsvAndHtml)篩民國 111 年，13 筆均與 [FinMind 2022 下市櫃表](https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockDelisting&start_date=2022-01-01&end_date=2022-12-31)同代號、同日期。FinMind 共 28 筆，多出 15 筆含上櫃和 ETF，兩表市場與證券類型範圍不同，不能直接作普通股母數。定穎（6251）[8 月歷史行情](https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=6251&start_date=2022-08-10&end_date=2022-08-26)最後一筆仍為 8/12、20.30 元；奇力新（2456）[停牌行情](https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=2456&start_date=2021-06-28&end_date=2021-07-02)把 6/30 寫成零成交、收盤 0，TWSE 原表為 `--`，0 只能描述無成交、不能拿來算股價報酬。現行個股快照不保存無成交列，未從缺列反推停牌。
3. **確認一筆真實下市換股處置。** 定穎投控（3715）[2022Q3 原始財報](https://doc.twse.com.tw/server-java/t57sb01?step=1&co_id=3715&year=111&seamon=3&mtype=A)第 10 頁事後確認，2022-08-25 以 **6251 每 1 股普通股換發 3715 1 股普通股**；同日 6251 終止上市。該 PDF 在 **2022-11-03 18:01:17** 上傳，不能單憑此檔當成 8/25 之前的資訊。後續另找到 [MoneyDJ 2022-07-13 09:14 轉載重訊](https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=099b1a66-92f7-47a2-b29c-840609170bf1)，已列出比例與停止買賣日；以其轉載時間的下一分鐘作保守可用上界，而非宣稱 MOPS 原文時分已核實。8/12 收盤不可當結算價，`convert-case` 目前只重播整數股數轉換，仍不含成交模擬。原檔 SHA-256 `3eff83cf829749b71b9f47db564e69e70a48a6140fa81ad770e50ddf89f5a3dc`。
4. **月營收缺口已確定性質。** [FinMind 官方說明](https://finmind.github.io/tutor/TaiwanMarket/Fundamental/#taiwanstockmonthrevenue)明載 `create_time` 是入庫日期，自 2026-04-21 才開始記錄，當天存在初始化值，並非 MOPS 首發。再查 [1216 的 2022-06 月營收](https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockMonthRevenue&data_id=1216&start_date=2022-07-01&end_date=2022-07-04)，數字 44,266,245,000 元和 MOPS 一致，`create_time` 仍空；相同數值只能確認金額，不能補出發布時點。6251 更正附件仍缺歷史版本證據。

## 來源優先順序

- **現在可用：** TWSE／MOPS 原件與時間證據優先，FinMind 用於價量及退市日期對照；已用於兩檔指定日期的篩選 QA。需要當期而無當時封存的資料可自現在起定期保存原始回應，分開記首次觀測、官方公告與後續差異。
- **後續資料商樣本：** [FinLab 資料文件](https://studio.finlab.finance/docs/reference/dataframe)及 [TEJ 下市覆蓋做法](https://www.tejwin.com/insight/倖存者偏差/)提供可比較路徑；後者示範 `TWN/ANPRCSTD` 與 `TWN/AAPRCDA`。日後索取樣本時，先請供應商回傳 1216 2022Q2 原始公告、6251 歷次更正與 6251→3715 生效及對價，驗證發布時刻、版本保留、完整母數、生效及授權範圍，再決定是否採購。公開文件未足以驗收其完整歷史版本，未購買。
