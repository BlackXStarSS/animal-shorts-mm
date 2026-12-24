"""Kaggle clip maker: makes the moving 3D clips on Kaggle's FREE T4 GPU,
then saves them where the studio looks first, so the studio skips Hugging Face.

GitHub runs this BEFORE daily.py. If anything goes wrong it only prints a
warning: daily.py then uses Hugging Face like before.
Needs GitHub secrets KAGGLE_USERNAME and KAGGLE_KEY.
"""
import os, sys, json, math, glob, shutil, tempfile, time

ROOT = os.path.dirname(os.path.abspath(__file__))
SLUG = "animal-shorts-clips"
MAX_FRAMES = 81          # 24 fps -> about 3.4 s per clip (longer lines hold the last frame)
POLL_MINUTES = int(os.environ.get("KAGGLE_WAIT_MINUTES", "170"))


def note(msg):
    print(msg, flush=True)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write(msg + "\n\n")


def run(cmd):
    import subprocess
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def sleep(s):
    time.sleep(s)


def frames_for(secs):
    n = 4 * math.ceil((secs * 24 - 1) / 4) + 1
    return int(max(17, min(MAX_FRAMES, n)))


def plan_jobs(studio, daily):
    """Works out today's clips exactly like the studio does, so the saved names match."""
    state = daily.load_state()
    eps = sorted(d for d in os.listdir(daily.EPISODES)
                 if os.path.isdir(os.path.join(daily.EPISODES, d))) if os.path.isdir(daily.EPISODES) else []
    if state["next"] >= len(eps):
        return None, []
    name = eps[state["next"]]
    ep = os.path.join(daily.EPISODES, name)
    chars = studio.parse_characters(daily.read(os.path.join(ep, "characters.txt")) or daily.read(os.path.join(ROOT, "characters.txt")))
    lines = studio.parse_script(daily.read(os.path.join(ep, "script.txt")), chars)
    seed = int(daily.read(os.path.join(ep, "seed.txt")).strip() or daily.episode_seed(name))
    up_pic = {studio._stem(p): p for p in glob.glob(os.path.join(ep, "pictures", "*")) if p.lower().endswith(daily.PIC_EXT)}
    repo_pic = {studio._stem(p): p for p in glob.glob(os.path.join(ROOT, "scenes", "*")) if p.lower().endswith(daily.PIC_EXT)}
    tmp = tempfile.mkdtemp()
    jobs, seen = [], set()
    for i, ln in enumerate(lines):
        pic = up_pic.get(ln["scene"]) or repo_pic.get(ln["scene"])
        if not pic:
            note(f"ℹ️ Line {i+1}: scene '{ln['scene']}' has no picture in the repo, so Kaggle skips it.")
            continue
        mp3, wav = os.path.join(tmp, f"{i}.mp3"), os.path.join(tmp, f"{i}.wav")
        studio.robot_voice(studio.clean_caption(ln["text"]), chars[ln["who"]], mp3)
        studio.to_wav(mp3, wav)
        a = studio.trim_silence(studio.read_wav(wav))
        secs = float(studio.np.clip(round(len(a) / studio.SR + 0.3, 1), 1.0, 5.0))
        key = studio._sha(open(pic, "rb").read(), ln["motion"], secs, seed + i)
        if key in seen or os.path.exists(os.path.join(studio.CACHE, f"wan_{key}.mp4")):
            continue
        seen.add(key)
        jobs.append({"key": key, "line": i + 1, "image": os.path.relpath(pic, ROOT).replace(os.sep, "/"),
                     "prompt": f"{ln['motion']}. 3D animated cartoon style, smooth expressive motion",
                     "frames": frames_for(secs), "seed": seed + i})
    return name, jobs


