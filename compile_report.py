#!/usr/bin/env python3
"""Compile rankings/<year>.json files -> a nice PDF report + two CSVs.

Report: title page + one section per year, each with a Pop top-10 and an
Anime top-10 table. CSVs are flat (one row per song) for reuse / batch input.
"""
import csv, glob, json, os, sys
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, PageBreak)

RANK_DIR = sys.argv[1] if len(sys.argv) > 1 else "rankings"
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "report_out"
os.makedirs(OUT_DIR, exist_ok=True)

years = {}
for fp in sorted(glob.glob(os.path.join(RANK_DIR, "*.json"))):
    try:
        d = json.load(open(fp))
        years[int(d["year"])] = d
    except Exception as e:
        print("skip", fp, e)

# ---- CSVs ----
with open(os.path.join(OUT_DIR, "pop_top10_by_year.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["year", "genre", "rank", "title", "artist", "note"])
    for y in sorted(years):
        for e in years[y].get("pop", []):
            w.writerow([y, "pop", e.get("rank"), e.get("title"), e.get("artist"), e.get("note", "")])
with open(os.path.join(OUT_DIR, "anime_top10_by_year.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["year", "genre", "rank", "title", "artist", "anime", "note"])
    for y in sorted(years):
        for e in years[y].get("anime", []):
            w.writerow([y, "anime", e.get("rank"), e.get("title"), e.get("artist"),
                        e.get("anime", ""), e.get("note", "")])
# combined CSV for the batch transcriber (year,genre,rank,title,artist)
with open(os.path.join(OUT_DIR, "all_songs.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["year", "genre", "rank", "title", "artist"])
    for y in sorted(years):
        for e in years[y].get("pop", []):
            w.writerow([y, "pop", e.get("rank"), e.get("title"), e.get("artist")])
        for e in years[y].get("anime", []):
            w.writerow([y, "anime", e.get("rank"), e.get("title"), e.get("artist")])

# ---- PDF ----
styles = getSampleStyleSheet()
h1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=26, spaceAfter=6)
sub = ParagraphStyle("sub", parent=styles["Normal"], fontSize=10, textColor=colors.grey)
yr = ParagraphStyle("yr", parent=styles["Heading1"], fontSize=17, textColor=colors.HexColor("#1a3c6e"))
cap = ParagraphStyle("cap", parent=styles["Heading2"], fontSize=11, spaceBefore=6, spaceAfter=2)
cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=8, leading=9.5)


def table(rows, headers, widths):
    data = [[Paragraph(f"<b>{h}</b>", cell) for h in headers]]
    for r in rows:
        data.append([Paragraph(str(c), cell) for c in r])
    t = Table(data, colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3c6e")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef2f8")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d4e5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


doc = SimpleDocTemplate(os.path.join(OUT_DIR, "Song Rankings 2000-2026.pdf"),
                        pagesize=A4, topMargin=1.4 * cm, bottomMargin=1.2 * cm,
                        leftMargin=1.3 * cm, rightMargin=1.3 * cm)
story = [Paragraph("Most Popular Songs", h1),
         Paragraph("Top 10 Anime songs and Top 10 Pop songs, per year, 2000-2026", styles["Heading2"]),
         Spacer(1, 8),
         Paragraph("Pop = Billboard Year-End Hot 100 (US). Anime = most popular opening/ending "
                   "theme songs of anime from that year, ranked by popularity (best-effort, "
                   "web-sourced; earlier years are more subjective). 2026 pop is year-to-date.", sub),
         Spacer(1, 6),
         Paragraph(f"{len(years)} years, {sum(len(years[y].get('pop',[]))+len(years[y].get('anime',[])) for y in years)} songs total",
                   sub),
         PageBreak()]

for y in sorted(years):
    d = years[y]
    story.append(Paragraph(str(y), yr))
    story.append(Paragraph(f"Pop - Top 10 <font size=7 color='#888'>({d.get('pop_source','')})</font>", cap))
    story.append(table([[e.get("rank"), e.get("title"), e.get("artist")] for e in d.get("pop", [])],
                       ["#", "Title", "Artist"], [1 * cm, 8.5 * cm, 7.5 * cm]))
    story.append(Paragraph(f"Anime - Top 10 <font size=7 color='#888'>(confidence: {d.get('anime_confidence','?')})</font>", cap))
    story.append(table([[e.get("rank"), e.get("title"), e.get("artist"), e.get("anime", "")] for e in d.get("anime", [])],
                       ["#", "Song", "Artist", "Anime"], [1 * cm, 6.2 * cm, 5.3 * cm, 4.5 * cm]))
    story.append(PageBreak())

doc.build(story)
print(f"wrote {OUT_DIR}/Song Rankings 2000-2026.pdf  ({len(years)} years)")
print(f"wrote CSVs: pop_top10_by_year.csv, anime_top10_by_year.csv, all_songs.csv")
