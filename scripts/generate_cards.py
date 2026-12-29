"""プロフィール README に載せる日本語の画像5枚を、GitHub の公開データから作る。

使い方: GITHUB_TOKEN=... python3 scripts/generate_cards.py
標準ライブラリだけで動く。途中で失敗したときは、前の画像を残したまま終わる。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import xml.dom.minidom
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

LOGIN = os.environ.get("PROFILE_LOGIN", "yamato-snow")
OUT = Path(__file__).resolve().parent.parent / "img" / "cards"
TODAY = datetime.now(timezone(timedelta(hours=9))).date()

BG, LINE, TITLE, TEXT, SUB, ACCENT = "#1a1b27", "#2f334d", "#70a5fd", "#c0caf5", "#7dcfc0", "#bf91f3"
FONT = "'Hiragino Sans','Noto Sans JP','Noto Sans CJK JP','Yu Gothic UI',Meiryo,sans-serif"
RANK_COLOR = {"S": "#ffc777", "A": "#4fd6be", "B": "#7dcfff", "C": "#a9b1d6", "-": "#565f89"}

# 名前, 単位, C・B・A・S に届く数
TROPHIES = [
    ("活動回数", "回", (100, 1000, 3000, 10000)),
    ("1日の最多", "回", (10, 30, 100, 500)),
    ("最長の連続", "日", (7, 20, 50, 100)),
    ("リポジトリ", "個", (1, 10, 30, 50)),
    ("使った言語", "種類", (1, 4, 7, 10)),
    ("プルリクエスト", "件", (1, 10, 50, 200)),
    ("issue", "件", (1, 10, 30, 100)),
    ("スター", "個", (1, 10, 30, 100)),
    ("フォロワー", "人", (1, 10, 50, 100)),
    ("GitHub歴", "年", (1, 3, 5, 10)),
]


def graphql(query, **variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-cards"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.load(response)
            if result.get("errors"):
                raise RuntimeError(result["errors"])
            return result["data"]
        except (urllib.error.URLError, TimeoutError, RuntimeError):
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def fetch():
    # 公開の分だけを数える（どのトークンで動かしても、非公開の情報が混ざらないようにする）
    base = graphql(
        """query($login:String!,$pr:String!,$issue:String!){
          user(login:$login){location createdAt followers{totalCount}}
          pr:search(type:ISSUE,query:$pr){issueCount}
          issue:search(type:ISSUE,query:$issue){issueCount}}""",
        login=LOGIN,
        pr=f"author:{LOGIN} is:pr is:public",
        issue=f"author:{LOGIN} is:issue is:public",
    )
    user = base["user"]
    created = datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).date()

    days, commits = {}, 0
    for year in range(created.year, TODAY.year + 1):
        part = graphql(
            """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
              contributionsCollection(from:$from,to:$to){totalCommitContributions
              contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}""",
            login=LOGIN, **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
        )["user"]["contributionsCollection"]
        commits += part["totalCommitContributions"]
        for week in part["contributionCalendar"]["weeks"]:
            for item in week["contributionDays"]:
                day = date.fromisoformat(item["date"])
                if day.year == year and day <= TODAY:
                    days[day] = item["contributionCount"]

    repos, cursor = [], None
    while True:
        page = graphql(
            """query($login:String!,$cursor:String){user(login:$login){
              repositories(first:100,after:$cursor,privacy:PUBLIC,ownerAffiliations:OWNER,isFork:false){
              pageInfo{hasNextPage endCursor}
              nodes{stargazerCount languages(first:20){edges{size node{name color}}}}}}}""",
            login=LOGIN, cursor=cursor,
        )["user"]["repositories"]
        repos += page["nodes"]
        cursor = page["pageInfo"]["endCursor"]
        if not page["pageInfo"]["hasNextPage"]:
            break

    languages = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            size, color = languages.get(name, (0, edge["node"]["color"] or "#888888"))
            languages[name] = (size + edge["size"], color)

    longest, run = 0, 0
    first = min(days)
    for offset in range((TODAY - first).days + 1):
        run = run + 1 if days.get(first + timedelta(days=offset), 0) else 0
        longest = max(longest, run)
    # 今日の活動がまだ無くても、昨日まで続いていれば連続とみなす
    cursor_day = TODAY if days.get(TODAY, 0) else TODAY - timedelta(days=1)
    current = 0
    while days.get(cursor_day, 0):
        current += 1
        cursor_day -= timedelta(days=1)

    years = TODAY.year - created.year - ((TODAY.month, TODAY.day) < (created.month, created.day))
    return {
        "location": user["location"] or "", "created": created, "years": years,
        "followers": user["followers"]["totalCount"], "repos": len(repos),
        "stars": sum(repo["stargazerCount"] for repo in repos),
        "pr": base["pr"]["issueCount"], "issue": base["issue"]["issueCount"],
        "commits": commits, "days": days, "total": sum(days.values()),
        "best": max(days.values()), "current": current, "longest": longest,
        "languages": sorted(((n, s, c) for n, (s, c) in languages.items()), key=lambda x: -x[1]),
    }


def text(x, y, value, size=15, fill=TEXT, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(str(value))}</text>')


def card(width, height, label, parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}" font-family="{FONT}">'
            f'<rect width="{width}" height="{height}" rx="8" fill="{BG}"/>{"".join(parts)}</svg>\n')


def nice_max(value):
    unit = 1
    while True:
        for step in (1, 2, 2.5, 4, 5):
            if step * unit * 4 >= value and step * unit == int(step * unit):
                return int(step * unit * 4)
        unit *= 10


def activity_card(d):
    p = [text(28, 42, "GitHubの活動", 20, TITLE, weight=700),
         text(822, 42, f"{TODAY:%Y年%-m月%-d日} 更新", 14, SUB, "end")]
    for x, value, unit, label in ((28, d["total"], "回", "これまでの活動"), (218, d["current"], "日", "いまの連続記録"),
                                  (368, d["longest"], "日", "最長の連続記録")):
        p.append(f'<text x="{x}" y="100" font-size="34" font-weight="700" fill="{ACCENT}">{value:,}'
                 f'<tspan font-size="16" dx="4">{unit}</tspan></text>')
        p.append(text(x, 126, label, 15))
    rows = [("所在地", d["location"] or "未設定"), ("GitHub歴", f'{d["created"]:%Y年%-m月}から'),
            ("公開リポジトリ", f'{d["repos"]}個'), ("フォロワー", f'{d["followers"]}人')]
    for i, (label, value) in enumerate(rows):
        x, y = 28 + (i % 2) * 240, 176 + (i // 2) * 32
        p += [text(x, y, label, 15, SUB), text(x + 116, y, value, 15, weight=600)]
    months, year, month = [], TODAY.year, TODAY.month
    for _ in range(12):
        months.insert(0, (year, month))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    counts = [sum(c for day, c in d["days"].items() if (day.year, day.month) == m) for m in months]
    top = max(max(counts), 1)
    p.append(text(540, 84, "月ごとの活動（直近12か月）", 14, SUB))
    for i, (m, count) in enumerate(zip(months, counts)):
        height = max(2, 88 * count / top)
        x = 540 + i * 24
        p.append(f'<rect x="{x}" y="{200 - height:.1f}" width="16" height="{height:.1f}" rx="2" fill="{TITLE}"/>')
        p.append(text(x + 8, 218, m[1], 13, SUB, "middle"))
        if count == top:
            p.append(text(x + 16, 200 - height - 5, f"{count:,}", 13, TEXT, "end"))
    return card(850, 236, "GitHubの活動", p)


def trophy_card(d):
    values = [d["total"], d["best"], d["longest"], d["repos"], len(d["languages"]),
              d["pr"], d["issue"], d["stars"], d["followers"], d["years"]]
    p = [text(28, 42, "トロフィー", 20, TITLE, weight=700), text(822, 42, "ランクは S・A・B・C の4段階", 14, SUB, "end")]
    for i, ((name, unit, steps), value) in enumerate(zip(TROPHIES, values)):
        x, y = 20 + (i % 5) * 164, 60 + (i // 5) * 152
        reached = sum(value >= step for step in steps)
        rank = "-CBAS"[reached]
        color, cx = RANK_COLOR[rank], x + 77
        p.append(f'<rect x="{x}" y="{y}" width="154" height="142" rx="6" fill="none" stroke="{LINE}"/>')
        p.append(text(cx, y + 25, name, 15, TEXT, "middle", 600))
        p.append(f'<g fill="none" stroke="{color}" stroke-width="4"><path d="M{cx-22} {y+43}h-12q0 20 17 21"/>'
                 f'<path d="M{cx+22} {y+43}h12q0 20 -17 21"/></g>'
                 f'<path d="M{cx-23} {y+37}h46v14q0 24 -18 27v7h10v7h-30v-7h10v-7q-18 -3 -18 -27z" fill="{color}"/>')
        p.append(text(cx, y + 64, rank, 22, BG, "middle", 700))
        p.append(text(cx, y + 114, f"{value:,}{unit}", 15, color, "middle", 700))
        # 帯は、次のランクまでの進み具合（S は満タン）
        low = steps[reached - 1] if reached else 0
        rate = 1 if reached == 4 else (value - low) / (steps[reached] - low)
        p.append(f'<rect x="{x+17}" y="{y+125}" width="120" height="5" rx="2.5" fill="{LINE}"/>')
        if rate:
            p.append(f'<rect x="{x+17}" y="{y+125}" width="{max(5, 120*rate):.1f}" height="5" rx="2.5" fill="{color}"/>')
    return card(850, 374, "GitHubのトロフィー", p)


def stats_card(d):
    p = [text(24, 40, "公開リポジトリの統計", 19, TITLE, weight=700)]
    rows = [("もらったスター", d["stars"], "個"), ("コミット", d["commits"], "回"),
            ("プルリクエスト", d["pr"], "件"), ("issue", d["issue"], "件")]
    for i, (label, value, unit) in enumerate(rows):
        y = 78 + i * 34
        p += [f'<circle cx="30" cy="{y-5}" r="5" fill="{ACCENT}"/>', text(46, y, label, 16),
              text(394, y, f"{value:,}{unit}", 17, SUB, "end", 700)]
    return card(418, 206, "公開リポジトリの統計", p)


def language_card(d):
    total = sum(size for _, size, _ in d["languages"]) or 1
    shown = d["languages"][:5]
    rest = total - sum(size for _, size, _ in shown)
    if rest > 0:
        shown = shown + [("その他", rest, "#565f89")]
    p = [text(24, 40, "よく使う言語", 19, TITLE, weight=700),
         '<clipPath id="bar"><rect x="24" y="62" width="370" height="12" rx="6"/></clipPath><g clip-path="url(#bar)">']
    x = 24.0
    for _, size, color in shown:
        width = 370 * size / total
        p.append(f'<rect x="{x:.2f}" y="62" width="{width:.2f}" height="12" fill="{escape(color)}"/>')
        x += width
    p.append("</g>")
    for i, (name, size, color) in enumerate(shown):
        cx, y = 30 + (i % 2) * 190, 110 + (i // 2) * 34
        p += [f'<circle cx="{cx}" cy="{y-5}" r="6" fill="{escape(color)}"/>', text(cx + 13, y, name, 15),
              text(cx + 172, y, f"{100*size/total:.1f}%", 15, SUB, "end")]
    return card(418, 206, "よく使う言語", p)


def graph_card(d):
    span = [TODAY - timedelta(days=30 - i) for i in range(31)]
    counts = [d["days"].get(day, 0) for day in span]
    top = nice_max(max(counts))
    left, right, upper, lower = 78, 822, 72, 268
    p = [text(28, 42, "直近1か月の活動", 20, TITLE, weight=700),
         text(822, 42, "コミットやプルリクエストなどの1日ごとの回数", 14, SUB, "end")]
    for i in range(5):
        y = lower - (lower - upper) * i / 4
        p.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="{LINE}"/>')
        p.append(text(left - 10, y + 5, f"{top*i//4:,}回", 13, SUB, "end"))
    points = [(left + (right - left) * i / 30, lower - (lower - upper) * c / top) for i, c in enumerate(counts)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    p.append(f'<polygon points="{left},{lower} {path} {right},{lower}" fill="{TITLE}" opacity="0.18"/>')
    p.append(f'<polyline points="{path}" fill="none" stroke="{TITLE}" stroke-width="3" stroke-linejoin="round"/>')
    for i, ((x, y), day) in enumerate(zip(points, span)):
        p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{TEXT}"/>')
        if i % 5 == 0:
            p.append(text(x, 294, f"{day.month}/{day.day}", 13, SUB, "middle"))
    best = counts.index(max(counts))
    x, y = points[best]
    p.append(text(min(max(x, 130), 770), y - 9, f"最多 {counts[best]:,}回", 14, ACCENT, "middle", 700))
    return card(850, 310, "直近1か月の活動", p)


def main():
    data = fetch()
    cards = {"activity": activity_card, "trophies": trophy_card, "stats": stats_card,
             "languages": language_card, "graph": graph_card}
    images = {name: build(data) for name, build in cards.items()}
    for svg in images.values():
        xml.dom.minidom.parseString(svg)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, svg in images.items():
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    print({k: v for k, v in data.items() if k not in ("days", "languages")}, file=sys.stderr)


if __name__ == "__main__":
    main()
