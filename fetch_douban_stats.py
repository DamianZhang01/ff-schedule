"""Fetch douban rating & vote count for scheduled films via Frodo API"""
import json, time, hmac, hashlib, base64, urllib.parse, urllib.request, ssl
from datetime import datetime
from pathlib import Path

# --- SSL & Proxy: bypass corporate proxy ---
ssl_ctx = ssl.create_default_context()
ssl_ctx.check_hostname = False
ssl_ctx.verify_mode = ssl.CERT_NONE

opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPSHandler(context=ssl_ctx),
)

# --- Frodo API setup ---
FRODO_BASE = "https://frodo.douban.com/api/v2"
FRODO_API_KEY = "0dad551ec0f84ed02907ff5c42e8ec70"
HMAC_KEY = "bf7dddc7c9cfe6f7"
USER_AGENT = (
    "api-client/1 com.douban.frodo/7.22.0.beta9(231) Android/23 "
    "product/Mate 40 vendor/HUAWEI model/Mate 40 brand/HUAWEI  "
    "rom/android  network/wifi  platform/AndroidPad"
)

# Load cookie from douban-mcp .env
env_path = Path("/Users/zhenyu/Desktop/other-projects/douban-mcp/.env")
COOKIE = ""
for line in env_path.read_text().splitlines():
    if line.startswith("DOUBAN_COOKIE="):
        COOKIE = line.split("=", 1)[1].strip()
        break

def _frodo_sign(url_path, date, method="GET"):
    raw = f"{method.upper()}&{urllib.parse.quote(url_path, safe='')}&{date}"
    mac = hmac.new(HMAC_KEY.encode(), raw.encode(), hashlib.sha1)
    return base64.b64encode(mac.digest()).decode()

def frodo_get(path, params=None):
    date = datetime.now().strftime("%Y%m%d")
    full_url = FRODO_BASE + path
    query = {
        "os_rom": "android",
        "apiKey": FRODO_API_KEY,
        "_ts": date,
        "_sig": _frodo_sign(urllib.parse.urlparse(full_url).path, date),
    }
    if params:
        query.update(params)
    url = full_url + "?" + urllib.parse.urlencode(query)
    headers = {"User-Agent": USER_AGENT}
    if COOKIE:
        headers["Cookie"] = COOKIE
    req = urllib.request.Request(url, headers=headers)
    try:
        resp = opener.open(req, timeout=20)
        return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body)
        except:
            return e.code, {"body": body[:500]}
    except Exception as e:
        return 0, {"error": str(e)}

# --- Scheduled films from off_fri24 Plan A ---
scheduled_films = [
    "卡斯帕尔·豪泽尔之谜", "史楚锡流浪记", "沃伊采克",
    "诺斯费拉图:夜晚的幽灵 4K", "眼镜蛇", "心火",
    "陆上行舟", "电影梦+赫尔佐格吃他的鞋 4K", "与马克·布朗的七次散步",
    "魔幻迷宫 4K", "红气球之旅", "合法副本",
    "僵尸新娘 4K", "旅行 4K", "飞越疯人院 4K",
    "罗斯 4K", "象人 4K", "生命的标记",
    "沉默与黑暗的世界", "艾德·伍德", "小岛惊魂 4K",
    "木兰花", "私恋失调", "血色将至", "天生狂徒 导演剪辑版",
]

# Priority mapping
priority_map = {}
import yaml
wl = yaml.safe_load(Path("data/watchlist_bjiff16.yaml").read_text())
for item in wl.get("watchlist", []):
    priority_map[item["title"]] = item["priority"]

# Load match.json for douban_ids
match_data = json.loads(Path("data/bjiff_16th_match.json").read_text())
mapping = match_data["mapping"]

# Build schedule_title -> info lookup (both douban_title and schedule_title as keys)
title_to_info = {}
for douban_title, info in mapping.items():
    st = info.get("schedule_title", "")
    title_to_info[st] = info
    title_to_info[douban_title] = info
    # Also normalized without colon variants
    import re
    norm = re.sub(r'[\s·:：]', '', st)
    title_to_info[norm] = info

# Fetch from Frodo API
results = []
for film in scheduled_films:
    info = title_to_info.get(film)
    # Try normalized lookup
    if not info:
        import re
        norm = re.sub(r'[\s·:：]', '', film)
        info = title_to_info.get(norm)
    if not info:
        print(f"⚠️  No match info for: {film}")
        results.append({"film": film, "rating": "N/A", "votes": 0, "priority": priority_map.get(film, "")})
        continue

    douban_id = info["douban_id"]
    pri = priority_map.get(film, "")
    print(f"Fetching: {film} (douban_id={douban_id})...", end=" ", flush=True)

    code, data = frodo_get(f"/movie/{douban_id}")
    if code == 200:
        rating_info = data.get("rating", {})
        rating_val = rating_info.get("value", 0)
        vote_count = rating_info.get("count", 0)
        # "count" in Frodo API is total ratings; also check for "star_count" or use rating_count
        # Frodo API: rating.count = number of ratings, collect_count = 看过人数
        collect_count = data.get("collect_count", 0)  # this is "看过" count
        rating_str = f"{rating_val}" if rating_val and rating_val > 0 else "N/A"
        print(f"⭐ {rating_str} (评分{vote_count}人, 看过{collect_count}人)")
        results.append({
            "film": film,
            "rating": rating_str,
            "rating_num": rating_val if rating_val else 0,
            "votes": vote_count,
            "collect_count": collect_count,
            "priority": pri,
            "douban_id": douban_id,
        })
    else:
        print(f"❌ HTTP {code}: {data}")
        results.append({
            "film": film,
            "rating": "N/A",
            "rating_num": 0,
            "votes": 0,
            "collect_count": 0,
            "priority": pri,
            "douban_id": douban_id,
        })

    time.sleep(0.8)

# Sort: N/A first, then by collect_count descending
def sort_key(r):
    if r["rating"] == "N/A":
        return (0, 0)
    return (1, -r.get("votes", 0))

results.sort(key=sort_key)

# Print table
print("\n" + "=" * 75)
print(f"  {'影片':<25} {'优先级':>4} {'豆瓣评分':>6} {'评分人数':>10}")
print("  " + "─" * 55)
for r in results:
    v = r.get("votes", 0)
    votes_display = f"{v:,}" if v else "N/A"
    pri_str = f"P{r['priority']}" if r['priority'] else ""
    print(f"  {r['film']:<25} {pri_str:>4} {r['rating']:>8} {votes_display:>10}")
