# =====================================================================
#  AI Shorts Studio: free, personal "Higgsfield-style" studio
#  Runs on a FREE CPU Hugging Face Space. The GPU work is sent to free
#  public Hugging Face apps using YOUR account's daily ZeroGPU time:
#    pictures : black-forest-labs/FLUX.1-schnell
#    moving 3D: zerogpu-aoti/wan2-2-fp8da-aoti-faster  (Wan 2.2 14B)
#  Voices: your own recordings, or the free robot Burmese voice.
# =====================================================================
import os, re, json, math, random, hashlib, tempfile, time, wave, glob
import numpy as np
import ffmpeg
from PIL import Image, ImageDraw, ImageFont, features

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("STUDIO_OUT", os.path.join(tempfile.gettempdir(), "ai_shorts_studio"))
CACHE = os.path.join(OUT, "cache")
os.makedirs(CACHE, exist_ok=True)

W, H, FPS, SR = 1080, 1920, 30, 24000
HF_TOKEN = os.environ.get("HF_TOKEN")
WAN_SPACE = os.environ.get("WAN_SPACE", "zerogpu-aoti/wan2-2-fp8da-aoti-faster")
IMG_SPACE = os.environ.get("IMG_SPACE", "black-forest-labs/FLUX.1-schnell")
DAILY_GPU_SECONDS = int(os.environ.get("DAILY_GPU_SECONDS", "300"))
WAN_STEPS = 4
IMG_GPU_SECONDS = 70
RETRY_WAIT = 5
STYLE = "3D animated movie style, Pixar-like funny cartoon, vibrant colors, soft sunny lighting"
IMAGE_RULES = "vertical composition, animals only, nobody else around, no humans, no text, no signs, no watermark"
VIDEO_NEG = "static, frozen, blurry, low quality, deformed, extra limbs, melting face, text, subtitles, watermark, humans, people"

DEFAULT_CHARACTERS = """# key | name | robot voice | pitch | rate | look (added to every picture they are in)
ma_ma_kywe | Ma Ma Kywe | my-MM-NilarNeural | -15Hz | -5% | a chubby gray water buffalo auntie standing on two legs, two big curved horns, curly brown hair with a pink flower, red lipstick, purple eyeshadow, gold hoop earrings, colorful longyi and blouse
ko_myauk | Ko Myauk | my-MM-ThihaNeural | -5Hz | -10% | a skinny brown monkey standing on two legs, black sunglasses, backwards red cap, orange food delivery jacket
maung_bae | Maung Bae | my-MM-ThihaNeural | +25Hz | +15% | a small young white duck standing upright, messy feather tuft, big round glasses, oversized blue hoodie, gaming headset around his neck
ma_kyaung | Ma Kyaung | my-MM-NilarNeural | +15Hz | +5% | a slim sassy orange cat lady standing on two legs, long eyelashes, pink lipstick, trendy pink outfit, small handbag
u_khway | U Khway | my-MM-ThihaNeural | -20Hz | -15% | a big chubby brown dog standing on two legs, security guard uniform and cap, whistle, sleepy eyes
sayar_sate | Sayar Sate | my-MM-ThihaNeural | -25Hz | -10% | an old white goat standing on two legs, long white beard, small round glasses, white shirt and green longyi
daw_sin | Daw Sin | my-MM-NilarNeural | -20Hz | -5% | a big round gray elephant auntie standing on two legs, thanaka on her cheeks, hair bun with a flower, apron over a colorful blouse and longyi
"""

DEFAULT_SCENES = """# id | what the picture shows (write character keys; their looks are added automatically)
scene1 | ma_ma_kywe waving excitedly at a smartphone on a tripod, phone seen from the back, quiet street with a small wooden tea shop
scene2 | ko_myauk on the left holding out a takeaway food bag with a bored face, ma_ma_kywe on the right holding up her phone and smiling, quiet street outside a wooden tea shop
scene3 | close-up of ko_myauk looking at a smartphone with a flat deadpan face, sunglasses pushed down his nose, blurred quiet street
scene4 | maung_bae holding up two smartphones, one in each wing, nervous embarrassed grin, sweat drop, quiet street outside a tea shop
scene5 | ma_kyaung walking past showing her phone screen, smug proud laugh, tail curled, quiet street outside a tea shop
scene6 | close-up of ma_ma_kywe extremely shocked, jaw dropped, huge eyes, hooves on her cheeks, hair flying up, dramatic lighting
"""

