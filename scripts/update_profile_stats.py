#!/usr/bin/env python3
"""Generate Midnight Intelligence SVGs from GitHub's public records.

No external Python packages, no credentials in output.
Run: GH_TOKEN=... python3 scripts/update_profile_stats.py
"""
import argparse
import calendar
import datetime as dt
import html
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

USER = "rrrafaa"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "stats"
DARK = "#0D1117"
PANEL = "#131A28"
BORDER = "#30394D"
WHITE = "#E6EDF3"
MUTED = "#A6B4C9"
PURPLE = "#A78BFA"
BLUE = "#60A5FA"
PALETTE = ["#A78BFA", "#60A5FA", "#818CF8", "#38BDF8", "#C084FC", "#64748B"]
HEAT = {"NONE":"#202938", "FIRST_QUARTILE":"#3B2C63", "SECOND_QUARTILE":"#5A48A3",
        "THIRD_QUARTILE":"#7761D9", "FOURTH_QUARTILE":"#86B8FF"}
# Light mode reuses the exact same queried data and chart geometry.
LIGHT_COLORS = {
    "#0D1117": "#FFFFFF",
    "#131A28": "#F6F8FA",
    "#30394D": "#D0D7DE",
    "#E6EDF3": "#24292F",
    "#A6B4C9": "#57606A",
    "#A78BFA": "#6741C7",
    "#60A5FA": "#0969DA",
    "#818CF8": "#4F46BC",
    "#38BDF8": "#087E8B",
    "#C084FC": "#9752C9",
    "#64748B": "#64748B",
    "#202938": "#EBEDF0",
    "#3B2C63": "#E1D9FC",
    "#5A48A3": "#BBAAF3",
    "#7761D9": "#8A72DE",
    "#86B8FF": "#5036A8",
    "#232E40": "#E6EAF1",
    "#263043": "#DDE3EC"
}


def light_variant(svg):
    return re.sub(r"#[0-9A-Fa-f]{6}\b", lambda m: LIGHT_COLORS.get(m.group(0).upper(), m.group(0)), svg)


FONT = "system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"


def request(url, token=None, payload=None):
    headers = {"User-Agent": "rrrafaa-profile-stats/1.0", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=35) as response:
        return json.load(response)


def public_get(url, token):
    # A repository-scoped Actions token can be denied access to other public
    # repositories. Those endpoints are also accessible without authentication.
    try:
        return request(url, token=token)
    except HTTPError as exc:
        if token and exc.code in (401, 403, 404):
            return request(url)
        raise


def repositories_stats(token):
    owned = []
    for page in range(1, 101):
        entries = public_get(f"https://api.github.com/users/{USER}/repos?type=owner&per_page=100&page={page}", token)
        if not isinstance(entries, list):
            raise ValueError("Unexpected repository response")
        owned.extend(r for r in entries if not r.get("private") and not r.get("fork")
                     and r.get("owner", {}).get("login", "").lower() == USER.lower())
        if len(entries) < 100:
            break
    else:
        raise ValueError("Repository pagination limit exceeded")
    counts = Counter()
    for repo in owned:
        if repo["name"].lower() == USER.lower():
            continue  # Do not let this profile's automation skew language shares.
        path = f"{quote(USER)}/{quote(repo['name'])}"
        langs = public_get(f"https://api.github.com/repos/{path}/languages", token)
        if not isinstance(langs, dict) or any(not isinstance(v, int) or v < 0 for v in langs.values()):
            raise ValueError("Unexpected language response")
        counts.update(langs)
    return len(owned), sum(r.get("stargazers_count", 0) for r in owned), counts


def contribution_stats(token, today):
    if not token:
        raise ValueError("GH_TOKEN is required for the contribution query")
    start = today - dt.timedelta(days=364)
    query = """query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalPullRequestContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date weekday contributionCount contributionLevel } }
          }
        }
      }
    }"""
    variables = {"login": USER, "from": start.isoformat() + "T00:00:00Z",
                 "to": today.isoformat() + "T23:59:59Z"}
    value = request("https://api.github.com/graphql", token=token,
                    payload={"query": query, "variables": variables})
    if value.get("errors"):
        # Deliberately avoid printing arbitrary API response content.
        raise ValueError("GitHub GraphQL returned errors for the contribution query")
    collection = value["data"]["user"]["contributionsCollection"]
    return collection["totalPullRequestContributions"], collection["contributionCalendar"]


def e(x):
    return html.escape(str(x), quote=True)


def text(x, y, value, size=13, color=WHITE, weight=400, anchor="start"):
    return f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(value)}</text>'


def rect(x, y, w, h, fill=PANEL, radius=0, stroke=None):
    edge = f' stroke="{stroke}"' if stroke else ""
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{radius}" fill="{fill}"{edge}/>'


def line(x1,y1,x2,y2,color=BORDER,width=1):
    return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{width}"/>'


def wrapper(w, h, title, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{e(title)}">'
            f'<title>{e(title)}</title><g font-family="{FONT}">'
            + rect(0.5,0.5,w-1,h-1,DARK,12,BORDER)
            + "".join(body) + "</g></svg>\n")


