#!/usr/bin/env python3
"""
Sinh bộ dữ liệu DEMO giả lập cho Threadkeeper (fbvault.py) — 10 cuộc trò chuyện, toàn bộ tên/nội dung là bịa.

    python demo/make_demo.py            # ghi ra demo/data (xoá bản cũ nếu có)

Kết quả mô phỏng đúng 2 nguồn mà fbvault.py đọc:
  1. Bản tải "Thông tin của bạn" (Facebook) — chuỗi bị lỗi mã hoá kiểu Facebook
     ("Ki\\u00e1\\u00bb\\u0081u"), để thấy công cụ sửa tiếng Việt;
  2. Bản "Tải xuống dữ liệu lưu trữ an toàn" (tin nhắn mã hoá đầu-cuối) — thư mục
     demo/data/messages/<Tên>_<n>.json + media/.

10 cuộc trò chuyện sau khi build:
  inbox            : Nguyễn Văn An, Trần Thị Bình, nhóm "Lớp A1 thân yêu", nhóm "Team dự án Demo"
  archived_threads : Lê Hoàng Cường
  message_requests : Phạm Minh Đức
  e2ee_cutover     : Võ Thị Lan   (+ file mã hoá nối vào → cuộc 2 phần)
                     Đặng Quốc Em (+ file mã hoá có tin trùng → bị lọc trùng)
  e2ee_storage     : Bùi Thu Hà, Ngô Thanh Hải (chỉ có trong bản mã hoá → cuộc mới)
  (+ 1 file mã hoá rỗng "Trịnh Mai_5.json" để thấy công cụ bỏ qua file rỗng)

Chỉ dùng thư viện chuẩn. Kết quả cố định (random seed cố định).
"""
import datetime as dt
import json
import os
import random
import shutil
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data")
OWNER = "Người Dùng Demo"
TZ = dt.timezone(dt.timedelta(hours=7))
rnd = random.Random(2026)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PHRASES = [
    "Chào cậu, dạo này thế nào?", "Mình vẫn ổn, cảm ơn nhé!", "Tối nay đi cà phê không?",
    "Ok, 8h ở quán cũ nhé", "Hôm nay trời Hà Nội đẹp quá", "Gửi mình file báo cáo với",
    "Đã gửi rồi đó, kiểm tra giúp mình", "Haha buồn cười thật", "Cuối tuần này họp lớp nhé",
    "Nhớ mang theo ảnh cũ", "Chúc mừng sinh nhật! 🎂", "Cảm ơn bạn nhiều ❤️",
    "Mai mấy giờ xuất phát?", "Khoảng 7h sáng", "Đường tắc lắm, mình đến muộn 15 phút",
    "Không sao, cứ từ từ", "Món phở ở đây ngon lắm", "Lần sau mình lại đi Đà Lạt nhé",
    "Đồng ý 👍", "Tuần sau nộp bài rồi đấy", "Ừ mình đang làm, gần xong rồi",
    "Bạn xem phim mới chưa?", "Chưa, hay không?", "Hay lắm, nên xem", "Ngủ ngon nhé",
    "Sáng mai gọi mình dậy với", "Họp lúc 9h phòng 302", "Nhận được rồi, cảm ơn",
    "Có ai đi đá bóng chiều nay không?", "Cho mình một suất", "Tết này về quê không?",
    "Có, về từ 27 Tết", "Nhớ mua quà cho bà nhé", "Hẹn gặp lại!",
]
REACTS = ["❤", "😆", "👍", "😮", "😢"]


# --------------------------------------------------------------------------- #
def mojibake(o):
    """Mô phỏng lỗi của Facebook: UTF-8 bị ghi thành từng byte latin-1."""
    if isinstance(o, str):
        return o.encode("utf-8").decode("latin-1")
    if isinstance(o, list):
        return [mojibake(x) for x in o]
    if isinstance(o, dict):
        return {k: mojibake(v) for k, v in o.items()}
    return o


def write_fb(rel, obj):
    """File của bản tải 'Thông tin của bạn': escape \\uXXXX giống Facebook."""
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(mojibake(obj), f, ensure_ascii=True, indent=2)


def write_plain(rel, obj):
    """File của bản lưu trữ an toàn: UTF-8 bình thường."""
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def png(rel, rgb, w=96, h=64):
    """Ảnh PNG một màu (không cần Pillow)."""
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(p, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def ts(y, m, d, hh=20, mm=0):
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=TZ).timestamp())


