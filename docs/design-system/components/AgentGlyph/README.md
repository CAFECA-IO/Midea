# AgentGlyph

智能體的圖示方塊：`amber-soft` 底、`amber-text` 線條圖示，圓角是邊長的 30%。

- `icon`：`Icon` 的名稱（記者 news、研究員 paper、美術 brush、製片 film、選片 star、編審 shield、節目編排 calendar、演員經紀 mask）。
- `size`：預設 40；側欄 22、需要你列表 34、智能體頁標題 56。
- `tone="block"` 時改成 `rank-down-soft` 底與 `rank-down` 圖示，其他狀態不變色（狀態交給 `AgentStatus`）。
- 純裝飾，`aria-hidden`；旁邊一定要有智能體名稱。