DEFAULT_SCRIPT = """# character | scene | camera (in/out/pan/shake) | movement for the moving video | Burmese line
ma_ma_kywe | scene1 | in | waves excitedly at the phone and talks to the camera with big mouth movements, flips her curly hair | ဟိုင်း ဖန်တို့ရေ! ဒီနေ့ မမကျွဲ Live လာပြီနော်!
ko_myauk | scene2 | out | the monkey holds out the food bag, talks with a bored face, then shrugs | အော်ဒါ ရောက်ပြီ အန်တီ။
ma_ma_kywe | scene1 | in | bounces on her feet, points at the phone and talks excitedly | ကိုမျောက်၊ ငါ့ ဖန် တစ်သန်းကို နှုတ်ဆက်လိုက်!
ko_myauk | scene3 | in | slowly lowers his sunglasses with one finger, talks with a flat deadpan face, sighs | အန်တီ... ကြည့်နေတာ သုံးယောက်ပဲ ရှိတယ်။ တစ်ယောက်က အန်တီ့အမေ။
maung_bae | scene4 | out | nervously raises both phones and laughs awkwardly while talking, glasses slide down his beak | ကျန်တဲ့ နှစ်ယောက်က ကျွန်တော်ပါ... ဖုန်းနှစ်လုံးနဲ့။
ma_kyaung | scene5 | pan | struts from left to right showing her phone, laughs and winks, flicks her tail | ငါ့ Live မှာတော့ ငါးထောင် ရှိတယ်နော်။
ma_ma_kywe | scene6 | shake | screams in shock, jaw drops, hair flies up, stumbles backwards | ဘာ!!! ဘယ်လိုဖြစ်တာလဲ!
"""

def _load_default(name, fallback):
    p = os.path.join(ROOT, name)
    if os.path.exists(p):
        return open(p, encoding="utf-8").read()
    return fallback

# ----------------------------- parsing -----------------------------
def _rows(text, n):
    rows = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        parts = [p.strip() for p in s.split("|", n - 1)]
        if len(parts) < n:
            raise ValueError(f"This line needs {n} parts separated by | :\n{s}")
        rows.append(parts)
    return rows

def parse_characters(text):
    return {r[0].lower(): {"name": r[1], "voice": r[2], "pitch": r[3], "rate": r[4], "look": r[5]} for r in _rows(text, 6)}

def parse_scenes(text):
    return {r[0].lower(): r[1] for r in _rows(text, 2)}

def parse_script(text, chars):
    lines = []
    for i, r in enumerate(_rows(text, 5), 1):
        who = r[0].lower()
        if who not in chars:
            raise ValueError(f"Line {i}: unknown character '{r[0]}'. Add it in the Characters tab.")
        cam = r[2].lower() if r[2].lower() in ("in", "out", "pan", "shake") else "in"
        lines.append({"who": who, "scene": r[1].lower(), "camera": cam, "motion": r[3], "text": r[4]})
    if not lines:
        raise ValueError("The script is empty.")
    return lines

def scene_prompt(desc, chars):
    used, text = [], desc
    for key, c in chars.items():
        pat = re.compile(r"\b" + re.escape(key) + r"\b", re.I)
        if pat.search(text) or c["name"].lower() in text.lower():
            used.append(c)
            text = pat.sub(c["name"], text)
    looks = " ".join(f"{c['name']} is {c['look']}." for c in used)
    return f"{STYLE}. {text}. {looks} {IMAGE_RULES}"

# ----------------------------- small helpers -----------------------------
def _sha(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode("utf-8"))
    return h.hexdigest()[:16]

def _fpath(f):
    return getattr(f, "name", None) or (f.get("path") if isinstance(f, dict) else f)

def _stem(p):
    return os.path.splitext(os.path.basename(p))[0].lower().strip()

def _signed(v, unit):
    v = (v or "").strip() or f"+0{unit}"
    return v if v[0] in "+-" else "+" + v