# ---------------- the script that runs ON KAGGLE ----------------
KERNEL = r'''
import os, re, sys, json, time, shutil, subprocess, urllib.request
JOBS = json.loads(__JOBS__)
REPO, RUN_ID, NEG = __REPO__, __RUN_ID__, __NEG__
OUT = "/kaggle/working"
os.makedirs(OUT + "/clips", exist_ok=True)
done = {"run_id": RUN_ID, "ok": [], "failed": {}}
def save():
    json.dump(done, open(OUT + "/done.json", "w"), indent=1)
def sh(cmd):
    print("$", cmd, flush=True); subprocess.run(cmd, shell=True, check=True)
save()
try:
    sh(f"git clone --depth 1 https://github.com/{REPO}.git /tmp/repo")
    sh("git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git /tmp/ComfyUI")
    reqs = [l for l in open("/tmp/ComfyUI/requirements.txt").read().splitlines()
            if l.strip() and not l.strip().startswith("#") and not re.match(r"^(torch|torchvision|torchaudio)\b", l.strip())]
    open("/tmp/req.txt", "w").write("\n".join(reqs))
    sh(f"{sys.executable} -m pip install -q -r /tmp/req.txt imageio imageio-ffmpeg huggingface_hub")
    from huggingface_hub import hf_hub_download
    for sub, name in [("diffusion_models", "wan2.2_ti2v_5B_fp16.safetensors"),
                      ("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
                      ("vae", "wan2.2_vae.safetensors")]:
        p = hf_hub_download("Comfy-Org/Wan_2.2_ComfyUI_repackaged", f"split_files/{sub}/{name}", local_dir="/tmp/hf")
        os.makedirs(f"/tmp/ComfyUI/models/{sub}", exist_ok=True)
        shutil.move(p, f"/tmp/ComfyUI/models/{sub}/{name}")
        print("model ready:", name, flush=True)
    log = open(OUT + "/comfy_log.txt", "w")
    server = subprocess.Popen([sys.executable, "main.py", "--lowvram", "--listen", "127.0.0.1", "--port", "8188"],
                              cwd="/tmp/ComfyUI", stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5); break
        except Exception:
            time.sleep(5)
    from PIL import Image
    import imageio.v2 as imageio
    def post(path, data):
        req = urllib.request.Request("http://127.0.0.1:8188" + path, data=json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    def get(path):
        return json.loads(urllib.request.urlopen("http://127.0.0.1:8188" + path, timeout=60).read())
    for job in JOBS:
        k = job["key"]
        try:
            im = Image.open("/tmp/repo/" + job["image"]).convert("RGB")
            s = max(480 / im.width, 832 / im.height)
            im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
            x, y = (im.width - 480) // 2, (im.height - 832) // 2
            im.crop((x, y, x + 480, y + 832)).save(f"/tmp/ComfyUI/input/{k}.png")
            wf = {
              "4": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
              "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
              "6": {"class_type": "CLIPTextEncode", "inputs": {"text": job["prompt"], "clip": ["5", 0]}},
              "7": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["5", 0]}},
              "10": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
              "11": {"class_type": "LoadImage", "inputs": {"image": f"{k}.png"}},
              "12": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["10", 0], "width": 480, "height": 832,
                     "length": job["frames"], "batch_size": 1, "start_image": ["11", 0]}},
              "13": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["4", 0], "shift": 8.0}},
              "14": {"class_type": "KSampler", "inputs": {"seed": job["seed"], "steps": 20, "cfg": 5.0, "sampler_name": "uni_pc",
                     "scheduler": "simple", "denoise": 1.0, "model": ["13", 0], "positive": ["6", 0],
                     "negative": ["7", 0], "latent_image": ["12", 0]}},
              "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["10", 0]}},
              "18": {"class_type": "SaveImage", "inputs": {"filename_prefix": k, "images": ["15", 0]}},
            }
            pid = post("/prompt", {"prompt": wf, "client_id": "animal-shorts"})["prompt_id"]
            t0, h = time.time(), None
            while time.time() - t0 < 2400:
                h = get(f"/history/{pid}").get(pid)
                if h and (h.get("outputs") or h.get("status", {}).get("completed") is not None):
                    break
                if server.poll() is not None:
                    raise RuntimeError("ComfyUI stopped (see comfy_log.txt)")
                time.sleep(10)
            imgs = (h or {}).get("outputs", {}).get("18", {}).get("images", [])
            if not imgs:
                raise RuntimeError("no frames came back: " + json.dumps((h or {}).get("status", {}))[:400])
            paths = [os.path.join("/tmp/ComfyUI/output", i.get("subfolder", ""), i["filename"]) for i in imgs]
            w = imageio.get_writer(f"{OUT}/clips/{k}.mp4", fps=24, codec="libx264", quality=8, macro_block_size=16)
            for p in paths:
                w.append_data(imageio.imread(p))
            w.close()
            for p in paths:
                os.remove(p)
            done["ok"].append(k)
            print(f"clip ready: line {job['line']} ({time.time()-t0:.0f}s)", flush=True)
        except Exception as e:
            done["failed"][k] = str(e)[:400]
            print(f"clip FAILED: line {job['line']}: {e}", flush=True)
        save()
    server.terminate()
except Exception as e:
    done["failed"]["setup"] = str(e)[:400]
    print("SETUP FAILED:", e, flush=True)
save()
'''


