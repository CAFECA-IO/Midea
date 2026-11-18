# AgentCard

團隊格線裡的一位智能體，整張是連結（到智能體頁）。

- 上：`AgentGlyph`＋名稱與角色（一行，超出省略）。
- `AgentStatus`，下面兩行寫「正在做什麼」（例：「每日報導：寫第 3 / 5 篇 · 06:12」）；有 `progress`（0–1）時加進度條。
- 底列：「今天 n 篇」與「下一次 明天 06:00」。
- `state` 為 wait 時琥珀框、block 時紅框，讓需要人處理的卡片在格線中跳出來。
- 格線用 `repeat(auto-fill, minmax(240px, 1fr))`。