FONT_URL = "https://github.com/notofonts/notofonts.github.io/raw/main/fonts/NotoSansMyanmar/hinted/ttf/NotoSansMyanmar-Bold.ttf"
_FONT = "unset"
def find_font():
    global _FONT
    if _FONT != "unset":
        return _FONT
    local = os.path.join(CACHE, "NotoSansMyanmar-Bold.ttf")
    cands = [os.path.join(ROOT, "fonts", "NotoSansMyanmar-Bold.ttf"), local]
    for pat in ("NotoSansMyanmar*Bold*.ttf", "NotoSansMyanmar*.ttf", "Padauk*Bold*.ttf", "Padauk*.ttf"):
        cands += glob.glob(f"/usr/share/fonts/**/{pat}", recursive=True)
    for f in cands:
        if os.path.exists(f) and os.path.getsize(f) > 10000:
            _FONT = f
            return f
    try:
        import urllib.request
        urllib.request.urlretrieve(FONT_URL, local)
        if os.path.getsize(local) > 10000:
            _FONT = local
            return local
    except Exception:
        pass
    _FONT = None
    return None

# ----------------------------- audio -----------------------------
def to_wav(src, dst):
    ffmpeg.input(src).output(dst, ac=1, ar=SR, acodec="pcm_s16le").overwrite_output().run(quiet=True)
    return dst

def read_wav(p):
    with wave.open(p) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("float32") / 32768
    return x

def write_wav(p, x):
    d = (np.clip(np.asarray(x), -1, 1) * 32767).astype("<i2")
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(d.tobytes())

def trim_silence(x, thr=0.01):
    idx = np.where(np.abs(x) > thr)[0]
    if len(idx) == 0:
        return x
    return x[max(0, idx[0] - int(0.05 * SR)): min(len(x), idx[-1] + int(0.12 * SR))]

def robot_voice(text, c, mp3):
    import asyncio, edge_tts
    async def go():
        await edge_tts.Communicate(text, c["voice"], rate=_signed(c["rate"], "%"), pitch=_signed(c["pitch"], "Hz")).save(mp3)
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(go())
    finally:
        loop.close()
    return mp3

def clean_caption(t):
    return re.sub(r"\[[^\]]*\]", "", t).replace("  ", " ").strip()

# ----------------------------- Hugging Face GPU apps -----------------------------
_clients = {}
def get_client(space):
    if space not in _clients:
        from gradio_client import Client
        try:
            _clients[space] = Client(space, hf_token=HF_TOKEN, verbose=False)
        except TypeError:
            _clients[space] = Client(space, token=HF_TOKEN, verbose=False)
    return _clients[space]

def _path(x):
    if isinstance(x, (list, tuple)):
        return _path(x[0]) if x else None
    if isinstance(x, dict):
        for k in ("video", "path", "name", "url"):
            if x.get(k):
                return _path(x[k])
        return None
    return x

def call_image(prompt, seed):
    r = get_client(IMG_SPACE).predict(prompt, int(seed), False, 768, 1344, 4, api_name="/infer")
    return _path(r)

def call_wan(image_path, motion, secs, seed):
    from gradio_client import handle_file
    r = get_client(WAN_SPACE).predict(
        input_image=handle_file(image_path),
        prompt=f"{motion}. 3D animated cartoon style, smooth expressive motion",
        steps=WAN_STEPS, negative_prompt=VIDEO_NEG, duration_seconds=float(secs),
        guidance_scale=1, guidance_scale_2=1, seed=int(seed), randomize_seed=False,
        api_name="/generate_video")
    return _path(r)

def est_wan_seconds(secs, w=480, h=832):
    frames = 1 + int(np.clip(int(round(secs * 16)), 8, 80))
    factor = frames * w * h / (81 * 832 * 624)
    return 10 + WAN_STEPS * 15 * factor ** 1.5

class QuotaHit(Exception):
    pass

def with_retry(fn, tries=3):
    last = None
    for t in range(tries):
        try:
            return fn()
        except Exception as e:
            msg = str(e)
            if "quota" in msg.lower() or "runs limit" in msg.lower():
                raise QuotaHit(msg)
            last = e
            if t < tries - 1:
                time.sleep(RETRY_WAIT)
    raise last

