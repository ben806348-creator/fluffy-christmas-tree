# 🎄 毛線球聖誕樹 · The Woolen Christmas Tree

以 Claude Code 打造的互動 3D 毛線球聖誕樹（three.js，單一 HTML 檔，電腦與手機皆可遊玩），另附「圖片變毛絨 3D」Python 腳本與完整提示詞。

*Interactive 3D woolen Christmas trees built with Claude Code — plus a script that turns any image into a plush 3D toy, and the full prompts used to make it all.*

### ▶ 線上遊玩 · Play online
**https://ben806348-creator.github.io/fluffy-christmas-tree/**

## 目錄結構 · Contents

```
.
├── index.html                  # 作品集入口頁 / Landing page
├── 1_聖誕樹成品/                # 聖誕樹成品 / The trees
│   ├── Merry Xmas.html         # 星夜毛絨聖誕樹（最終設計版）/ Main piece
│   ├── 聖誕快樂鴨.html          # 聖誕快樂鴨 / The Merry Duck
│   ├── 設計稿.html              # 星夜版設計稿 / Design notes
│   └── 手勢說明圖.html          # 攝影機手勢說明 / Gesture guide
├── 2_圖片變毛絨3D腳本/          # 圖片變毛絨 3D / Image-to-plush script
│   ├── jpg2fluffy.py
│   └── 範例/                    # 範例圖片與輸出 / Examples
├── 使用說明.md                  # 詳細玩法說明 / Full guide
└── 提示詞.md                    # 四步完整提示詞 / Prompts
```

## 快速開始 · Quick start

**遊玩聖誕樹：** 直接開啟上方線上網址，或下載 `1_聖誕樹成品/Merry Xmas.html`，以 Chrome、Edge 或 Safari 開啟。

| 操作 | 效果 |
|---|---|
| 點選空白處 | 樹散開／合攏 |
| 按住拖曳 | 旋轉整棵樹 |
| 散開後點選角色 | 拿到眼前觀看 |
| 點選星星 | 切換燈光 |
| 按住畫圈／來回甩動 | 光帶繞樹／下雪 |
| 散開後點選粉色禮盒 | 抽一張好事籤 |

電腦版點右上角手套圖示可開啟攝影機手勢（首次需連網下載辨識模型，畫面僅在本機處理，不會上傳）。

**把自己的圖片變成毛絨 3D**（只需 Python 3，無其他相依套件）：

```bash
python3 2_圖片變毛絨3D腳本/jpg2fluffy.py 你的圖片.png          # 長毛
python3 2_圖片變毛絨3D腳本/jpg2fluffy.py 你的圖片.png --pile   # 短絨
```

**自己做一棵：** 依照 [`提示詞.md`](提示詞.md) 一步一段貼給 Claude Code。

完整說明請見 [`使用說明.md`](使用說明.md)。

## 宣告 · Notice

僅供學習交流，請勿商用。
*For learning purposes only.*
