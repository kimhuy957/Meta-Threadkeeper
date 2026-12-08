# Threadkeeper: an offline archive and viewer for your Facebook / Messenger data

[Tiếng Việt](README.md) · **English**

**Threadkeeper** (command-line tool: `fbvault.py`) turns a Facebook "Download your information" export into a **clean JSON archive** and a set of **offline web pages**. An export usually comes as many `.zip` parts, with garbled non-ASCII text and messages scattered across files. With Threadkeeper you can reread every conversation the way Messenger shows it, search without diacritics, browse statistics, and see "on this day" memories and yearly recaps.

Threadkeeper also merges **end-to-end encrypted messages** from Messenger's *"Download secure storage data"* export. The regular Facebook export does **not** include those messages.

- 🐍 Requires only **Python ≥ 3.9**, with **no third-party packages**
- 🔒 **Sends nothing to the Internet**: the generated HTML pages load no external libraries and open with a double-click
- 🌐 The user interface and command output are in **Vietnamese**. Text repair works for any language, because the export problem it fixes is not specific to Vietnamese

> This repository contains **only code and synthetic demo data** (10 conversations with invented names and content). It contains nobody's real data.

![Message viewer: a conversation whose end-to-end encrypted part is appended after the regular part](docs/images/viewer-e2ee.png)