# ----------------------------- pictures & frames -----------------------------
def cover(img, w=W, h=H):
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    r = img.resize((max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))), Image.LANCZOS)
    x, y = (r.width - w) // 2, (r.height - h) // 2
    return r.crop((x, y, x + w, y + h))

def placeholder(text):
    im = Image.new("RGB", (768, 1344), (40, 40, 60))
    ImageDraw.Draw(im).text((40, 640), f"Missing picture: {text}", fill="white")
    return im

def zoom_frames(img, n, eff, seed=0):
    rnd = random.Random(seed)
    base = img.convert("RGB")
    s = max(W / base.width, H / base.height) * 1.2
    big = base.resize((int(base.width * s), int(base.height * s)), Image.LANCZOS)
    for k in range(n):
        t = k / max(n - 1, 1)
        dx = dy = 0
        if eff == "in": z = 1.0 + 0.12 * t
        elif eff == "out": z = 1.12 - 0.12 * t
        elif eff == "pan": z = 1.08; dx = (t - 0.5) * 0.10
        else:
            z = 1.0 + 0.18 * min(t * 3, 1); a = 0.02 * (1 - t) if t < 0.6 else 0
            dx, dy = rnd.uniform(-a, a), rnd.uniform(-a, a)
        cw, ch = big.width / 1.2 / z, big.height / 1.2 / z
        cx, cy = big.width / 2 + dx * big.width, big.height / 2 + dy * big.height
        yield big.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H), Image.BILINEAR)

def decode_clip(path, max_seconds=6.0):
    vs = [s for s in ffmpeg.probe(path)["streams"] if s["codec_type"] == "video"][0]
    w, h = int(vs["width"]), int(vs["height"])
    try:
        out, _ = (ffmpeg.input(path, t=max_seconds).filter("fps", fps=FPS)
                  .output("pipe:", format="rawvideo", pix_fmt="rgb24").run(capture_stdout=True, quiet=True))
        arr = np.frombuffer(out, np.uint8).reshape(-1, h, w, 3)
        return [Image.fromarray(a) for a in arr]
    except Exception:
        d = tempfile.mkdtemp(dir=CACHE)
        ffmpeg.input(path, t=max_seconds).filter("fps", fps=FPS).output(os.path.join(d, "f%05d.png")).overwrite_output().run(quiet=True)
        return [Image.open(f).convert("RGB") for f in sorted(glob.glob(os.path.join(d, "f*.png")))]

def clip_frames(path, n):
    src = decode_clip(path, max_seconds=n / FPS + 0.2)
    if not src:
        raise ValueError("empty clip")
    last_k, last = None, None
    for k in range(n):
        j = min(k, len(src) - 1)
        if j != last_k:
            last_k, last = j, cover(src[j])
        yield last

def caption_layer(text, font_path, size=64):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not font_path or not text:
        return layer
    try:
        font = ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.RAQM)
    except Exception:
        font = ImageFont.truetype(font_path, size)
    d = ImageDraw.Draw(layer)
    lines, cur = [], ""
    for wd in text.split(" "):
        test = (cur + " " + wd).strip()
        if d.textlength(test, font=font) <= W * 0.86 or not cur:
            cur = test
        else:
            lines.append(cur); cur = wd
    if cur:
        lines.append(cur)
    lh = int(size * 1.7)
    y = int(H * 0.70) - lh * len(lines) // 2
    for ln in lines:
        tw = d.textlength(ln, font=font)
        d.text(((W - tw) / 2, y), ln, font=font, fill="white", stroke_width=6, stroke_fill="black")
        y += lh
    return layer

_ENC = None
def video_encoder():
    global _ENC
    if _ENC:
        return _ENC
    for enc in ("libx264", "libopenh264", "mpeg4"):
        try:
            t = os.path.join(CACHE, "enc_test.mp4")
            p = (ffmpeg.input("pipe:", format="rawvideo", pix_fmt="rgb24", s="64x64", framerate=FPS)
                 .output(t, vcodec=enc, pix_fmt="yuv420p").overwrite_output().run_async(pipe_stdin=True, quiet=True))
            p.stdin.write(np.zeros((3, 64, 64, 3), np.uint8).tobytes()); p.stdin.close(); p.wait()
            if p.returncode == 0 and os.path.getsize(t) > 0:
                _ENC = enc
                return enc
        except Exception:
            pass
    _ENC = "mpeg4"
    return _ENC

