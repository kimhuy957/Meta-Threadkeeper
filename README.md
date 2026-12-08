# Threadkeeper — Kho sao lưu & trình xem dữ liệu Facebook / Messenger (chạy offline)

**Tiếng Việt** · [English](README.en.md)

**Threadkeeper** (công cụ dòng lệnh `fbvault.py`) biến bản tải xuống dữ liệu Facebook (nhiều file `.zip`, tiếng Việt bị lỗi mã hoá, tin nhắn rải rác) thành một **kho JSON gọn gàng** và một bộ **trang web đọc offline**: đọc lại toàn bộ tin nhắn như Messenger, tìm kiếm không dấu, thống kê, "ngày này năm xưa", tổng kết năm.

Công cụ ghép được cả **tin nhắn mã hoá đầu-cuối** (bản *"Tải xuống dữ liệu lưu trữ an toàn"* của Messenger), là phần mà bản tải "Thông tin của bạn" của Facebook **không có**.

- 🐍 Chỉ cần **Python ≥ 3.9**, **không cài thêm thư viện nào**
- 🔒 **Không gửi dữ liệu ra Internet**: trang HTML không tải thư viện ngoài, mở trực tiếp bằng nhấp đúp
- 🇻🇳 Giao diện và thông báo bằng tiếng Việt

> Repo này **chỉ có code và dữ liệu demo giả lập** (10 cuộc trò chuyện với tên và nội dung bịa). Không có dữ liệu thật của ai.

![Trang xem tin nhắn: cuộc trò chuyện có phần tin nhắn mã hoá đầu-cuối được nối vào sau phần tin nhắn thường](docs/images/viewer-e2ee.png)