def build_kernel(jobs, repo, run_id, neg):
    return (KERNEL.replace("__JOBS__", repr(json.dumps(jobs, ensure_ascii=False)))
                  .replace("__REPO__", repr(repo))
                  .replace("__RUN_ID__", repr(run_id))
                  .replace("__NEG__", repr(neg)))


def read_done(odir):
    dj = os.path.join(odir, "done.json")
    try:
        return json.loads(open(dj, encoding="utf-8").read()) if os.path.exists(dj) else {}
    except Exception:
        return {}


def main(studio, daily, env):
    user, key = env.get("KAGGLE_USERNAME"), env.get("KAGGLE_KEY")
    if not (user and key):
        note("ℹ️ Kaggle secrets not set: skipping Kaggle, Hugging Face will make the clips.")
        return 0
    name, jobs = plan_jobs(studio, daily)
    if name is None:
        note("ℹ️ No episode left, nothing for Kaggle to make.")
        return 0
    if not jobs:
        note(f"✅ {name}: all moving clips are already saved, Kaggle not needed today.")
        return 0
    run_id = f"{env.get('GITHUB_RUN_ID', 'local')}-{env.get('GITHUB_RUN_ATTEMPT', '1')}"
    kdir = tempfile.mkdtemp()
    open(os.path.join(kdir, "script.py"), "w", encoding="utf-8").write(
        build_kernel(jobs, env.get("GITHUB_REPOSITORY", ""), run_id, studio.VIDEO_NEG))
    kid = f"{user}/{SLUG}"
    json.dump({"id": kid, "title": SLUG, "code_file": "script.py", "language": "python", "kernel_type": "script",
               "is_private": True, "enable_gpu": True, "enable_internet": True, "machine_shape": "NvidiaTeslaT4",
               "dataset_sources": [], "competition_sources": [], "kernel_sources": [], "model_sources": []},
              open(os.path.join(kdir, "kernel-metadata.json"), "w"), indent=1)
    note(f"🚀 {name}: sending {len(jobs)} clip(s) to Kaggle's free GPU…")
    rc, out = run(["kaggle", "kernels", "push", "-p", kdir, "--accelerator", "NvidiaTeslaT4"])
    if rc != 0 and ("accelerator" in out.lower() or "unrecognized" in out.lower()):
        rc, out = run(["kaggle", "kernels", "push", "-p", kdir])
    if rc != 0:
        note(f"⚠️ Kaggle push failed, using Hugging Face instead:\n```\n{out[-1500:]}\n```")
        return 0
    print(out, flush=True)
    odir = tempfile.mkdtemp()
    t0, last, finished = time.time(), "", False
    sleep(60)
    while time.time() - t0 < POLL_MINUTES * 60:
        rc, st = run(["kaggle", "kernels", "status", kid])
        s = st.lower()
        if s != last:
            print(time.strftime("%H:%M:%S"), st.strip(), flush=True)
            last = s
        if any(w in s for w in ("complete", "error", "cancel")):
            shutil.rmtree(odir, ignore_errors=True)
            os.makedirs(odir)
            run(["kaggle", "kernels", "output", kid, "-p", odir])
            if read_done(odir).get("run_id") == run_id:      # today's run, not an older one
                finished = True
                break
            if ("error" in s or "cancel" in s) and time.time() - t0 > 600:
                note(f"⚠️ Kaggle stopped with an error:\n```\n{st.strip()}\n```")
                break
        sleep(60)
    if not finished:
        note(f"⚠️ Kaggle didn't finish in time. Hugging Face will make any missing clips.")
    os.makedirs(studio.CACHE, exist_ok=True)
    wanted = {j["key"] for j in jobs}
    got = 0
    for p in glob.glob(os.path.join(odir, "**", "*.mp4"), recursive=True):
        k = os.path.splitext(os.path.basename(p))[0]
        if k in wanted:
            shutil.copy(p, os.path.join(studio.CACHE, f"wan_{k}.mp4"))
            got += 1
    fails = "\n".join(f"- {k[:8]}: {v}" for k, v in (read_done(odir).get("failed") or {}).items())
    note(f"🎞️ Kaggle made {got}/{len(jobs)} moving clip(s)." + (f"\nProblems:\n{fails}" if fails else ""))
    return 0


if __name__ == "__main__":
    import app as studio
    import daily
    try:
        main(studio, daily, os.environ)
    except Exception as e:
        note(f"⚠️ Kaggle step failed ({e}). Hugging Face will make the clips instead.")
    sys.exit(0)
