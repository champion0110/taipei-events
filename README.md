# 台北週末去哪玩

搜尋台北、新北、基隆、桃園近期活動的網站。可以依日期、地區、類型、是否需要購票、關鍵字篩選。

## 資料來源
- 文化部「藝文活動」開放資料（cloud.culture.tw）
- 新北市政府「活動訊息」開放資料（data.ntpc.gov.tw）
- 活動通 Accupass：企業、品牌、民間單位舉辦的台北活動（讀取活動頁公開的 schema.org 資料，限速 4 條連線）
- 台北世貿／南港展覽館展覽檔期表：企業與公協會主辦的展覽
- 場地官網（`venue_sources.py`）：華山1914、松山文創園區、臺北流行音樂中心、臺北小巨蛋、TICC、Legacy、Zepp New Taipei、花博公園
- 民眾投稿：GitHub Issues 上加了「核准」標籤的投稿
- `markets.json`：手動整理的固定假日市集，可以自行增減

## 民眾投稿與審核
1. 網站右上角的「投稿活動」會開啟 GitHub 的投稿表單（`.github/ISSUE_TEMPLATE/submit-event.yml`），投稿者需要 GitHub 帳號。
2. 投稿會出現在 Issues，帶有「投稿」標籤。
3. 管理者確認內容沒問題，就在那則 Issue 加上「核准」標籤。網站會自動重建，約 10 分鐘後出現。
4. 想下架，把「核准」標籤拿掉即可。活動結束後會自動從網站消失。

「投稿」「核准」兩個標籤由 `.github/workflows/labels.yml` 自動建立。

## 熱門場地
`venues.json` 列出熱門場地：`match` 是用來比對場地名稱或地址的字，`search` 是拿去活動通搜尋的關鍵字。
網頁上的「場地」下拉選單就是這份清單，想新增場地直接編輯這個檔案。

## 自動更新
`.github/workflows/update.yml` 每天台灣時間 05:17 執行 `build_data.py` 產生 `events.json`，再部署到 GitHub Pages。
如果抓到的活動數量異常偏少，該次不部署，網站保留前一天的資料。

## 新增市集
編輯 `markets.json`，`days` 用 0=週日、1=週一 … 6=週六。

## 本機預覽
```
python3 build_data.py
python3 -m http.server 8000
```
