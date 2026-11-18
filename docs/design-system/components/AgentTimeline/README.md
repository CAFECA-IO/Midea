# AgentTimeline

今天 00:00–24:00 每位智能體一列的時間軸（SVG，寬度 100%，手機外層橫向捲動、最小 720px）。

- `lanes[]`：`name`、`segs[]`（`from`、`to` 為小時，可帶小數；`status`：done／running 琥珀、wait 琥珀淺底框、failed／block 紅；`title` 為滑過提示）。
- `foreign[]`：外部行程佔用 GPU（≥ 8 GB）的時段，整欄淡紅底，用來解釋為什麼封面或研究延後。
- `now`：目前時間的直線。
- 圖例寫在卡片標題列右側。
