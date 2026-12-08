#!/usr/bin/env python3
"""
fbvault — Biến bản tải xuống Facebook (nhiều phần .zip đã giải nén) thành một
"kho" JSON chuẩn hoá: sửa lỗi mã hoá tiếng Việt, gộp các phần, chống trùng,
đánh chỉ mục media, thống kê và sinh dashboard HTML có biểu đồ.

Chỉ dùng thư viện chuẩn của Python (>= 3.9). Không gửi dữ liệu ra ngoài.

    python fbvault.py scan    --src D:\\FB_data
    python fbvault.py build   --src D:\\FB_data --out D:\\FB_data\\vault [--e2ee D:\\FB_data\\messages]
    python fbvault.py report  --out D:\\FB_data\\vault
    python fbvault.py search  --out D:\\FB_data\\vault "từ khoá" [--sender ...] [--since 2020-01-01]
    python fbvault.py verify  --out D:\\FB_data\\vault [--media]
    python fbvault.py export-thread --out D:\\FB_data\\vault <thread_id> [--format html|txt]
    python fbvault.py consolidate --src D:\\FB_data --dest D:\\FB_merged [--mode hardlink|copy]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fbvault_plus as plus  # noqa: E402  (trang & thống kê mở rộng)

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"
MSG_ROOT = "your_facebook_activity/messages/"
THREAD_FILE_RE = re.compile(
    r"^your_facebook_activity/messages/([^/]+)/([^/]+)/message_(\d+)\.json$")
MEDIA_KINDS = {
    "photo": {".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".bmp"},
    "gif": {".gif"},
    "video": {".mp4", ".mov", ".flv", ".webm", ".mkv", ".avi"},
    "audio": {".aac", ".mp3", ".wav", ".ogg", ".m4a", ".opus"},
}
WEEKDAYS_VI = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Tiện ích chung
# --------------------------------------------------------------------------- #
def log(*a):
    print("[fbvault]", *a, flush=True)


def fix_text(s: str) -> str:
    """Facebook ghi UTF-8 nhưng escape từng byte như latin-1 ("Ki\\u00e1\\u00bb\\u0081u")."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def fix(o):
    if isinstance(o, str):
        return fix_text(o)
    if isinstance(o, list):
        return [fix(x) for x in o]
    if isinstance(o, dict):
        return {fix_text(k): fix(v) for k, v in o.items()}
    return o


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return fix(json.load(f))


