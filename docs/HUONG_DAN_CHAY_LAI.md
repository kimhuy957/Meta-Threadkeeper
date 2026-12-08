# Hướng dẫn chạy lại khi có dữ liệu mới

**Tiếng Việt** · [English](RERUN_GUIDE.md)

Tài liệu này dành cho người **đã dựng kho một lần** và giờ có bản tải Facebook mới hoặc tin nhắn mã hoá đầu-cuối ("mess bảo mật") mới. Nếu dùng lần đầu, xem [README](../README.md) trước.

Các lệnh dưới đây dùng **PowerShell** và 3 biến. Sửa 3 dòng này cho đúng máy của bạn rồi dán vào cửa sổ PowerShell trước khi chạy các lệnh khác:

```powershell
$TOOL = "D:\threadkeeper\fbvault\fbvault.py"   # file fbvault.py trong repo này
$SRC  = "D:\FB_data"                       # thư mục chứa dữ liệu Facebook đã giải nén
$OUT  = "D:\FB_data\vault"                 # thư mục kho kết quả
```

`$OUT` phải nằm **cùng ổ đĩa** với `$SRC`, vì trang web trỏ tới ảnh bằng đường dẫn tương đối.

Có 2 nguồn dữ liệu, cập nhật độc lập:

| Nguồn | Lấy ở đâu | Đặt ở đâu trong `$SRC` |
|---|---|---|
| **① Bản tải "Thông tin của bạn"** (tin nhắn thường, bài viết, bạn bè, đăng nhập…) | Facebook › Cài đặt › Trung tâm tài khoản › *Thông tin của bạn và quyền* › *Tải xuống thông tin của bạn* | các thư mục `your_facebook_activity`, `personal_information`, `connections`, … ngay ở gốc `$SRC`, **hoặc** mỗi phần zip một thư mục `facebook-*` |
| **② Tin nhắn mã hoá đầu-cuối** | Messenger › *Quyền riêng tư & an toàn* › *Đoạn chat được mã hoá đầu-cuối* › *Lưu trữ tin nhắn* › *Tải xuống dữ liệu lưu trữ an toàn* | một thư mục con, ví dụ `$SRC\messages`, chứa trực tiếp các file `<Tên>_<n>.json` và thư mục `media` |

---

## 0. Ba điều KHÔNG được làm

1. **Không để 2 thư mục tin nhắn mã hoá cùng lúc** (ví dụ `messages` và `messages_moi`). Công cụ tự nhận *mọi* thư mục con có dạng `<Tên>_<n>.json`. Nếu có 2 file cho cùng một người, nó coi là "trùng tên", **không ghép** vào cuộc trò chuyện cũ mà tách thành cuộc riêng. Chỉ giữ **một** thư mục, lấy từ **bản tải mới nhất**.
2. **Không tải bản Facebook chỉ một khoảng ngày** rồi trộn vào bản cũ. Hai file trùng đường dẫn (ví dụ `inbox/abc_123/message_1.json`) thì công cụ chỉ giữ **bản lớn hơn**, nên tin trong bản còn lại sẽ mất. Luôn chọn **"Toàn bộ thời gian"** và **thay hẳn** bản cũ.
3. **Không để thư mục sao lưu kho cũ bên trong `$SRC`** (ví dụ `$SRC\vault_cu`). Công cụ chỉ bỏ qua các tên `vault`, `fbvault`, `New folder`, `.claude`, `__pycache__`. Thư mục tên khác sẽ bị đọc như dữ liệu. Hãy sao lưu ra **ngoài** `$SRC`.

---

## 1. Sao lưu kho hiện tại (tuỳ chọn)

```powershell
New-Item -ItemType Directory -Force D:\vault_luu
Move-Item $OUT "D:\vault_luu\vault_$(Get-Date -Format yyyyMMdd)"
```

## 2A. Có tin nhắn mã hoá mới

1. Tải *dữ liệu lưu trữ an toàn* trong Messenger. Bạn nhận một hoặc vài file `messages (N).zip`, mỗi file chứa `*.json` ở gốc và thư mục `media/`.
   - Nhiều file zip của **cùng một lần tải**: giải nén tất cả vào **cùng một thư mục**.
   - Zip của **các lần tải khác nhau**: chỉ dùng **bản mới nhất**. Bản lưu trữ an toàn luôn chứa toàn bộ những gì Messenger đã sao lưu, nên bản mới thường có nhiều file JSON hơn.
2. Thay thư mục cũ:

```powershell
Move-Item "$SRC\messages" "D:\vault_luu\messages_cu_$(Get-Date -Format yyyyMMdd)"
Expand-Archive -LiteralPath "D:\Downloads\messages (3).zip" -DestinationPath "$SRC\messages"
```

