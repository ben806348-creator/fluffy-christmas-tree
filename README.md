# 🎄 毛線球聖誕樹 · Woolen Christmas

兩棵可以玩的 3D 聖誕樹（three.js，單一 HTML 檔，電腦與手機皆可遊玩），另附「圖片變毛絨 3D」Python 腳本與完整提示詞。

*Two playable 3D Christmas trees in a single HTML file each — plus a script that turns any image into a plush 3D toy, and the full prompts behind them.*

### ▶ 線上遊玩 · Play online
**https://ben806348-creator.github.io/fluffy-christmas-tree/**

| 三麗鷗聖誕樹 · The Sanrio Christmas Tree | 聖誕快樂鴨 · The Merry Duck |
|---|---|
| ![三麗鷗聖誕樹](assets/xmas.jpg) | ![聖誕快樂鴨](assets/duck.jpg) |
| 毛線球堆成的大樹，掛滿毛絨三麗鷗角色；好事籤、角色圖鑑、願望卡、攝影機手勢 | 軟糖聖誕樹與一群會呱呱叫的小鴨；鴨鴨合唱、拆禮物、下雪 |

## 目錄結構 · Contents

```
.
├── index.html                  # 作品集入口頁 / Landing page
├── assets/                     # 入口頁截圖 / Screenshots
├── 1_聖誕樹成品/                # 聖誕樹成品 / The trees
│   ├── Merry Xmas.html         # 三麗鷗聖誕樹 / The Sanrio Christmas Tree
│   ├── 聖誕快樂鴨.html          # 聖誕快樂鴨 / The Merry Duck
│   ├── 設計稿.html              # 三麗鷗聖誕樹設計稿 / Design notes
│   └── 手勢說明圖.html          # 攝影機手勢說明 / Gesture guide
├── 2_圖片變毛絨3D腳本/          # 圖片變毛絨 3D / Image-to-plush script
│   ├── jpg2fluffy.py
│   └── 範例/                    # 範例圖片與輸出 / Examples
├── 使用說明.md                  # 詳細玩法說明 / Full guide
└── 提示詞.md                    # 兩棵樹的完整提示詞 / Prompts
```

## 快速開始 · Quick start

**玩聖誕樹：** 開啟上方線上網址，或下載 `1_聖誕樹成品/` 裡的 HTML，用 Chrome、Edge 或 Safari 開啟。各種操作見 [`使用說明.md`](使用說明.md)。

**把自己的圖片變成毛絨 3D**（只需 Python 3，無其他相依套件）：

```bash
python3 2_圖片變毛絨3D腳本/jpg2fluffy.py 你的圖片.png          # 長毛
python3 2_圖片變毛絨3D腳本/jpg2fluffy.py 你的圖片.png --pile   # 短絨
```

**自己做一棵：** 照 [`提示詞.md`](提示詞.md) 一步一段貼給 AI 程式助手，有聖誕快樂鴨和三麗鷗聖誕樹兩套。