*Trang xem tin nhắn với dữ liệu demo: cuộc trò chuyện "Võ Thị Lan" gồm phần tin nhắn thường và phần 🔒 tin nhắn mã hoá đầu-cuối được nối vào sau. Xem thêm ở [Ảnh minh hoạ](#ảnh-minh-hoạ-dữ-liệu-demo).*

---

## Mục lục

1. [Tính năng](#1-tính-năng)
2. [Chạy thử ngay với dữ liệu demo](#2-chạy-thử-ngay-với-dữ-liệu-demo)
3. [Dùng với dữ liệu Facebook của bạn](#3-dùng-với-dữ-liệu-facebook-của-bạn)
4. [Các lệnh](#4-các-lệnh)
5. [Tin nhắn mã hoá đầu-cuối được ghép thế nào](#5-tin-nhắn-mã-hoá-đầu-cuối-được-ghép-thế-nào)
6. [Cấu trúc kho kết quả](#6-cấu-trúc-kho-kết-quả)
7. [Cập nhật khi có dữ liệu mới](#7-cập-nhật-khi-có-dữ-liệu-mới)
8. [Cấu trúc repo](#8-cấu-trúc-repo)
9. [Bảo mật & quyền riêng tư](#9-bảo-mật--quyền-riêng-tư)
10. [Câu hỏi thường gặp / sự cố](#10-câu-hỏi-thường-gặp--sự-cố)
11. [Giấy phép](#11-giấy-phép)

---

## 1. Tính năng

### Xử lý dữ liệu

| Vấn đề của bản tải Facebook | Threadkeeper làm gì |
|---|---|
| Tiếng Việt bị lỗi: `Nguy\u00e1\u00bb\u0085n` thay vì `Nguyễn` | sửa ở **mọi** chuỗi, mọi file |
| Dữ liệu chia thành hàng chục phần zip, file trùng lặp giữa các phần | gộp các phần, chống trùng file và trùng tin nhắn |
| Tin nhắn mã hoá đầu-cuối nằm ở bản tải riêng, định dạng khác | đọc bản *lưu trữ an toàn*, **nối vào đúng cuộc trò chuyện cũ** thành phần thứ 2 |
| Tin một cuộc trò chuyện bị chia nhiều file `message_N.json`, mới nhất trước | gộp, sắp tăng dần theo thời gian, ID tin nhắn ổn định |
| Ảnh/video rải ở nhiều phần | lập chỉ mục media, trang web trỏ đúng tới file gốc |
| Khó kiểm chứng đủ / thiếu | `scan` báo cáo trước khi dựng, `verify` đối chiếu sau khi dựng, mọi file kho có checksum SHA-256 |

### Các trang web sinh ra (mở offline)

| Trang | Nội dung |
|---|---|
| `index.html` | trang chủ: con số nổi bật, "ngày này năm xưa" của hôm nay, lối vào mọi trang |
| `viewer.html` | **đọc lịch sử tin nhắn** kiểu Messenger: danh sách cuộc trò chuyện, nhảy tới ngày, lọc người gửi, tìm trong cuộc, ảnh/video/ghi âm. Cuộc có tin mã hoá hiện 🔒² và chia "Phần 1/2 · Tin nhắn thường", "Phần 2/2 · 🔒 Tin nhắn mã hoá" |
| `search.html` | tìm trong toàn bộ tin nhắn ngay trên trình duyệt: không dấu vẫn khớp, `"cụm từ"`, `-loại trừ`, `@"người gửi"`, lọc năm/nhóm |
| `dashboard.html` | thống kê và biểu đồ: tin theo tháng/giờ/thứ, người nhắn nhiều nhất, bạn thân, quảng cáo & quyền riêng tư, thời gian dùng Facebook, đăng nhập… kèm 30 bảng chi tiết (lọc, sắp xếp, tải CSV) |
| `memories.html` | **ngày này năm xưa**: lịch 366 ngày, mỗi ngày là các cuộc trò chuyện, bài viết, bạn mới qua từng năm |
| `recap.html` | **năm của bạn** (kiểu "Wrapped"): số tin, số từ, phút gọi, top cuộc trò chuyện, tháng/giờ cao điểm |
| `explorer.html` | duyệt mọi bộ JSON khác (quảng cáo, đăng nhập, sở thích…) dạng bảng, tải CSV, xem JSON gốc |

Giao diện sáng/tối, nhớ lựa chọn cho mọi trang.

### Ảnh minh hoạ (dữ liệu demo)

Mọi ảnh dưới đây chụp từ kho dựng bằng dữ liệu demo giả lập trong repo. Bạn có thể tự tạo lại bằng [`run_demo.ps1`](#2-chạy-thử-ngay-với-dữ-liệu-demo).

**Trang chủ (`index.html`)**: con số nổi bật, "ngày này năm xưa" của hôm nay, lối vào mọi trang.

![Trang chủ](docs/images/home.png)

**Lịch sử tin nhắn (`viewer.html`)**: danh sách cuộc trò chuyện bên trái (🔒² = cuộc có 2 phần), tin nhắn theo ngày bên phải. Thanh "Phần 1/2 · Tin nhắn thường" cho biết đang đọc phần nào, kèm nút chuyển sang phần kia.

![Lịch sử tin nhắn, phần tin nhắn thường](docs/images/viewer.png)

**Tìm kiếm toàn bộ (`search.html`)**: gõ `da lat` vẫn khớp "Đà Lạt"; kết quả gom theo cuộc trò chuyện, nhấp để mở đúng tin nhắn.

![Tìm kiếm không dấu](docs/images/search.png)

**Thống kê (`dashboard.html`)**: tổng quan, tin nhắn đã gửi/nhận theo tháng (nhấp một tháng để mở cuộc trò chuyện), và nhiều mục khác bên dưới.

![Dashboard thống kê](docs/images/dashboard.png)

**Ngày này năm xưa (`memories.html`)**: lịch 366 ngày tô màu theo số năm có kỷ niệm; mỗi ngày hiện các cuộc trò chuyện và trích đoạn qua từng năm.

![Ngày này năm xưa](docs/images/memories.png)

**Năm của bạn (`recap.html`)**: tổng kết từng năm kiểu "Wrapped", so sánh với năm trước, top cuộc trò chuyện và người nhắn nhiều nhất.

![Tổng kết năm](docs/images/recap.png)

**Khám phá dữ liệu (`explorer.html`)**: duyệt mọi bộ JSON khác của bản tải (bạn bè, bài viết, đăng nhập…) dạng bảng hoặc JSON gốc.

![Khám phá dữ liệu](docs/images/explorer.png)

---

## 2. Chạy thử ngay với dữ liệu demo

```powershell
git clone https://github.com/kimhuy957/Meta-Threadkeeper.git threadkeeper
cd threadkeeper
powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
```

Script sẽ: sinh lại dữ liệu demo → `scan` → `build` → `verify` → mở `demo\vault\index.html`.

Chạy tay từng bước (Windows, macOS, Linux đều được; trên macOS/Linux dùng `python3` và dấu `/`):

```powershell
python demo\make_demo.py                                   # sinh demo\data (10 cuộc trò chuyện giả)
python fbvault\fbvault.py scan   --src demo\data           # kiểm tra trước, không ghi gì
python fbvault\fbvault.py build  --src demo\data --out demo\vault
python fbvault\fbvault.py verify --out demo\vault --media  # đối chiếu kho
start demo\vault\index.html
```

Bộ demo được thiết kế để thấy mọi tình huống:

| Cuộc trò chuyện (giả) | Loại | Minh hoạ |
|---|---|---|
| Nguyễn Văn An, Trần Thị Bình | `inbox`, 1-1 | ảnh, cảm xúc, cuộc gọi |
| Lớp A1 thân yêu, Team dự án Demo | `inbox`, nhóm | nhóm nhiều người |
| Lê Hoàng Cường | `archived_threads` | chat đã lưu trữ |
| Phạm Minh Đức | `message_requests` | tin nhắn chờ |
| Võ Thị Lan | `e2ee_cutover` + file mã hoá | **cuộc có 2 phần**: thường → mã hoá, có ảnh và link |
| Đặng Quốc Em | `e2ee_cutover` + file mã hoá | 4 tin mã hoá **trùng** tin thường bị lọc |
| Bùi Thu Hà, Ngô Thanh Hải | chỉ có trong bản mã hoá | thành **cuộc mới** `e2ee_storage`, tin đã thu hồi, ảnh |
| Trịnh Mai | file mã hoá rỗng | bị bỏ qua |

Kết quả mong đợi của `scan`: `10 cuộc trò chuyện, 443 tin = thường 345 + mã hoá 98`.

Dữ liệu bản tải thường trong demo được ghi **đúng kiểu lỗi mã hoá của Facebook** (`\u00e1\u00bb…`), để bạn thấy công cụ sửa tiếng Việt.

---

## 3. Dùng với dữ liệu Facebook của bạn

### Bước 1 — Tải dữ liệu

**① Bản "Thông tin của bạn"** (tin nhắn thường, bài viết, bạn bè, bình luận, đăng nhập…)
Facebook › Cài đặt & quyền riêng tư › Cài đặt › **Trung tâm tài khoản** › *Thông tin của bạn và quyền* › **Tải xuống thông tin của bạn**. Chọn:
- Định dạng: **JSON** (bắt buộc, không chọn HTML)
- Chất lượng phương tiện: **Cao**
- Khoảng thời gian: **Toàn bộ thời gian**

Facebook gửi link tải nhiều phần `facebook-<tài khoản>-<ngày>-<mã>.zip` sau vài giờ đến vài ngày.

**② Tin nhắn mã hoá đầu-cuối** (từ khoảng 2024, đa số chat 1-1 trên Messenger đã mã hoá, và các tin này **không** có trong bản ①)
Messenger › Cài đặt › **Quyền riêng tư & an toàn** › *Đoạn chat được mã hoá đầu-cuối* › **Lưu trữ tin nhắn** › **Tải xuống dữ liệu lưu trữ an toàn**. Bạn nhận một hoặc vài file `messages (N).zip`, mỗi file gồm các `<Tên>_<n>.json` và thư mục `media/`.

### Bước 2 — Sắp xếp thư mục

Chọn **một** trong hai cách:

```text
Cách A: cây dữ liệu ở gốc                Cách B: mỗi phần zip một thư mục
D:\FB_data\                              D:\FB_data\
├── your_facebook_activity\              ├── facebook-ten-01_12_2026-AbCd\
├── personal_information\                ├── facebook-ten-01_12_2026-EfGh\
├── connections\                         ├── facebook-ten-01_12_2026-...\
├── logged_information\                  └── messages\        ← bản mã hoá ②
├── ... (các thư mục khác của bản ①)         ├── Nguyễn Văn A_1.json
└── messages\        ← bản mã hoá ②          └── media\
    ├── Nguyễn Văn A_1.json
    └── media\
```

- **Cách A**: giải nén *mọi* phần zip ① vào cùng `D:\FB_data` (file trùng thì ghi đè).
- **Cách B**: giải nén mỗi phần vào thư mục con tên `facebook-…`. Công cụ tự gộp và bỏ trùng.
- Bản mã hoá ②: giải nén vào **một** thư mục con bất kỳ (khuyên đặt tên `messages`). Các file `.json` phải nằm **ngay trong** thư mục đó. Công cụ tự nhận ra thư mục này.
- Đặt repo (code) ở đâu cũng được, ví dụ `D:\threadkeeper`.

### Bước 3 — Kiểm tra, dựng kho, kiểm chứng

```powershell
python D:\threadkeeper\fbvault\fbvault.py scan   --src D:\FB_data
python D:\threadkeeper\fbvault\fbvault.py build  --src D:\FB_data --out D:\FB_data\vault
python D:\threadkeeper\fbvault\fbvault.py verify --out D:\FB_data\vault --media
```

`scan` in báo cáo **"KIỂM TRA NHANH TIN NHẮN — 2 NHÓM"**: số tin thường, tin mã hoá, cuộc nào được ghép 2 phần, tin trùng, media thiếu, tổng tin dự kiến. Đọc kỹ bảng này trước khi build. [docs/HUONG_DAN_CHAY_LAI.md](docs/HUONG_DAN_CHAY_LAI.md#3-kiểm-tra-trước-scan-chỉ-đọc) giải thích từng dòng.

`build` có 6 bước. Với khoảng 30 GB / 1 triệu tin nhắn, mất cỡ 4 phút.

### Bước 4 — Mở

Nhấp đúp `D:\FB_data\vault\index.html`. Ảnh/video được nạp từ thư mục gốc qua đường dẫn tương đối, nên **giữ nguyên vị trí `D:\FB_data`** sau khi build.

---

## 4. Các lệnh

Cú pháp: `python fbvault/fbvault.py [--tz GIỜ] <lệnh> [tuỳ chọn]`. `--tz` là múi giờ dùng cho thống kê, mặc định `7` (UTC+7), và phải đặt **trước** tên lệnh.

| Lệnh | Việc làm | Tuỳ chọn chính |
|---|---|---|
| `scan --src DIR` | kiểm kê phần, dung lượng, file trùng; kiểm tra tin nhắn 2 nhóm. **Chỉ đọc** | `--e2ee DIR` (lặp được) · `--json FILE` ghi báo cáo đầy đủ · `--no-messages` bỏ phần kiểm tra tin |
| `build --src DIR --out DIR` | dựng kho + toàn bộ trang HTML | `--e2ee DIR` · `--zips DIR` (nơi để zip gốc, chỉ để thống kê dung lượng) |
| `verify --out DIR` | kiểm checksum kho, đếm lại tin từng cuộc, thứ tự 2 phần | `--media` kiểm thêm file media gốc còn đủ |
| `search --out DIR "từ khoá"` | tìm tin nhắn không phân biệt dấu ngay trong cửa sổ lệnh | `--sender` · `--thread` · `--since YYYY-MM-DD` · `--until` · `--limit` · `--full` |
| `export-thread --out DIR <id>` | xuất 1 cuộc trò chuyện ra HTML (có ảnh/video) hoặc TXT vào `vault/exports/` | `--format html\|txt`. `<id>` là một phần của thread_id (ví dụ `nguyenvanan`) hoặc đúng tên hiển thị |
| `report --out DIR` | sinh lại các trang HTML (sau khi sửa template), không đọc lại dữ liệu | |
| `index --out DIR` | dựng lại chỉ mục tìm kiếm không dấu (`build` đã tự làm) | |
| `consolidate --src DIR --dest DIR` | gộp nhiều phần `facebook-*` thành một cây thư mục, bỏ trùng | `--mode hardlink` (mặc định, không tốn thêm dung lượng) \| `copy` |

Ví dụ:

```powershell
python fbvault\fbvault.py search --out D:\FB_data\vault "hop lop" --since 2020-01-01 --sender "Hải"
python fbvault\fbvault.py export-thread --out D:\FB_data\vault nguyenvanan --format html
python fbvault\fbvault.py --tz 9 build --src D:\FB_data --out D:\FB_data\vault
```

---

## 5. Tin nhắn mã hoá đầu-cuối được ghép thế nào

Khi Messenger chuyển một cuộc chat 1-1 sang mã hoá, bản tải ① chỉ giữ tin **trước** thời điểm chuyển (thư mục `e2ee_cutover`). Phần sau nằm ở bản ②. Threadkeeper xử lý như sau:

- **Ghép khi chắc chắn**: một file mã hoá được nối vào cuộc trò chuyện cũ khi có **đúng một** file mã hoá và **đúng một** cuộc cũ **cùng danh sách người tham gia**.
- **Hai phần, không trộn**: cuộc được ghép vẫn là *một* cuộc trò chuyện, nhưng tin chia thành 2 khối riêng, mỗi khối tăng dần theo thời gian. Khối có tin đầu sớm hơn đứng trước. Trường `segments` ghi `origin` (`export` / `e2ee_storage`), `start`, `count`, `first`, `last`.
- **Chống trùng**: tin mã hoá trùng ID với tin thường bị bỏ (giữ bản thường). Tin từ bản mã hoá có `"origin": "e2ee_storage"`.
- **Không đoán bừa**: khi không có cuộc cũ, hoặc **trùng tên** (nhiều người cùng tên hiển thị, nhiều file cho một tên), file mã hoá thành **cuộc mới** loại `e2ee_storage`. Công cụ cố ý không ghép để tránh nối nhầm hai người. Danh sách nằm ở `inventory.json › e2ee_storage › merged / new` (kèm lý do).
- **Thiếu người tham gia**: bản ② có khi ghi thiếu người trong nhóm. Công cụ bổ sung theo danh sách người gửi, nên nhóm không bị nối nhầm vào chat 1-1.
- **Giới hạn**: bản ② chỉ có những gì Messenger đã sao lưu, nên có thể còn **khoảng trống** giữa tin cuối của `e2ee_cutover` và tin đầu của bản lưu trữ.

---

## 6. Cấu trúc kho kết quả

| Đường dẫn trong `vault/` | Nội dung |
|---|---|
| `manifest.json` | phiên bản, nguồn, số liệu chính, **SHA-256 của mọi file trong kho** |
| `catalog.json` | danh mục mọi bộ dữ liệu: số bản ghi, khoảng thời gian, phân bố theo năm |
| `inventory.json` | kiểm kê phần, file trùng, dung lượng; báo cáo ghép tin mã hoá (`e2ee_storage`) |
| `messages/threads.json` | danh sách cuộc trò chuyện (chỉ metadata) |
| `messages/threads/<kind>/<id>.json` | toàn bộ tin của 1 cuộc, theo schema [`fbvault/schema/thread.schema.json`](fbvault/schema/thread.schema.json) |
| `messages/messages.ndjson` | mỗi dòng một tin nhắn, để nạp vào DuckDB/SQLite/Elasticsearch |
| `messages/messages.fold.txt` | chỉ mục tìm kiếm đã bỏ dấu (dòng N ↔ tin N) |
| `data/<đường dẫn gốc>.json` | mọi file JSON khác của Facebook, giữ cấu trúc, đã sửa tiếng Việt |
| `media/index.ndjson` | chỉ mục media: `uri` → phần chứa file, kích thước, loại, số bản trùng |
| `stats.json` | số liệu cho dashboard |
| `viewer/`, `search/`, `memories/`, `explorer/` | dữ liệu gọn cho các trang HTML (nạp được qua `file://`) |
| `*.html` | các trang ở [mục 1](#các-trang-web-sinh-ra-mở-offline) |
| `exports/` | kết quả `export-thread` |

Media **không** bị sao chép vào kho. Kho trỏ tới file gốc.

Truy vấn nâng cao với [DuckDB](https://duckdb.org) (tuỳ chọn):

```sql
SELECT strftime(to_timestamp(ts/1000), '%Y') AS nam, count(*) AS so_tin
FROM read_ndjson_auto('D:/FB_data/vault/messages/messages.ndjson')
WHERE from_me GROUP BY 1 ORDER BY 1;
```

---

## 7. Cập nhật khi có dữ liệu mới

Khi tải lại bản Facebook hoặc tin nhắn mã hoá mới, làm theo **[docs/HUONG_DAN_CHAY_LAI.md](docs/HUONG_DAN_CHAY_LAI.md)**. Ba quy tắc quan trọng nhất:

1. Chỉ giữ **một** thư mục tin nhắn mã hoá, lấy từ **bản tải mới nhất**.
2. Bản Facebook mới phải là **"Toàn bộ thời gian"** và **thay hẳn** bản cũ, không trộn.
3. Sao lưu kho cũ ra **ngoài** thư mục dữ liệu.

---

## 8. Cấu trúc repo

```text
.
├── README.md                  ← tài liệu này (tiếng Việt)
├── README.en.md               ← tài liệu tiếng Anh
├── LICENSE                    ← giấy phép MIT
├── run_demo.ps1               ← chạy demo 1 lệnh (Windows)
├── .gitignore                 ← chặn dữ liệu thật / kho kết quả
├── docs/
│   ├── HUONG_DAN_CHAY_LAI.md  ← quy trình cập nhật dữ liệu mới (tiếng Việt)
│   ├── RERUN_GUIDE.md         ← quy trình cập nhật dữ liệu mới (tiếng Anh)
│   └── images/                ← ảnh minh hoạ chụp từ dữ liệu demo
├── fbvault/
│   ├── fbvault.py             ← chương trình chính (CLI)
│   ├── fbvault_plus.py        ← thống kê mở rộng + trang index/search/memories/recap/explorer
│   ├── *_template.html        ← giao diện các trang (HTML/CSS/JS thuần, không thư viện ngoài)
│   └── schema/thread.schema.json
└── demo/
    ├── make_demo.py           ← sinh dữ liệu giả lập (cố định, chạy lại cho cùng kết quả)
    └── data/                  ← 10 cuộc trò chuyện giả: bản tải thường + bản mã hoá (messages/)
```

Sửa giao diện: chỉnh `fbvault/*_template.html` rồi chạy `report --out <kho>`, không cần build lại.

---

## 9. Bảo mật & quyền riêng tư

- Threadkeeper **không** kết nối mạng, không thu thập gì. Mọi trang HTML chạy cục bộ.
- Kho `vault/` chứa **toàn bộ tin nhắn của bạn ở dạng dễ đọc**. Hãy đối xử như dữ liệu nhạy cảm: để trên ổ mã hoá (BitLocker/VeraCrypt), sao lưu theo 3-2-1, **không** đưa lên git, cloud công khai hay chia sẻ link.
- `.gitignore` đã chặn `vault/`, các thư mục dữ liệu Facebook, `*.zip` và báo cáo `kiem_tra*.json`. Trước mỗi lần commit, hãy chạy `git status` để chắc chắn không có file lạ.
- Bản tải Facebook có cả IP đăng nhập, email, số điện thoại, danh sách bạn bè. Mọi thứ đó vào kho qua `data/`.

---

## 10. Câu hỏi thường gặp / sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| `Không tìm thấy thư mục facebook-* trong …` | `--src` phải chứa `your_facebook_activity` (cách A) hoặc các thư mục `facebook-*` (cách B). Thường do giải nén bị lồng thêm một thư mục |
| `[Nhóm 2] (không tìm thấy thư mục …)` | file `.json` mã hoá không nằm ngay trong một thư mục con của `--src` → dùng `--e2ee <thư mục>` |
| Chat mã hoá không ghép mà thành cuộc mới | xem `inventory.json › e2ee_storage › new › why`. Có 2 thư mục mã hoá cùng lúc thì xoá bản cũ |
| Ảnh/video không hiện | đã di chuyển thư mục dữ liệu sau khi build → build lại |
| Chữ tiếng Việt lỗi trong cửa sổ lệnh Windows | chạy `chcp 65001`, hoặc dùng Windows Terminal |
| `run_demo.ps1 cannot be loaded … execution policy` | chạy `powershell -ExecutionPolicy Bypass -File .\run_demo.ps1` |
| Bản tải cũ định dạng HTML | không hỗ trợ. Hãy tải lại với định dạng **JSON** |
| `ValueError: path is on mount 'F:', start on mount 'C:'` | `--out` phải nằm **cùng ổ đĩa** với `--src` (trang web trỏ tới ảnh bằng đường dẫn tương đối) |

---

## 11. Giấy phép

[MIT](LICENSE): được tự do dùng, sửa, phân phối lại, kể cả cho mục đích thương mại, miễn là giữ nguyên thông báo bản quyền.