def _ts(x):
    h, m = int(x // 3600), int(x % 3600 // 60); s = x % 60
    return f"{h:02d}:{m:02d}:{int(s):02d},{int((s % 1) * 1000):03d}"

# ----------------------------- the whole pipeline -----------------------------
def make_short(chars_text, scenes_text, script_text, pictures, voices, animate, captions, seed):
    log = []
    def say(m):
        log.append(m)
        return "\n".join(log)
    gallery = []
    try:
        chars = parse_characters(chars_text)
        scenes = parse_scenes(scenes_text)
        lines = parse_script(script_text, chars)
    except Exception as e:
        yield say(f"❌ {e}"), None, None, gallery
        return
    seed = int(seed or 1)
    job = os.path.join(OUT, time.strftime("short_%Y%m%d_%H%M%S"))
    os.makedirs(job, exist_ok=True)
    yield say(f"🎬 {len(lines)} lines, {len({l['scene'] for l in lines})} scenes."), None, None, gallery
    if not HF_TOKEN and animate:
        yield say("⚠️ No HF_TOKEN secret found. GPU calls will use the tiny anonymous quota."), None, None, gallery

    # 1) voices (no GPU)
    up_voice = {}
    for f in voices or []:
        p = _fpath(f); m = re.search(r"line\s*0*(\d+)", _stem(p))
        if m:
            up_voice[int(m.group(1))] = p
    audio = []
    for i, ln in enumerate(lines, 1):
        wav = os.path.join(job, f"line{i:02d}.wav")
        try:
            if i in up_voice:
                to_wav(up_voice[i], wav); src = "your recording"
            else:
                mp3 = os.path.join(job, f"line{i:02d}_robot.mp3")
                robot_voice(clean_caption(ln["text"]), chars[ln["who"]], mp3)
                to_wav(mp3, wav); src = "robot voice"
            x = trim_silence(read_wav(wav))
        except Exception as e:
            x = np.zeros(int(2 * SR), "float32"); src = f"SILENT (voice failed: {str(e)[:120]})"
        audio.append(x)
        yield say(f"🎙️ Line {i} ({chars[ln['who']]['name']}): {len(x)/SR:.1f}s, {src}"), None, None, gallery

    # 2) pictures
    up_pic = {_stem(_fpath(f)): _fpath(f) for f in (pictures or [])}
    repo_pic = {_stem(p): p for p in glob.glob(os.path.join(ROOT, "scenes", "*")) if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))}
    pics, quota_hit, gpu_used = {}, False, 0.0
    for sid in dict.fromkeys(l["scene"] for l in lines):
        if sid in up_pic:
            pics[sid] = up_pic[sid]; how = "uploaded"
        elif sid in repo_pic:
            pics[sid] = repo_pic[sid]; how = "from the scenes folder"
        else:
            desc = scenes.get(sid)
            cached = os.path.join(CACHE, f"img_{_sha(desc, seed)}.png")
            if desc is None:
                pics[sid] = None; how = "❌ not in the Scenes tab, using a placeholder"
            elif os.path.exists(cached):
                pics[sid] = cached; how = "drawn earlier (cache)"
            elif quota_hit:
                pics[sid] = None; how = "⏳ skipped, daily GPU time used up"
            else:
                yield say(f"🖼️ Drawing {sid} (about {IMG_GPU_SECONDS} GPU seconds)…"), None, None, gallery
                try:
                    r = with_retry(lambda: call_image(scene_prompt(desc, chars), seed))
                    Image.open(r).convert("RGB").save(cached)
                    pics[sid] = cached; how = "drawn now"; gpu_used += IMG_GPU_SECONDS
                except QuotaHit:
                    quota_hit = True; pics[sid] = None; how = "⏳ daily GPU time used up, placeholder for now"
                except Exception as e:
                    pics[sid] = None; how = f"❌ drawing failed ({str(e)[:120]})"
        if pics[sid] is None:
            ph = os.path.join(job, f"{sid}_placeholder.png"); placeholder(sid).save(ph); pics[sid] = ph
        gallery.append((pics[sid], sid))
        yield say(f"🖼️ {sid}: {how}"), None, None, gallery

    # 3) moving 3D clips
    clips = [None] * len(lines)
    secs = [float(np.clip(round(len(a) / SR + 0.3, 1), 1.0, 5.0)) for a in audio]
    if animate:
        need = 0.0
        for i, ln in enumerate(lines):
            key = _sha(open(pics[ln["scene"]], "rb").read(), ln["motion"], secs[i], seed + i)
            if not os.path.exists(os.path.join(CACHE, f"wan_{key}.mp4")):
                need += est_wan_seconds(secs[i])
        yield say(f"⚡ Moving clips need about {need:.0f} GPU seconds (free accounts get about {DAILY_GPU_SECONDS} a day, pictures used {gpu_used:.0f})."), None, None, gallery
        for i, ln in enumerate(lines):
            key = _sha(open(pics[ln["scene"]], "rb").read(), ln["motion"], secs[i], seed + i)
            cached = os.path.join(CACHE, f"wan_{key}.mp4")
            if os.path.exists(cached):
                clips[i] = cached
                yield say(f"🎞️ Line {i+1}: moving clip from cache"), None, None, gallery
                continue
            if quota_hit:
                yield say(f"⏳ Line {i+1}: daily GPU time used up, camera-move instead"), None, None, gallery
                continue
            yield say(f"🎞️ Line {i+1}: animating {secs[i]:.1f}s with Wan 2.2…"), None, None, gallery
            try:
                r = with_retry(lambda: call_wan(pics[ln["scene"]], ln["motion"], secs[i], seed + i))
                with open(r, "rb") as fi, open(cached, "wb") as fo:
                    fo.write(fi.read())
                clips[i] = cached
                yield say(f"✅ Line {i+1}: moving clip ready"), None, None, gallery
            except QuotaHit:
                quota_hit = True
                yield say(f"⏳ Line {i+1}: daily GPU time used up. Finished clips are saved; press Make Short again after it resets."), None, None, gallery
            except Exception as e:
                yield say(f"⚠️ Line {i+1}: Wan failed ({str(e)[:150]}), camera-move instead"), None, None, gallery

    # 4) build the video
    font = find_font() if captions else None
    if captions and not (font and features.check("raqm")):
        yield say("⚠️ Burmese captions can't be drawn here; use the .srt file in CapCut."), None, None, gallery
        font = None
    yield say("🧩 Building the Short…"), None, None, gallery
    gap, tail = 0.3, 0.8
    parts, durs = [], []
    for i, a in enumerate(audio):
        extra = gap + (tail if i == len(audio) - 1 else 0)
        parts.append(np.concatenate([a, np.zeros(int(extra * SR), "float32")]))
        durs.append(len(parts[-1]) / SR)
    wav_all = os.path.join(job, "audio.wav")
    write_wav(wav_all, np.concatenate(parts))
    silent = os.path.join(job, "video_noaudio.mp4")
    proc = (ffmpeg.input("pipe:", format="rawvideo", pix_fmt="rgb24", s=f"{W}x{H}", framerate=FPS)
            .output(silent, vcodec=video_encoder(), pix_fmt="yuv420p", video_bitrate="6M").overwrite_output()
            .run_async(pipe_stdin=True, quiet=True))
    srt, t0, img_cache = [], 0.0, {}
    for i, (ln, dur) in enumerate(zip(lines, durs)):
        n = max(1, int(round(dur * FPS)))
        cap = caption_layer(clean_caption(ln["text"]), font)
        frames = None
        if clips[i]:
            try:
                frames = clip_frames(clips[i], n)
            except Exception as e:
                say(f"⚠️ Line {i+1}: couldn't read the clip ({e}), camera-move instead")
        if frames is None:
            p = pics[ln["scene"]]
            img_cache.setdefault(p, Image.open(p))
            frames = zoom_frames(img_cache[p], n, ln["camera"], seed=i)
        for f in frames:
            f = f.convert("RGBA"); f.alpha_composite(cap)
            proc.stdin.write(np.asarray(f.convert("RGB")).tobytes())
        srt.append(f"{i+1}\n{_ts(t0)} --> {_ts(t0 + dur - gap)}\n{clean_caption(ln['text'])}\n")
        t0 += dur
    proc.stdin.close(); proc.wait()
    srt_path = os.path.join(job, "captions.srt")
    open(srt_path, "w", encoding="utf-8").write("\n".join(srt))
    final = os.path.join(job, "short.mp4")
    v, a = ffmpeg.input(silent), ffmpeg.input(wav_all)
    ffmpeg.output(v.video, a.audio, final, vcodec="copy", acodec="aac", audio_bitrate="192k").overwrite_output().run(quiet=True)
    moving = sum(1 for c in clips if c)
    yield say(f"🎉 Done: {t0:.1f}s Short, {moving}/{len(lines)} lines with moving 3D."), final, srt_path, gallery