def conversation(people, start, end, n):
    """n tin nhắn ngẫu nhiên giữa start..end (epoch giây), tăng dần."""
    stamps = sorted(rnd.randint(start, end) for _ in range(n))
    return [(t, rnd.choice(people), rnd.choice(PHRASES)) for t in stamps]


# --------------------------------------------------------------------------- #
# 1. Bản tải "Thông tin của bạn"
# --------------------------------------------------------------------------- #
def fb_thread(kind, tid, title, others, msgs, photos=0, call=False):
    """Ghi your_facebook_activity/messages/<kind>/<tid>/message_1.json (+ ảnh)."""
    base = f"your_facebook_activity/messages/{kind}/{tid}"
    out = []
    for i, (t, who, text) in enumerate(msgs):
        m = {"sender_name": who, "timestamp_ms": t * 1000, "content": text,
             "is_geoblocked_for_viewer": False, "is_unsent_image_by_messenger_kid_parent": False}
        if i % 7 == 3:
            m["reactions"] = [{"reaction": rnd.choice(REACTS),
                               "actor": OWNER if who != OWNER else others[0]}]
        out.append(m)
    for k in range(photos):  # vài tin ảnh
        t = msgs[len(msgs) * (k + 1) // (photos + 1)][0] + 30
        uri = f"{base}/photos/{tid}_{k + 1}.png"
        png(uri, (rnd.randint(40, 220), rnd.randint(40, 220), rnd.randint(40, 220)))
        out.append({"sender_name": rnd.choice([OWNER] + others), "timestamp_ms": t * 1000,
                    "photos": [{"uri": uri, "creation_timestamp": t}],
                    "is_geoblocked_for_viewer": False})
    if call:
        t = msgs[-1][0] + 600
        out.append({"sender_name": OWNER, "timestamp_ms": t * 1000,
                    "content": "Cuộc gọi đã kết thúc.", "call_duration": 754})
    out.sort(key=lambda x: -x["timestamp_ms"])  # Facebook ghi mới nhất trước
    write_fb(f"{base}/message_1.json", {
        "participants": [{"name": p} for p in others + [OWNER]],
        "messages": out, "title": title, "is_still_participant": True,
        "thread_path": f"{kind}/{tid}", "magic_words": []})


def make_regular():
    an, binh, cuong, duc = "Nguyễn Văn An", "Trần Thị Bình", "Lê Hoàng Cường", "Phạm Minh Đức"
    lan, em = "Võ Thị Lan", "Đặng Quốc Em"
    lop = ["Nguyễn Văn An", "Trần Thị Bình", "Lê Hoàng Cường"]
    team = ["Ngô Thanh Hải", "Bùi Thu Hà"]

    fb_thread("inbox", "nguyenvanan_1000000000000001", an, [an],
              conversation([OWNER, an], ts(2019, 3, 1), ts(2025, 11, 20), 70), photos=2, call=True)
    fb_thread("inbox", "tranthibinh_1000000000000002", binh, [binh],
              conversation([OWNER, binh], ts(2020, 6, 1), ts(2025, 6, 30), 45), photos=1)
    fb_thread("inbox", "lopa1thanyeu_1000000000000003", "Lớp A1 thân yêu", lop,
              conversation([OWNER] + lop, ts(2018, 9, 5), ts(2025, 12, 1), 90), photos=2)
    fb_thread("inbox", "teamduandemo_1000000000000004", "Team dự án Demo", team,
              conversation([OWNER] + team, ts(2023, 2, 1), ts(2024, 12, 31), 40))
    fb_thread("archived_threads", "lehoangcuong_1000000000000005", cuong, [cuong],
              conversation([OWNER, cuong], ts(2017, 1, 1), ts(2019, 12, 31), 25))
    fb_thread("message_requests", "phamminhduc_1000000000000006", duc, [duc],
              conversation([duc], ts(2024, 5, 1), ts(2024, 5, 3), 3))
    # trước thời điểm Messenger chuyển sang mã hoá đầu-cuối (03/2024)
    lan_old = conversation([OWNER, lan], ts(2021, 1, 1), ts(2024, 3, 10), 35)
    fb_thread("e2ee_cutover", "vothilan_1000000000000007", lan, [lan], lan_old, photos=1)
    em_old = conversation([OWNER, em], ts(2022, 4, 1), ts(2024, 4, 1), 30)
    fb_thread("e2ee_cutover", "dangquocem_1000000000000008", em, [em], em_old)
    return lan_old, em_old


def make_other_datasets():
    write_fb("personal_information/profile_information/profile_information.json", {"profile_v2": {
        "name": {"full_name": OWNER, "first_name": "Demo", "middle_name": "", "last_name": "Người Dùng"},
        "emails": {"emails": ["demo@example.com"], "previous_emails": [], "pending_emails": []},
        "current_city": {"name": "Hà Nội, Việt Nam", "timestamp": ts(2018, 1, 1)},
        "hometown": {"name": "Đà Nẵng", "timestamp": ts(2018, 1, 1)},
        "gender": {"gender_option": "MALE"},
        "registration_timestamp": ts(2015, 8, 20, 9)}})

    friends = ["Nguyễn Văn An", "Trần Thị Bình", "Lê Hoàng Cường", "Võ Thị Lan", "Đặng Quốc Em",
               "Bùi Thu Hà", "Ngô Thanh Hải", "Phan Thị Giang", "Đỗ Văn Khánh", "Lý Thu Trang"]
    write_fb("connections/friends/your_friends.json", {"friends_v2": [
        {"name": n, "timestamp": ts(2015 + i % 9, 1 + i, 3 + i)} for i, n in enumerate(friends)]})
    write_fb("connections/friends/removed_friends.json", {"deleted_friends_v2": [
        {"name": "Tài Khoản Cũ", "timestamp": ts(2022, 7, 7)}]})

    posts = []
    for i, (y, text) in enumerate([(2019, "Chuyến đi Sa Pa tuyệt vời!"), (2020, "Ở nhà mùa dịch, đọc sách"),
                                   (2021, "Tốt nghiệp rồi 🎓"), (2022, "Ngày đầu đi làm"),
                                   (2023, "Đà Lạt mùa hoa"), (2024, "Chạy bộ 10km đầu tiên"),
                                   (2025, "Tết sum vầy")]):
        posts.append({"timestamp": ts(y, 1 + i, 10 + i, 18), "data": [{"post": text}],
                      "title": f"{OWNER} đã cập nhật trạng thái."})
    write_fb("your_facebook_activity/posts/your_posts__check_ins__photos_and_videos_1.json", posts)

    write_fb("your_facebook_activity/comments_and_reactions/comments.json", {"comments_v2": [
        {"timestamp": ts(2020 + i, 2 + i, 14), "title": f"{OWNER} đã bình luận về bài viết của {n}.",
         "data": [{"comment": {"timestamp": ts(2020 + i, 2 + i, 14), "comment": c, "author": OWNER}}]}
        for i, (n, c) in enumerate([("Nguyễn Văn An", "Đẹp quá!"), ("Trần Thị Bình", "Chúc mừng bạn nhé"),
                                    ("Lê Hoàng Cường", "Haha"), ("Võ Thị Lan", "Nhớ quá"),
                                    ("Bùi Thu Hà", "Tuyệt vời 👏")])]})

    write_fb("logged_information/search/your_search_history.json", {"searches_v2": [
        {"timestamp": ts(2023, 1 + i, 5), "title": "Bạn đã tìm kiếm trên Facebook",
         "data": [{"text": f'"{q}"'}]}
        for i, q in enumerate(["quán phở ngon", "Nguyễn Văn An", "vé máy bay Đà Lạt",
                               "quán phở ngon", "lịch chiếu phim"])]})

    write_fb("security_and_login_information/account_activity.json", {"account_activity_v2": [
        {"action": "Đăng nhập", "timestamp": ts(2024, 1 + i, 1 + i, 8), "ip_address": f"203.0.113.{10 + i}",
         "user_agent": ua, "city": "Hà Nội", "region": "Hà Nội", "country": "VN", "site_name": "Facebook"}
        for i, ua in enumerate(["Mozilla/5.0 (Linux; Android 14) Mobile", "Mozilla/5.0 (Windows NT 10.0; Win64)",
                                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
                                "Mozilla/5.0 (Linux; Android 14) Mobile"])]})

    write_fb("your_facebook_activity/pages/pages_you've_liked.json", {"page_likes_v2": [
        {"name": n, "timestamp": ts(2016 + i, 3, 3)} for i, n in
        enumerate(["Trang Demo Ẩm Thực", "Trang Demo Du Lịch", "Trang Demo Công Nghệ"])]})
    write_fb("your_facebook_activity/groups/your_group_membership_activity.json", {"groups_joined_v2": [
        {"timestamp": ts(2019 + i, 4, 4), "title": f"{OWNER} đã trở thành thành viên của {g}.",
         "data": [{"name": g}]} for i, g in enumerate(["Nhóm Demo Chạy Bộ", "Nhóm Demo Lập Trình"])]})


# --------------------------------------------------------------------------- #
# 2. Bản "Tải xuống dữ liệu lưu trữ an toàn" (tin nhắn mã hoá đầu-cuối)
# --------------------------------------------------------------------------- #
def e2ee_msg(t, who, text, typ="text", media=None, unsent=False, react=None):
    m = {"isUnsent": unsent, "media": media or [], "reactions": react or [],
         "senderName": who, "text": "" if unsent else text, "timestamp": t * 1000, "type": typ}
    return m


def e2ee_file(name, participants, msgs):
    write_plain(f"messages/{name}.json", {"participants": participants, "threadName": name,
                                          "messages": msgs})


def make_e2ee(lan_old, em_old):
    lan, em, ha, hai = "Võ Thị Lan", "Đặng Quốc Em", "Bùi Thu Hà", "Ngô Thanh Hải"

    # Võ Thị Lan: tiếp nối sau thời điểm chuyển mã hoá → cuộc có 2 phần
    new = conversation([OWNER, lan], lan_old[-1][0] + 86400 * 3, ts(2025, 12, 1), 30)
    png("messages/media/3f2a9c1e-0001-4d6b-9a77-demo00000001.png", (230, 120, 90))
    msgs = [e2ee_msg(t, w, x) for t, w, x in new]
    msgs.insert(5, e2ee_msg(new[5][0] + 60, lan, "", "media",
                            [{"uri": "./media/3f2a9c1e-0001-4d6b-9a77-demo00000001.png"}]))
    msgs.insert(9, e2ee_msg(new[9][0] + 60, lan, "https://example.com/bai-viet-demo", "link"))
    e2ee_file(f"{lan}_1", [OWNER, lan], msgs)

    # Đặng Quốc Em: 4 tin đầu trùng với cuối phần tin thường → bị lọc trùng
    dup = [e2ee_msg(t, w, x) for t, w, x in em_old[-4:]]
    new = conversation([OWNER, em], em_old[-1][0] + 3600, ts(2025, 10, 10), 20)
    e2ee_file(f"{em}_2", [OWNER, em], dup + [e2ee_msg(t, w, x) for t, w, x in new])

    # Bùi Thu Hà: chỉ có trong bản mã hoá → cuộc trò chuyện mới; có 1 tin đã thu hồi
    new = conversation([OWNER, ha], ts(2024, 8, 1), ts(2025, 12, 5), 25)
    msgs = [e2ee_msg(t, w, x, react=[{"actor": OWNER, "reaction": "❤"}] if i == 2 else None)
            for i, (t, w, x) in enumerate(new)]
    msgs.insert(7, e2ee_msg(new[7][0] + 30, ha, "", "placeholder", unsent=True))
    e2ee_file(f"{ha}_3", [OWNER, ha], msgs)

    # Ngô Thanh Hải: cuộc mới, có 2 ảnh
    new = conversation([OWNER, hai], ts(2024, 6, 1), ts(2025, 9, 9), 18)
    msgs = [e2ee_msg(t, w, x) for t, w, x in new]
    for k, col in enumerate([(80, 160, 220), (120, 200, 120)]):
        uri = f"./media/3f2a9c1e-000{k + 2}-4d6b-9a77-demo0000000{k + 2}.png"
        png("messages/media/" + uri[8:], col)
        msgs.insert(3 + 5 * k, e2ee_msg(new[3 + 5 * k][0] + 45, hai, "", "media", [{"uri": uri}]))
    e2ee_file(f"{hai}_4", [OWNER, hai], msgs)

    # file rỗng (bản tải thật có nhiều file như vậy) → công cụ bỏ qua
    e2ee_file("Trịnh Mai_5", [OWNER, "Trịnh Mai"], [])


def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    lan_old, em_old = make_regular()
    make_other_datasets()
    make_e2ee(lan_old, em_old)
    n = sum(len(f) for _, _, f in os.walk(OUT))
    print(f"Đã tạo dữ liệu demo: {OUT} ({n} file)")


if __name__ == "__main__":
    main()