def format_n(value):
    return f"{value:,}" if value is not None else "—"


def pending(title, detail, height):
    return wrapper(720,height,title,[
        text(28,38,title,19,PURPLE,650),
        text(360,height/2+5,detail,13,MUTED,400,"middle")])


def grouped_languages(counts, maximum=5):
    total = sum(counts.values())
    if total <= 0:
        return []
    active = [(name, n) for name,n in counts.most_common() if n > 0]
    vals = active[:maximum]
    other = sum(n for _,n in active[maximum:])
    if other:
        vals.append(("Other", other))
    return [(name, n / total * 100) for name,n in vals]


def language_svg(counts):
    shares = grouped_languages(counts)
    if not shares:
        return pending("Languages", "No counted source language data available.", 320)
    title = "Language distribution by bytes in owned, public, non-fork repositories"
    parts = [rect(12,12,340,272,PANEL,9,BORDER),rect(364,12,344,272,PANEL,9,BORDER),
             text(30,40,"Language radar",17,PURPLE,650),text(382,40,"Language distribution",17,BLUE,650)]
    radar = shares[:5]
    if len(radar) >= 3:
        cx, cy, radius, n = 182,157,79,len(radar)
        def point(i, factor):
            angle = -math.pi/2 + i*2*math.pi/n
            return cx+radius*factor*math.cos(angle), cy+radius*factor*math.sin(angle)
        def points(factors):
            return " ".join(f"{x:.1f},{y:.1f}" for i,f in enumerate(factors) for x,y in [point(i,f)])
        for factor in (.25,.5,.75,1):
            parts.append(f'<polygon points="{points([factor]*n)}" fill="none" stroke="{BORDER}"/>')
        for i,(name,_) in enumerate(radar):
            x,y=point(i,1)
            parts.append(line(cx,cy,x,y))
            lx,ly=point(i,1.27)
            label = "Notebook" if name == "Jupyter Notebook" else (name[:12]+"…" if len(name)>13 else name)
            anchor="start" if lx>cx+15 else "end" if lx<cx-15 else "middle"
            # Keep long labels comfortably inside the panel.
            if anchor=="start": lx=min(lx,252)
            elif anchor=="end": lx=max(lx,110)
            parts.append(text(lx,ly+4,label,11,MUTED,500,anchor))
        maximum=max(s for _,s in radar)
        ratios=[math.sqrt(s/maximum) for _,s in radar]
        parts.append(f'<polygon points="{points(ratios)}" fill="{PURPLE}" fill-opacity=".19" stroke="{PURPLE}" stroke-width="2"/>')
        for i,f in enumerate(ratios):
            x,y=point(i,f)
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.3" fill="{BLUE}"/>')
        parts.append(text(182,270,"Radius: square root of relative language share",10,MUTED,400,"middle"))
    else:
        parts.append(text(182,136,radar[0][0],17,WHITE,650,"middle"))
        parts.append(text(182,188,f"{radar[0][1]:.1f}%",32,PURPLE,700,"middle"))
        parts.append(text(182,218,"Largest share of source bytes",11,MUTED,400,"middle"))
    x=382
    for i,(_,share) in enumerate(shares):
        w=308*share/100
        parts.append(rect(x,57,w,8,PALETTE[i],0))
        x+=w
    for i,(name,share) in enumerate(shares):
        y=92+i*31
        parts.extend([rect(382,y-9,8,8,PALETTE[i],2),
            text(399,y,name,12,WHITE,500),text(690,y,f"{share:.1f}%",12,WHITE,600,"end"),
            rect(382,y+7,308,3,"#232E40",2),
            rect(382,y+7,308*share/100,3,PALETTE[i],2)])
    parts.append(text(360,304,"Owned public non-fork repositories · profile repository excluded · shares by bytes",11,MUTED,400,"middle"))
    return wrapper(720,320,title,parts)


def summary_svg(repo_count, contributions, pr_count, stars, today):
    labels=[("Public repos",repo_count),("Contributions · 365d",contributions),("PRs · 365d",pr_count),("Stars earned",stars)]
    p=[text(22,27,"GitHub activity snapshot",13,MUTED,550)]
    for i,(label,value) in enumerate(labels):
        x=18+175*i
        if i:
            p.append(line(x-5,40,x-5,92))
        p.extend([text(x+83,58,label,11,MUTED,500,"middle"),
                  text(x+83,87,format_n(value),26,PURPLE if i%2==0 else BLUE,700,"middle")])
    p.append(text(360,114,f"GitHub-visible record · updated {today.isoformat()} UTC",10,MUTED,400,"middle"))
    return wrapper(720,128,"GitHub summary statistics",p)


