# ETF Regime Lab｜R04 Stage A 中期研究交接

2026-12-09（台北） · R04-Stage-A-v1.0 · A-G7 待 Research Chat 與 Owner

**建議暫緩 Stage B。新增 Strict PIT 行情觀察及訓練列均為 0。** 18 件繼承的股息最終金額公告能證明各自發布時間及版本，適用範圍限個別金額成熟。完整價格、歷史版本與依賴未取得同等證據。建議 DC1（台北 18:00）優先納入 Owner 審查。原批准欄未定義 cutoff，未採用新截止時間。

## 保存與基準

R03A 有條件結案，封存還原 442 檔逐檔校驗，archive ID 為 r03a-v1.0-research，SHA-256 為 `775812d08ff061d1abaf7a9367b0ad61bd75eaa5384617c86f75ca1aeaf9b000`。主線為 `31b525abec2095bed33289911af84c5f8dbcc9c1`，Model-v0 m4b-baseline 為 `f2a2fce5a3379ee7c2eb3d0cb8a12e3eabab7eb5`。候選 research/r04-stage-a 同基底，尚無新提交；保護 refs、工作樹及正式 E09 保留中繼資料已核對。

原基準核對：89／96 個月 0050 日線及 88／96 個月市場日曆；FinMind 1,976 日，其中 1,836 日重疊、9,180 欄全數相符，140 日 vendor-only。已知開市 1,812 日中 1,772 日有官方 0050 觀察，245 個日曆日市場狀態未知。合併 3,541 筆收盤觀察。C1/C2 為 9／9、C3 為 4／9、C4 為 0／9。原 243 組描述及 160 項測試紀錄吻合。v1.0、v2.0 A1–A4 與 P2 AUDIT_ONLY 維持，R02 配對補遺仍 BLOCKED。
[R03A 保存](R03A-PRESERVATION.md) · [基準核對](owner/benchmark/r04-stage-a-v1.0/r03a-baseline-reconciliation.json)

## 歷史規則、欄位與版本

| 日期或適用範圍 | 規則證據 | 限制 |
| --- | --- | --- |
| 2010 起至 2012 調整之前 | 官方個股日報自 2010-01-04 起提供 | 當時完整揭示制度、發布時間、例外未取得 |
| 2012-02-20 起原制度 | 收盤前揭示試算，具條件的收盤延遲可至 13:33 | 逐日延遲、標的例外及當時原資料版本未完整重建 |
| 2019-01-01 起 | 補班星期六取消市場交易交割 | 特別休市依日期原證據 |
| 2020-03-23 起 | 普通盤中改逐筆，開收盤維持集合競價 | 不溯用至改制前 |
| 2022-09-26 起的特定狀態 | 延長撮合間隔有價證券的穩定措施 | 未建立 0050 每日特殊狀態表 |
| 盤後、日報 | 普通與合併盤後報表分開產製，現制 14:30 盤後撮合 | 不反推整段歷史版次、發布或使用者實際取得時間 |