## 2B. Có bản tải Facebook "Thông tin của bạn" mới

Khi yêu cầu tải, chọn: **JSON**, **chất lượng phương tiện Cao**, **Toàn bộ thời gian**, chọn tất cả mục. Facebook gửi nhiều phần `facebook-<tài khoản>-<ngày>-<mã>.zip`.

**Cách 1 — thay tại chỗ** (cây dữ liệu nằm thẳng ở gốc `$SRC`):

```powershell
$cu = "D:\vault_luu\fb_cu_$(Get-Date -Format yyyyMMdd)"
New-Item -ItemType Directory -Force $cu
Get-ChildItem $SRC -Directory |
  Where-Object { $_.Name -notin 'fbvault','messages','vault' } |
  Move-Item -Destination $cu
Get-ChildItem "D:\Downloads\facebook-*.zip" | ForEach-Object {
  Expand-Archive -LiteralPath $_.FullName -DestinationPath $SRC -Force }
```

**Cách 2 — thư mục mới, mỗi phần một thư mục con** (không động vào bản cũ):

```powershell
$SRC = "D:\FB_$(Get-Date -Format yyyyMMdd)"; $OUT = "$SRC\vault"
New-Item -ItemType Directory -Force $SRC
Get-ChildItem "D:\Downloads\facebook-*.zip" | ForEach-Object {
  Expand-Archive -LiteralPath $_.FullName -DestinationPath (Join-Path $SRC $_.BaseName) }
# rồi đặt thư mục tin nhắn mã hoá (mục 2A) vào $SRC\messages
```

Công cụ tự nhận các thư mục `facebook-*`, gộp lại và bỏ file trùng giữa các phần.

---

## 3. Kiểm tra trước (`scan`, chỉ đọc)

```powershell
python $TOOL scan --src $SRC --json "D:\vault_luu\kiem_tra_$(Get-Date -Format yyyyMMdd).json"
```

| Dòng trong báo cáo | Phải thấy | Nếu sai |
|---|---|---|
| `Chủ tài khoản:` | tên của bạn | thiếu `personal_information/profile_information/profile_information.json` |
| `[Nhóm 1] Tổng: … → <ngày>` | ngày cuối gần ngày tải | bản tải ① cũ / thiếu phần |
| `[Nhóm 2] Thư mục:` | **đúng một** dòng | nhiều dòng = vi phạm điều 1. "không tìm thấy" = JSON bị lồng thêm một thư mục, hoặc dùng `--e2ee` |
| `[Nhóm 2] … file` | ≥ lần trước | đang dùng bản tải cũ |
| `Media: … thiếu file` | 0 hoặc rất ít | chưa giải nén `media/` / thiếu một file zip |
| `[Ghép] … trùng tên` | ít | nhiều bất thường = có 2 thư mục mã hoá |
| `[Dự kiến trong kho]` | tổng tin ≥ lần trước | — |

## 4. Dựng kho

```powershell
python $TOOL build --src $SRC --out $OUT
```

- Thư mục mã hoá nằm ngoài `$SRC`: thêm `--e2ee "<thư mục>"` (lặp lại được).
- Múi giờ (mặc định +7): `python $TOOL --tz 7 build …` (đặt **trước** tên lệnh).

## 5. Kiểm tra sau

```powershell
python $TOOL verify --out $OUT --media
```

Phải thấy `thiếu 0, sai 0`, `lỗi 0`, và tổng tin bằng `[Dự kiến trong kho]` ở bước 3.

## 6. Mở kết quả

```powershell
Start-Process "$OUT\index.html"
```

Ảnh/video được nạp thẳng từ `$SRC`, nên **đừng di chuyển `$SRC`** sau khi build. Đã di chuyển thì build lại.

## 7. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `Không tìm thấy thư mục facebook-* trong …` | `$SRC` không chứa `your_facebook_activity` hay `facebook-*`. Có thể bị lồng thêm một thư mục khi giải nén |
| `--e2ee …: không phải thư mục tin nhắn mã hoá` | trỏ nhầm thư mục cha / thư mục `media` |
| Chat mã hoá thành cuộc mới thay vì ghép | xem `$OUT\inventory.json` › `e2ee_storage` › `new` › `why` |
| Ảnh không hiện | đã di chuyển dữ liệu gốc → build lại |
| Chữ Việt lỗi trong cửa sổ lệnh | `chcp 65001` hoặc dùng Windows Terminal |
| Khoảng trống tin nhắn quanh lúc chuyển sang mã hoá | giới hạn phía Facebook: bản lưu trữ chỉ có những gì đã được sao lưu |

## Tóm tắt

```powershell
python $TOOL scan   --src $SRC
python $TOOL build  --src $SRC --out $OUT
python $TOOL verify --out $OUT --media
Start-Process "$OUT\index.html"
```
