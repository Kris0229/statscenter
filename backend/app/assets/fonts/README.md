# 戰報圖字型（T53）

戰報 PNG（`app/services/report_template.py`）只用這個資料夾裡的字型，不依賴主機字型。
正式環境（Render 原生 Python 環境）沒有中文字型，以前靠系統字型名稱時中文會變成方框。

| 檔案 | 字型 | 版本 | 官方來源 | 授權 |
|---|---|---|---|---|
| `NotoSansCJKtc-VF.otf` | Noto Sans CJK TC（可變字重 100–900） | 2.004（tag `Sans2.004`） | https://github.com/notofonts/noto-cjk/blob/Sans2.004/Sans/Variable/OTF/NotoSansCJKtc-VF.otf | SIL OFL 1.1，`OFL-NotoSansCJK.txt`（https://github.com/notofonts/noto-cjk/blob/Sans2.004/LICENSE） |
| `BarlowCondensed-Bold.ttf` | Barlow Condensed Bold | 1.408（tag `v1.408`） | https://github.com/jpt/barlow/blob/v1.408/fonts/ttf/BarlowCondensed-Bold.ttf | SIL OFL 1.1，`OFL-Barlow.txt`（https://github.com/jpt/barlow/blob/v1.408/OFL.txt） |
| `JetBrainsMono[wght].ttf` | JetBrains Mono（可變字重 100–800） | 2.304（tag `v2.304`） | https://github.com/JetBrains/JetBrainsMono/blob/v2.304/fonts/variable/JetBrainsMono%5Bwght%5D.ttf | SIL OFL 1.1，`OFL-JetBrainsMono.txt`（https://github.com/JetBrains/JetBrainsMono/blob/v2.304/OFL.txt） |

檔案都是官方原檔，沒有修改或子集化。SHA-256：

```
fb6fd590a4bcfe1b5d71b8bb0054719256b815e8fc700dd70fd171a3660a9e6b  NotoSansCJKtc-VF.otf
e476562ec9c1e16cf16475895b511f08c804f438cc9a9f80a44ea50a0eeb5b65  BarlowCondensed-Bold.ttf
662a196d58f1183bf2d77428b6d5283fe3f45161ab021bea4036bc98e5cac016  JetBrainsMono[wght].ttf
6a73f9541c2de74158c0e7cf6b0a58ef774f5a780bf191f2d7ec9cc53efe2bf2  OFL-NotoSansCJK.txt
186d750eb496a4c17a76385f82be6aea2ac1cf2de074a811d63786cf374ea73f  OFL-Barlow.txt
30f0c136e3c88e422d0791acd97238870f9054a9729bc34cf2ff0d4ed8cac4ad  OFL-JetBrainsMono.txt
```

## 涵蓋範圍

Noto Sans CJK TC 用的是完整版，不是只含台灣常用字的 `NotoSansTC` 子集：

- CJK 基本區（U+4E00–9FFF）20,976 / 20,992 字，擴充 A 區 6,582 / 6,592 字，擴充 B 區 2,108 字。
- Big5、CP950、Big5-HKSCS 的漢字全部涵蓋。

字型裡沒有的字（例如大部分擴充 B 區以後的字），在正式環境會只有那一個字顯示成方框，同一個名字裡的其他字照常顯示。

## 怎麼載入

- 模板用 `@font-face` 指向這裡的 `file://` 路徑。
- `report_render.py` 先把 HTML 寫成暫存檔，再用 `file://` 開啟，因為 `set_content()` 的 about:blank 頁面讀不到 `file://` 字型。
- 從 `file://` 開啟的頁面可以讀取任何本機檔案，所以模板除了把使用者文字全部 HTML escape，還在 `<head>` 加了 CSP，只允許附帶字型（`file:`）和 data: 背景圖。
- 截圖前會等所有字型載入完成；只要有一個載入失敗就丟出 `ReportFontError`，不會產生並快取一張方框圖。
- `pip install -e .` 是 editable 安裝，執行時直接讀原始碼目錄裡的這些檔案。如果改成非 editable 安裝（`pip install .`），要另外在 pyproject 設定 package-data，背景圖 `dawn-field.jpg` 也一樣。
