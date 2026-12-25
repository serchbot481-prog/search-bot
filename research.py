"""Video research. Use: python research.py [collect|run|report]. Settings come from environment variables."""
import sys, os, re, csv, json, time, statistics as st
from datetime import datetime, timezone, timedelta
from collections import Counter
import requests

MODEL = "gemini-3.5-flash-lite"   # change if AI Studio shows another free model
MIN_AGE, MAX_AGE = 14, 180        # days
PER_SIDE = 17                     # good and bad videos kept per channel
YT = "https://www.googleapis.com/youtube/v3/"

BASE = """Watch this whole short video, picture and sound. Report only what is really in it. Use "unknown" if unsure.
Do not copy the script, except the first sentence. Answer as one JSON object with exactly these keys:
"sexual_content": yes or no,
"""
BLOCKS = {
 "script": """"first_sentence": exact words,
"hook_type": one of question, surprising_fact, bold_claim, story, challenge, list, other,
"structure": the steps in order with seconds, in your own words,
"word_count": number of spoken words,
"ending_type": one of loop, question, answer, call_to_action, other,""",
 "visuals": """"first_3_sec_screen": short,
"visual_style": one of real_footage, animation_2d, animation_3d, maps, still_images, talking_person, mixed,
"picture_changes": approximate number of picture changes,
"on_screen_text": one of word_by_word, sentences, labels_only, none,""",
 "sound": """"voice": one of human, ai, none, unsure,
"music": short,
"sound_effects": one of many, few, none,""",
}
FOCUS = os.getenv("FOCUS") or "script"
TYPES = ["history", "geography", "science"] if os.getenv("TYPE", "all") in ("", "all") else [os.environ["TYPE"]]
PROMPT = (BASE + "\n".join(v for k, v in BLOCKS.items() if FOCUS in (k, "all"))
          + f'\n"keeps_watching": main reason about the {FOCUS}, one sentence,\n"weakest_part": one sentence')
os.makedirs("data", exist_ok=True)

def secret(name):
    return os.getenv(name) or sys.exit(f"Missing secret {name}. Add it in Settings > Secrets and variables > Actions.")

def yt(path, key, **p):
    r = requests.get(YT + path, params={**p, "key": key}, timeout=60)
    if not r.ok: sys.exit(f"YouTube error {r.status_code}: {r.text[:300]}")
    return r.json()

def seconds(d):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", d)
    a = [int(x or 0) for x in m.groups()] if m else [0, 0, 0, 0]
    return a[0]*86400 + a[1]*3600 + a[2]*60 + a[3]

