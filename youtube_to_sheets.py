#!/usr/bin/env python3
"""Batch transcription from a song list.

For each (title, artist) row it searches YouTube for a piano cover, preferring
Synthesia-style videos that the vision pipeline reads well, downloads it, runs
transcribe.py, and records the source URL in a manifest. Transcription is
CPU-bound, so 2-3 workers is usually enough for vision mode; audio mode is lighter.

Usage:
  python youtube_to_sheets.py songs.csv --out-dir OUT --mode vision --workers 2 --limit 10
  # songs.csv columns: year,genre,rank,title,artist
"""
from __future__ import annotations
import argparse, csv, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))


def sh(cmd, timeout=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def find_cover(title, artist):
    """Return (url, video_title) for the best piano-cover match, or (None, None)."""
    query = f"ytsearch6:{title} {artist} piano cover"
    r = sh(["yt-dlp", "--no-warnings", "--skip-download", "--flat-playlist",
            "--print", "%(title)s\t%(id)s\t%(duration)s", query], timeout=90)
    cands = []
    for line in r.stdout.strip().splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        vt, vid, dur = parts[0], parts[1], parts[2]
        try:
            dur = float(dur)
        except ValueError:
            dur = 0
        if not (40 <= dur <= 420):            # skip non-song-length results
            continue
        score = 0
        low = vt.lower()
        if "pianella" in low: score += 5      # best match for the vision pipeline
        if "piano" in low: score += 2
        if "cover" in low or "tutorial" in low: score += 1
        if "karaoke" in low or "lyrics" in low: score -= 2
        cands.append((score, f"https://youtu.be/{vid}", vt))
    if not cands:
        return None, None
    cands.sort(reverse=True)
    return cands[0][1], cands[0][2]


def process(job):
    year, genre, rank, title, artist, out_dir, mode = job
    tag = f"{year} {genre} #{rank} {title} - {artist}"
    safe = re.sub(r"[^\w\- ]", "", f"{rank:02d} {title} - {artist}")[:80]
    dest = os.path.join(out_dir, str(year), genre)
    os.makedirs(dest, exist_ok=True)
    result = {"year": year, "genre": genre, "rank": rank, "title": title,
              "artist": artist, "status": "", "source_url": "", "video_title": "", "pdf": ""}
    pdf_path = os.path.join(dest, safe + ".pdf")
    if os.path.exists(pdf_path):                 # resume: skip songs already done
        result["status"], result["pdf"] = "exists", pdf_path
        sp = os.path.splitext(pdf_path)[0] + ".source.txt"
        if os.path.exists(sp):
            for ln in open(sp):
                if ln.startswith("YouTube source:"):
                    result["source_url"] = ln.split(":", 1)[1].strip()
        print(f"[          exists] {tag}", flush=True)
        return result
    try:
        url, vt = find_cover(title, artist)
        if not url:
            result["status"] = "no_cover_found"; return result
        result["source_url"], result["video_title"] = url, vt
        with tempfile.TemporaryDirectory() as tmp:
            fmt = ("bestvideo[height<=720]+bestaudio/best[height<=720]/best"
                   if mode == "vision" else "bestaudio/best")
            vid = os.path.join(tmp, "v.%(ext)s")
            dl = sh(["yt-dlp", "--no-warnings", "-f", fmt, "--merge-output-format", "mp4",
                     "-o", vid, url], timeout=300)
            got = [os.path.join(tmp, f) for f in os.listdir(tmp)]
            if not got:
                result["status"] = f"download_failed"; return result
            media = got[0]
            pdf = os.path.join(dest, safe + ".pdf")
            cmd = [sys.executable, os.path.join(HERE, "transcribe.py"), media,
                   "--out", pdf, "--title", f"{title} - {artist}"]
            if mode == "audio":
                cmd.append("--audio-only")
            tr = sh(cmd, timeout=900)
            if not os.path.exists(pdf):
                result["status"] = "transcribe_failed:" + tr.stderr.strip()[-200:]; return result
            # drop a source-link sidecar next to the PDF
            with open(os.path.splitext(pdf)[0] + ".source.txt", "w") as f:
                f.write(f"{title} - {artist} ({year}, {genre})\nYouTube source: {url}\n"
                        f"Video: {vt}\nTranscribed by mp4-to-sheet ({mode} mode)\n")
            result["status"], result["pdf"] = "ok", pdf
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
    except Exception as e:
        result["status"] = f"error:{type(e).__name__}:{e}"
    print(f"[{result['status']:>16}] {tag}", flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("songs_csv")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--mode", choices=["vision", "audio"], default="vision")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()

    jobs = []
    with open(a.songs_csv) as f:
        for row in csv.DictReader(f):
            jobs.append((int(row["year"]), row["genre"], int(row["rank"]),
                         row["title"], row["artist"], os.path.abspath(a.out_dir), a.mode))
    if a.limit:
        jobs = jobs[:a.limit]
    os.makedirs(a.out_dir, exist_ok=True)
    print(f"processing {len(jobs)} songs, mode={a.mode}, workers={a.workers}")

    results = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for fut in as_completed([ex.submit(process, j) for j in jobs]):
            results.append(fut.result())
    with open(os.path.join(a.out_dir, "manifest.json"), "w") as f:
        json.dump(results, f, indent=1)
    ok = sum(1 for r in results if r["status"] == "ok")
    print(f"\nDONE: {ok}/{len(results)} transcribed. manifest -> {a.out_dir}/manifest.json")


if __name__ == "__main__":
    main()