def dump_json(obj, path, pretty=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        if pretty:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        else:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def sha256_file(path, buf=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def media_kind(ext: str) -> str:
    ext = ext.lower()
    for k, exts in MEDIA_KINDS.items():
        if ext in exts:
            return k
    return "file"


class Clock:
    """Chuyển epoch sang giờ địa phương theo múi giờ cố định (mặc định +7)."""

    def __init__(self, tz_hours: float):
        self.tz = dt.timezone(dt.timedelta(hours=tz_hours))

    def dt(self, ts: float) -> dt.datetime:
        if ts > 1e11:  # mili-giây
            ts = ts / 1000.0
        return dt.datetime.fromtimestamp(ts, self.tz)

    def iso(self, ts):
        return self.dt(ts).isoformat(timespec="seconds") if ts else None


# Thư mục cấp 1 không thuộc dữ liệu Facebook (khi --src là chính cây thư mục tải xuống)
SKIP_TOP = {"fbvault", "vault", ".claude", "__pycache__", "New folder"}
FB_TOP = ("your_facebook_activity", "personal_information", "connections", "logged_information")


def list_parts(src):
    parts = sorted(
        d for d in os.listdir(src)
        if d.startswith("facebook-") and os.path.isdir(os.path.join(src, d)))
    if not parts and any(os.path.isdir(os.path.join(src, d)) for d in FB_TOP):
        return ["."]  # chế độ "gốc": --src chính là một bản tải xuống đã giải nén
    return parts


def walk_part(base, part, skip=()):
    """os.walk một phần; ở chế độ gốc bỏ qua thư mục kho / công cụ nằm cùng chỗ
    (và các thư mục tin nhắn mã hoá đầu-cuối, đọc riêng)."""
    skip_abs = {os.path.normcase(os.path.abspath(s)) for s in skip}
    for dp, dn, fn in os.walk(base):
        if part == "." and os.path.abspath(dp) == os.path.abspath(base):
            dn[:] = [d for d in dn if d not in SKIP_TOP
                     and os.path.normcase(os.path.abspath(os.path.join(dp, d))) not in skip_abs]
        yield dp, dn, fn


# --------------------------------------------------------------------------- #
# Tin nhắn mã hoá đầu-cuối (Messenger › Lưu trữ tin nhắn › Tải xuống dữ liệu lưu trữ an toàn)
# Định dạng: <Tên>_<n>.json = {"participants": [...], "threadName": "...", "messages": [
#   {"senderName", "timestamp", "text", "type": text|media|link|placeholder,
#    "media": [{"uri": "./media/<uuid>.jpeg"}], "reactions": [{"actor","reaction"}], "isUnsent"}]}
# --------------------------------------------------------------------------- #
E2EE_KIND = "e2ee_storage"
E2EE_HELP = ("thư mục tin nhắn mã hoá đầu-cuối (bản 'Tải xuống dữ liệu lưu trữ an toàn'); "
             "lặp lại được. Mặc định: tự tìm thư mục con của --src có dạng này")
E2EE_KEYS = {"participants", "threadName", "messages"}


def is_e2ee_dir(path):
    """Thư mục có file JSON dạng bản tải lưu trữ an toàn ở cấp 1?"""
    if not os.path.isdir(path):
        return False
    for f in sorted(os.listdir(path))[:20]:
        if f.endswith(".json"):
            try:
                d = load_json(os.path.join(path, f))
            except (ValueError, OSError):
                continue
            return isinstance(d, dict) and E2EE_KEYS <= set(d)
    return False


def find_e2ee_dirs(src, given=None):
    if given:
        dirs = [os.path.abspath(g) for g in given]
        for g in dirs:
            if not is_e2ee_dir(g):
                sys.exit(f"--e2ee {g}: không phải thư mục tin nhắn mã hoá (thiếu *.json dạng participants/threadName/messages)")
        return dirs
    found = []
    for d in sorted(os.listdir(src)):
        p = os.path.join(src, d)
        if d in SKIP_TOP or d.startswith("facebook-") or d in FB_TOP or not os.path.isdir(p):
            continue
        if is_e2ee_dir(p):
            found.append(os.path.abspath(p))
    return found


def _slug(s):
    return re.sub(r"[^a-z0-9]", "", _fold(s or ""))


def load_e2ee(dirs, src, owner):
    """Đọc các thư mục mã hoá -> (danh sách cuộc trò chuyện, {uri media: entry cho bảng files})."""
    convs, media = [], {}
    for d in dirs:
        parent = os.path.dirname(d)
        part = os.path.relpath(parent, src).replace(os.sep, "/")
        tag = os.path.basename(d)
        for f in sorted(os.listdir(d)):
            ap = os.path.join(d, f)
            if not f.endswith(".json") or not os.path.isfile(ap):
                continue
            doc = load_json(ap)
            if not (isinstance(doc, dict) and E2EE_KEYS <= set(doc)):
                continue
            msgs = doc.get("messages") or []
            listed = [p for p in doc.get("participants") or [] if p]
            # bản tải có khi ghi thiếu người tham gia (nhóm bị đặt tên theo 1 người): bổ sung theo người gửi
            people = list(dict.fromkeys(listed + [m.get("senderName") for m in msgs if m.get("senderName")]))
            name = doc.get("threadName") or os.path.splitext(f)[0]
            mnum = re.search(r"_(\d+)$", name)
            convs.append({"file": f"{part}/{tag}/{f}", "name": name,
                          "num": mnum.group(1) if mnum else "0",
                          "listed": listed, "participants": people, "messages": msgs})
            for m in msgs:
                for it in m.get("media") or []:
                    uri = (it.get("uri") or "").replace("\\", "/")
                    if not uri:
                        continue
                    rel = f"{tag}/" + uri[2:] if uri.startswith("./") else f"{tag}/{uri.lstrip('/')}"
                    it["_rel"] = rel
                    if rel not in media:
                        fp = os.path.join(parent, rel)
                        if os.path.exists(fp):
                            media[rel] = {"part": part, "size": os.path.getsize(fp), "copies": 1}
    return convs, media


def e2ee_to_raw(m):
    """Chuyển 1 tin nhắn bản mã hoá sang dạng Facebook gốc để dùng chung normalize_message
    (nhờ đó id tin nhắn giống hệt, chống trùng được với tin cũ)."""
    raw = {"sender_name": m.get("senderName"), "timestamp_ms": m.get("timestamp") or 0}
    unsent = bool(m.get("isUnsent"))
    text = m.get("text") or ""
    typ = m.get("type")
    if unsent:
        raw["is_unsent"] = True
    elif typ == "link":
        if text:
            raw["share"] = {"link": text}
    elif text:
        raw["content"] = text
    for it in m.get("media") or []:
        rel = it.get("_rel")
        if not rel:
            continue
        kind = media_kind(os.path.splitext(rel)[1].lower())
        key = {"photo": "photos", "video": "videos", "audio": "audio_files",
               "gif": "gifs"}.get(kind, "files")
        raw.setdefault(key, []).append({"uri": rel})
    if m.get("reactions"):
        raw["reactions"] = [{"reaction": r.get("reaction"), "actor": r.get("actor")}
                            for r in m["reactions"]]
    return raw


def normalize_e2ee(m, owner, clock):
    """Chuẩn hoá 1 tin của bản mã hoá; id giống cách tính của tin thường để chống trùng."""
    nm = normalize_message(e2ee_to_raw(m), owner, clock)
    if nm.get("media") or nm.get("share"):
        # ảnh trong 1 album / các link gửi cùng lúc có chung mốc thời gian
        # -> phân biệt bằng tên file, địa chỉ link
        key = (nm["id"] + "|" + "|".join(x["uri"] for x in nm.get("media", ()))
               + "|" + (nm.get("share") or {}).get("link", ""))
        nm["id"] = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    nm["origin"] = E2EE_KIND
    return nm


# Hai nhóm tin nhắn trong 1 cuộc trò chuyện. Không trộn lẫn theo giờ: mỗi nhóm là một
# "phần" (khối) riêng, tăng dần theo thời gian; phần nào có tin đầu tiên sớm hơn đứng trước.
ORIGIN_EXPORT = "export"  # tin nhắn thường — bản tải "Thông tin của bạn"
SEG_LABEL = {ORIGIN_EXPORT: "Tin nhắn thường (bản tải Thông tin của bạn)",
             E2EE_KIND: "Tin nhắn mã hoá đầu-cuối (bản lưu trữ an toàn)"}


def _first_ts(ms):
    return next((x["ts"] for x in ms if x["ts"]), 0)


def order_segments(groups, clock):
    """groups: [(origin, iterable tin)] -> (danh sách tin nối theo phần, mô tả các phần).
    Chỉ so tin đầu tiên của mỗi phần: phần bắt đầu sớm hơn đứng trước, phần kia nối vào sau."""
    segs = []
    for origin, ms in groups:
        ms = sorted(ms, key=lambda x: x["ts"])
        if ms:
            segs.append((origin, ms))
    segs.sort(key=lambda s: (_first_ts(s[1]), s[0] != ORIGIN_EXPORT))
    msgs, meta = [], []
    for origin, ms in segs:
        tss = [x["ts"] for x in ms if x["ts"]]
        meta.append({"origin": origin, "label": SEG_LABEL[origin], "start": len(msgs),
                     "count": len(ms), "sent": sum(1 for x in ms if x["from_me"]),
                     "first": clock.iso(tss[0]) if tss else None,
                     "last": clock.iso(tss[-1]) if tss else None})
        msgs += ms
    return msgs, meta


def find_owner(abspath, threads):
    """Chủ tài khoản: lấy từ hồ sơ; không có thì đoán người có mặt ở nhiều cuộc trò chuyện nhất."""
    profile, owner = {}, None
    pi = abspath("personal_information/profile_information/profile_information.json")
    if pi:
        profile = load_json(pi).get("profile_v2", {})
        owner = (profile.get("name") or {}).get("full_name")
    if not owner:
        cnt = collections.Counter()
        for rels in list(threads.values())[:300]:
            if rels:
                for p in load_json(abspath(rels[0])).get("participants", []):
                    cnt[p.get("name")] += 1
        owner = cnt.most_common(1)[0][0] if cnt else "?"
    return owner, profile


def thread_rels_sorted(rels):
    return sorted(rels, key=lambda r: int(THREAD_FILE_RE.match(r).group(3)))


def match_e2ee(convs, threads, owner, abspath):
    """Ghép file mã hoá với cuộc trò chuyện thường khi khớp chắc chắn (đúng 1 file và đúng 1
    cuộc trò chuyện cùng danh sách người tham gia); còn lại tạo cuộc mới loại e2ee_storage.
    Thêm khoá (E2EE_KIND, tid) vào threads cho cuộc mới. -> (e2ee_for, merged, new)"""
    e2ee_for = collections.defaultdict(list)  # (kind, tid) -> [conv]
    merged, new = [], []
    by_set = collections.defaultdict(list)
    for c in convs:
        if c["messages"]:
            by_set[frozenset(c["participants"])].append(c)
    # cuộc trò chuyện cũ có thể khớp: lọc nhanh theo slug tên rồi xác nhận bằng participants
    want = {}
    for key, cs in by_set.items():
        others = [p for p in key if p != owner]
        if len(cs) == 1 and len(others) == 1:
            want.setdefault(_slug(others[0]), []).append(key)
    cand = collections.defaultdict(list)
    for (kind, tid), rels in threads.items():
        keys = want.get(tid.rsplit("_", 1)[0])
        if not keys or not rels:
            continue
        first = thread_rels_sorted(rels)[0]
        ps = frozenset(p.get("name") for p in load_json(abspath(first)).get("participants", []))
        if ps in keys:
            cand[ps].append((kind, tid))
    for key, cs in sorted(by_set.items(), key=lambda kv: kv[1][0]["name"]):
        hits = cand.get(key, [])
        for c in cs:
            if len(cs) == 1 and len(hits) == 1:
                e2ee_for[hits[0]].append(c)
                merged.append({"file": c["file"], "into": "/".join(hits[0]),
                               "messages": len(c["messages"])})
            else:
                others = [p for p in c["participants"] if p != owner]
                tid = f"{_slug(' '.join(others)) or 'chat'}_{c['num']}"
                c["title"] = ", ".join(others) or c["name"]
                e2ee_for[(E2EE_KIND, tid)].append(c)
                threads.setdefault((E2EE_KIND, tid), [])
                why = ("trùng tên với nhiều cuộc trò chuyện" if len(cs) > 1 or len(hits) > 1
                       else "không có cuộc trò chuyện cũ")
                new.append({"file": c["file"], "thread": f"{E2EE_KIND}/{tid}",
                            "messages": len(c["messages"]), "why": why})
    return e2ee_for, merged, new


def read_thread_groups(kind, tid, rels, econvs, owner, clock, abspath):
    """Đọc 1 cuộc trò chuyện thành 2 nhóm: tin thường (từ message_N.json) và tin mã hoá
    (từ bản lưu trữ). Tin mã hoá trùng id với tin thường bị bỏ (giữ bản thường).
    -> (meta, plain{id: tin}, enc{id: tin}, thống kê)"""
    meta, plain, enc = None, {}, {}
    st = {"export_raw": 0, "e2ee_raw": 0, "dup_export": 0, "dup_e2ee": 0}
    for rel in thread_rels_sorted(rels):
        d = load_json(abspath(rel))
        if meta is None:
            meta = {k: v for k, v in d.items() if k != "messages"}
        for raw in d.get("messages", []):
            st["export_raw"] += 1
            nm = normalize_message(raw, owner, clock)
            plain.setdefault(nm["id"], nm)
    for c in econvs:
        if meta is None:
            meta = {"participants": [{"name": p} for p in c["participants"]],
                    "title": c.get("title"), "is_still_participant": True}
        for raw in c["messages"]:
            st["e2ee_raw"] += 1
            nm = normalize_e2ee(raw, owner, clock)
            if nm["id"] in plain:
                st["dup_export"] += 1  # đã có trong phần tin thường
            elif nm["id"] in enc:
                st["dup_e2ee"] += 1  # trùng ngay trong bản mã hoá
            else:
                enc[nm["id"]] = nm
    return meta or {}, plain, enc, st


# --------------------------------------------------------------------------- #
# 1. SCAN — kiểm kê các phần, tìm file trùng
# --------------------------------------------------------------------------- #
def scan(src, zips=None, skip=()):
    parts = list_parts(src)
    if not parts:
        sys.exit(f"Không tìm thấy thư mục facebook-* trong {src}")
    files = {}  # rel -> {"part", "size", "copies"}
    part_info = []
    t0 = time.time()
    for p in parts:
        base = os.path.join(src, p)
        n = size = 0
        for dp, _dn, fn in walk_part(base, p, skip):
            for f in fn:
                ap = os.path.join(dp, f)
                rel = os.path.relpath(ap, base).replace(os.sep, "/")
                if p == "." and "/" not in rel and not rel.endswith(".json"):
                    continue  # file lẻ ở gốc (zip, ghi chú…) không thuộc cây dữ liệu
                try:
                    sz = os.path.getsize(ap)
                except OSError:
                    continue
                n += 1
                size += sz
                e = files.get(rel)
                if e is None:
                    files[rel] = {"part": p, "size": sz, "copies": 1}
                else:
                    e["copies"] += 1
                    if sz > e["size"]:  # giữ bản lớn nhất nếu khác nhau
                        e.update(part=p, size=sz)
        part_info.append({"name": p, "files": n, "bytes": size})
        log(f"  {p}: {n:,} file, {size / 1e9:.2f} GB")
    zips_dir = os.path.abspath(zips) if zips else os.path.join(src, "New folder")
    if not zips and not os.path.isdir(zips_dir) and parts == ["."]:
        zips_dir = src  # bản tải xuống đặt .zip ngay cạnh các thư mục dữ liệu
    zip_bytes = 0
    zip_count = 0
    if os.path.isdir(zips_dir):
        for f in os.listdir(zips_dir):
            if f.lower().endswith(".zip"):
                zip_count += 1
                zip_bytes += os.path.getsize(os.path.join(zips_dir, f))
    log(f"Quét xong {len(files):,} đường dẫn duy nhất trong {time.time() - t0:.0f}s")
    return {"parts": part_info, "files": files,
            "zip_archive": {"dir": zips_dir if zip_count else None,
                            "count": zip_count, "bytes": zip_bytes}}


def summarize_inventory(inv):
    files = inv["files"]
    by_ext = collections.defaultdict(lambda: [0, 0])
    by_top = collections.defaultdict(lambda: [0, 0])
    dup_files = dup_bytes = 0
    empty = []
    for rel, e in files.items():
        ext = os.path.splitext(rel)[1].lower() or "(none)"
        by_ext[ext][0] += 1
        by_ext[ext][1] += e["size"]
        segs = rel.split("/")
        top = "/".join(segs[:2]) if segs[0] == "your_facebook_activity" and len(segs) > 2 else segs[0]
        if rel.startswith(MSG_ROOT):
            top = "your_facebook_activity/messages"
        by_top[top][0] += 1
        by_top[top][1] += e["size"]
        if e["copies"] > 1:
            dup_files += e["copies"] - 1
            dup_bytes += (e["copies"] - 1) * e["size"]
        if e["size"] == 0:
            empty.append(rel)
    total_files = sum(p["files"] for p in inv["parts"])
    total_bytes = sum(p["bytes"] for p in inv["parts"])
    return {
        "parts": inv["parts"],
        "zip_archive": inv["zip_archive"],
        "total_files": total_files,
        "total_bytes": total_bytes,
        "unique_files": len(files),
        "unique_bytes": sum(e["size"] for e in files.values()),
        "duplicate_copies": dup_files,
        "duplicate_bytes": dup_bytes,
        "empty_files": sorted(set(empty))[:50],
        "by_ext": sorted(({"ext": k, "files": v[0], "bytes": v[1]} for k, v in by_ext.items()),
                         key=lambda r: -r["bytes"]),
        "by_area": sorted(({"area": k, "files": v[0], "bytes": v[1]} for k, v in by_top.items()),
                          key=lambda r: -r["bytes"]),
    }


def check_message_groups(src, files, e2ee_dirs, clock):
    """Kiểm tra nhanh tin nhắn theo 2 nhóm, đúng như build sẽ làm (không ghi gì ra đĩa):
    nhóm 1 = tin thường (your_facebook_activity/messages), nhóm 2 = tin mã hoá (bản lưu trữ
    an toàn); cách ghép 2 nhóm, phần nào đứng trước, số tin trùng, media thiếu."""
    def abspath(rel):
        e = files.get(rel)
        return os.path.join(src, e["part"], rel) if e else None

    threads = collections.defaultdict(list)
    for rel in files:
        m = THREAD_FILE_RE.match(rel)
        if m:
            threads[(m.group(1), m.group(2))].append(rel)
    owner, _ = find_owner(abspath, threads)
    n_plain_threads = len(threads)

    # ---- nhóm 2: đọc bản mã hoá ----
    convs, e2ee_media = load_e2ee(e2ee_dirs, src, owner) if e2ee_dirs else ([], {})
    g2 = {"dirs": e2ee_dirs, "json_files": 0, "files": len(convs),
          "empty_files": sorted(c["file"] for c in convs if not c["messages"]),
          "messages": sum(len(c["messages"]) for c in convs), "unsent": 0,
          "types": collections.Counter(), "media_refs": 0, "media_found": len(e2ee_media),
          "media_missing": [], "media_failed": 0, "media_orphans": 0,
          "first": None, "last": None}
    refs, tss = set(), []
    for c in convs:
        for m in c["messages"]:
            g2["types"][m.get("type") or "?"] += 1
            g2["unsent"] += bool(m.get("isUnsent"))
            if m.get("timestamp"):
                tss.append(m["timestamp"])
            for it in m.get("media") or []:
                if it.get("_rel"):
                    g2["media_refs"] += 1
                    refs.add(it["_rel"])
                    if it["_rel"] in e2ee_media:
                        pass
                    elif "failed to download" in it["_rel"].lower():
                        g2["media_failed"] += 1  # Messenger ghi rõ không tải được lúc xuất
                    else:
                        g2["media_missing"].append(it["_rel"])
    if tss:
        g2["first"], g2["last"] = clock.iso(min(tss)), clock.iso(max(tss))
    for d in e2ee_dirs:
        g2["json_files"] += sum(1 for f in os.listdir(d) if f.endswith(".json"))
        md = os.path.join(d, "media")
        if os.path.isdir(md):
            tag = os.path.basename(d)
            g2["media_orphans"] += sum(1 for f in os.listdir(md) if f"{tag}/media/{f}" not in refs)
    g2["types"] = dict(g2["types"].most_common())

    # ---- ghép 2 nhóm, đọc từng cuộc trò chuyện y như build ----
    e2ee_for, merged, new = match_e2ee(convs, threads, owner, abspath) if convs else ({}, [], [])
    rep_by = {r["into"]: r for r in merged}
    rep_by.update({r["thread"]: r for r in new})
    g1 = {"threads": n_plain_threads, "files": 0, "bytes": 0, "by_kind": {},
          "messages_raw": 0, "messages": 0, "first": None, "last": None,
          "empty_threads": 0, "media_refs": 0, "media_missing": 0}
    tot = collections.Counter()
    lo = hi = None
    t0 = time.time()
    for i, ((kind, tid), rels) in enumerate(sorted(threads.items())):
        econvs = e2ee_for.get((kind, tid), [])
        _meta, plain, enc, st = read_thread_groups(kind, tid, rels, econvs, owner, clock, abspath)
        tot.update(st)
        tot["e2ee_kept"] += len(enc)
        if rels:
            k = g1["by_kind"].setdefault(kind, {"threads": 0, "files": 0, "messages": 0})
            k["threads"] += 1
            k["files"] += len(rels)
            k["messages"] += len(plain)
            g1["files"] += len(rels)
            g1["bytes"] += sum(files[r]["size"] for r in rels)
            g1["messages_raw"] += st["export_raw"]
            g1["messages"] += len(plain)
            g1["empty_threads"] += not plain
            for x in plain.values():
                if x["ts"]:
                    lo = x["ts"] if lo is None else min(lo, x["ts"])
                    hi = x["ts"] if hi is None else max(hi, x["ts"])
                for mm in x.get("media", ()):
                    g1["media_refs"] += 1
                    g1["media_missing"] += mm["uri"] not in files
        if econvs:
            _msgs, segs = order_segments(
                [(ORIGIN_EXPORT, plain.values()), (E2EE_KIND, enc.values())], clock)
            r = rep_by.get(f"{kind}/{tid}")
            if r is not None:
                r.update(kept=len(enc), dup_export=st["dup_export"], dup_e2ee=st["dup_e2ee"],
                         order=[s["origin"] for s in segs],
                         parts=[{k: s[k] for k in ("origin", "count", "first", "last")}
                                for s in segs])
            if len(segs) == 2:
                tot["threads_2_parts"] += 1
                tot["export_first" if segs[0]["origin"] == ORIGIN_EXPORT else "e2ee_first"] += 1
                if segs[1]["first"] and segs[0]["last"] and segs[1]["first"] < segs[0]["last"]:
                    tot["overlap"] += 1
                    if r is not None:
                        r["overlap"] = True
            elif segs and segs[0]["origin"] == E2EE_KIND:
                tot["threads_e2ee_only"] += 1
            else:
                tot["threads_dup_only"] += 1
        if (i + 1) % 300 == 0:
            log(f"  …đã đọc {i + 1}/{len(threads)} cuộc trò chuyện ({time.time() - t0:.0f}s)")
    g1["first"], g1["last"] = clock.iso(lo), clock.iso(hi)
    return {"owner": owner, "export": g1, "e2ee": g2, "merged": merged, "new": new,
            "totals": dict(tot),
            "expected": {"threads": len(threads), "messages": g1["messages"] + tot["e2ee_kept"],
                         "export": g1["messages"], "e2ee": tot["e2ee_kept"]}}


def print_message_check(r):
    g1, g2, t, ex = r["export"], r["e2ee"], r["totals"], r["expected"]
    d10 = lambda s: (s or "—")[:10]  # noqa: E731
    print("\n══════ KIỂM TRA NHANH TIN NHẮN — 2 NHÓM ══════")
    print(f"Chủ tài khoản: {r['owner']}")
    print(f"\n[Nhóm 1] Tin nhắn THƯỜNG — your_facebook_activity/messages")
    for kind, k in sorted(g1["by_kind"].items(), key=lambda kv: -kv[1]["messages"]):
        print(f"  {kind:24} {k['threads']:>6,} cuộc {k['files']:>6,} file {k['messages']:>10,} tin")
    print(f"  Tổng: {g1['threads']:,} cuộc, {g1['files']:,} file ({g1['bytes'] / 1e6:,.0f} MB), "
          f"{g1['messages']:,} tin (đọc {g1['messages_raw']:,}, bỏ "
          f"{g1['messages_raw'] - g1['messages']:,} trùng), {d10(g1['first'])} → {d10(g1['last'])}")
    print(f"  Media: {g1['media_refs']:,} tham chiếu, thiếu file {g1['media_missing']:,}"
          f"{' · cuộc không có tin: ' + format(g1['empty_threads'], ',') if g1['empty_threads'] else ''}")
    print(f"\n[Nhóm 2] Tin nhắn MÃ HOÁ ĐẦU-CUỐI — bản lưu trữ an toàn")
    if not g2["dirs"]:
        print("  (không tìm thấy thư mục — dùng --e2ee <thư mục> nếu để chỗ khác)")
    else:
        for d in g2["dirs"]:
            print(f"  Thư mục: {d}")
        skipped = g2["json_files"] - g2["files"]
        print(f"  {g2['files']:,} file ({len(g2['empty_files'])} rỗng"
              f"{f', {skipped} file JSON không đúng định dạng' if skipped else ''}), "
              f"{g2['messages']:,} tin ({g2['unsent']:,} đã thu hồi), "
              f"{d10(g2['first'])} → {d10(g2['last'])}")
        print("  Loại tin: " + ", ".join(f"{k} {v:,}" for k, v in g2["types"].items()))
        print(f"  Media: {g2['media_refs']:,} tham chiếu, {g2['media_found']:,} file có thật, "
              f"thiếu file {len(g2['media_missing']):,}, Messenger ghi 'Failed to download media' "
              f"{g2['media_failed']:,}, file không ai dùng {g2['media_orphans']:,}")
        print(f"\n[Ghép] mỗi cuộc giữ 2 PHẦN đọc riêng (không trộn); phần có tin đầu sớm hơn đứng trước")
        print(f"  {len(r['merged'])} file nối vào cuộc cũ → {t.get('threads_2_parts', 0)} cuộc có 2 phần "
              f"(thường trước: {t.get('export_first', 0)}, mã hoá trước: {t.get('e2ee_first', 0)}, "
              f"chồng lấn thời gian: {t.get('overlap', 0)})"
              + (f", {t['threads_dup_only']} cuộc toàn tin trùng" if t.get("threads_dup_only") else ""))
        why = collections.Counter(x["why"] for x in r["new"])
        print(f"  {len(r['new'])} file thành cuộc mới chỉ có phần mã hoá: "
              + ", ".join(f"{k} {v}" for k, v in why.items()))
        print(f"  Tin mã hoá: giữ {t.get('e2ee_kept', 0):,} / {t.get('e2ee_raw', 0):,} — bỏ "
              f"{t.get('dup_export', 0):,} đã có ở phần thường, {t.get('dup_e2ee', 0):,} trùng nội bộ")
        rows = sorted(r["merged"], key=lambda x: -x.get("kept", 0))
        if rows:
            print(f"\n  {'Cuộc trò chuyện':42} {'Phần 1 (đọc trước)':34} {'Phần 2 (nối sau)':34} trùng")
            for x in rows:
                ps = x.get("parts") or []
                cell = lambda p: (f"{'thường' if p['origin'] == ORIGIN_EXPORT else 'mã hoá'} "  # noqa: E731
                                  f"{p['count']:,} {d10(p['first'])}→{d10(p['last'])[2:]}")
                c1 = cell(ps[0]) if ps else ""
                c2 = cell(ps[1]) if len(ps) > 1 else "(không có)"
                flag = " ⚠chồng lấn" if x.get("overlap") else ""
                print(f"  {x['into'][:42]:42} {c1:34} {c2:34} {x.get('dup_export', 0):,}{flag}")
    print(f"\n[Dự kiến trong kho] {ex['threads']:,} cuộc trò chuyện, {ex['messages']:,} tin "
          f"= thường {ex['export']:,} + mã hoá {ex['e2ee']:,}")
    print("  Sau khi build, chạy `verify` để đối chiếu đủ số tin và thứ tự 2 phần.")


def cmd_scan(a):
    src = os.path.abspath(a.src)
    e2ee_dirs = find_e2ee_dirs(src, getattr(a, "e2ee", None))
    inv = scan(src, skip=e2ee_dirs)
    s = summarize_inventory(inv)
    print(json.dumps({k: v for k, v in s.items() if k not in ("by_ext", "by_area")},
                     ensure_ascii=False, indent=1))
    print("Theo định dạng (top 12):")
    for r in s["by_ext"][:12]:
        print(f"  {r['ext']:8} {r['files']:>7,} file {r['bytes'] / 1e9:8.2f} GB")
    if a.no_messages:
        for d in e2ee_dirs:
            print(f"Tin nhắn mã hoá đầu-cuối: {d}")
        return
    log("Kiểm tra tin nhắn 2 nhóm (đọc toàn bộ, ~1–2 phút)…")
    rep = check_message_groups(src, inv["files"], e2ee_dirs, Clock(a.tz))
    print_message_check(rep)
    if a.json:
        dump_json(rep, os.path.abspath(a.json))
        print(f"Báo cáo đầy đủ (JSON): {os.path.abspath(a.json)}")


# --------------------------------------------------------------------------- #
# 2. BUILD — dựng kho JSON chuẩn hoá
# --------------------------------------------------------------------------- #
KNOWN_MSG_KEYS = {"sender_name", "timestamp_ms", "content", "photos", "videos", "audio_files",
                  "gifs", "files", "sticker", "share", "reactions", "is_unsent", "call_duration",
                  "is_geoblocked_for_viewer", "is_unsent_image_by_messenger_kid_parent"}


def normalize_message(m, owner, clock):
    ts = m.get("timestamp_ms") or 0
    media = []
    for key, kind in (("photos", "photo"), ("videos", "video"), ("audio_files", "audio"),
                      ("gifs", "gif"), ("files", "file")):
        for it in m.get(key) or []:
            if it.get("uri"):
                media.append({"kind": kind, "uri": it["uri"],
                              "ts": it.get("creation_timestamp")})
    sticker = (m.get("sticker") or {}).get("uri")
    text = m.get("content")
    if m.get("is_unsent"):
        mtype = "unsent"
    elif "call_duration" in m:
        mtype = "call"
    elif media:
        mtype = media[0]["kind"]
    elif sticker:
        mtype = "sticker"
    elif m.get("share"):
        mtype = "share"
    elif text:
        mtype = "text"
    else:
        mtype = "other"
    out = {
        "ts": ts,
        "time": clock.iso(ts),
        "sender": m.get("sender_name"),
        "from_me": m.get("sender_name") == owner,
        "type": mtype,
    }
    if text:
        out["text"] = text
    if media:
        out["media"] = media
    if sticker:
        out["sticker"] = sticker
    if m.get("share"):
        out["share"] = m["share"]
    if m.get("reactions"):
        out["reactions"] = [{"emoji": r.get("reaction"), "actor": r.get("actor"),
                             "ts": r.get("timestamp")} for r in m["reactions"]]
    if "call_duration" in m:
        out["call_duration"] = m["call_duration"]
    if m.get("is_unsent"):
        out["unsent"] = True
    extra = {k: v for k, v in m.items() if k not in KNOWN_MSG_KEYS}
    if extra:
        out["extra"] = extra  # không bỏ sót trường lạ -> khôi phục được nguyên vẹn
    key = f"{ts}|{out['sender']}|{text or ''}|{len(media)}|{sticker or ''}"
    out["id"] = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    return out


def count_records(obj):
    if isinstance(obj, list):
        return len(obj)
    if isinstance(obj, dict):
        lists = [v for v in obj.values() if isinstance(v, list)]
        if len(obj) == 1 and lists:
            return len(lists[0])
        if lists:
            return max(len(v) for v in lists)
        return 1
    return 1


def iter_records(obj):
    if isinstance(obj, list):
        yield from obj
    elif isinstance(obj, dict):
        lists = [v for v in obj.values() if isinstance(v, list)]
        if lists:
            for v in lists:
                yield from v
        else:
            yield obj


def first_ts(rec):
    if isinstance(rec, dict):
        for k in ("timestamp", "creation_timestamp", "start_timestamp", "timestamp_ms",
                  "registration_timestamp"):
            v = rec.get(k)
            if isinstance(v, (int, float)) and v > 0:
                return v
    return None


def build(a):
    src, out = os.path.abspath(a.src), os.path.abspath(a.out)
    clock = Clock(a.tz)
    t0 = time.time()
    log("Bước 1/6: kiểm kê các phần…")
    e2ee_dirs = find_e2ee_dirs(src, getattr(a, "e2ee", None))
    inv = scan(src, getattr(a, "zips", None), skip=e2ee_dirs)
    files = inv["files"]
    summary = summarize_inventory(inv)

    def abspath(rel):
        e = files.get(rel)
        return os.path.join(src, e["part"], rel) if e else None

    part_prefix = {}

    def url_of(uri):
        """Đường dẫn tương đối (URL) từ thư mục kho tới file media gốc; None nếu không có."""
        e = files.get(uri) if uri else None
        if not e:
            return None
        pre = part_prefix.get(e["part"])
        if pre is None:
            pre = part_prefix[e["part"]] = urllib.parse.quote(
                os.path.relpath(os.path.join(src, e["part"]), out).replace(os.sep, "/"))
        return pre + "/" + urllib.parse.quote(uri)

    log("Bước 2/6: chuẩn hoá tin nhắn…")
    threads = collections.defaultdict(list)
    for rel in files:
        m = THREAD_FILE_RE.match(rel)
        if m:
            threads[(m.group(1), m.group(2))].append(rel)
    owner, profile = find_owner(abspath, threads)
    log(f"  Chủ tài khoản: {owner}")

    # ---- tin nhắn mã hoá đầu-cuối: thành "phần" riêng của cuộc trò chuyện cũ nếu khớp chắc chắn ----
    e2ee_for = collections.defaultdict(list)  # (kind, tid) -> [conv]
    e2ee_report = {"dirs": e2ee_dirs, "files": 0, "empty": 0, "messages": 0, "media": 0,
                   "merged": [], "new": []}
    if e2ee_dirs:
        convs, e2ee_media = load_e2ee(e2ee_dirs, src, owner)
        for rel, e in e2ee_media.items():
            files.setdefault(rel, e)  # media dùng chung url_of / media index / verify
        e2ee_report["files"] = len(convs)
        e2ee_report["media"] = len(e2ee_media)
        convs_ne = [c for c in convs if c["messages"]]
        e2ee_report["empty"] = len(convs) - len(convs_ne)
        e2ee_report["messages"] = sum(len(c["messages"]) for c in convs_ne)
        e2ee_for, e2ee_report["merged"], e2ee_report["new"] = match_e2ee(
            convs, threads, owner, abspath)
        log(f"  Mã hoá đầu-cuối: {len(convs)} file ({e2ee_report['empty']} rỗng), "
            f"{e2ee_report['messages']:,} tin, {len(e2ee_media):,} media — thành phần riêng của "
            f"{len(e2ee_report['merged'])} cuộc cũ, tạo {len(e2ee_report['new'])} cuộc mới")
    summary["e2ee_storage"] = e2ee_report
    e2ee_rep_by = {r["into"]: r for r in e2ee_report["merged"]}
    e2ee_rep_by.update({r["thread"]: r for r in e2ee_report["new"]})
    totals = {"export_raw": 0, "export_kept": 0, "e2ee_raw": 0, "e2ee_kept": 0,
              "dup_export": 0, "dup_e2ee": 0, "threads_2_parts": 0, "threads_e2ee_only": 0,
              "export_first": 0, "e2ee_first": 0, "overlap": 0}
    inv["e2ee_storage"] = [os.path.relpath(d, src).replace(os.sep, "/") for d in e2ee_dirs]

    for d in ("messages", "viewer"):
        if os.path.isdir(os.path.join(out, d)):
            shutil.rmtree(os.path.join(out, d))
    ndjson_path = os.path.join(out, "messages", "messages.ndjson")
    os.makedirs(os.path.dirname(ndjson_path), exist_ok=True)
    thread_index = []
    msg_stats = MessageStats(owner, clock)
    extras = plus.Extras(out, owner, clock)
    with open(ndjson_path, "w", encoding="utf-8", newline="\n") as nd:
        for i, ((kind, tid), rels) in enumerate(sorted(threads.items())):
            econvs = e2ee_for.get((kind, tid), [])
            meta, plain, enc, st = read_thread_groups(kind, tid, rels, econvs, owner, clock,
                                                      abspath)
            # 2 phần đọc riêng: tin thường và tin mã hoá, không trộn theo giờ
            msgs, segments = order_segments(
                [(ORIGIN_EXPORT, plain.values()), (E2EE_KIND, enc.values())], clock)
            for k in st:
                totals[k] += st[k]
            totals["export_kept"] += len(plain)
            totals["e2ee_kept"] += len(enc)
            participants = [p.get("name") for p in meta.get("participants", [])]
            title = meta.get("title") or ", ".join(x for x in participants if x != owner)
            thread_id = f"{kind}/{tid}"
            tss = [x["ts"] for x in msgs if x["ts"]]
            info = {
                "thread_id": thread_id,
                "kind": kind,
                "title": title,
                "participants": participants,
                "is_group": len(participants) > 2,
                "is_still_participant": meta.get("is_still_participant"),
                "image": (meta.get("image") or {}).get("uri"),
                "message_count": len(msgs),
                "sent": sum(1 for x in msgs if x["from_me"]),
                "first": clock.iso(min(tss)) if tss else None,
                "last": clock.iso(max(tss)) if tss else None,
                "media_count": sum(len(x.get("media", ())) for x in msgs),
                "path": f"messages/threads/{kind}/{tid}.json",
            }
            if econvs:
                info["e2ee_messages"] = len(enc)  # số tin lấy từ bản lưu trữ mã hoá đầu-cuối
                info["segments"] = segments  # các phần đọc, theo thứ tự hiển thị
                rep = e2ee_rep_by.get(thread_id)
                if rep is not None:
                    rep.update(kept=len(enc), dup_export=st["dup_export"],
                               dup_e2ee=st["dup_e2ee"],
                               order=[s["origin"] for s in segments],
                               parts=[{k: s[k] for k in ("origin", "count", "first", "last")}
                                      for s in segments])
                if len(segments) == 2:
                    totals["threads_2_parts"] += 1
                    totals["export_first" if segments[0]["origin"] == ORIGIN_EXPORT
                           else "e2ee_first"] += 1
                    a_last = max(x["ts"] for x in msgs[:segments[1]["start"]])
                    if _first_ts(msgs[segments[1]["start"]:]) < a_last:
                        totals["overlap"] += 1  # 2 phần chồng lấn thời gian
                        if rep is not None:
                            rep["overlap"] = True
                elif segments and segments[0]["origin"] == E2EE_KIND:
                    totals["threads_e2ee_only"] += 1
            doc = {"schema": "fbvault.thread/" + SCHEMA_VERSION, **info,
                   "source": {"files": sorted(f"{files[r]['part']}/{r}" for r in rels)
                              + [c["file"] for c in econvs],
                              "meta": {k: v for k, v in meta.items()
                                       if k not in ("participants", "title", "image",
                                                    "is_still_participant")}},
                   "messages": msgs}
            dump_json(doc, os.path.join(out, info["path"]), pretty=False)
            for x in msgs:
                nd.write(json.dumps({"thread": thread_id, "id": x["id"], "ts": x["ts"],
                                     "sender": x["sender"], "from_me": x["from_me"],
                                     "type": x["type"], "text": x.get("text"),
                                     "n_media": len(x.get("media", ())),
                                     **({"origin": x["origin"]} if x.get("origin") else {})},
                                    ensure_ascii=False) + "\n")
            msg_stats.add_thread(info, msgs)
            extras.add_thread(info, msgs)
            write_viewer_thread(out, info, msgs, owner, url_of)
            thread_index.append(info)
            if (i + 1) % 200 == 0:
                log(f"  …{i + 1}/{len(threads)} cuộc trò chuyện")
    extras.finish_search(a.tz)
    e2ee_report["totals"] = totals
    log(f"  Tin thường: {totals['export_kept']:,} (đọc {totals['export_raw']:,}, "
        f"bỏ {totals['export_raw'] - totals['export_kept']:,} trùng)")
    if e2ee_dirs:
        log(f"  Tin mã hoá: {totals['e2ee_kept']:,} (đọc {totals['e2ee_raw']:,}, bỏ "
            f"{totals['dup_export']:,} đã có ở phần thường + {totals['dup_e2ee']:,} trùng nội bộ)")
        log(f"  {totals['threads_2_parts']} cuộc có 2 phần (thường trước: {totals['export_first']}, "
            f"mã hoá trước: {totals['e2ee_first']}, chồng lấn thời gian: {totals['overlap']}); "
            f"{totals['threads_e2ee_only']} cuộc chỉ có phần mã hoá")
    thread_index.sort(key=lambda t: -t["message_count"])
    dump_json({"schema": "fbvault.threads/" + SCHEMA_VERSION, "owner": owner,
               "threads": thread_index}, os.path.join(out, "messages", "threads.json"))
    write_viewer_index(out, thread_index, owner, a.tz, url_of)

    log("Bước 3/6: chuẩn hoá các nhóm dữ liệu khác…")
    data_dir = os.path.join(out, "data")
    if os.path.isdir(data_dir):
        shutil.rmtree(data_dir)
    catalog = []
    datasets = {}
    for rel in sorted(files):
        if not rel.endswith(".json") or THREAD_FILE_RE.match(rel):
            continue
        try:
            d = load_json(abspath(rel))
        except (ValueError, OSError) as e:
            catalog.append({"path": rel, "error": str(e)})
            continue
        datasets[rel] = d
        dump_json(d, os.path.join(data_dir, rel))
        years = collections.Counter()
        tss = []
        for r in iter_records(d):
            t = first_ts(r)
            if t:
                tss.append(t)
                years[clock.dt(t).year] += 1
        segs = rel.split("/")
        catalog.append({
            "path": "data/" + rel,
            "source": f"{files[rel]['part']}/{rel}",
            "category": segs[0] if segs[0] != "your_facebook_activity" else "/".join(segs[:2]),
            "name": os.path.splitext(segs[-1])[0],
            "records": count_records(d),
            "bytes": files[rel]["size"],
            "first": clock.iso(min(tss)) if tss else None,
            "last": clock.iso(max(tss)) if tss else None,
            "by_year": dict(sorted(years.items())),
        })
    dump_json({"schema": "fbvault.catalog/" + SCHEMA_VERSION, "datasets": catalog},
              os.path.join(out, "catalog.json"))

    log("Bước 4/6: chỉ mục media…")
    media_path = os.path.join(out, "media", "index.ndjson")
    os.makedirs(os.path.dirname(media_path), exist_ok=True)
    with open(media_path, "w", encoding="utf-8", newline="\n") as f:
        for rel, e in sorted(files.items()):
            ext = os.path.splitext(rel)[1].lower()
            if ext == ".json" or rel.endswith(".zip") and e["size"] == 0:
                continue
            f.write(json.dumps({"uri": rel, "part": e["part"], "bytes": e["size"],
                                "kind": media_kind(ext), "copies": e["copies"]},
                               ensure_ascii=False) + "\n")

    log("Bước 5/6: tính thống kê…")
    stats = compute_stats(summary, msg_stats, thread_index, datasets, files, clock,
                          owner, profile, src, out, url_of)
    log("  Mở rộng: tổng kết năm, insights, ngày này năm xưa, trình khám phá…")
    stats["years"] = plus.compute_years(extras, datasets, clock)
    stats["insights"] = plus.compute_insights(
        datasets, clock, thread_index, owner,
        {n: (v[0], len(v[1]), clock.iso(v[2]), clock.iso(v[3]))
         for n, v in msg_stats.sender_info.items()})
    plus.write_memories(out, extras, msg_stats, datasets, clock)
    plus.write_explorer(out, catalog, datasets)
    dump_json(stats, os.path.join(out, "stats.json"))
    dump_json(summary, os.path.join(out, "inventory.json"))

    log("Bước 6/6: chỉ mục tìm kiếm, manifest + checksum…")
    build_search_index(out)
    write_manifest(out, src, inv, owner, stats)
    render_dashboard(out)
    log(f"Hoàn tất trong {time.time() - t0:.0f}s → {out}")


def write_viewer_thread(out, info, msgs, owner, url_of):
    """viewer/t/<kind>/<id>.js — dữ liệu gọn cho trang xem lịch sử tin nhắn (nạp được cả qua file://)."""
    people, pidx = [], {}

    def pi(name):
        if name not in pidx:
            pidx[name] = len(people)
            people.append(name)
        return pidx[name]

    rows = []
    for x in msgs:
        rec = [x["ts"], pi(x["sender"]), x.get("text") or "", x["type"]]
        ex = {}
        if x.get("media"):
            ex["m"] = [[mm["kind"], url_of(mm["uri"]), os.path.basename(mm["uri"])]
                       for mm in x["media"]]
        if x.get("sticker"):
            ex["s"] = url_of(x["sticker"])
        if x.get("share"):
            ex["l"] = x["share"].get("link") or x["share"].get("share_text")
        if x.get("reactions"):
            ex["r"] = [[r.get("emoji"), r.get("actor")] for r in x["reactions"]]
        if "call_duration" in x:
            ex["c"] = x["call_duration"]
        if ex:
            rec.append(ex)
        rows.append(rec)
    payload = {"id": info["thread_id"], "title": info["title"], "kind": info["kind"],
               "is_group": info["is_group"], "participants": info["participants"],
               "count": info["message_count"], "sent": info["sent"],
               "first": info["first"], "last": info["last"], "img": url_of(info["image"]),
               "people": people, "me": pidx.get(owner, -1), "m": rows}
    if info.get("segments"):
        # các phần đọc: [nguồn, vị trí bắt đầu, số tin, đầu, cuối] — theo thứ tự hiển thị
        payload["seg"] = [[s["origin"], s["start"], s["count"], s["first"], s["last"]]
                          for s in info["segments"]]
    path = os.path.join(out, "viewer", "t", *info["thread_id"].split("/")) + ".js"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("window.__THREAD__(")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(");\n")


def write_viewer_index(out, thread_index, owner, tz, url_of):
    rows = [{"id": t["thread_id"], "title": t["title"], "kind": t["kind"], "g": t["is_group"],
             "n": t["message_count"], "s": t["sent"], "f": t["first"], "l": t["last"],
             "img": url_of(t["image"]), "p": ", ".join(x for x in t["participants"][:30] if x),
             **({"e": t["e2ee_messages"], "np": len(t.get("segments") or ())}
                if t.get("e2ee_messages") is not None else {})}
            for t in thread_index]
    path = os.path.join(out, "viewer", "threads.js")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("window.__THREADS__(")
        json.dump({"owner": owner, "tz": tz, "threads": rows}, f, ensure_ascii=False,
                  separators=(",", ":"))
        f.write(");\n")


class MessageStats:
    def __init__(self, owner, clock):
        self.owner, self.clock = owner, clock
        self.by_month = collections.defaultdict(lambda: [0, 0])
        self.by_day = collections.Counter()
        self.heat = [[0] * 24 for _ in range(7)]
        self.heat_me = [[0] * 24 for _ in range(7)]
        self.types = collections.Counter()
        self.emojis = collections.Counter()
        self.senders = collections.Counter()
        self.kinds = collections.Counter()
        self.total = self.sent = 0
        self.calls = 0
        self.call_seconds = 0
        self.chars_sent = 0
        self.words_sent = 0
        self.first = self.last = None
        self.month_thread = collections.defaultdict(collections.Counter)
        self.day_thread = collections.defaultdict(collections.Counter)
        self.sender_info = {}  # tên -> [số tin, {thread}, ts đầu, ts cuối]

    def add_thread(self, info, msgs):
        self.kinds[info["kind"]] += 1
        tid = info["thread_id"]
        for x in msgs:
            if not x["ts"]:
                continue
            d = self.clock.dt(x["ts"])
            self.total += 1
            me = x["from_me"]
            mon, day = d.strftime("%Y-%m"), d.strftime("%Y-%m-%d")
            self.by_month[mon][0 if me else 1] += 1
            self.by_day[day] += 1
            self.month_thread[mon][tid] += 1
            self.day_thread[day][tid] += 1
            si = self.sender_info.get(x["sender"])
            if si is None:
                si = self.sender_info[x["sender"]] = [0, set(), x["ts"], x["ts"]]
            si[0] += 1
            si[1].add(tid)
            si[2] = min(si[2], x["ts"])
            si[3] = max(si[3], x["ts"])
            self.heat[d.weekday()][d.hour] += 1
            if me:
                self.sent += 1
                self.heat_me[d.weekday()][d.hour] += 1
                t = x.get("text") or ""
                self.chars_sent += len(t)
                self.words_sent += len(t.split())
            else:
                self.senders[x["sender"]] += 1
            self.types[x["type"]] += 1
            if x["type"] == "call":
                self.calls += 1
                self.call_seconds += x.get("call_duration") or 0
            for r in x.get("reactions", ()):
                if r.get("emoji"):
                    self.emojis[r["emoji"]] += 1
            self.first = x["ts"] if self.first is None else min(self.first, x["ts"])
            self.last = x["ts"] if self.last is None else max(self.last, x["ts"])


def _get(datasets, rel, key=None):
    d = datasets.get(rel)
    if d is None:
        return []
    if key:
        return d.get(key, []) if isinstance(d, dict) else []
    return list(iter_records(d))


def _year_counts(records, clock):
    c = collections.Counter()
    for r in records:
        t = first_ts(r)
        if t:
            c[clock.dt(t).year] += 1
    return c


def compute_stats(summary, ms, thread_index, datasets, files, clock, owner, profile, src, out,
                  url_of=None):
    A = "your_facebook_activity/"
    posts = _get(datasets, A + "posts/your_posts__check_ins__photos_and_videos_1.json")
    comments = _get(datasets, A + "comments_and_reactions/comments.json", "comments_v2")
    reactions = []
    for rel in datasets:
        if rel.startswith(A + "comments_and_reactions/likes_and_reactions"):
            reactions += _get(datasets, rel)
    friends = _get(datasets, "connections/friends/your_friends.json", "friends_v2")
    removed = _get(datasets, "connections/friends/removed_friends.json", "deleted_friends_v2")
    followers = _get(datasets, "connections/followers/people_who_followed_you.json")
    searches = _get(datasets, "logged_information/search/your_search_history.json", "searches_v2")
    pages = _get(datasets, A + "pages/pages_you've_liked.json", "page_likes_v2")
    groups = _get(datasets, A + "groups/your_group_membership_activity.json", "groups_joined_v2")
    group_posts = _get(datasets, A + "groups/group_posts_and_comments.json", "group_posts_v2")
    group_comments = _get(datasets, A + "groups/your_comments_in_groups.json", "group_comments_v2")
    acct = _get(datasets, "security_and_login_information/account_activity.json",
                "account_activity_v2")
    notifications = _get(datasets, "logged_information/notifications/notifications.json",
                         "notifications_v2")

    yearly_sources = {
        "messages": None, "posts": posts, "comments": comments, "reactions": reactions,
        "searches": searches, "friends_added": friends, "friends_removed": removed,
        "groups_joined": groups, "pages_liked": pages,
    }
    years = collections.defaultdict(dict)
    for m, (s, r) in ms.by_month.items():
        y = int(m[:4])
        years[y]["messages"] = years[y].get("messages", 0) + s + r
    for name, recs in yearly_sources.items():
        if recs is None:
            continue
        for y, n in _year_counts(recs, clock).items():
            years[y][name] = n
    yearly = [{"year": y, **{k: years[y].get(k, 0) for k in yearly_sources}}
              for y in sorted(years)]

    vi_react = {"Thích": "LIKE", "Yêu thích": "LOVE", "Haha": "HAHA", "Wow": "WOW",
                "Buồn": "SORRY", "Phẫn nộ": "ANGER", "Thương thương": "CARE", "Like": "LIKE",
                "Love": "LOVE", "Sad": "SORRY", "Angry": "ANGER", "Care": "CARE"}
    fb_reacts = collections.Counter()
    for r in reactions:
        for d in r.get("data", []):  # định dạng cũ
            rr = (d.get("reaction") or {}).get("reaction")
            if rr:
                fb_reacts[rr] += 1
        for lv in r.get("label_values", []):  # định dạng mới (2024+)
            if lv.get("label") in ("Cảm xúc", "Reaction") and lv.get("value"):
                fb_reacts[vi_react.get(lv["value"], lv["value"])] += 1

    search_terms = collections.Counter()
    for s in searches:
        for d in s.get("data", []):
            t = (d.get("text") or "").strip().strip('"').lower()
            if t:
                search_terms[t] += 1

    cities = collections.Counter()
    countries = collections.Counter()
    actions = collections.Counter()
    browsers = collections.Counter()
    for r in acct:
        if r.get("city"):
            cities[r["city"]] += 1
        if r.get("country"):
            countries[r["country"]] += 1
        if r.get("action"):
            actions[r["action"]] += 1
        ua = r.get("user_agent") or ""
        dev = ("Android" if "Android" in ua else "iPhone/iOS" if ("iPhone" in ua or "iOS" in ua)
               else "Windows" if "Windows" in ua else "macOS" if "Mac OS" in ua
               else "Linux" if "Linux" in ua else "Khác")
        browsers[dev] += 1

    # chuỗi ngày nhắn tin liên tục dài nhất
    days = sorted(ms.by_day)
    best = cur = 0
    best_end = None
    prev = None
    for d in days:
        dd = dt.date.fromisoformat(d)
        cur = cur + 1 if prev and (dd - prev).days == 1 else 1
        if cur > best:
            best, best_end = cur, dd
        prev = dd

    # thư mục ảnh minh hoạ: ảnh từ bài viết của chính chủ
    def rel_url(uri):
        e = files.get(uri)
        if not e:
            return None
        ap = os.path.join(src, e["part"], uri)
        return urllib.parse.quote(os.path.relpath(ap, out).replace(os.sep, "/"))

    gallery = []
    for p in sorted(posts, key=lambda x: -(x.get("timestamp") or 0)):
        for att in p.get("attachments", []):
            for d in att.get("data", []):
                med = d.get("media") or {}
                uri = med.get("uri", "")
                if ("stickers_used" not in uri and rel_url(uri)
                        and os.path.splitext(uri)[1].lower() in MEDIA_KINDS["photo"]):
                    text = next((x.get("post") for x in p.get("data", []) if x.get("post")), None)
                    gallery.append({"src": rel_url(uri), "ts": clock.iso(p.get("timestamp")),
                                    "caption": (med.get("description") or text or med.get("title")
                                                or p.get("title") or "")[:120]})
        if len(gallery) >= 24:
            break

    def avatar(t):
        return rel_url(t["image"]) if t.get("image") else None

    top_groups = [t for t in thread_index if t["is_group"]][:15]
    top_direct = [t for t in thread_index if not t["is_group"]][:15]

    def slim(t):
        return {"title": t["title"], "count": t["message_count"], "sent": t["sent"],
                "kind": t["kind"], "first": t["first"], "last": t["last"],
                "media": t["media_count"], "img": avatar(t), "id": t["thread_id"]}

    media_by_kind = collections.Counter()
    media_bytes_kind = collections.Counter()
    for rel, e in files.items():
        ext = os.path.splitext(rel)[1].lower()
        if ext != ".json":
            k = media_kind(ext)
            media_by_kind[k] += 1
            media_bytes_kind[k] += e["size"]

    all_ts = [t for t in (ms.first, ms.last) if t]
    for recs in (posts, comments, reactions, friends, searches, pages, groups):
        all_ts += [first_ts(r) for r in recs if first_ts(r)]
    reg = profile.get("registration_timestamp")

    return {
        "schema": "fbvault.stats/" + SCHEMA_VERSION,
        "generated_at": dt.datetime.now(clock.tz).isoformat(timespec="seconds"),
        "tz_hours": clock.tz.utcoffset(None).total_seconds() / 3600,
        "owner": owner,
        "registered": clock.iso(reg) if reg else None,
        "overview": {
            "messages": ms.total, "sent": ms.sent, "received": ms.total - ms.sent,
            "threads": len(thread_index),
            "group_threads": sum(1 for t in thread_index if t["is_group"]),
            "direct_threads": sum(1 for t in thread_index if not t["is_group"]),
            "posts": len(posts), "comments": len(comments), "reactions": len(reactions),
            "friends": len(friends), "friends_removed": len(removed),
            "followers": len(followers), "searches": len(searches),
            "pages_liked": len(pages), "groups_joined": len(groups),
            "group_posts": len(group_posts), "group_comments": len(group_comments),
            "notifications": len(notifications),
            "calls": ms.calls, "call_minutes": round(ms.call_seconds / 60),
            "words_sent": ms.words_sent, "chars_sent": ms.chars_sent,
            "active_days": len(ms.by_day),
            "longest_streak": best,
            "longest_streak_end": best_end.isoformat() if best_end else None,
            "first_activity": clock.iso(min(all_ts)) if all_ts else None,
            "last_activity": clock.iso(max(all_ts)) if all_ts else None,
            "datasets": len(datasets),
        },
        "storage": {
            "parts": len(summary["parts"]),
            "total_files": summary["total_files"], "total_bytes": summary["total_bytes"],
            "unique_files": summary["unique_files"], "unique_bytes": summary["unique_bytes"],
            "duplicate_copies": summary["duplicate_copies"],
            "duplicate_bytes": summary["duplicate_bytes"],
            "zip_archive": summary["zip_archive"],
            "by_ext": summary["by_ext"][:14],
            "by_area": summary["by_area"][:12],
            "by_kind": [{"kind": k, "files": media_by_kind[k], "bytes": media_bytes_kind[k]}
                        for k, _ in media_bytes_kind.most_common()],
            "per_part": [{"name": (p["name"] if p["name"] != "." else os.path.basename(src))[-8:],
                          "files": p["files"], "bytes": p["bytes"]}
                         for p in summary["parts"]],
        },
        "messages_by_month": [{"month": m, "sent": v[0], "received": v[1]}
                              for m, v in sorted(ms.by_month.items())],
        "heatmap": {"days": WEEKDAYS_VI, "all": ms.heat, "me": ms.heat_me},
        "message_types": [{"type": k, "count": v} for k, v in ms.types.most_common()],
        "message_emojis": [{"emoji": k, "count": v} for k, v in ms.emojis.most_common(12)],
        "top_senders": [{"name": k, "count": v} for k, v in ms.senders.most_common(15)],
        "thread_kinds": [{"kind": k, "count": v} for k, v in ms.kinds.most_common()],
        "top_groups": [slim(t) for t in top_groups],
        "top_direct": [slim(t) for t in top_direct],
        "busiest_days": [{"day": d, "count": n} for d, n in ms.by_day.most_common(10)],
        "yearly": yearly,
        "fb_reactions": [{"reaction": k, "count": v} for k, v in fb_reacts.most_common()],
        "top_searches": [{"term": k, "count": v} for k, v in search_terms.most_common(15)],
        "logins": {
            "cities": [{"name": k, "count": v} for k, v in cities.most_common(10)],
            "countries": [{"name": k, "count": v} for k, v in countries.most_common(8)],
            "actions": [{"name": k, "count": v} for k, v in actions.most_common(10)],
            "devices": [{"name": k, "count": v} for k, v in browsers.most_common()],
        },
        "gallery": gallery,
        "lists": full_lists(ms, thread_index, clock, url_of or (lambda u: None), owner,
                            friends, removed, pages, groups, searches, acct, posts, comments,
                            cities, countries),
    }


def _name_of(rec):
    for d in rec.get("data", []) if isinstance(rec.get("data"), list) else []:
        if isinstance(d, dict) and d.get("name"):
            return d["name"]
    return rec.get("name") or rec.get("title") or ""


def full_lists(ms, thread_index, clock, url_of, owner, friends, removed, pages, groups,
               searches, acct, posts, comments, cities, countries):
    """Danh sách đầy đủ cho các bảng chi tiết trong dashboard."""
    titles = {t["thread_id"]: t["title"] for t in thread_index}

    def tlist(counter, n):
        return [{"id": k, "title": titles.get(k, k), "count": v} for k, v in counter.most_common(n)]

    def iso(ts):
        return clock.iso(ts) if ts else None

    search_last = {}
    search_cnt = collections.Counter()
    for r in searches:
        for d in r.get("data", []):
            t = (d.get("text") or "").strip().strip('"')
            if t:
                k = t.lower()
                search_cnt[k] += 1
                search_last[k] = max(search_last.get(k, 0), r.get("timestamp") or 0)

    def ua_dev(ua):
        ua = ua or ""
        return ("Android" if "Android" in ua else "iPhone/iOS" if ("iPhone" in ua or "iOS" in ua)
                else "Windows" if "Windows" in ua else "macOS" if "Mac OS" in ua
                else "Linux" if "Linux" in ua else "Khác")

    def post_text(p):
        for d in p.get("data", []):
            if isinstance(d, dict) and d.get("post"):
                return d["post"]
        return ""

    def n_media(p):
        return sum(1 for a in p.get("attachments", []) for d in a.get("data", [])
                   if isinstance(d, dict) and d.get("media"))

    def comment_text(c):
        for d in c.get("data", []):
            if isinstance(d, dict) and isinstance(d.get("comment"), dict):
                return d["comment"].get("comment") or ""
        return ""

    return {
        "threads": [{"id": t["thread_id"], "title": t["title"], "kind": t["kind"],
                     "g": t["is_group"], "count": t["message_count"], "sent": t["sent"],
                     "media": t["media_count"], "first": t["first"], "last": t["last"],
                     "members": len(t["participants"]), "img": url_of(t["image"]),
                     "people": ", ".join(x for x in t["participants"][:60] if x)}
                    for t in thread_index],
        "senders": sorted(({"name": n, "count": v[0], "threads": len(v[1]),
                            "first": iso(v[2]), "last": iso(v[3]), "me": n == owner}
                           for n, v in ms.sender_info.items()), key=lambda r: -r["count"]),
        "month_threads": {m: tlist(c, 12) for m, c in ms.month_thread.items()},
        "days": [{"day": d, "count": n, "threads": tlist(ms.day_thread[d], 5)}
                 for d, n in ms.by_day.most_common(200)],
        "emojis": [{"emoji": k, "count": v} for k, v in ms.emojis.most_common()],
        "searches": [{"term": k, "count": v, "last": iso(search_last.get(k))}
                     for k, v in search_cnt.most_common()],
        "friends": [{"name": r.get("name"), "date": iso(r.get("timestamp"))} for r in friends],
        "removed": [{"name": r.get("name"), "date": iso(r.get("timestamp"))} for r in removed],
        "pages": [{"name": r.get("name"), "date": iso(r.get("timestamp")), "url": r.get("url")}
                  for r in pages],
        "groups": [{"name": _name_of(r), "date": iso(r.get("timestamp"))} for r in groups],
        "logins": [{"time": iso(r.get("timestamp")), "action": r.get("action"),
                    "city": r.get("city"), "country": r.get("country"), "ip": r.get("ip_address"),
                    "device": ua_dev(r.get("user_agent")), "ua": (r.get("user_agent") or "")[:160]}
                   for r in sorted(acct, key=lambda r: -(r.get("timestamp") or 0))],
        "cities": [{"name": k, "count": v} for k, v in cities.most_common()],
        "countries": [{"name": k, "count": v} for k, v in countries.most_common()],
        "posts": [{"date": iso(p.get("timestamp")), "title": p.get("title") or "",
                   "text": post_text(p)[:500], "media": n_media(p)}
                  for p in sorted(posts, key=lambda p: -(p.get("timestamp") or 0))],
        "comments": [{"date": iso(c.get("timestamp")), "title": c.get("title") or "",
                      "text": comment_text(c)[:500]}
                     for c in sorted(comments, key=lambda c: -(c.get("timestamp") or 0))],
    }


def write_manifest(out, src, inv, owner, stats):
    entries = {}
    for dp, _dn, fn in os.walk(out):
        for f in fn:
            ap = os.path.join(dp, f)
            rel = os.path.relpath(ap, out).replace(os.sep, "/")
            if (rel in ("manifest.json", "dashboard.html", "viewer.html")
                    or rel.endswith(".html") and "/" not in rel
                    or rel.split("/")[0] in ("exports", "search", "memories", "explorer")):
                continue  # file sinh ra / tạo lại được, không thuộc dữ liệu kho
            entries[rel] = {"bytes": os.path.getsize(ap), "sha256": sha256_file(ap)}
    manifest = {
        "schema": "fbvault.manifest/" + SCHEMA_VERSION,
        "tool": {"name": "fbvault", "version": TOOL_VERSION},
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "owner": owner,
        "source": {"root": src, "parts": inv["parts"], "zip_archive": inv["zip_archive"],
                   "e2ee_storage": inv.get("e2ee_storage", [])},
        "counts": {k: stats["overview"][k] for k in ("messages", "threads", "posts", "comments",
                                                    "reactions", "friends", "datasets")},
        "layout": {
            "messages/threads.json": "Danh sách cuộc trò chuyện (metadata)",
            "messages/threads/<kind>/<id>.json": "Toàn bộ tin nhắn 1 cuộc trò chuyện, đã sửa mã hoá, tăng dần theo thời gian (cuộc có tin mã hoá: theo từng phần, xem segments)",
            "messages/messages.ndjson": "Mỗi dòng một tin nhắn — để tìm kiếm/nạp vào DuckDB, SQLite",
            "messages/messages.fold.txt": "Chỉ mục tìm kiếm không dấu, dòng N ứng với tin nhắn N",
            "data/<đường dẫn gốc>.json": "Các nhóm dữ liệu khác, giữ nguyên cấu trúc Facebook, đã sửa mã hoá",
            "media/index.ndjson": "Chỉ mục media: uri -> phần chứa file, kích thước, số bản trùng",
            "catalog.json": "Danh mục bộ dữ liệu: số bản ghi, khoảng thời gian, phân bố theo năm",
            "stats.json": "Số liệu tổng hợp dùng cho dashboard",
            "inventory.json": "Kiểm kê các phần tải xuống, dung lượng, file trùng",
        },
        "files": entries,
    }
    dump_json(manifest, os.path.join(out, "manifest.json"))


def cmd_build(a):
    build(a)


# --------------------------------------------------------------------------- #
# 3. REPORT — dashboard HTML tự chứa (không cần Internet)
# --------------------------------------------------------------------------- #
def render_dashboard(out):
    tpl_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard_template.html")
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    with open(os.path.join(out, "stats.json"), encoding="utf-8") as f:
        stats = f.read()
    payload = stats.replace("</", "<\\/")
    html_out = tpl.replace("/*__STATS__*/null", payload)
    with open(os.path.join(out, "dashboard.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(html_out)
    log("Dashboard: " + os.path.join(out, "dashboard.html"))
    shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer_template.html"),
                    os.path.join(out, "viewer.html"))
    log("Trang xem tin nhắn: " + os.path.join(out, "viewer.html"))
    plus.render_pages(out)


def cmd_report(a):
    render_dashboard(os.path.abspath(a.out))


def cmd_refresh(a):
    out = os.path.abspath(a.out)
    plus.refresh(out, Clock(a.tz))
    render_dashboard(out)


# --------------------------------------------------------------------------- #
# 4. SEARCH — tra cứu tin nhắn
# --------------------------------------------------------------------------- #
def _build_fold_table():
    import unicodedata
    table = {}
    for cp in list(range(0xC0, 0x250)) + list(range(0x1E00, 0x1F00)):
        ch = chr(cp)
        base = "".join(c for c in unicodedata.normalize("NFD", ch)
                       if unicodedata.category(c) != "Mn")
        if base != ch:
            table[cp] = base
    table[ord("đ")] = "d"
    table[ord("Đ")] = "d"
    return table


_FOLD = _build_fold_table()


def _fold(s: str) -> str:
    """Bỏ dấu tiếng Việt + chữ thường, để "hop lop" khớp "Họp lớp"."""
    return s.lower().translate(_FOLD)


def build_search_index(out):
    """messages.fold.txt: mỗi dòng = nội dung + người gửi đã bỏ dấu, khớp từng dòng messages.ndjson."""
    src = os.path.join(out, "messages", "messages.ndjson")
    dst = os.path.join(out, "messages", "messages.fold.txt")
    with open(src, encoding="utf-8") as f, open(dst, "w", encoding="utf-8", newline="\n") as g:
        for line in f:
            r = json.loads(line)
            text = f"{r.get('text') or ''} | {r.get('sender') or ''}"
            g.write(_fold(text).replace("\n", " ").replace("\r", " ") + "\n")
    return dst


def cmd_index(a):
    log("Chỉ mục tìm kiếm: " + build_search_index(os.path.abspath(a.out)))


def cmd_search(a):
    path = os.path.join(a.out, "messages", "messages.ndjson")
    q = _fold(a.query)
    since = dt.datetime.fromisoformat(a.since).timestamp() * 1000 if a.since else None
    until = dt.datetime.fromisoformat(a.until).timestamp() * 1000 if a.until else None
    clock = Clock(a.tz)
    n = 0
    fold_path = os.path.join(a.out, "messages", "messages.fold.txt")
    folds = open(fold_path, encoding="utf-8") if os.path.exists(fold_path) else None
    with open(path, encoding="utf-8") as f:
        for line in f:
            fl = next(folds) if folds else None
            if q and q not in (fl if fl is not None else _fold(line)):  # lọc nhanh trước khi parse JSON
                continue
            r = json.loads(line)
            if since and r["ts"] < since or until and r["ts"] > until:
                continue
            if a.sender and _fold(a.sender) not in _fold(r["sender"] or ""):
                continue
            if a.thread and a.thread not in r["thread"]:
                continue
            if q and q not in _fold(r.get("text") or ""):
                continue
            n += 1
            text = " ⏎ ".join((r.get("text") or f"<{r['type']}>").split("\n"))
            if not a.full and len(text) > 200:
                text = text[:200] + "…"
            print(f"{clock.iso(r['ts'])}  [{r['thread']}]  {r['sender']}: {text}")
            if n >= a.limit:
                print(f"… dừng ở {a.limit} kết quả (dùng --limit để tăng)")
                break
    print(f"{n} kết quả")


# --------------------------------------------------------------------------- #
# 5. VERIFY — kiểm tra toàn vẹn
# --------------------------------------------------------------------------- #
def check_vault_messages(out):
    """Kiểm tra tin nhắn trong kho theo 2 nhóm (thường / mã hoá): đủ số lượng, mỗi phần tăng
    dần theo thời gian, đúng nguồn, phần bắt đầu sớm hơn đứng trước. -> số lỗi."""
    idx = json.load(open(os.path.join(out, "messages", "threads.json"), encoding="utf-8"))
    errs = []
    tot = collections.Counter()
    for t in idx["threads"]:
        doc = json.load(open(os.path.join(out, t["path"]), encoding="utf-8"))
        ms, tid = doc["messages"], t["thread_id"]
        tot["msgs"] += len(ms)
        if len(ms) != t["message_count"]:
            errs.append(f"{tid}: có {len(ms)} tin, danh sách ghi {t['message_count']}")
        n_enc = sum(1 for m in ms if m.get("origin") == E2EE_KIND)
        tot["e2ee"] += n_enc
        tot["export"] += len(ms) - n_enc
        segs = doc.get("segments")
        if not segs:
            segs = [{"origin": ORIGIN_EXPORT, "start": 0, "count": len(ms)}]
            if n_enc:
                errs.append(f"{tid}: có {n_enc} tin mã hoá nhưng không có mô tả phần")
        else:
            tot["threads_2_parts" if len(segs) > 1 else
                "threads_e2ee_only" if segs[0]["origin"] == E2EE_KIND else "threads_dup_only"] += 1
            if n_enc != t.get("e2ee_messages", 0):
                errs.append(f"{tid}: {n_enc} tin mã hoá, danh sách ghi {t.get('e2ee_messages')}")
        pos, prev_first = 0, None
        for s in segs:
            part = ms[s["start"]:s["start"] + s["count"]]
            if s["start"] != pos or len(part) != s["count"]:
                errs.append(f"{tid}: phần {s['origin']} lệch vị trí/số tin")
            pos = s["start"] + s["count"]
            if any(part[j]["ts"] > part[j + 1]["ts"] for j in range(len(part) - 1)):
                errs.append(f"{tid}: phần {s['origin']} không tăng dần theo thời gian")
            want_enc = s["origin"] == E2EE_KIND
            if any((m.get("origin") == E2EE_KIND) != want_enc for m in part):
                errs.append(f"{tid}: phần {s['origin']} lẫn tin của nhóm kia")
            f0 = _first_ts(part)
            if prev_first is not None and f0 < prev_first:
                errs.append(f"{tid}: phần {s['origin']} bắt đầu sớm hơn phần trước nhưng đứng sau")
            prev_first = f0
        if pos != len(ms):
            errs.append(f"{tid}: các phần chỉ phủ {pos}/{len(ms)} tin")
    nd = 0
    with open(os.path.join(out, "messages", "messages.ndjson"), encoding="utf-8") as f:
        for _ in f:
            nd += 1
    if nd != tot["msgs"]:
        errs.append(f"messages.ndjson có {nd:,} dòng, các cuộc trò chuyện có {tot['msgs']:,} tin")
    inv_path = os.path.join(out, "inventory.json")
    if os.path.exists(inv_path):
        tt = (json.load(open(inv_path, encoding="utf-8")).get("e2ee_storage") or {}).get("totals")
        if tt:
            for k, n in (("export_kept", tot["export"]), ("e2ee_kept", tot["e2ee"])):
                if tt.get(k) != n:
                    errs.append(f"inventory {k}={tt.get(k)}, trong kho đếm được {n}")
    for e in errs[:30]:
        print("TIN NHẮN", e)
    print(f"Tin nhắn: {tot['msgs']:,} = thường {tot['export']:,} + mã hoá {tot['e2ee']:,}; "
          f"{tot['threads_2_parts']} cuộc có 2 phần, {tot['threads_e2ee_only']} cuộc chỉ có phần "
          f"mã hoá" + (f", {tot['threads_dup_only']} cuộc có file mã hoá nhưng toàn tin trùng"
                       if tot["threads_dup_only"] else "") + f"; lỗi {len(errs)}")
    return len(errs)


def cmd_verify(a):
    out = os.path.abspath(a.out)
    man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    bad = missing = 0
    for rel, e in man["files"].items():
        ap = os.path.join(out, rel)
        if not os.path.exists(ap):
            missing += 1
            print("THIẾU   ", rel)
        elif sha256_file(ap) != e["sha256"]:
            bad += 1
            print("SAI HASH", rel)
    print(f"Kho: {len(man['files'])} file, thiếu {missing}, sai {bad}")
    bad += check_vault_messages(out)
    if a.media:
        src = man["source"]["root"]
        lost = 0
        with open(os.path.join(out, "media", "index.ndjson"), encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                ap = os.path.join(src, r["part"], r["uri"])
                if not os.path.exists(ap) or os.path.getsize(ap) != r["bytes"]:
                    lost += 1
                    if lost <= 20:
                        print("MEDIA LỖI", r["uri"])
        print(f"Media lỗi/thiếu: {lost}")
        bad += lost
    sys.exit(1 if bad or missing else 0)


# --------------------------------------------------------------------------- #
# 6. EXPORT-THREAD — khôi phục 1 cuộc trò chuyện ra dạng đọc được
# --------------------------------------------------------------------------- #
def cmd_export_thread(a):
    out = os.path.abspath(a.out)
    idx = json.load(open(os.path.join(out, "messages", "threads.json"), encoding="utf-8"))
    cands = [t for t in idx["threads"] if a.thread in t["thread_id"] or a.thread == t["title"]]
    if not cands:
        sys.exit("Không tìm thấy cuộc trò chuyện")
    t = cands[0]
    doc = json.load(open(os.path.join(out, t["path"]), encoding="utf-8"))
    man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    media_parts = {}
    used = {x["uri"] for m in doc["messages"] for x in m.get("media", [])}
    with open(os.path.join(out, "media", "index.ndjson"), encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["uri"] in used:
                media_parts[r["uri"]] = r["part"]
    src = man["source"]["root"]
    dest_dir = os.path.join(out, "exports")
    os.makedirs(dest_dir, exist_ok=True)
    base = os.path.join(dest_dir, t["thread_id"].replace("/", "__"))
    segs = doc.get("segments") or []
    seg_at = {s["start"]: (n, s) for n, s in enumerate(segs, 1)} if len(segs) > 1 else {}

    def seg_title(n, s):
        return (f"Phần {n}/{len(segs)} · {s['label']} · {s['count']:,} tin · "
                f"{s['first']} → {s['last']}")

    if a.format == "txt":
        with open(base + ".txt", "w", encoding="utf-8") as f:
            f.write(f"# {doc['title']}  ({doc['message_count']} tin nhắn)\n")
            for k, m in enumerate(doc["messages"]):
                if k in seg_at:
                    f.write(f"\n===== {seg_title(*seg_at[k])} =====\n")
                extra = " ".join(f"[{x['kind']}]" for x in m.get("media", []))
                f.write(f"{m['time']}  {m['sender']}: {m.get('text') or ''} {extra}\n")
        print(base + ".txt")
        return
    rows = []
    for k, m in enumerate(doc["messages"]):
        if k in seg_at:
            rows.append(f'<h3 class="seg">{html.escape(seg_title(*seg_at[k]))}</h3>')
        body = html.escape(m.get("text") or "")
        for x in m.get("media", []):
            part = media_parts.get(x["uri"])
            if not part:
                body += f'<div class="miss">[{x["kind"]} không còn trong bản tải]</div>'
                continue
            url = urllib.parse.quote(os.path.relpath(os.path.join(src, part, x["uri"]),
                                                     dest_dir).replace(os.sep, "/"))
            if x["kind"] in ("photo", "gif"):
                body += f'<img loading="lazy" src="{url}">'
            elif x["kind"] == "video":
                body += f'<video controls preload="none" src="{url}"></video>'
            elif x["kind"] == "audio":
                body += f'<audio controls preload="none" src="{url}"></audio>'
            else:
                body += f'<a href="{url}">📎 {html.escape(os.path.basename(x["uri"]))}</a>'
        if m.get("share", {}).get("link"):
            body += f'<a href="{html.escape(m["share"]["link"])}">🔗 {html.escape(m["share"]["link"])}</a>'
        if m.get("reactions"):
            body += '<span class="re">' + "".join(html.escape(r["emoji"] or "") for r in m["reactions"]) + "</span>"
        rows.append(f'<div class="m {"me" if m["from_me"] else ""}"><b>{html.escape(m["sender"] or "")}</b>'
                    f'<time>{m["time"]}</time><div>{body}</div></div>')
    page = f"""<!doctype html><meta charset="utf-8"><title>{html.escape(doc['title'])}</title>
<style>body{{font:14px system-ui;max-width:760px;margin:auto;padding:16px;background:#f5f5f5}}
.m{{background:#fff;border-radius:10px;padding:8px 12px;margin:6px 60px 6px 0}}.me{{background:#dbeafe;margin:6px 0 6px 60px}}
time{{color:#666;font-size:11px;margin-left:8px}}img,video{{max-width:100%;max-height:320px;display:block;margin-top:4px;border-radius:6px}}
.re{{float:right}}.miss{{color:#a00;font-size:12px}}
.seg{{background:#334;color:#fff;border-radius:8px;padding:8px 12px;margin:22px 0 10px;font-size:14px}}</style>
<h2>{html.escape(doc['title'])}</h2><p>{doc['message_count']:,} tin nhắn · {doc['first']} → {doc['last']}</p>
{''.join(rows)}"""
    with open(base + ".html", "w", encoding="utf-8") as f:
        f.write(page)
    print(base + ".html")


# --------------------------------------------------------------------------- #
# 7. CONSOLIDATE — gộp 27 phần thành 1 cây thư mục gốc, bỏ trùng
# --------------------------------------------------------------------------- #
def cmd_consolidate(a):
    inv = scan(a.src)
    dest = os.path.abspath(a.dest)
    todo = {rel: e for rel, e in inv["files"].items()
            if not (rel.endswith(".zip") and e["size"] == 0)}
    need = sum(e["size"] for e in todo.values())
    if a.mode == "copy":
        os.makedirs(dest, exist_ok=True)
        free = shutil.disk_usage(dest).free
        if free < need * 1.02:
            sys.exit(f"Không đủ chỗ: cần {need / 1e9:.1f} GB, còn {free / 1e9:.1f} GB. "
                     "Dùng --mode hardlink (cùng ổ đĩa, không tốn thêm dung lượng).")
    n = skipped = saved = 0
    errors = []
    for i, (rel, e) in enumerate(sorted(todo.items())):
        s = os.path.join(a.src, e["part"], rel)
        d = os.path.join(dest, rel)
        if os.path.exists(d):
            if os.path.getsize(d) != e["size"]:
                errors.append((rel, "đã tồn tại nhưng khác kích thước"))
            skipped += 1
            continue
        os.makedirs(os.path.dirname(d), exist_ok=True)
        try:
            if a.mode == "hardlink":
                os.link(s, d)  # không sao chép dự phòng: tránh làm đầy ổ đĩa
            else:
                shutil.copy2(s, d)
        except OSError as ex:
            errors.append((rel, str(ex)))
            continue
        n += 1
        saved += (e["copies"] - 1) * e["size"]
        if (i + 1) % 5000 == 0:
            log(f"  …{i + 1:,}/{len(todo):,}")
    log(f"Đã gộp {n:,} file mới (+{skipped:,} đã có sẵn) vào {dest}; "
        f"dữ liệu thật {need / 1e9:.2f} GB, bỏ {saved / 1e9:.2f} GB bản trùng")
    if errors:
        for rel, msg in errors[:20]:
            log(f"  LỖI {rel}: {msg}")
        sys.exit(f"{len(errors)} file lỗi — chưa nên xoá dữ liệu gốc")


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Kho sao lưu JSON cho dữ liệu Facebook")
    ap.add_argument("--tz", type=float, default=7, help="múi giờ (giờ), mặc định +7")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="kiểm kê các phần tải xuống + kiểm tra nhanh tin nhắn 2 nhóm")
    s.add_argument("--src", required=True)
    s.add_argument("--e2ee", action="append", help=E2EE_HELP)
    s.add_argument("--json", help="ghi báo cáo kiểm tra tin nhắn đầy đủ ra file JSON")
    s.add_argument("--no-messages", action="store_true",
                   help="chỉ kiểm kê file, bỏ qua kiểm tra tin nhắn (nhanh hơn)")
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("build", help="dựng kho JSON chuẩn hoá + thống kê + dashboard")
    s.add_argument("--src", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--e2ee", action="append", help=E2EE_HELP)
    s.add_argument("--zips", help='thư mục chứa các file .zip gốc (mặc định: <src>\\New folder)')
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("report", help="sinh lại dashboard từ stats.json")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_report)
    s = sub.add_parser("refresh", help="tính lại insights (quảng cáo, bạn thân…) từ kho + sinh lại trang")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_refresh)
    s = sub.add_parser("index", help="dựng lại chỉ mục tìm kiếm không dấu")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_index)
    s = sub.add_parser("search", help="tìm tin nhắn (không phân biệt dấu)")
    s.add_argument("--out", required=True)
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--sender")
    s.add_argument("--thread")
    s.add_argument("--since")
    s.add_argument("--until")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--full", action="store_true", help="in toàn bộ nội dung tin dài")
    s.set_defaults(fn=cmd_search)
    s = sub.add_parser("verify", help="kiểm tra checksum kho (và media nguồn)")
    s.add_argument("--out", required=True)
    s.add_argument("--media", action="store_true")
    s.set_defaults(fn=cmd_verify)
    s = sub.add_parser("export-thread", help="xuất 1 cuộc trò chuyện ra HTML/TXT")
    s.add_argument("--out", required=True)
    s.add_argument("thread")
    s.add_argument("--format", choices=("html", "txt"), default="html")
    s.set_defaults(fn=cmd_export_thread)
    s = sub.add_parser("consolidate", help="gộp các phần thành 1 cây thư mục, bỏ trùng")
    s.add_argument("--src", required=True)
    s.add_argument("--dest", required=True)
    s.add_argument("--mode", choices=("hardlink", "copy"), default="hardlink")
    s.set_defaults(fn=cmd_consolidate)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