def discover(key, kind):
    after = (datetime.now(timezone.utc) - timedelta(days=MAX_AGE)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for order in ("viewCount", "relevance"):
        found = yt("search", key, part="snippet", q=f"{kind} facts shorts", type="video", videoDuration="short",
                   order=order, safeSearch="strict", relevanceLanguage="en", publishedAfter=after, maxResults=50)
        ids += [i["snippet"]["channelId"] for i in found["items"]][:25]
    return list(dict.fromkeys(ids))[:12]

def channel_list(key):
    listed = []
    if os.path.exists("channels.txt"):
        listed = [[x.strip() for x in l.split(",")[:2]] for l in open("channels.txt", encoding="utf-8") if l.strip() and not l.startswith("#")]
    for kind in TYPES:
        mine = [c for c in listed if c[0] == kind]
        yield from mine if mine else [[kind, c] for c in discover(key, kind)]

def collect():
    key = secret("YT_KEY")
    rows, now = [], datetime.now(timezone.utc)
    for kind, handle in channel_list(key):
        by = {"forHandle": handle} if handle.startswith("@") else {"id": handle}
        items = yt("channels", key, part="contentDetails", **by).get("items")
        if not items: print("Channel not found:", handle); continue
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        vids, page = [], None
        while True:
            p = dict(part="contentDetails", playlistId=uploads, maxResults=50)
            if page: p["pageToken"] = page
            data = yt("playlistItems", key, **p)
            vids += [i["contentDetails"]["videoId"] for i in data["items"]]
            page = data.get("nextPageToken")
            oldest = data["items"][-1]["contentDetails"].get("videoPublishedAt") if data["items"] else None
            if not page or len(vids) >= 600 or (oldest and (now - datetime.fromisoformat(oldest.replace("Z", "+00:00"))).days > MAX_AGE): break
        found = []
        for i in range(0, len(vids), 50):
            for v in yt("videos", key, part="snippet,statistics,contentDetails", id=",".join(vids[i:i+50]))["items"]:
                age = (now - datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days
                sec = seconds(v["contentDetails"].get("duration", ""))
                if MIN_AGE <= age <= MAX_AGE and 0 < sec <= 180 and "viewCount" in v["statistics"]:
                    found.append(dict(id=v["id"], type=kind, channel=handle, title=v["snippet"]["title"],
                        posted=v["snippet"]["publishedAt"][:10], length=sec, views=int(v["statistics"]["viewCount"])))
        if not found: print(handle, "has no short videos in range"); continue
        median = max(st.median(v["views"] for v in found), 1)
        for v in found:
            v["usual_views"], v["ratio"] = int(median), round(v["views"] / median, 2)
            v["label"] = "good" if v["ratio"] >= 3 else "bad" if v["ratio"] <= 0.5 else "middle"
        found.sort(key=lambda v: v["ratio"])
        keep = [v for v in found if v["label"] == "bad"][:PER_SIDE] + [v for v in found if v["label"] == "good"][-PER_SIDE:]
        rows += keep
        print(handle, "kept", len(keep))
    if not rows: sys.exit("No videos kept. Check channels.txt")
    old = {r["id"]: r for r in load_videos()}
    old.update({r["id"]: r for r in rows})
    rows = list(old.values())
    with open("data/videos.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
    print("Total:", len(rows), "-> data/videos.csv")

def load_videos():
    if not os.path.exists("data/videos.csv"): return []
    return list(csv.DictReader(open("data/videos.csv", encoding="utf-8-sig")))

def done():
    if not os.path.exists("data/answers.jsonl"): return {}
    answers = map(json.loads, open("data/answers.jsonl", encoding="utf-8"))
    return {a["id"]: a for a in answers if a["focus"] == FOCUS}

def run(limit):
    key = secret("GEMINI_KEY")
    have = done()
    todo = [r for r in load_videos() if r["id"] not in have and r["type"] in TYPES]
    # mix types and labels, so a small or unfinished run is still useful
    seen = Counter(); order = []
    for r in todo:
        g = (r["type"], r["label"]); order.append((seen[g], len(order), r)); seen[g] += 1
    busy = 0
    for n, (_, _, r) in enumerate(sorted(order, key=lambda x: x[:2])[:limit], 1):
        body = {"contents": [{"parts": [{"file_data": {"file_uri": "https://www.youtube.com/watch?v=" + r["id"]}}, {"text": PROMPT}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
        while True:
            try:
                res = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                                    headers={"x-goog-api-key": key}, json=body, timeout=300)
                if res.status_code == 429:
                    busy += 1
                    if busy >= 4: return print("Limit reached. Run the same command tomorrow.")
                    print("Too fast, waiting 60 s"); time.sleep(60); continue
                res.raise_for_status()
                text = "".join(p.get("text", "") for p in res.json()["candidates"][0]["content"]["parts"])
                ans = json.loads(text)
                if isinstance(ans, list): ans = ans[0]
                with open("data/answers.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({**ans, "id": r["id"], "focus": FOCUS}, ensure_ascii=False) + "\n")
                busy = 0; print(n, "ok", r["type"], r["label"], r["id"])
            except Exception as e:
                detail = res.text[:200] if "res" in locals() else ""
                print(n, "skipped", r["id"], type(e).__name__, detail)
            break
        time.sleep(10)

def report():
    have = done()
    rows = [{**have[r["id"]], **r} for r in load_videos() if r["id"] in have and r["type"] in TYPES]
    rows = [r for r in rows if str(r.get("sexual_content")).lower() != "yes"]
    if not rows: sys.exit("No answers yet")
    for r in rows:
        try: r["words_per_min"] = round(float(r["word_count"]) * 60 / float(r["length"]))
        except (KeyError, ValueError, TypeError): pass
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(f"data/results_{FOCUS}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    out = [f"# Study: {FOCUS}"]
    choices = ["hook_type", "ending_type", "visual_style", "on_screen_text", "voice", "sound_effects"]
    for kind in TYPES:
        for label in ("good", "bad"):
            g = [r for r in rows if r["type"] == kind and r["label"] == label]
            if not g: continue
            out.append(f"\n## {kind}, {label}: {len(g)} videos, middle length {st.median(float(r['length']) for r in g)} s")
            for k in choices:
                c = Counter(str(r[k]) for r in g if k in r)
                if c: out.append(f"- {k}: " + ", ".join(f"{a} {round(100*b/sum(c.values()))}%" for a, b in c.most_common(4)))
            for r in sorted(g, key=lambda r: float(r["ratio"]), reverse=label == "good")[:15]:
                out.append(f"  - {r['id']} x{r['ratio']}, {r['views']} views | {r.get('keeps_watching')} | weak: {r.get('weakest_part')}")
    open(f"data/summary_{FOCUS}.md", "w", encoding="utf-8").write("\n".join(out))
    print("\n".join(out))

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "collect": collect()
elif cmd == "run": run(int(os.getenv("LIMIT") or 500))
elif cmd == "report": report()
else: print(__doc__)