# ----------------------------- website -----------------------------
HELP = """### How it works
1. **Characters**: your cast. Their *look* is added to every picture they appear in, so they stay the same.
2. **Scenes**: one line per picture (`id | what it shows`). Upload your own pictures named like the id (`scene1.png`), put them in the Space's `scenes/` folder, or let the studio draw them.
3. **Script**: one line per spoken line: `character | scene | camera | movement | Burmese line`.
4. Press **Make Short**. Voices → pictures → moving clips → captions → vertical MP4.

### Free GPU time
- Your free Hugging Face account gets about **5 GPU minutes a day**.
- A moving clip of 3–5 s uses about **35–50 s**; a new picture about **70 s**.
- If time runs out, those lines use a camera move instead. Finished clips are **saved**, so press Make Short again tomorrow with the **same seed** to finish only what's left.
- Tip: reuse scene pictures and keep lines short.

### Your own voices
Upload recordings named `line1`, `line2`, … (any audio). Lines without a recording use the robot Burmese voice.
"""

def build_ui():
    import gradio as gr
    with gr.Blocks(title="AI Shorts Studio") as demo:
        gr.Markdown("# 🎬 AI Shorts Studio\nPaste your script and press **Make Short**. Free: uses your Hugging Face daily GPU time.")
        with gr.Tab("🎬 Studio"):
            script = gr.Textbox(label="Script: character | scene | camera | movement | Burmese line",
                                value=_load_default("script.txt", DEFAULT_SCRIPT), lines=12)
            with gr.Row():
                pics = gr.File(label="Scene pictures (optional), named like scene1.png", file_count="multiple", file_types=["image"])
                voices = gr.File(label="Your own voice per line (optional), named line1, line2…", file_count="multiple", file_types=["audio"])
            with gr.Row():
                animate = gr.Checkbox(value=True, label="Moving 3D (Wan 2.2, uses GPU time)")
                captions = gr.Checkbox(value=True, label="Burmese captions")
                seed = gr.Number(value=1, precision=0, label="Seed (change for different takes)")
            go = gr.Button("🎬 Make Short", variant="primary")
            video = gr.Video(label="Your Short")
            srt = gr.File(label="Captions (.srt)")
            log = gr.Textbox(label="Progress", lines=14)
            gallery = gr.Gallery(label="Scene pictures", columns=3, height=380)
        with gr.Tab("🖼️ Scenes"):
            scenes = gr.Textbox(label="Scenes: id | what the picture shows",
                                value=_load_default("scenes.txt", DEFAULT_SCENES), lines=12)
        with gr.Tab("🎭 Characters"):
            chars = gr.Textbox(label="Characters: key | name | robot voice | pitch | rate | look",
                               value=_load_default("characters.txt", DEFAULT_CHARACTERS), lines=12)
            gr.Markdown("Changes here last until the Space restarts. To keep them, edit `characters.txt` in the Space's Files.")
        with gr.Tab("❓ Help"):
            gr.Markdown(HELP)
        go.click(make_short, [chars, scenes, script, pics, voices, animate, captions, seed], [log, video, srt, gallery])
    return demo

if __name__ == "__main__":
    build_ui().queue(default_concurrency_limit=1).launch(allowed_paths=[OUT, ROOT])