def contribution_svg(cal,today):
    weeks=cal.get("weeks",[])
    if not weeks:
        return pending("Contributions", "GitHub contribution record unavailable.", 260)
    start=today-dt.timedelta(days=364)
    selected=[]
    for w in weeks:
        selected.append([d for d in w["contributionDays"] if start.isoformat()<=d["date"]<=today.isoformat()])
    selected=[w for w in selected if w]
    if not selected:
        return pending("Contributions","No contribution calendar available.",260)
    totals=[sum(d["contributionCount"] for d in w) for w in selected]
    peak=max(totals) or 1
    step=10**max(0,math.floor(math.log10(peak))-1)
    ymax=math.ceil(peak/step)*step
    ymax=max(4,ymax)
    ymax=math.ceil(ymax/4)*4
    parts=[text(22,28,"Weekly contributions",17,PURPLE,650),
           text(698,28,f"{format_n(cal['totalContributions'])} contributions · last 365 days",12,BLUE,600,"end")]
    left,right=54,696
    top,base=48,143
    for j in range(5):
        val=ymax*j/4
        yy=base-(base-top)*j/4
        parts.extend([line(left,yy,right,yy,"#263043",.7),text(left-8,yy+4,str(int(val)),10,MUTED,400,"end")])
    xs=[left+(right-left)*i/max(1,len(totals)-1) for i in range(len(totals))]
    ys=[base-(base-top)*v/ymax for v in totals]
    plot=" ".join(f"{x:.1f},{y:.1f}" for x,y in zip(xs,ys))
    parts.extend([f'<polygon points="{left},{base} {plot} {right},{base}" fill="{PURPLE}" fill-opacity=".13"/>',
                  f'<polyline points="{plot}" fill="none" stroke="{PURPLE}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
                  text(left,158,start.strftime("%b %Y"),10,MUTED),
                  text(right,158,today.strftime("%b %Y"),10,MUTED,400,"end"),
                  line(20,171,700,171),
                  text(22,191,"Contribution calendar",15,BLUE,600)])
    grid_x=47
    cell=10
    period=(650/len(selected))
    grid_y=216
    last_month=None
    last_label_col=-5
    for i,w in enumerate(selected):
        first=dt.date.fromisoformat(w[0]["date"])
        if first.month!=last_month and i-last_label_col>=4:
            parts.append(text(grid_x+i*period,209,calendar.month_abbr[first.month],10,MUTED))
            last_month=first.month
            last_label_col=i
        for d in w:
            x=grid_x+i*period
            y=grid_y+d["weekday"]*12
            tooltip=f'{d["date"]}: {d["contributionCount"]} contributions'
            color=HEAT.get(d["contributionLevel"],HEAT["NONE"])
            parts.append(f'<rect x="{x:.2f}" y="{y}" width="{min(cell,period-2):.2f}" height="10" rx="2" fill="{color}"><title>{e(tooltip)}</title></rect>')
    for weekday,label in [(1,"Mon"),(3,"Wed"),(5,"Fri")]:
        parts.append(text(37,grid_y+weekday*12+8,label,9,MUTED,400,"end"))
    parts.append(text(552,315,"Less",10,MUTED,400,"end"))
    for i,c in enumerate(HEAT.values()):
        parts.append(rect(560+13*i,306,10,10,c,2))
    parts.append(text(632,315,"More",10,MUTED))
    parts.append(text(22,315,"GitHub-visible contribution levels",10,MUTED))
    return wrapper(720,329,"GitHub contribution activity and calendar",parts)


def write_assets(out, counts, repos, stars, prs, cal, today):
    out.mkdir(parents=True, exist_ok=True)
    blobs = {"languages.svg": language_svg(counts),
             "activity.svg": summary_svg(repos,cal["totalContributions"],prs,stars,today),
             "contributions.svg": contribution_svg(cal,today)}
    blobs.update({name.replace(".svg", "-light.svg"): light_variant(svg)
                  for name, svg in list(blobs.items())})
    # Build every SVG before overwriting any file, allowing failures to preserve the previous snapshot.
    import xml.etree.ElementTree as ET
    for svg in blobs.values():
        ET.fromstring(svg)
    for name,svg in blobs.items():
        (out/name).write_text(svg,encoding="utf-8")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--initialize",action="store_true",help="Create truthful, unpopulated initial cards.")
    args=parser.parse_args()
    if args.initialize:
        OUT.mkdir(parents=True,exist_ok=True)
        initial=[("languages.svg","Language radar & distribution",320),
                 ("activity.svg","GitHub activity snapshot",128),
                 ("contributions.svg","Contribution activity",329)]
        for filename,title,height in initial:
            path=OUT/filename
            if not path.exists():
                path.write_text(pending(title,"Awaiting first GitHub data refresh.",height),encoding="utf-8")
            light_path = OUT / filename.replace(".svg", "-light.svg")
            if not light_path.exists():
                light_path.write_text(light_variant(path.read_text(encoding="utf-8")), encoding="utf-8")
        return
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    today=dt.datetime.now(dt.timezone.utc).date()
    repos,stars,counts=repositories_stats(token)
    prs,cal=contribution_stats(token,today)
    write_assets(OUT,counts,repos,stars,prs,cal,today)
    print("Updated six light and dark SVGs from GitHub records.")


if __name__=="__main__":
    main()