*The message viewer on the demo data: the "Võ Thị Lan" conversation has a regular part and a 🔒 end-to-end encrypted part appended after it. More in [Screenshots](#screenshots-demo-data). The interface is in Vietnamese; captions below explain each page.*

---

## Table of contents

1. [Features](#1-features)
2. [Try it now with the demo data](#2-try-it-now-with-the-demo-data)
3. [Use it with your own Facebook data](#3-use-it-with-your-own-facebook-data)
4. [Commands](#4-commands)
5. [How end-to-end encrypted messages are merged](#5-how-end-to-end-encrypted-messages-are-merged)
6. [Output archive layout](#6-output-archive-layout)
7. [Updating when you have new data](#7-updating-when-you-have-new-data)
8. [Repository layout](#8-repository-layout)
9. [Security and privacy](#9-security-and-privacy)
10. [FAQ and troubleshooting](#10-faq-and-troubleshooting)
11. [Reading the Vietnamese output](#11-reading-the-vietnamese-output)
12. [License](#12-license)

---

## 1. Features

### Data processing

| Problem with the Facebook export | What Threadkeeper does |
|---|---|
| Non-ASCII text is garbled: `Nguy\u00e1\u00bb\u0085n` instead of `Nguyễn`. Facebook writes UTF-8 bytes as Latin-1 escapes | repairs **every** string in every file |
| The export is split into dozens of zip parts, and files are duplicated across parts | merges the parts and removes duplicate files and duplicate messages |
| End-to-end encrypted messages come in a separate download with a different format | reads the *secure storage* export and **appends it to the matching old conversation** as a second segment |
| One conversation is split over several `message_N.json` files, newest first | merges them, sorts oldest first, and gives each message a stable ID |
| Photos and videos are scattered across parts | indexes all media so the web pages link to the original files |
| Hard to tell whether anything is missing | `scan` reports before building, `verify` cross-checks after building, and every archive file has a SHA-256 checksum |

### Generated web pages (work offline)

| Page | Contents |
|---|---|
| `index.html` | home page: headline numbers, today's "on this day", links to every page |
| `viewer.html` | **message history** in a Messenger-like layout: conversation list, jump to a date, filter by sender, search inside a conversation, photos, videos and voice messages. Conversations with encrypted messages show 🔒² and are split into "Part 1/2 · regular messages" and "Part 2/2 · 🔒 encrypted messages" |
| `search.html` | search all messages in the browser: diacritics are optional, `"exact phrase"`, `-exclude`, `@"sender"`, filters by year or group |
| `dashboard.html` | statistics and charts: messages by month, hour and weekday, top contacts, close friends, ads and privacy, time spent on Facebook, logins, plus 30 detail tables (filter, sort, CSV export) |
| `memories.html` | **on this day**: a 366-day calendar; each day lists conversations, posts and new friends across the years |
| `recap.html` | **your year** ("Wrapped" style): messages, words, call minutes, top conversations, peak month and hour |
| `explorer.html` | browse every other JSON dataset (ads, logins, interests…) as tables, export CSV, view the raw JSON |

Light and dark themes; your choice is remembered across pages.

### Screenshots (demo data)

Every screenshot below comes from an archive built from the synthetic demo data in this repository. You can reproduce them with [`run_demo.ps1`](#2-try-it-now-with-the-demo-data). The interface is in Vietnamese.

**Home (`index.html`)**: headline numbers, today's "on this day", links to every page.

![Home page](docs/images/home.png)

**Message history (`viewer.html`)**: conversation list on the left (🔒² = two-part conversation), messages grouped by day on the right. The "Phần 1/2 · Tin nhắn thường" bar ("Part 1/2 · regular messages") shows which part you are reading, with a button to jump to the other part.

![Message history, regular part](docs/images/viewer.png)

**Full-text search (`search.html`)**: typing `da lat` still matches "Đà Lạt"; results are grouped by conversation, and clicking one opens that exact message.

![Diacritic-insensitive search](docs/images/search.png)

**Statistics (`dashboard.html`)**: overview cards and messages sent/received per month (click a month to open its conversations), with many more sections further down.

![Statistics dashboard](docs/images/dashboard.png)

**On this day (`memories.html`)**: a 366-day calendar shaded by how many years have memories; each day lists conversations and message excerpts across the years.

![On this day](docs/images/memories.png)

**Your year (`recap.html`)**: a "Wrapped"-style yearly summary with year-over-year comparison, top conversations and top senders.

![Yearly recap](docs/images/recap.png)

**Data explorer (`explorer.html`)**: browse every other JSON dataset in the export (friends, posts, logins…) as a table or as raw JSON.

![Data explorer](docs/images/explorer.png)

---

## 2. Try it now with the demo data

```powershell
git clone https://github.com/kimhuy957/Meta-Threadkeeper.git threadkeeper
cd threadkeeper
powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
```

The script regenerates the demo data, runs `scan`, `build` and `verify`, then opens `demo\vault\index.html`.

To run the steps by hand (Windows, macOS or Linux; on macOS/Linux use `python3` and `/`):

```powershell
python demo\make_demo.py                                   # generate demo\data (10 fake conversations)
python fbvault\fbvault.py scan   --src demo\data           # pre-flight check, writes nothing
python fbvault\fbvault.py build  --src demo\data --out demo\vault
python fbvault\fbvault.py verify --out demo\vault --media  # cross-check the archive
start demo\vault\index.html
```

The demo data covers each case the tool handles:

| Conversation (fake) | Type | Demonstrates |
|---|---|---|
| Nguyễn Văn An, Trần Thị Bình | `inbox`, one-to-one | photos, reactions, a call |
| Lớp A1 thân yêu, Team dự án Demo | `inbox`, group | multi-person groups |
| Lê Hoàng Cường | `archived_threads` | archived chat |
| Phạm Minh Đức | `message_requests` | message request |
| Võ Thị Lan | `e2ee_cutover` + encrypted file | **two-segment conversation**: regular, then encrypted, with a photo and a link |
| Đặng Quốc Em | `e2ee_cutover` + encrypted file | 4 encrypted messages that **duplicate** regular ones are dropped |
| Bùi Thu Hà, Ngô Thanh Hải | encrypted export only | become **new conversations** of kind `e2ee_storage`; include an unsent message and photos |
| Trịnh Mai | empty encrypted file | skipped |

Expected `scan` result: `10 cuộc trò chuyện, 443 tin = thường 345 + mã hoá 98`, meaning 10 conversations and 443 messages: 345 regular plus 98 encrypted.

The regular-export part of the demo is written with **Facebook's exact encoding bug** (`\u00e1\u00bb…`), so you can see the text repair at work.

---

## 3. Use it with your own Facebook data

### Step 1: download your data

**① "Download your information"** (regular messages, posts, friends, comments, logins…)
Facebook › Settings & privacy › Settings › **Accounts Center** › *Your information and permissions* › **Download your information**. Choose:
- Format: **JSON** (required; do not choose HTML)
- Media quality: **High**
- Date range: **All time**

After a few hours or days, Facebook sends links to several parts named `facebook-<account>-<date>-<code>.zip`.

**② End-to-end encrypted messages**
Since about 2024, most one-to-one Messenger chats are end-to-end encrypted, and those messages are **not** in export ①.
Messenger › Settings › **Privacy & safety** › *End-to-end encrypted chats* › **Message storage** › **Download secure storage data**. You get one or more `messages (N).zip` files. Each contains `<Name>_<n>.json` files and a `media/` folder.

> Facebook changes its menus often, so the exact wording above may differ on your account.

### Step 2: arrange the folders

Pick **one** layout:

```text
Layout A: data tree at the root          Layout B: one folder per zip part
D:\FB_data\                              D:\FB_data\
├── your_facebook_activity\              ├── facebook-name-01_12_2026-AbCd\
├── personal_information\                ├── facebook-name-01_12_2026-EfGh\
├── connections\                         ├── facebook-name-01_12_2026-...\
├── logged_information\                  └── messages\        ← encrypted export ②
├── ... (other folders from export ①)        ├── Nguyen Van A_1.json
└── messages\        ← encrypted export ②    └── media\
    ├── Nguyen Van A_1.json
    └── media\
```

- **Layout A**: extract *every* part of export ① into the same `D:\FB_data` (overwrite duplicates).
- **Layout B**: extract each part into its own sub-folder named `facebook-…`. The tool merges them and removes duplicates.
- Encrypted export ②: extract it into **one** sub-folder (we suggest `messages`). The `.json` files must sit **directly inside** that folder. The tool detects the folder automatically.
- The repository (code) can live anywhere, for example `D:\threadkeeper`.

### Step 3: check, build, verify

```powershell
python D:\threadkeeper\fbvault\fbvault.py scan   --src D:\FB_data
python D:\threadkeeper\fbvault\fbvault.py build  --src D:\FB_data --out D:\FB_data\vault
python D:\threadkeeper\fbvault\fbvault.py verify --out D:\FB_data\vault --media
```

`scan` prints a **"KIỂM TRA NHANH TIN NHẮN — 2 NHÓM"** report (quick message check, 2 groups). It shows regular and encrypted message counts, which conversations get two segments, duplicates, missing media, and the expected total. Read it before building. [docs/RERUN_GUIDE.md](docs/RERUN_GUIDE.md#3-pre-flight-check-scan-read-only) explains each line in English.

`build` runs in 6 steps and takes about 4 minutes for roughly 30 GB and 1 million messages.

### Step 4: open

Double-click `D:\FB_data\vault\index.html`. Photos and videos are loaded from the source folder through relative paths, so **do not move `D:\FB_data`** after building.

---

## 4. Commands

Syntax: `python fbvault/fbvault.py [--tz HOURS] <command> [options]`. `--tz` is the time zone used for statistics (default `7`, i.e. UTC+7) and must come **before** the command name.

| Command | What it does | Main options |
|---|---|---|
| `scan --src DIR` | inventory of parts, sizes and duplicate files; two-group message check. **Read-only** | `--e2ee DIR` (repeatable) · `--json FILE` writes the full report · `--no-messages` skips the message check |
| `build --src DIR --out DIR` | builds the archive and all HTML pages | `--e2ee DIR` · `--zips DIR` (where the original zips are; used only for size statistics) |
| `verify --out DIR` | checks archive checksums, recounts messages per conversation, checks segment order | `--media` also checks that original media files still exist |
| `search --out DIR "query"` | diacritic-insensitive message search in the terminal | `--sender` · `--thread` · `--since YYYY-MM-DD` · `--until` · `--limit` · `--full` |
| `export-thread --out DIR <id>` | exports one conversation as HTML (with photos and videos) or TXT into `vault/exports/` | `--format html\|txt`. `<id>` is part of the thread_id (e.g. `nguyenvanan`) or the exact display title |
| `report --out DIR` | regenerates the HTML pages (after you edit a template) without re-reading the data | |
| `index --out DIR` | rebuilds the diacritic-free search index (`build` already does this) | |
| `consolidate --src DIR --dest DIR` | merges many `facebook-*` parts into a single tree, removing duplicates | `--mode hardlink` (default, uses no extra space) \| `copy` |

Examples:

```powershell
python fbvault\fbvault.py search --out D:\FB_data\vault "hop lop" --since 2020-01-01 --sender "Hai"
python fbvault\fbvault.py export-thread --out D:\FB_data\vault nguyenvanan --format html
python fbvault\fbvault.py --tz -5 build --src D:\FB_data --out D:\FB_data\vault
```

---

## 5. How end-to-end encrypted messages are merged

When Messenger switches a one-to-one chat to end-to-end encryption, export ① keeps only the messages from **before** the switch (folder `e2ee_cutover`). Later messages are only in export ②. Threadkeeper handles this as follows:

- **Merge only when certain**: an encrypted file is appended to an old conversation only when there is **exactly one** encrypted file and **exactly one** old conversation with the **same participant list**.
- **Two segments, never interleaved**: a merged conversation is still *one* conversation, but its messages form two separate blocks, each sorted by time. The block whose first message is earlier comes first. The `segments` field records `origin` (`export` / `e2ee_storage`), `start`, `count`, `first`, `last`.
- **De-duplication**: an encrypted message whose ID matches a regular message is dropped (the regular copy is kept). Messages from the encrypted export carry `"origin": "e2ee_storage"`.
- **No guessing**: if there is no old conversation, or names **collide** (several people share a display name, or one name has several files), the encrypted file becomes a **new conversation** of kind `e2ee_storage`. The tool does this on purpose so it never joins two different people. The list, with reasons, is in `inventory.json › e2ee_storage › merged / new`.
- **Missing participants**: export ② sometimes omits group members. The tool adds them from the list of senders, so a group is never mistaken for a one-to-one chat.
- **Limitation**: export ② contains only what Messenger has backed up, so there may be a **gap** between the last message in `e2ee_cutover` and the first message in secure storage.

---

## 6. Output archive layout

| Path inside `vault/` | Contents |
|---|---|
| `manifest.json` | versions, sources, key numbers, **SHA-256 of every archive file** |
| `catalog.json` | every dataset: record count, time range, distribution by year |
| `inventory.json` | parts, duplicate files, sizes; encrypted-message merge report (`e2ee_storage`) |
| `messages/threads.json` | conversation list (metadata only) |
| `messages/threads/<kind>/<id>.json` | all messages of one conversation, following [`fbvault/schema/thread.schema.json`](fbvault/schema/thread.schema.json) |
| `messages/messages.ndjson` | one message per line, ready for DuckDB, SQLite or Elasticsearch |
| `messages/messages.fold.txt` | diacritic-free search index (line N ↔ message N) |
| `data/<original path>.json` | every other Facebook JSON file, structure kept, text repaired |
| `media/index.ndjson` | media index: `uri` → containing part, size, kind, number of copies |
| `stats.json` | numbers behind the dashboard |
| `viewer/`, `search/`, `memories/`, `explorer/` | compact data for the HTML pages (loadable over `file://`) |
| `*.html` | the pages listed in [section 1](#generated-web-pages-work-offline) |
| `exports/` | output of `export-thread` |

Media is **not** copied into the archive; the archive points to the original files.

Advanced queries with [DuckDB](https://duckdb.org) (optional):

```sql
SELECT strftime(to_timestamp(ts/1000), '%Y') AS year, count(*) AS messages
FROM read_ndjson_auto('D:/FB_data/vault/messages/messages.ndjson')
WHERE from_me GROUP BY 1 ORDER BY 1;
```

---

## 7. Updating when you have new data

When you download a new Facebook export or new encrypted messages, follow **[docs/RERUN_GUIDE.md](docs/RERUN_GUIDE.md)**. The three most important rules:

1. Keep **only one** encrypted-message folder, from your **latest** download.
2. A new Facebook export must cover **"All time"** and **replace** the old one, never be mixed with it.
3. Back up the old archive **outside** the data folder.

---

## 8. Repository layout

```text
.
├── README.md                  ← Vietnamese documentation
├── README.en.md               ← this file
├── LICENSE                    ← MIT
├── run_demo.ps1               ← one-command demo (Windows)
├── .gitignore                 ← keeps real data and archives out of git
├── docs/
│   ├── HUONG_DAN_CHAY_LAI.md  ← update procedure (Vietnamese)
│   ├── RERUN_GUIDE.md         ← update procedure (English)
│   └── images/                ← screenshots taken from the demo data
├── fbvault/
│   ├── fbvault.py             ← main program (CLI)
│   ├── fbvault_plus.py        ← extended statistics + index/search/memories/recap/explorer pages
│   ├── *_template.html        ← page templates (plain HTML/CSS/JS, no external libraries)
│   └── schema/thread.schema.json
└── demo/
    ├── make_demo.py           ← synthetic data generator (deterministic)
    └── data/                  ← 10 fake conversations: regular export + encrypted export (messages/)
```

To change the UI, edit `fbvault/*_template.html` and run `report --out <archive>`. There is no need to rebuild.

---

## 9. Security and privacy

- Threadkeeper opens **no** network connections and collects nothing. All pages run locally.
- The `vault/` archive holds **all of your messages in an easy-to-read form**. Treat it as sensitive data: keep it on an encrypted drive (BitLocker, FileVault, VeraCrypt), follow the 3-2-1 backup rule, and **never** push it to git, public cloud storage or a shared link.
- `.gitignore` already blocks `vault/`, Facebook data folders at the repo root, `*.zip` and `kiem_tra*.json` reports. Run `git status` before every commit to make sure nothing unexpected is staged.
- The Facebook export also includes login IP addresses, emails, phone numbers and your friend list. All of that ends up in the archive under `data/`.

---

## 10. FAQ and troubleshooting

| Symptom | Fix |
|---|---|
| `Không tìm thấy thư mục facebook-* trong …` (no `facebook-*` folder found) | `--src` must contain `your_facebook_activity` (layout A) or `facebook-*` folders (layout B). Usually the zip was extracted into one extra nested folder |
| `[Nhóm 2] (không tìm thấy thư mục …)` (encrypted folder not found) | the encrypted `.json` files are not directly inside a sub-folder of `--src`; pass `--e2ee <folder>` |
| `--e2ee …: không phải thư mục tin nhắn mã hoá` (not an encrypted-message folder) | you pointed at the parent folder or at `media/` |
| An encrypted chat became a new conversation instead of being merged | check `inventory.json › e2ee_storage › new › why`. If two encrypted folders exist, remove the old one |
| Photos or videos do not show | the data folder was moved after building; build again |
| Garbled text in the Windows console | run `chcp 65001` first, or use Windows Terminal |
| `run_demo.ps1 cannot be loaded … execution policy` | run `powershell -ExecutionPolicy Bypass -File .\run_demo.ps1` |
| Old export in HTML format | not supported; download again in **JSON** format |
| `ValueError: path is on mount 'F:', start on mount 'C:'` | `--out` must be on the **same drive** as `--src` (pages link to media with relative paths) |
| Statistics by hour look shifted | set your time zone: `python fbvault\fbvault.py --tz <hours> build …` |

---

## 11. Reading the Vietnamese output

Commands print Vietnamese. The lines you will check most:

| Output | Meaning |
|---|---|
| `Chủ tài khoản:` | account owner (read from your profile) |
| `[Nhóm 1] Tin nhắn THƯỜNG` | group 1: regular messages from export ① |
| `[Nhóm 2] Tin nhắn MÃ HOÁ ĐẦU-CUỐI` | group 2: end-to-end encrypted messages from export ② |
| `cuộc` / `tin` / `file` | conversations / messages / files |
| `bỏ … trùng` | … duplicates dropped |
| `thiếu file` / `rỗng` | missing files / empty |
| `[Ghép] … cuộc có 2 phần` | merge: … conversations with two segments |
| `thường trước` / `mã hoá trước` | regular first / encrypted first |
| `chồng lấn thời gian` | the two segments overlap in time |
| `cuộc mới … trùng tên` / `không có cuộc trò chuyện cũ` | new conversation because of a name collision / no old conversation |
| `[Dự kiến trong kho] … = thường … + mã hoá …` | expected archive totals = regular + encrypted |
| `Bước N/6` · `Hoàn tất` | build step N of 6 · done |
| `Kho: … thiếu 0, sai 0` | archive: 0 missing, 0 checksum mismatches |
| `Tin nhắn: … lỗi 0` · `Media lỗi/thiếu: 0` | messages: 0 errors · media broken/missing: 0 |

---

## 12. License

[MIT](LICENSE). You may use, modify and redistribute this software freely, provided the copyright notice is kept.
