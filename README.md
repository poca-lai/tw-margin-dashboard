# 台股上市櫃融資動態追蹤

固定基準 2026-10-06。內附截至 2026-12-15 的 48 日歷史種子及可離線開啟的雙層標籤 HTML。歷史種子尚未全部獨立核實。

## GitHub 安裝
1. 建立 public repository `tw-margin-dashboard`，將本 ZIP 解壓後的所有內容上傳至 repository 根目錄（包括隱藏的 `.github`）。不要把整個外層資料夾再包一層。
2. Settings → Pages → Source 選 GitHub Actions。Settings → Actions → General 確認允許 workflow 寫入 repository（若組織政策禁止，需調整政策）。
3. Actions → Daily margin dashboard → Run workflow，先勾選 build_only，確認初次部署成功。網站通常為 https://你的帳號.github.io/tw-margin-dashboard/ 。
4. 再 Run workflow，不勾 build_only，查看 log 是否成功取得兩市場官方資料。只有成功才會更新 CSV 和網站。若失敗，保留上次網站，請提供錯誤 log。
5. 排程 UTC 14、15、16 點，即台灣 22、23、次日 00 點（週一至週五的 UTC 日期）；後兩次用於重試及修訂。GitHub 排程可能延遲；公開庫長期無活動可能停用排程。

## 本機測試（非必要）
Python 3.12：`pip install -r requirements.txt`，`python scripts/update.py --build-only`；開啟 website/index.html。`python scripts/update.py` 需要網路。

## 資料及限制
- TWSE MI_5MINS_HIST、MI_MARGN；TPEx legacy st41_result、margin_bal_result。融資金額仟元除以 100000 轉億元，不使用張數。
- 依官方指數交易日期補抓，重查最近七個日曆日及上次資料後的交易日；兩市場均成功才保存。次日報表前日餘額用於修訂（若遇市場轉板，可能含口徑調整）。
- 目前環境無法連線官方 API，TPEx 歷史指數回應格式、日期參數及 HTML 日期標題需在首次 GitHub run 驗證。解析失敗會停止，不會估算。歷史種子首日融資日變動仍空白。
- 波段沿用原版：全期最低收盤及其後最高收盤，並非完整局部轉折演算法。
- 網站與 CSV 公開；勿上傳帳密或私人資訊。現有 ChatGPT 通知排程獨立，未自動串接此網址。
