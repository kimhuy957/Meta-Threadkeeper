# Re-running Threadkeeper when you have new data

[Tiếng Việt](HUONG_DAN_CHAY_LAI.md) · **English**

This guide is for people who **have built an archive once** and now have a new Facebook export or new end-to-end encrypted messages. If this is your first run, read the [README](../README.en.md) first.

The commands below use **PowerShell** and three variables. Edit these three lines for your machine and paste them into the PowerShell window before running anything else:

```powershell
$TOOL = "D:\threadkeeper\fbvault\fbvault.py"   # fbvault.py from this repository
$SRC  = "D:\FB_data"                       # folder with the extracted Facebook data
$OUT  = "D:\FB_data\vault"                 # output archive folder
```

`$OUT` must be on the **same drive** as `$SRC`, because the pages link to media with relative paths.

(macOS/Linux: use `TOOL=…`, `SRC=…`, `OUT=…`, `python3 "$TOOL" …`, and the equivalent `mv` / `unzip` commands.)

There are two data sources, and you can update each one independently:

| Source | Where to get it | Where it goes inside `$SRC` |
|---|---|---|
| **① "Download your information"** (regular messages, posts, friends, logins…) | Facebook › Settings › Accounts Center › *Your information and permissions* › *Download your information* | the folders `your_facebook_activity`, `personal_information`, `connections`, … directly in `$SRC`, **or** one `facebook-*` folder per zip part |
| **② End-to-end encrypted messages** | Messenger › *Privacy & safety* › *End-to-end encrypted chats* › *Message storage* › *Download secure storage data* | one sub-folder, e.g. `$SRC\messages`, holding the `<Name>_<n>.json` files and a `media` folder directly |

---

## 0. Three things you must NOT do

1. **Do not keep two encrypted-message folders at once** (e.g. `messages` and `messages_new`). The tool picks up *every* sub-folder of `<Name>_<n>.json` files. When it finds two files for the same person, it treats them as a "name collision", **does not merge** them into the old conversation, and creates separate conversations instead. Keep **one** folder, from your **latest** download.
2. **Do not download a Facebook export for a limited date range** and mix it with the old one. When two files share a path (e.g. `inbox/abc_123/message_1.json`), the tool keeps only the **larger** file, so the messages in the other file are lost. Always choose **"All time"** and **replace** the old export completely.
3. **Do not keep a backup of the old archive inside `$SRC`** (e.g. `$SRC\vault_old`). The tool skips only folders named `vault`, `fbvault`, `New folder`, `.claude` and `__pycache__`. Any other folder is read as Facebook data. Back up to a location **outside** `$SRC`.

---

## 1. Back up the current archive (optional)

```powershell
New-Item -ItemType Directory -Force D:\vault_backup
Move-Item $OUT "D:\vault_backup\vault_$(Get-Date -Format yyyyMMdd)"
```

`build` overwrites `messages/`, `viewer/` and `data/` in the archive. Skip this step if you do not need the old archive.

## 2A. You have new encrypted messages

1. Download *secure storage data* in Messenger. You get one or more `messages (N).zip` files. Each holds `*.json` files at its root and a `media/` folder.
   - Several zips from **the same download**: extract all of them into **the same folder**.
   - Zips from **different downloads**: use **only the newest**. Secure storage always contains everything Messenger has backed up, so a newer download usually has more JSON files.
2. Replace the old folder:

```powershell
Move-Item "$SRC\messages" "D:\vault_backup\messages_old_$(Get-Date -Format yyyyMMdd)"
Expand-Archive -LiteralPath "D:\Downloads\messages (3).zip" -DestinationPath "$SRC\messages"
```

## 2B. You have a new "Download your information" export

When requesting it, choose **JSON**, **High** media quality, **All time**, and select every category. Facebook sends several parts named `facebook-<account>-<date>-<code>.zip`.

**Option 1: replace in place** (data tree directly in `$SRC`):