Open 是原交易範圍首次合資格成交；High/Low 取對應時段全部可比成交；Close 是最終實際成交，試算不可替代；Volume 須確認普通、盤後、零股或合併範圍。市場、標的與觀察日曆分列。形成、完成、產製、發布、取得與版本六者分開。共用上游的官方與 FinMind 數值一致支持報表核對，未能證明當時的適用版本、逐日更正或重刊。PITB 須 Q1–Q6 同時成立，目前缺 Q3 可得界、Q4 版本，逐日 Q1、Q2、Q5、Q6 也有局部缺口。未知或缺資料列為 PITX，事後可信列為 PITC。
[TWSE 2012 規則](https://www.twse.com.tw/staticFiles/news/event/event_download_201112220858_06.pdf) · [TWSE 2020 改制](https://twmonthly.twse.com.tw/front/content/8a8185be709fa32c01710a5c019f0028?date=Apr.+2020) · [TWSE 歷史沿革](https://www.twse.com.tw/en/about/company/history.html) · [規則登錄表](owner/benchmark/r04-stage-a-v1.0/historical-market-rule-registry.csv) · [可得證據](owner/benchmark/r04-stage-a-v1.0/field-availability-evidence.csv) · [版本證據](owner/benchmark/r04-stage-a-v1.0/historical-version-evidence.csv)

18 件窄用途 PITA 為原核心 14 件、延伸 4 件；無新增公告資格。公告已知不等同實際發放入帳，原 v2.0 權利、應收、已收與收盤付款代理區分保留。Legacy Core H5 原用途仍可用。延伸、合併只可用於窗口描述及追溯，新增經濟目標訓練 BLOCKED。資料分類維持按欄位、日期、合約及用途。九份官方文件已凍結，無新行情批量擷取。
[證據路線](owner/benchmark/r04-stage-a-v1.0/pit-route-qualification.csv) · [原公告](owner/benchmark/r04-stage-a-v1.0/inherited-corporate-vintage-evidence.csv) · [准入矩陣](owner/benchmark/r04-stage-a-v1.0/dataset-admission-matrix.csv) · [逐筆欄位證據](owner/benchmark/r04-stage-a-v1.0/observation-field-evidence.csv.gz) · [逐筆目標遮罩](owner/benchmark/r04-stage-a-v1.0/target-eligibility.csv.gz)

## 決策時鐘及描述窗口

DC0 保留收盤事件，13:30 是名義時鐘。DC1 為 18:00，與普通及可確認盤後撮合留有緩衝。DC2 22:00 尚無可證明額外合格欄位。DC3 次合資格日 08:30，開盤名義間隔約 30 分鐘但無法保證送單或成交。未知交易日不跳接，晚於原收盤錨點的 cutoff 只使用該錨點作市場情境，不將它當新預測期限。真正出場或經濟標籤成熟還需證據。
[詳細 DC0–DC3 評估](decision-contract-assessment.md) · [PIT 方法](market-data-pit-methodology.md)

下表列 DC1、暖身 60 日的開盤至開盤窗口與實際封閉區間非重疊窗口。全表 972 組另含 27／120 暖身、不同目標與其餘 cutoff。窗口數只計描述性時鐘和價格條件。開盤持有風險另用實際持有收盤窗。

| 資料 | H5 | H20 | H60 |
| --- | ---: | ---: | ---: |
| 0050-m3b-v1 | 1,639／274 | 1,624／78 | 1,584／26 |
| 0050-r03a-extension-v1 | 1,385／234 | 1,310／64 | 1,146／20 |
| 0050-r03a-combined-v1 | 3,090／518 | 3,015／145 | 2,851／48 |

Legacy 年度方案用 2018 起擴張訓練、2021–2024 四個驗證年。合併長窗方案用 2010 起擴張訓練、2019–2021 與 2022–2024 兩折，仍受前段日曆空缺。DC1、H20、L60 的開盤價格驗證名義容量依序 223、225、218、221；合併長窗 710、706。**Strict PIT 共同遮罩均是 0。** 觀察端點在折界前只是必要條件，成熟另核對。年度折 H60 的連續日曆只容一個完整 180 日區塊，建議延後正式推論。長窗只有兩折，無法提供四折一致性資訊。樣本與區塊容量不是獨立觀察或有效樣本數。

Stage B 候選預算上限七項。H20 以經濟報酬優先、價格分開、H5 為原參照；H60 延後。Owner Gate 待決定 cutoff、補證方式及符合資格後的實際目標、區間、折、模型與統計家族。若 Strict PIT 仍零，建議保持 BLOCKED。
[窗口](owner/benchmark/r04-stage-a-v1.0/sample-sufficiency.csv) · [候選折](owner/benchmark/r04-stage-a-v1.0/candidate-fold-plans.csv) · [區塊容量](owner/benchmark/r04-stage-a-v1.0/bootstrap-feasibility.csv) · [Stage B 候選設計](stage-b-design-proposal.md)

## 驗證與停止點

177 項測試通過（前期 160、Stage A oracle 17），兩次以同一來源重建逐位元相符。E09 合成工程 5 個及 E10 4 個原件位元核對。沒有訓練預測模型、執行新策略回測、以模型結果選擇資料、作 Power/MDE 或執行模型 bootstrap。前瞻收集未啟動，正式 E09 觀察未存取。Stage B 與 R05 尚未啟動。

```sh
git --no-optional-locks -C owner/main status --porcelain
git -C owner/main rev-parse HEAD m4b-baseline
(cd owner/research-archives/r03a-v1.0 && shasum -a 256 -c SHA256SUMS)
cd r04-work
UV_OFFLINE=1 ./scripts/check_e10
../r03a-work/.venv/bin/python -B -m scripts.r04_stage_a .output/replay-final-a .output/raw
../r03a-work/.venv/bin/python -B -m scripts.r04_stage_a .output/replay-final-b .output/raw
diff -qr .output/replay-final-a .output/replay-final-b
(cd ../owner/benchmark/r04-stage-a-v1.0 && shasum -a 256 -c SHA256SUMS)
```

[逐閘門評估](R04-STAGE-A-EVALUATION.md) · [驗證](owner/benchmark/r04-stage-a-v1.0/verification.json) · [manifest](owner/benchmark/r04-stage-a-v1.0/manifest.json) · [SHA256SUMS](owner/benchmark/r04-stage-a-v1.0/SHA256SUMS)
