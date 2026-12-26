"""Draw the README stats cards from GitHub's own API. Standard library only.

Usage: GITHUB_TOKEN=... python stats.py <login> <output folder>
Any API problem stops the run before a file is written, so the last good cards stay online.
"""
import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

# Every card uses the same three accents, left to right: blue, red, purple.
THEMES = {
    "dark": dict(bg="#0D1117", text="#F0ECFF", muted="#A9A6C4", accents=("#3B9EFF", "#FF6B81", "#A97BFF"), track="#1F1B38"),
    "light": dict(bg="#FFFFFF", text="#1E1640", muted="#5B5678", accents=("#1F6FEB", "#D1304B", "#7A3FE0"), track="#ECE7FA"),
}
FONT = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
TOP_LANGUAGES = 5
# Outlines of the Jersey 10 digits (SIL Open Font License), as [advance width, path].
DIGITS = json.loads(Path(__file__).with_name("digits.json").read_text())


def api(query, **variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "readme-stats"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def fetch(login):
    calendar = "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}"
    recent = api(f"query($l:String!){{user(login:$l){{createdAt contributionsCollection{{{calendar}}}}}}}", l=login)
    days = {}

    def add(collection):
        for week in collection["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                days[date.fromisoformat(day["date"])] = day["contributionCount"]

    this_year = datetime.now(timezone.utc).year
    for year in range(int(recent["createdAt"][:4]), this_year + 1):  # one request can cover a year at most
        past = api(
            f"query($l:String!,$a:DateTime!,$b:DateTime!){{user(login:$l){{contributionsCollection(from:$a,to:$b){{{calendar}}}}}}}",
            l=login, a=f"{year}-01-01T00:00:00Z", b=f"{year}-12-31T23:59:59Z",
        )
        add(past["contributionsCollection"])
    add(recent["contributionsCollection"])

    sizes, cursor = Counter(), None
    while True:
        repos = api(
            "query($l:String!,$c:String){user(login:$l){repositories(first:100,after:$c,ownerAffiliations:OWNER,"
            "isFork:false,privacy:PUBLIC){pageInfo{hasNextPage endCursor}"
            "nodes{languages(first:50){edges{size node{name}}}}}}}",
            l=login, c=cursor,
        )["repositories"]
        for repo in repos["nodes"]:
            for edge in repo["languages"]["edges"]:
                sizes[edge["node"]["name"]] += edge["size"]
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    calendar = recent["contributionsCollection"]["contributionCalendar"]
    weeks = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in calendar["weeks"]]
    return dict(total=calendar["totalContributions"], weeks=weeks, days=days, sizes=sizes)


def streaks(days, today):
    """Return (current length, longest length)."""
    longest = run = 0
    for day in sorted(d for d in days if d <= today):
        run = run + 1 if days[day] else 0
        longest = max(longest, run)
    # A day that is not over yet does not break the streak.
    day = today if days.get(today) else today - timedelta(days=1)
    current = 0
    while days.get(day):
        current += 1
        day -= timedelta(days=1)
    return current, longest


def frame(width, height, theme):
    """Return the card background with a border that runs from blue through purple to red."""
    blue, red, purple = theme["accents"]
    return (
        f'<linearGradient id="edge"><stop stop-color="{blue}"/><stop offset=".5" stop-color="{purple}"/><stop offset="1" stop-color="{red}"/></linearGradient>'
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="{theme["bg"]}" stroke="url(#edge)" stroke-width="2"/>'
    )


def number(x, y, value, height, colour):
    scale, out = height / 750, []
    for character in f"{value:,}":
        width, path = DIGITS[character]
        out.append(f'<path transform="translate({x:.1f} {y}) scale({scale:.4f} {-scale:.4f})" d="{path}" fill="{colour}"/>')
        x += width * scale
    return "".join(out)


def words(x, y, value, colour, size=14, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{colour}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'


def card(data, today, theme, phone):
    t = THEMES[theme]
    current, longest = streaks(data["days"], today)
    unit = lambda n: "day" if n == 1 else "days"
    # GitHub counts bytes of code, so these are shares of code in public, non-fork repositories.
    whole = sum(data["sizes"].values()) or 1
    languages = [(name, size / whole) for name, size in data["sizes"].most_common(TOP_LANGUAGES)]

    if phone:
        width, height, pad = 400, 634, 24
        stats, digit = [(pad, 74), (pad, 192), (212, 192)], 44
        bars, langs = (pad, 306, width - 2 * pad, 64), (pad, 418, width - 2 * pad)
    else:
        width, height, pad = 846, 348, 32
        stats, digit = [(pad, 84), (366, 84), (606, 84)], 50
        bars, langs = (pad, 194, 270, 98), (366, 194, 448)

    blue, red, purple = t["accents"]
    out = [frame(width, height, t)]
    facts = [
        (data["total"], "contributions", "in the last 12 months"),
        (current, f"{unit(current)} in a row", "current streak"),
        (longest, f"{unit(longest)} in a row", "longest streak"),
    ]
    for (x, y), (value, label, note), colour in zip(stats, facts, t["accents"]):
        out += [number(x, y, value, digit, colour), words(x, y + 26, label, t["text"], 16, 700), words(x, y + 46, note, t["muted"], 13)]

    x, y, w, h = bars
    weeks, step = data["weeks"], w / len(data["weeks"])
    peak = max(weeks) or 1
    out.append(words(x, y - 14, "Contributions by week", t["text"], 14, 700))
    for i, count in enumerate(weeks):
        tall = max(2, count / peak * h)
        out.append(f'<rect x="{x + i * step:.2f}" y="{y + h - tall:.1f}" width="{step - 1.5:.2f}" height="{tall:.1f}" fill="{(purple if count == peak else blue) if count else t["track"]}"/>')
    if any(weeks):
        out.append(words(x + w, y - 14, f"best: {peak}", t["muted"], 12, 400, "end"))

    x, y, w = langs
    out.append(words(x, y - 14, "Top languages, by share of code", t["text"], 14, 700))
    for i, (name, share) in enumerate(languages):
        row, left, room = y + 12 + i * 22 if not phone else y + 14 + i * 34, x + 128, w - 128 - 56
        out += [
            words(x, row, name, t["text"], 14),
            f'<rect x="{left}" y="{row - 10}" width="{room}" height="10" fill="{t["track"]}"/>',
            f'<rect x="{left}" y="{row - 10}" width="{max(2, share * room):.1f}" height="10" fill="{purple}"/>',
            words(x + w, row, "<1%" if share < 0.01 else f"{share:.0%}", t["text"], 14, 700, "end"),
        ]
    out.append(words(pad, height - 20, f"Live from GitHub. Last updated {today.day} {today:%b %Y}", t["muted"], 12))
    summary = (
        f"{data['total']} contributions in the last 12 months. Current streak {current} {unit(current)}, longest {longest} {unit(longest)}. "
        f"Top languages: {', '.join(f'{n} {s:.0%}' for n, s in languages)}. Updated {today}."
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" font-family="{FONT}">'
        f"<title>{escape(summary)}</title>{''.join(out)}</svg>\n"
    )


def main():
    login, folder = sys.argv[1], Path(sys.argv[2])
    data, today = fetch(login), datetime.now(timezone.utc).date()
    cards = {
        f"stats{'-phone' if phone else ''}-{theme}.svg": card(data, today, theme, phone)
        for theme in THEMES for phone in (False, True)
    }
    folder.mkdir(parents=True, exist_ok=True)
    for name, svg in cards.items():
        (folder / name).write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
