#!/usr/bin/env python3
"""Generate crisp dark/light neofetch-style SVG profile cards for Dreamer0iQ."""

from collections import deque
from datetime import date, datetime, timezone
import html
import json
import os
import pathlib
import urllib.request

from PIL import Image

USERNAME = os.environ.get("GH_USERNAME", "Dreamer0iQ")
OS_VALUE = os.environ.get("CARD_OS", "macOS")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ROOT = pathlib.Path(__file__).resolve().parent.parent
AVATAR_PATH = ROOT / "avatar.jpg"


def gh_get(url: str):
    headers = {"User-Agent": f"{USERNAME}-card-gen", "Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def compute_uptime(created_iso: str) -> str:
    created = datetime.fromisoformat(created_iso.replace("Z", "+00:00")).date()
    today = datetime.now(timezone.utc).date()
    years = today.year - created.year
    months = today.month - created.month
    days = today.day - created.day
    if days < 0:
        months -= 1
        prev_month_end = date(today.year, today.month, 1).toordinal() - 1
        days += date.fromordinal(prev_month_end).day
    if months < 0:
        years -= 1
        months += 12
    parts = []
    if years:
        parts.append(f"{years} {'year' if years == 1 else 'years'}")
    if months:
        parts.append(f"{months} {'month' if months == 1 else 'months'}")
    parts.append(f"{days} {'day' if days == 1 else 'days'}")
    return ", ".join(parts)


def fetch_profile():
    user = gh_get(f"https://api.github.com/users/{USERNAME}")
    repos = gh_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&type=owner")
    lang_counts = {}
    for repo in repos:
        if repo.get("fork"):
            continue
        lang = repo.get("language")
        if lang:
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
    top_langs = ", ".join(k for k, _ in sorted(lang_counts.items(), key=lambda x: -x[1])[:4]) or "Various"

    issues_total = 0
    prs_total = 0
    try:
        issues_total = gh_get(f"https://api.github.com/search/issues?q=author:{USERNAME}+type:issue").get("total_count", 0)
        prs_total = gh_get(f"https://api.github.com/search/issues?q=author:{USERNAME}+type:pr").get("total_count", 0)
    except Exception:
        pass

    return {
        "username": user.get("login", USERNAME),
        "name": user.get("name") or USERNAME,
        "os": OS_VALUE,
        "created": (user.get("created_at") or "")[:10],
        "uptime": compute_uptime(user["created_at"]) if user.get("created_at") else "",
        "languages": top_langs,
        "website": f"https://github.com/{user.get('login', USERNAME)}",
        "repos": str(user.get("public_repos", 0)),
        "issues": str(issues_total),
        "prs": str(prs_total),
    }


def make_ascii_tspans(im_path: pathlib.Path, theme: str):
    im = Image.open(im_path).convert("RGB")
    w, h = 40, 21
    small = im.resize((w, h), Image.Resampling.LANCZOS)
    px = small.load()

    def is_near_white(r, g, b):
        return r > 235 and g > 235 and b > 235

    bg = [[False] * w for _ in range(h)]
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_near_white(*px[x, y]) and not bg[y][x]:
                bg[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if is_near_white(*px[x, y]) and not bg[y][x]:
                bg[y][x] = True
                q.append((x, y))
    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and not bg[ny][nx] and is_near_white(*px[nx, ny]):
                bg[ny][nx] = True
                q.append((nx, ny))

    chars = " .,:;i1tfLCG08@"
    lines = []
    for y in range(h):
        yy = 62 + y * 20
        parts = []
        for x in range(w):
            if bg[y][x]:
                parts.append(" ")
            else:
                r, g, b = px[x, y]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                idx = int((lum / 255.0) * (len(chars) - 3)) + 2
                ch = html.escape(chars[min(idx, len(chars) - 1)])
                if theme == "dark":
                    rr = min(255, int(r * 1.04 + 8))
                    gg = min(255, int(g * 1.04 + 8))
                    bb = min(255, int(b * 1.04 + 8))
                else:
                    # Slightly darken very bright pixels (e.g. Yoshi's belly) on light theme
                    if lum > 210:
                        rr = max(0, int(r * 0.62))
                        gg = max(0, int(g * 0.62))
                        bb = max(0, int(b * 0.62))
                    else:
                        rr = max(0, int(r * 0.90))
                        gg = max(0, int(g * 0.90))
                        bb = max(0, int(b * 0.90))
                parts.append(f'<tspan fill="#{rr:02x}{gg:02x}{bb:02x}">{ch}</tspan>')
        lines.append(f'<tspan x="22" y="{yy}">{"".join(parts)}</tspan>')
    return "\n".join(lines)


THEMES = {
    "dark": {
        "bg": "#161b22",
        "text": "#c9d1d9",
        "key": "#ffa657",
        "value": "#a5d6ff",
        "sep": "#616e7f",
    },
    "light": {
        "bg": "#f6f8fa",
        "text": "#24292f",
        "key": "#953800",
        "value": "#0a3069",
        "sep": "#8c959f",
    },
}


def build_svg(data: dict, theme: str) -> str:
    c = THEMES[theme]
    width, height = 985, 510
    right_x = 415
    line_total = 56

    def header(y, title):
        dashes = "—" * max(2, line_total - len(title) - 1)
        return f'<tspan x="{right_x}" y="{y}">{html.escape(title)}</tspan><tspan> {dashes}</tspan>'

    def kv(y, key, val):
        dots = "." * max(2, line_total - 2 - len(key) - 2 - len(val) - 1)
        return (
            f'<tspan x="{right_x}" y="{y}" class="cc">. </tspan>'
            f'<tspan class="key">{html.escape(key)}</tspan>:'
            f'<tspan class="cc"> {dots} </tspan>'
            f'<tspan class="value">{html.escape(val)}</tspan>'
        )

    def blank(y):
        return f'<tspan x="{right_x}" y="{y}" class="cc">. </tspan>'

    right_lines = "\n".join([
        header(84, f"{data['username']}@github"),
        kv(118, "Name", data["name"]),
        kv(144, "OS", data["os"]),
        kv(170, "Created", data["created"]),
        kv(196, "Uptime", data["uptime"]),
        blank(222),
        kv(248, "Languages", data["languages"]),
        kv(274, "Website", data["website"]),
        blank(300),
        header(330, "- GitHub Stats"),
        kv(364, "Repos", data["repos"]),
        kv(390, "Issues", data["issues"]),
        kv(416, "Pull Requests", data["prs"]),
    ])

    ascii_block = make_ascii_tspans(AVATAR_PATH, theme)
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="Consolas,Monaco,monospace" width="{width}px" height="{height}px" viewBox="0 0 {width} {height}" font-size="15.5px">
<style>
.key {{ fill: {c['key']}; }}
.value {{ fill: {c['value']}; }}
.cc {{ fill: {c['sep']}; }}
text, tspan {{ white-space: pre; }}
</style>
<rect width="{width}px" height="{height}px" fill="{c['bg']}" rx="15"/>
<text x="22" y="62" fill="{c['text']}" font-size="15.5px">
{ascii_block}
</text>
<text x="{right_x}" y="84" fill="{c['text']}">
{right_lines}
</text>
</svg>
"""


def main():
    data = fetch_profile()
    for theme in ("dark", "light"):
        out = ROOT / f"{theme}.svg"
        out.write_text(build_svg(data, theme), encoding="utf-8")
        print(f"Wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
