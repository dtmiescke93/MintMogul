# Runs on a free Kaggle GPU (T4). Pushed by midas/studio/gpu_kaggle.py with JOBS filled in; outputs land in
# /kaggle/working/<job id>.<png|mp4>. Open weights only, all licensed for commercial use:
#   FLUX.1-schnell (Apache-2.0)  ad pictures and backgrounds
#   Wan2.1-T2V-1.3B (Apache-2.0) short b-roll clips (fits a T4)
#   rembg / U2-Net (MIT / Apache-2.0) cuts the real product out of its photo, so the label stays exactly as it is
# Product shots are never redrawn by AI: the real photo is cut out and placed on an AI background, and product clips
# are a slow camera push on that composite (ffmpeg), so the product can't be changed or misrepresented.
import base64
import gc
import io
import json
import subprocess
import sys
import time

JOBS = []  # filled in by gpu_kaggle.py
OUT = "/kaggle/working"
T0 = time.time()
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers>=0.33", "transformers", "accelerate", "sentencepiece",
                "ftfy", "imageio-ffmpeg", "rembg", "onnxruntime"], check=False)

import torch  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

DT = torch.bfloat16
_pipes = {}
SIZES = {"9:16": (768, 1344), "1:1": (1024, 1024), "16:9": (1344, 768), "4:5": (896, 1120)}


def _free(keep=None):
    for k in list(_pipes):
        if k != keep:
            del _pipes[k]
    gc.collect()
    torch.cuda.empty_cache()


def flux():
    if "flux" not in _pipes:
        _free("flux")
        from diffusers import FluxPipeline
        p = FluxPipeline.from_pretrained("black-forest-labs/FLUX.1-schnell", torch_dtype=DT)
        p.enable_model_cpu_offload()
        _pipes["flux"] = p
    return _pipes["flux"]


def wan():
    if "wan" not in _pipes:
        _free("wan")
        from diffusers import AutoencoderKLWan, WanPipeline
        mid = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
        vae = AutoencoderKLWan.from_pretrained(mid, subfolder="vae", torch_dtype=torch.float32)
        p = WanPipeline.from_pretrained(mid, vae=vae, torch_dtype=DT)
        p.enable_model_cpu_offload()
        _pipes["wan"] = p
    return _pipes["wan"]


def picture(prompt, aspect, seed):
    w, h = SIZES.get(aspect, SIZES["1:1"])
    g = torch.Generator("cpu").manual_seed(seed)
    return flux()(prompt, width=w, height=h, num_inference_steps=4, guidance_scale=0.0, max_sequence_length=256,
                  generator=g).images[0]


def product_shot(j):
    """Real product photo, cut out, on an AI background with a soft shadow. Label untouched."""
    from rembg import remove
    prod = Image.open(io.BytesIO(base64.b64decode(j["product_b64"]))).convert("RGBA")
    cut = remove(prod)
    bg = picture(j["prompt"] + ", empty surface in the foreground, nothing on it, product photography backdrop, "
                 "soft studio light, no text, no logos", j.get("aspect", "1:1"), j.get("seed", 1)).convert("RGBA")
    box = cut.getbbox() or (0, 0, cut.width, cut.height)
    cut = cut.crop(box)
    scale = min(bg.width * 0.62 / cut.width, bg.height * 0.55 / cut.height)
    cut = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))), Image.LANCZOS)
    x, y = (bg.width - cut.width) // 2, int(bg.height * 0.86) - cut.height
    shadow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    sh = Image.new("RGBA", (cut.width, max(8, cut.height // 10)), (0, 0, 0, 110))
    shadow.paste(sh, (x, y + cut.height - sh.height // 2))
    bg = Image.alpha_composite(bg, shadow.filter(ImageFilter.GaussianBlur(18)))
    bg.alpha_composite(cut, (x, y))
    return bg.convert("RGB")


def push_clip(img_path, out, seconds, aspect):
    """Slow camera push-in on a still (keeps a real product exactly as it is)."""
    import imageio_ffmpeg
    w, h = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080), "4:5": (1080, 1350)}.get(aspect, (1080, 1920))
    n = int(seconds * 30)
    vf = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
          f"zoompan=z='min(zoom+0.0009,1.12)':d={n}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30")
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loop", "1", "-i", img_path, "-vf", vf, "-t", str(seconds),
                    "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True)


def broll(j, out):
    from diffusers.utils import export_to_video
    w, h = (480, 832) if j.get("aspect", "9:16") == "9:16" else (832, 480)
    frames = wan()(prompt=j["prompt"], negative_prompt="text, watermark, logo, blurry, distorted, low quality, people's faces",
                   height=h, width=w, num_frames=81, guidance_scale=5.0,
                   generator=torch.Generator("cpu").manual_seed(j.get("seed", 1))).frames[0]
    export_to_video(frames, out, fps=16)


report = []
for j in JOBS:
    t = time.time()
    try:
        jid, kind = j["id"], j["kind"]
        if kind == "image":
            picture(j["prompt"], j.get("aspect", "1:1"), j.get("seed", 1)).save(f"{OUT}/{jid}.png")
        elif kind in ("product_image", "product_clip"):
            img = product_shot(j)
            img.save(f"{OUT}/{jid}.png")
            if kind == "product_clip":
                push_clip(f"{OUT}/{jid}.png", f"{OUT}/{jid}.mp4", j.get("seconds", 5), j.get("aspect", "9:16"))
        elif kind == "clip":
            broll(j, f"{OUT}/{jid}.mp4")
        report.append({"id": jid, "ok": True, "seconds": round(time.time() - t, 1)})
    except Exception as e:  # one bad job never stops the batch
        report.append({"id": j.get("id"), "ok": False, "error": str(e)[:400]})
    print(json.dumps(report[-1]), flush=True)
json.dump({"jobs": report, "gpu_minutes": round((time.time() - T0) / 60, 1)}, open(f"{OUT}/report.json", "w"))