```powershell
$old = "D:\vault_backup\fb_old_$(Get-Date -Format yyyyMMdd)"
New-Item -ItemType Directory -Force $old
Get-ChildItem $SRC -Directory |
  Where-Object { $_.Name -notin 'fbvault','messages','vault' } |
  Move-Item -Destination $old
Get-ChildItem "D:\Downloads\facebook-*.zip" | ForEach-Object {
  Expand-Archive -LiteralPath $_.FullName -DestinationPath $SRC -Force }
```

**Option 2: new folder, one sub-folder per part** (leaves the old data untouched):

```powershell
$SRC = "D:\FB_$(Get-Date -Format yyyyMMdd)"; $OUT = "$SRC\vault"
New-Item -ItemType Directory -Force $SRC
Get-ChildItem "D:\Downloads\facebook-*.zip" | ForEach-Object {
  Expand-Archive -LiteralPath $_.FullName -DestinationPath (Join-Path $SRC $_.BaseName) }
# then put the encrypted-message folder (section 2A) at $SRC\messages
```

The tool detects the `facebook-*` folders, merges them and removes duplicate files across parts.

---

## 3. Pre-flight check (`scan`, read-only)

```powershell
python $TOOL scan --src $SRC --json "D:\vault_backup\check_$(Get-Date -Format yyyyMMdd).json"
```

Read the **"KIỂM TRA NHANH TIN NHẮN — 2 NHÓM"** (quick message check) section at the end:

| Report line | Expected | If not |
|---|---|---|
| `Chủ tài khoản:` (account owner) | your name | `personal_information/profile_information/profile_information.json` is missing |
| `[Nhóm 1] Tổng: … → <date>` (group 1 total, regular messages) | the last date is close to the download date | export ① is outdated or a part is missing |
| `[Nhóm 2] Thư mục:` (group 2 folder, encrypted) | **exactly one** line | several lines = you broke rule 1. "không tìm thấy" (not found) = the JSON files sit one folder too deep; or use `--e2ee` |
| `[Nhóm 2] … file` | ≥ last time | you are using an older download |
| `Media: … thiếu file` (missing files) | 0 or very few | `media/` was not extracted, or a zip part is missing |
| `[Ghép] … trùng tên` (merge: name collision) | few | unusually many = two encrypted folders exist |
| `[Dự kiến trong kho]` (expected in archive) | total messages ≥ last time | — |

Write down the `[Dự kiến trong kho]` total so you can compare it in step 5.

## 4. Build the archive

```powershell
python $TOOL build --src $SRC --out $OUT
```

- Encrypted folder outside `$SRC`: add `--e2ee "<folder>"` (repeatable).
- Time zone (default +7): `python $TOOL --tz 7 build …`. The option goes **before** the command name.

## 5. Verify

```powershell
python $TOOL verify --out $OUT --media
```

You should see `thiếu 0, sai 0` (0 missing, 0 mismatched) and `lỗi 0` (0 errors). The message total should equal `[Dự kiến trong kho]` from step 3.

## 6. Open the result

```powershell
Start-Process "$OUT\index.html"
```

Photos and videos are loaded directly from `$SRC`, so **do not move `$SRC`** after building. If you move it, build again.

## 7. Common problems

| Symptom | Fix |
|---|---|
| `Không tìm thấy thư mục facebook-* trong …` (no `facebook-*` folder found) | `$SRC` contains neither `your_facebook_activity` nor `facebook-*`; the zip was probably extracted one folder too deep |
| `--e2ee …: không phải thư mục tin nhắn mã hoá` (not an encrypted-message folder) | you pointed at the parent folder or at `media/` |
| An encrypted chat became a new conversation instead of being merged | check `$OUT\inventory.json` › `e2ee_storage` › `new` › `why` |
| Photos do not show | the source data was moved; build again |
| Garbled text in the console | `chcp 65001`, or use Windows Terminal |
| Gap in messages around the switch to encryption | a Facebook limitation: secure storage contains only what was backed up |

## Summary

```powershell
python $TOOL scan   --src $SRC
python $TOOL build  --src $SRC --out $OUT
python $TOOL verify --out $OUT --media
Start-Process "$OUT\index.html"
```
