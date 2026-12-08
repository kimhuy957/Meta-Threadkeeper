"""
fbvault_plus — phần mở rộng cho fbvault.py.

Thêm vào kho:
  * search/     — chỉ mục tìm kiếm toàn bộ tin nhắn chạy trong trình duyệt (không cần máy chủ)
  * memories/   — "Ngày này năm xưa": mỗi ngày trong năm, xem lại tin nhắn/bài viết/bạn bè các năm trước
  * explorer/   — trình duyệt mọi bộ dữ liệu JSON dạng bảng (lọc, CSV, JSON gốc)
  * stats.json  — khoá "years" (tổng kết từng năm) và "insights" (quảng cáo, quyền riêng tư,
                  bạn thân, thời gian dùng Facebook, sự kiện, marketplace, mục đã lưu…)
  * index.html, search.html, memories.html, recap.html, explorer.html

Chỉ dùng thư viện chuẩn. Không gửi dữ liệu ra ngoài.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import shutil
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CHUNK_BYTES = 3_000_000


def _js(path, fn, payload, *args):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"window.{fn}(")
        for a in args:
            f.write(json.dumps(a, ensure_ascii=False) + ",")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(");\n")


# --------------------------------------------------------------------------- #
# Thu thập trong lúc duyệt tin nhắn
# --------------------------------------------------------------------------- #
class Extras:
    """Gắn vào vòng lặp build: chỉ mục tìm kiếm, mẫu tin nhắn theo ngày, thống kê theo năm."""

    def __init__(self, out, owner, clock):
        self.out, self.owner, self.clock = out, owner, clock
        sdir = os.path.join(out, "search")
        if os.path.isdir(sdir):
            shutil.rmtree(sdir)
        self.s_threads, self.s_people, self.s_pidx = [], [], {}
        self.chunk, self.chunk_bytes, self.n_chunks, self.n_indexed = [], 0, 0, 0
        self.samples = {}  # ngày -> {"me": [...], "them": [...]}
        self.years = collections.defaultdict(lambda: {
            "sent": 0, "received": 0, "words": 0, "calls": 0, "call_seconds": 0, "media": 0,
            "threads": collections.Counter(), "senders": collections.Counter(),
            "days": collections.Counter(), "months": [0] * 12, "hours": [0] * 24,
            "new_threads": 0})
        self.titles = {}

    def _pi(self, name):
        if name not in self.s_pidx:
            self.s_pidx[name] = len(self.s_people)
            self.s_people.append(name)
        return self.s_pidx[name]

    def _flush(self):
        if not self.chunk:
            return
        _js(os.path.join(self.out, "search", f"c{self.n_chunks}.js"), "__SC__",
            self.chunk, self.n_chunks)
        self.n_chunks += 1
        self.chunk, self.chunk_bytes = [], 0

    def _sample(self, day, key, rec):
        d = self.samples.setdefault(day, {"me": [], "them": []})
        lst = d[key]
        if len(lst) < 3:
            lst.append(rec)
        else:
            j = max(range(3), key=lambda k: lst[k][0])
            if rec[0] < lst[j][0]:
                lst[j] = rec

    def add_thread(self, info, msgs):
        tid = info["thread_id"]
        self.titles[tid] = info["title"]
        ti = len(self.s_threads)
        self.s_threads.append([tid, info["title"], 1 if info["is_group"] else 0])
        # tin sớm nhất (cuộc có 2 phần thường/mã hoá không còn tăng dần trên toàn danh sách)
        t0 = min((x["ts"] for x in msgs if x["ts"]), default=0)
        if t0:
            self.years[self.clock.dt(t0).year]["new_threads"] += 1
        for i, x in enumerate(msgs):
            ts = x["ts"]
            if not ts:
                continue
            d = self.clock.dt(ts)
            Y = self.years[d.year]
            me = x["from_me"]
            text = x.get("text") or ""
            Y["sent" if me else "received"] += 1
            Y["threads"][tid] += 1
            Y["days"][d.strftime("%m-%d")] += 1
            Y["months"][d.month - 1] += 1
            Y["media"] += len(x.get("media", ()))
            if me:
                Y["words"] += len(text.split())
                Y["hours"][d.hour] += 1
            elif x["sender"]:
                Y["senders"][x["sender"]] += 1
            if x["type"] == "call":
                Y["calls"] += 1
                Y["call_seconds"] += x.get("call_duration") or 0
            if text:
                t = text if len(text) <= 1200 else text[:1200] + "…"
                self.chunk.append([ti, int(ts // 1000), self._pi(x["sender"]), i, 1 if me else 0, t])
                self.chunk_bytes += len(t.encode("utf-8")) + 24
                self.n_indexed += 1
                if self.chunk_bytes >= CHUNK_BYTES:
                    self._flush()
                if len(text) >= 6 and x["type"] == "text":
                    rec = (ts, tid, i, t[:280], x["sender"])
                    self._sample(d.strftime("%Y-%m-%d"), "me" if me else "them", rec)

    def finish_search(self, tz):
        self._flush()
        _js(os.path.join(self.out, "search", "index.js"), "__SI__", {
            "owner": self.owner, "tz": tz, "threads": self.s_threads, "people": self.s_people,
            "chunks": self.n_chunks, "messages": self.n_indexed})


# --------------------------------------------------------------------------- #
# Tiện ích đọc định dạng "label_values" mới của Facebook (2024+)
# --------------------------------------------------------------------------- #
NAME_LABELS = ("Họ và tên", "Tên", "Name", "Full name", "Tên ứng dụng", "App name", "Tiêu đề", "Title")


def lv(rec, *labels):
    """Giá trị của nhãn đầu tiên (theo thứ tự ưu tiên trong labels) có mặt trong label_values,
    duyệt cả dict lồng nhau."""
    if not isinstance(rec, dict):
        return None
    found = {}
    stack = list(rec.get("label_values") or [])
    while stack:
        e = stack.pop(0)
        if not isinstance(e, dict):
            continue
        lab = e.get("label")
        if lab in labels and lab not in found:
            for k in ("value", "timestamp_value", "href"):
                if e.get(k) not in (None, ""):
                    found[lab] = e[k]
                    break
        for k in ("dict", "vec"):
            if isinstance(e.get(k), list):
                stack.extend(e[k])
    return next((found[l] for l in labels if l in found), None)


def lv_first(rec, key):
    """Giá trị đầu tiên có khoá key (value / timestamp_value / href) trong label_values."""
    for e in (rec or {}).get("label_values") or []:
        if isinstance(e, dict) and e.get(key) not in (None, ""):
            return e[key]
    return None


def all_values(obj, key="value"):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str):
                out.append(v)
            else:
                out += all_values(v, key)
    elif isinstance(obj, list):
        for v in obj:
            out += all_values(v, key)
    return out


def all_ts(obj):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("timestamp_value", "timestamp") and isinstance(v, (int, float)) and v > 0:
                out.append(v)
            else:
                out += all_ts(v)
    elif isinstance(obj, list):
        for v in obj:
            out += all_ts(v)
    return out


def recs(datasets, rel, key=None):
    d = datasets.get(rel)
    if d is None:
        return []
    if key:
        v = d.get(key) if isinstance(d, dict) else None
        return v if isinstance(v, list) else []
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        lists = [v for v in d.values() if isinstance(v, list)]
        if len(d) == 1 and lists:
            return lists[0]
        return [d]
    return []


def domain(url):
    try:
        h = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


# --------------------------------------------------------------------------- #
# Insights — các ý tưởng mới cho dashboard
# --------------------------------------------------------------------------- #
SKIP_NAMES = {"Người dùng Facebook", "Facebook User", "Facebook user", None, ""}


def sender_lookup_from_stats(senders, clock_iso=lambda x: x):
    """Dựng lại sender_info gọn từ stats.lists.senders (dùng cho lệnh refresh)."""
    return {r["name"]: (r["count"], r["threads"], r["first"], r["last"]) for r in senders}


def compute_insights(datasets, clock, thread_index, owner, sender_info):
    """sender_info: tên -> (số tin, số cuộc trò chuyện, ISO đầu, ISO cuối)."""
    A = "your_facebook_activity/"
    iso = lambda t: clock.iso(t) if t else None  # noqa: E731

    # ---- Quảng cáo & quyền riêng tư ----
    advertisers = sorted({v.strip() for v in all_values(
        datasets.get("ads_information/advertisers_using_your_activity_or_information.json"))
        if v.strip()}, key=str.lower)
    adv_interacted = []
    for r in recs(datasets, "ads_information/advertisers_you've_interacted_with.json"):
        adv_interacted.append({"name": r.get("title") or lv(r, *NAME_LABELS) or lv_first(r, "value"),
                               "date": iso(r.get("timestamp") or lv_first(r, "timestamp_value"))})
    ads_viewed = []
    for r in recs(datasets, "ads_information/ads_viewed.json"):
        ads_viewed.append({"title": lv_first(r, "value") or r.get("title") or "",
                           "url": lv_first(r, "href"),
                           "date": iso(lv_first(r, "timestamp_value") or r.get("timestamp"))})
    interests = recs(datasets, "logged_information/other_logged_information/ads_interests.json",
                     "topics_v2")
    categories = all_values(datasets.get("ads_information/other_categories_used_to_reach_you.json"))
    off_meta = []
    for r in recs(datasets, "apps_and_websites_off_of_facebook/your_activity_off_meta_technologies.json"):
        tss = all_ts(r.get("label_values"))
        types = collections.Counter(v for v in all_values(r.get("label_values"))
                                    if v.isupper() and len(v) > 2 and " " not in v)
        off_meta.append({"name": r.get("title") or lv(r, *NAME_LABELS) or "?",
                         "events": len(tss) or 1,
                         "first": iso(min(tss)) if tss else None,
                         "last": iso(max(tss)) if tss else None,
                         "types": ", ".join(k for k, _ in types.most_common(4))})
    off_meta.sort(key=lambda r: -r["events"])
    apps = []
    for r in recs(datasets, "apps_and_websites_off_of_facebook/connected_apps_and_websites.json",
                  "installed_apps_v2"):
        apps.append({"name": r.get("name"), "status": r.get("category"),
                     "added": iso(r.get("added_timestamp")),
                     "removed": iso(r.get("removed_timestamp"))})

    # ---- Bạn bè thân thiết: ghép danh sách bạn bè với cuộc trò chuyện 1-1 ----
    direct = {}
    for t in thread_index:
        if not t["is_group"] and t["title"]:
            cur = direct.get(t["title"])
            if cur is None or t["message_count"] > cur["message_count"]:
                direct[t["title"]] = t
    friends = recs(datasets, "connections/friends/your_friends.json", "friends_v2")
    removed = {r.get("name"): r.get("timestamp") for r in
               recs(datasets, "connections/friends/removed_friends.json", "deleted_friends_v2")}
    closeness = []
    seen = set()
    for r in friends:
        n = r.get("name")
        t = direct.get(n) if n not in seen else None  # trùng tên: chỉ gán cuộc trò chuyện 1 lần
        si = sender_info.get(n) if n not in seen else None
        seen.add(n)
        closeness.append({"name": n, "since": iso(r.get("timestamp")), "friend": True,
                          "direct": t["message_count"] if t else 0, "sent": t["sent"] if t else 0,
                          "all": si[0] if si else 0, "threads": si[1] if si else 0,
                          "first": si[2] if si else None, "last": si[3] if si else None,
                          "id": t["thread_id"] if t else None})
    for n, t in direct.items():  # người nhắn nhiều nhưng không (còn) trong danh sách bạn bè
        if n in seen or n in SKIP_NAMES or t["message_count"] < 200 or n == owner:
            continue
        si = sender_info.get(n)
        closeness.append({"name": n, "since": None, "friend": False,
                          "removed": iso(removed.get(n)),
                          "direct": t["message_count"], "sent": t["sent"],
                          "all": si[0] if si else 0, "threads": si[1] if si else 0,
                          "first": si[2] if si else None, "last": si[3] if si else None,
                          "id": t["thread_id"]})
    closeness.sort(key=lambda r: -(r["direct"] * 2 + r["all"]))
    friends_by_year = collections.Counter(clock.dt(r["timestamp"]).year for r in friends
                                          if r.get("timestamp"))
    silent = sum(1 for r in closeness if r["friend"] and r["all"] == 0)

    # ---- Ai quan tâm / bạn ghé thăm ----
    def name_counter(rel):
        c, last = collections.Counter(), {}
        for r in recs(datasets, rel):
            n = lv(r, *NAME_LABELS) or r.get("name") or r.get("title")
            if n:
                c[n] += 1
                last[n] = max(last.get(n, 0), r.get("timestamp") or 0)
        return [{"name": k, "count": v, "last": iso(last.get(k))} for k, v in c.most_common()]

    profile_visits = name_counter("logged_information/interactions/profile_visits.json")
    group_visits = name_counter("logged_information/interactions/groups_and_events_you've_visited.json")
    story_authors = collections.Counter()
    story_emojis = collections.Counter()
    for r in recs(datasets, A + "stories/story_reactions.json"):
        e = lv(r, "Biểu tượng cảm xúc", "Reaction", "Emoji")
        if e:
            story_emojis[e] += 1
        a = lv(r, *NAME_LABELS)
        if a:
            story_authors[a] += 1
    pokes = [{"from": r.get("poker"), "to": r.get("pokee"), "date": iso(r.get("timestamp"))}
             for r in recs(datasets, A + "other_activity/pokes.json", "pokes_v2")]
    dedup, pk = set(), []
    for p in pokes:
        k = (p["from"], p["to"], p["date"])
        if k not in dedup:
            dedup.add(k)
            pk.append(p)
    req_in = [{"name": r.get("name"), "date": iso(r.get("timestamp"))}
              for r in recs(datasets, "connections/friends/received_friend_requests.json",
                            "received_requests_v2")]
    req_out = [{"name": r.get("name"), "date": iso(r.get("timestamp"))}
               for r in recs(datasets, "connections/friends/sent_friend_requests.json",
                             "sent_requests_v2")]

    # ---- Thời gian dùng Facebook ----
    per_day = collections.Counter()
    per_hour = [0] * 24
    sessions = 0
    for r in recs(datasets, A + "other_activity/time_spent_on_facebook.json"):
        for e in r.get("label_values") or []:
            for item in e.get("vec") or []:
                tss = [x.get("timestamp_value") for x in item.get("dict") or []
                       if isinstance(x.get("timestamp_value"), (int, float))]
                if len(tss) >= 2:
                    a, b = min(tss), max(tss)
                    if 0 <= b - a < 6 * 3600:
                        sessions += 1
                        d = clock.dt(a)
                        per_day[d.strftime("%Y-%m-%d")] += (b - a) / 60
                        per_hour[d.hour] += (b - a) / 60
    time_spent = {"sessions": sessions,
                  "days": [{"day": k, "minutes": round(v, 1)} for k, v in sorted(per_day.items())],
                  "hours": [round(v, 1) for v in per_hour]}

    # ---- Liên kết đã mở từ Facebook ----
    links = []
    for r in recs(datasets, A + "other_activity/link_history.json"):
        u = lv_first(r, "value") or lv_first(r, "href")
        if u:
            links.append({"url": u, "domain": domain(u), "date": iso(r.get("timestamp"))})
    link_domains = collections.Counter(x["domain"] for x in links if x["domain"])

    # ---- Sự kiện ----
    events = []
    er = datasets.get(A + "events/your_event_responses.json") or {}
    er = er.get("event_responses_v2", er) if isinstance(er, dict) else {}
    lbl = {"events_joined": "Tham gia", "events_declined": "Từ chối", "events_interested": "Quan tâm"}
    for k, rows in (er.items() if isinstance(er, dict) else []):
        for r in rows if isinstance(rows, list) else []:
            events.append({"name": r.get("name"), "status": lbl.get(k, k),
                           "start": iso(r.get("start_timestamp")),
                           "reply": iso(r.get("response_time"))})
    events.sort(key=lambda r: r["start"] or "", reverse=True)

    # ---- Marketplace, mục đã lưu, game, phiên đăng nhập ----
    sold = [{"title": r.get("title"), "price": r.get("price"), "category": r.get("category"),
             "date": iso(r.get("created_timestamp")), "text": (r.get("description") or "")[:300]}
            for r in recs(datasets, A + "facebook_marketplace/items_sold.json", "items_selling_v2")]
    saved = []
    for r in recs(datasets, A + "saved_items_and_collections/your_saved_items.json", "saves_v2"):
        ext = {}
        for a in r.get("attachments") or []:
            for d in a.get("data") or []:
                ext = d.get("external_context") or ext
        saved.append({"date": iso(r.get("timestamp")), "title": r.get("title") or "",
                      "name": ext.get("name") or "", "url": ext.get("url") or ""})
    saved.sort(key=lambda r: r["date"] or "", reverse=True)
    games = {}
    for r in recs(datasets, A + "facebook_gaming/instant_games.json"):
        n = lv(r, "Tên ứng dụng", "App name", "Họ và tên", "Name", "Tiêu đề phụ")
        if n:
            t = lv(r, "Lần đầu tiên chơi", "First time played", "First played")
            games[n] = max(games.get(n) or 0, t or 0)
    sessions_now = [{"device": r.get("device"), "app": r.get("app"), "location": r.get("location"),
                     "ip": r.get("ip_address"), "created": iso(r.get("created_timestamp")),
                     "updated": iso(r.get("updated_timestamp")), "type": r.get("session_type")}
                    for r in recs(datasets, "security_and_login_information/where_you're_logged_in.json",
                                  "active_sessions_v2")]
    sessions_now.sort(key=lambda r: r["updated"] or "", reverse=True)
    follows = recs(datasets, A + "pages/pages_and_profiles_you_follow.json", "pages_followed_v2")

    return {
        "summary": {
            "advertisers": len(advertisers), "ads_viewed": len(ads_viewed),
            "interests": len(interests), "off_meta": len(off_meta),
            "off_meta_events": sum(r["events"] for r in off_meta), "apps": len(apps),
            "profile_visits": sum(r["count"] for r in profile_visits),
            "group_visits": sum(r["count"] for r in group_visits),
            "friend_requests_in": len(req_in), "friend_requests_out": len(req_out),
            "pokes": len(pk), "story_reactions": sum(story_emojis.values()),
            "fb_sessions": sessions,
            "fb_minutes": round(sum(per_day.values())),
            "links": len(links), "events": len(events), "saved": len(saved), "sold": len(sold),
            "games": len(games), "active_sessions": len(sessions_now), "follows": len(follows),
            "silent_friends": silent,
        },
        "advertisers": advertisers,
        "adv_interacted": adv_interacted,
        "ads_viewed": ads_viewed,
        "interests": interests,
        "categories": categories,
        "off_meta": off_meta,
        "apps": apps,
        "closeness": closeness,
        "friends_by_year": [{"year": y, "count": n} for y, n in sorted(friends_by_year.items())],
        "profile_visits": profile_visits,
        "group_visits": group_visits,
        "story_authors": [{"name": k, "count": v} for k, v in story_authors.most_common(15)],
        "story_emojis": [{"emoji": k, "count": v} for k, v in story_emojis.most_common(10)],
        "pokes": pk,
        "requests_in": req_in,
        "requests_out": req_out,
        "time_spent": time_spent,
        "links": sorted(links, key=lambda r: r["date"] or "", reverse=True),
        "link_domains": [{"name": k, "count": v} for k, v in link_domains.most_common(15)],
        "events": events,
        "sold": sold,
        "saved": saved,
        "games": [{"name": k, "played": iso(v)} for k, v in
                  sorted(games.items(), key=lambda kv: -(kv[1] or 0))],
        "sessions": sessions_now,
    }


# --------------------------------------------------------------------------- #
# Tổng kết từng năm
# --------------------------------------------------------------------------- #
def compute_years(ex, datasets, clock):
    A = "your_facebook_activity/"
    extra = collections.defaultdict(collections.Counter)

    def add(rel, key, name, ts_key="timestamp"):
        for r in recs(datasets, rel, key):
            t = r.get(ts_key) if isinstance(r, dict) else None
            if isinstance(t, (int, float)) and t > 0:
                extra[clock.dt(t).year][name] += 1

    add(A + "posts/your_posts__check_ins__photos_and_videos_1.json", None, "posts")
    add(A + "comments_and_reactions/comments.json", "comments_v2", "comments")
    add("connections/friends/your_friends.json", "friends_v2", "friends")
    add("connections/friends/removed_friends.json", "deleted_friends_v2", "unfriended")
    add("logged_information/search/your_search_history.json", "searches_v2", "searches")
    add(A + "pages/pages_you've_liked.json", "page_likes_v2", "pages")
    add(A + "groups/your_group_membership_activity.json", "groups_joined_v2", "groups")
    for rel in datasets:
        if rel.startswith(A + "comments_and_reactions/likes_and_reactions"):
            add(rel, None, "reactions")
    friends_by_year = collections.defaultdict(list)
    for r in recs(datasets, "connections/friends/your_friends.json", "friends_v2"):
        if r.get("timestamp"):
            friends_by_year[clock.dt(r["timestamp"]).year].append(r.get("name"))

    out = []
    for y in sorted(set(ex.years) | set(extra)):
        Y = ex.years.get(y)
        rec = {"year": y, **{k: extra[y].get(k, 0) for k in
                             ("posts", "comments", "friends", "unfriended", "searches", "pages",
                              "groups", "reactions")}}
        rec["new_friends_sample"] = friends_by_year.get(y, [])[:24]
        if Y:
            busiest = Y["days"].most_common(1)
            rec.update({
                "sent": Y["sent"], "received": Y["received"], "words": Y["words"],
                "calls": Y["calls"], "call_minutes": round(Y["call_seconds"] / 60),
                "media": Y["media"], "new_threads": Y["new_threads"],
                "active_days": len(Y["days"]), "months": Y["months"], "hours": Y["hours"],
                "busiest_day": {"day": f"{y}-{busiest[0][0]}", "count": busiest[0][1]} if busiest else None,
                "top_threads": [{"id": k, "title": ex.titles.get(k, k), "count": v}
                                for k, v in Y["threads"].most_common(10)],
                "top_senders": [{"name": k, "count": v} for k, v in Y["senders"].most_common(10)],
                "peak_hour": max(range(24), key=lambda h: Y["hours"][h]) if any(Y["hours"]) else None,
            })
        out.append(rec)
    return out


# --------------------------------------------------------------------------- #
# Ngày này năm xưa
# --------------------------------------------------------------------------- #
def write_memories(out, ex, ms, datasets, clock):
    A = "your_facebook_activity/"
    mdir = os.path.join(out, "memories")
    if os.path.isdir(mdir):
        shutil.rmtree(mdir)
    days = collections.defaultdict(dict)  # "MM-DD" -> {year: {...}}

    def slot(ts):
        d = clock.dt(ts)
        return days[d.strftime("%m-%d")].setdefault(d.year, {"day": d.strftime("%Y-%m-%d")})

    for day, cnt in ms.day_thread.items():
        d = dt.date.fromisoformat(day)
        s = days[d.strftime("%m-%d")].setdefault(d.year, {"day": day})
        s["count"] = sum(cnt.values())
        s["threads"] = [{"id": k, "title": ex.titles.get(k, k), "count": v} for k, v in cnt.most_common(5)]
        sm = ex.samples.get(day)
        if sm:
            s["samples"] = [{"ts": r[0], "id": r[1], "i": r[2], "text": r[3], "who": r[4], "me": k == "me"}
                            for k in ("me", "them") for r in sorted(sm[k])]
    for p in recs(datasets, A + "posts/your_posts__check_ins__photos_and_videos_1.json"):
        if not p.get("timestamp"):
            continue
        text = next((x.get("post") for x in p.get("data", []) if isinstance(x, dict) and x.get("post")), "")
        n_media = sum(1 for a in p.get("attachments", []) for d in a.get("data", [])
                      if isinstance(d, dict) and d.get("media"))
        slot(p["timestamp"]).setdefault("posts", []).append(
            {"time": clock.iso(p["timestamp"]), "title": p.get("title") or "", "text": text[:400],
             "media": n_media})
    for r in recs(datasets, "connections/friends/your_friends.json", "friends_v2"):
        if r.get("timestamp"):
            slot(r["timestamp"]).setdefault("friends", []).append(r.get("name"))
    for c in recs(datasets, A + "comments_and_reactions/comments.json", "comments_v2"):
        if not c.get("timestamp"):
            continue
        txt = ""
        for d in c.get("data", []):
            if isinstance(d, dict) and isinstance(d.get("comment"), dict):
                txt = d["comment"].get("comment") or ""
        s = slot(c["timestamp"]).setdefault("comments", [])
        if len(s) < 5:
            s.append({"title": c.get("title") or "", "text": txt[:240]})

    idx = {}
    for md, years in days.items():
        payload = [dict(v, year=y) for y, v in sorted(years.items(), reverse=True)]
        _js(os.path.join(mdir, "d", md + ".js"), "__MD__", payload, md)
        idx[md] = [len(years), sum(v.get("count", 0) for v in years.values()),
                   sum(len(v.get("posts", [])) for v in years.values())]
    _js(os.path.join(mdir, "index.js"), "__MI__", idx)


# --------------------------------------------------------------------------- #
# Trình khám phá dữ liệu
# --------------------------------------------------------------------------- #
def write_explorer(out, catalog, datasets):
    edir = os.path.join(out, "explorer")
    if os.path.isdir(edir):
        shutil.rmtree(edir)
    rows = []
    for i, c in enumerate(c for c in catalog if "error" not in c):
        rel = c["path"][len("data/"):]
        d = datasets.get(rel)
        if d is None:
            continue
        _js(os.path.join(edir, "d", f"{i}.js"), "__DS__", d, i)
        rows.append({"i": i, "path": rel, "category": c["category"], "name": c["name"],
                     "records": c["records"], "bytes": c["bytes"], "first": c["first"],
                     "last": c["last"], "by_year": c["by_year"]})
    _js(os.path.join(edir, "catalog.js"), "__CAT__", rows)


# --------------------------------------------------------------------------- #
# Sinh các trang HTML
# --------------------------------------------------------------------------- #
PAGES = ("index", "search", "memories", "recap", "explorer")


def refresh(out, clock):
    """Tính lại insights từ kho đã dựng (không cần đọc lại tin nhắn) rồi sinh lại các trang."""
    with open(os.path.join(out, "stats.json"), encoding="utf-8") as f:
        stats = json.load(f)
    with open(os.path.join(out, "messages", "threads.json"), encoding="utf-8") as f:
        threads = json.load(f)
    datasets = {}
    droot = os.path.join(out, "data")
    for dp, _dn, fn in os.walk(droot):
        for name in fn:
            if name.endswith(".json"):
                ap = os.path.join(dp, name)
                with open(ap, encoding="utf-8") as f:
                    datasets[os.path.relpath(ap, droot).replace(os.sep, "/")] = json.load(f)
    senders = sender_lookup_from_stats(stats.get("lists", {}).get("senders", []))
    stats["insights"] = compute_insights(datasets, clock, threads["threads"], threads.get("owner"), senders)
    with open(os.path.join(out, "stats.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)


def render_pages(out):
    with open(os.path.join(out, "stats.json"), encoding="utf-8") as f:
        stats = json.load(f)
    home = {"owner": stats.get("owner"), "registered": stats.get("registered"),
            "generated_at": stats.get("generated_at"), "overview": stats.get("overview"),
            "storage": {k: stats["storage"].get(k) for k in ("total_bytes", "total_files")},
            "insights": (stats.get("insights") or {}).get("summary"),
            "years": [{k: y.get(k, 0) for k in ("year", "sent", "received", "posts", "friends")}
                      for y in stats.get("years") or []],
            "gallery": stats.get("gallery", [])[:12]}
    recap = {"owner": stats.get("owner"), "tz": stats.get("tz_hours"), "years": stats.get("years") or []}
    data = {"index": home, "recap": recap}
    for name in PAGES:
        tpl = os.path.join(HERE, f"{name}_template.html")
        if not os.path.exists(tpl):
            continue
        with open(tpl, encoding="utf-8") as f:
            html_out = f.read()
        if name in data:
            payload = json.dumps(data[name], ensure_ascii=False).replace("</", "<\\/")
            html_out = html_out.replace("/*__DATA__*/null", payload)
        with open(os.path.join(out, f"{name}.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(html_out)
    print("[fbvault] Trang mở rộng:", ", ".join(f"{n}.html" for n in PAGES))
