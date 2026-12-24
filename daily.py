"""Daily Short: picks the next episode, makes it with the studio (app.py),
posts it to YouTube when it's ready, and remembers where it is in state.json.

Runs on GitHub Actions. GPU work goes to free Hugging Face apps using HF_TOKEN.
"""
import os, re, sys, json, glob, shutil, time

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(ROOT, "state.json")
EPISODES = os.path.join(ROOT, "episodes")
OUTDIR = os.path.join(ROOT, "out")
PIC_EXT = (".png", ".jpg", ".jpeg", ".webp")


def read(p, default=""):
    return open(p, encoding="utf-8").read() if os.path.exists(p) else default


def load_state():
    s = json.loads(read(STATE, "{}") or "{}")
    s.setdefault("next", 0); s.setdefault("tries", 0); s.setdefault("posted", [])
    return s


def save_state(s):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def summary(text):
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def episode_seed(name):
    m = re.match(r"(\d+)", name)
    return int(m.group(1)) if m else (sum(map(ord, name)) % 9999) + 1


def upload_youtube(video, title, description, tags, env):
    need = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    if not all(env.get(k) for k in need):
        return None, "YouTube secrets not set: video saved as a download only"
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = Credentials(None, refresh_token=env["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                        client_id=env["YT_CLIENT_ID"], client_secret=env["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {"title": title[:100], "description": description[:4900], "tags": tags, "categoryId": "23"},
        "status": {"privacyStatus": env.get("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(video, mimetype="video/mp4", chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"], "uploaded"


def main(studio, env, uploader=upload_youtube):
    max_days = int(env.get("MAX_TRY_DAYS", "2") or 2)
    force = str(env.get("FORCE_POST", "")).lower() in ("1", "true", "yes")
    state = load_state()
    eps = sorted(d for d in os.listdir(EPISODES) if os.path.isdir(os.path.join(EPISODES, d))) if os.path.isdir(EPISODES) else []
    if state["next"] >= len(eps):
        summary(f"## ❌ Out of episodes\nAll {len(eps)} episodes are posted. Add a new folder in `episodes/`.")
        return 1
    name = eps[state["next"]]
    ep = os.path.join(EPISODES, name)
    script = read(os.path.join(ep, "script.txt"))
    if not script.strip():
        summary(f"## ❌ {name} has no script.txt"); return 1
    chars = read(os.path.join(ep, "characters.txt")) or read(os.path.join(ROOT, "characters.txt"))
    scenes = read(os.path.join(ep, "scenes.txt")) or read(os.path.join(ROOT, "scenes.txt"))
    pictures = [p for p in glob.glob(os.path.join(ep, "pictures", "*")) if p.lower().endswith(PIC_EXT)]
    seed = int(read(os.path.join(ep, "seed.txt")).strip() or episode_seed(name))

    last = None
    for out in studio.make_short(chars, scenes, script, pictures, None, True, True, seed):
        last = out
        print(out[0].splitlines()[-1])
    log, video, srt = last[0], last[1], last[2]
    if not video or not os.path.exists(video):
        summary(f"## ❌ {name}: the Short was not made\n```\n{log[-3000:]}\n```"); return 1

    m = re.search(r"(\d+)/(\d+) lines with moving 3D", log)
    moving, total = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    state["tries"] += 1
    os.makedirs(OUTDIR, exist_ok=True)
    shutil.copy(video, os.path.join(OUTDIR, f"{name}.mp4"))
    if srt:
        shutil.copy(srt, os.path.join(OUTDIR, f"{name}.srt"))

    complete = total > 0 and moving == total
    if not (complete or force or state["tries"] >= max_days):
        save_state(state)
        summary(f"## ⏳ {name}: {moving}/{total} lines moving\nDaily GPU time ran out. Finished clips are saved; "
                f"it will finish tomorrow (try {state['tries']} of {max_days}). Preview is in the run's downloads.")
        return 0

    title = read(os.path.join(ep, "title.txt")).strip() or name
    desc = read(os.path.join(ep, "description.txt")).strip()
    tags = [t.strip() for t in read(os.path.join(ep, "tags.txt")).replace("\n", ",").split(",") if t.strip()]
    try:
        vid, how = uploader(os.path.join(OUTDIR, f"{name}.mp4"), title, desc, tags, env)
    except Exception as e:
        save_state(state)
        summary(f"## ❌ {name}: upload failed\n{e}\nIt will try again next run."); return 1
    state["posted"].append({"episode": name, "date": time.strftime("%Y-%m-%d"), "youtube": vid,
                            "moving": f"{moving}/{total}"})
    state["next"] += 1; state["tries"] = 0
    save_state(state)
    left = len(eps) - state["next"]
    link = f"https://youtube.com/shorts/{vid}" if vid else "(download it from this run)"
    summary(f"## ✅ {name} posted: {moving}/{total} lines moving\n{how}: {link}\n\n{left} episode(s) left.")
    if left == 0:
        summary("⚠️ That was the last episode. Add more in `episodes/` before the next run.")
    return 0


if __name__ == "__main__":
    import app as studio
    sys.exit(main(studio, os.environ))
