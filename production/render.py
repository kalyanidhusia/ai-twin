#!/usr/bin/env python3
"""Private, audio-first avatar production. Python 3.9+, FFmpeg/ffprobe."""
import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

FPS = 25
RATE = 48000
SPF = RATE // FPS
LIMIT = 30 * FPS
OVERLAP = 2 * FPS
PIN = "50aa0a94184315407a991ae804d9b58d6d311ba8"
ROOT = Path(__file__).resolve().parents[1]


def run(cmd, **kw):
    return subprocess.run([str(x) for x in cmd], check=True, **kw)


def output(cmd, **kw):
    return run(cmd, stdout=subprocess.PIPE, text=True, **kw).stdout.strip()


def ff(*args):
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n", *args])


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, data):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def private(path):
    p = Path(path).expanduser().resolve()
    if p == ROOT or ROOT in p.parents:
        raise ValueError("Use a private run directory OUTSIDE the repository")
    return p


def plan(total, limit=LIMIT, overlap=OVERLAP):
    if total < 1 or not 0 <= overlap < limit:
        raise ValueError("Invalid frame count or overlap")
    n = max(1, math.ceil((total - overlap) / (limit - overlap)))
    # Balance lengths, rather than creating a tiny last segment.
    length, extra = divmod(total + (n - 1) * overlap, n)
    clips, start = [], 0
    for i in range(n):
        frames = length + (i < extra)
        end = start + frames
        a = overlap // 2 if i else 0
        b = overlap - overlap // 2 if i < n - 1 else 0
        clips.append(dict(id=f"clip_{i+1:02d}", start=start, end=end,
                          frames=frames, trim_in=a, trim_out=frames-b))
        start = end - overlap
    assert clips[-1]["end"] == total
    assert sum(c["trim_out"]-c["trim_in"] for c in clips) == total
    assert all(c["frames"] <= limit for c in clips)
    return clips


def probe(path, count=False):
    args = ["ffprobe", "-v", "error"]
    if count:
        args += ["-count_frames"]
    return json.loads(output([*args, "-show_streams", "-show_format",
                              "-of", "json", path]))


def pcm(path, data):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(data)


def prepare(args):
    dest = private(args.run)
    portrait = Path(args.portrait).expanduser().resolve(strict=True)
    audio = Path(args.audio).expanduser().resolve(strict=True)
    if portrait.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        raise ValueError("Use a PNG or JPEG portrait")
    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    for name in ("audio", "renders", "inputs", "qc"):
        (dest/name).mkdir()
    img = dest / ("portrait" + portrait.suffix.lower())
    shutil.copy2(portrait, img)
    normalized = dest/"audio"/"normalized.wav"
    # One gain treatment for the entire recording, never per clip.
    ff("-i", audio, "-vn", "-ac", "1", "-ar", str(RATE),
       "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "pcm_s16le", normalized)
    with wave.open(str(normalized), "rb") as f:
        samples = f.getnframes()
        raw = f.readframes(samples)
    total = math.ceil(samples / SPF)
    raw += b"\x00" * (2 * (total*SPF-samples))
    master = dest/"audio"/"master.wav"
    pcm(master, raw)
    clips = plan(total)
    for c in clips:
        p = dest/"audio"/(c["id"]+".wav")
        pcm(p, raw[2*c["start"]*SPF:2*c["end"]*SPF])
        c["audio_sha256"] = digest(p)
    manifest = dict(fps=FPS, sample_rate=RATE, total_frames=total,
                    duration_seconds=total/FPS, overlap_frames=OVERLAP,
                    portrait=img.name, portrait_sha256=digest(img),
                    input_audio_sha256=digest(audio), master_sha256=digest(master),
                    prompt_sha256=digest(ROOT/"production/pxenrich/prompt.txt"),
                    pipeline_commit=output(["git","-C",ROOT,"rev-parse","HEAD"]),
                    clips=clips)
    write_json(dest/"manifest.json", manifest)
    print(f"{len(clips)} segments; {total/FPS:.2f}s; manifest: {dest/'manifest.json'}")


def load(dest):
    m = json.loads((dest/"manifest.json").read_text())
    if digest(dest/m["portrait"]) != m["portrait_sha256"]:
        raise ValueError("Portrait changed after preparation")
    if digest(dest/"audio/master.wav") != m["master_sha256"]:
        raise ValueError("Master audio changed after preparation")
    if m["fps"] != FPS or m["sample_rate"] != RATE:
        raise ValueError("Unexpected manifest timebase")
    for c in m["clips"]:
        if digest(dest/"audio"/(c["id"]+".wav")) != c["audio_sha256"]:
            raise ValueError("Segment audio changed: "+c["id"])
    return m


def render(args):
    dest = private(args.run)
    m = load(dest)
    upstream = Path(args.upstream).expanduser().resolve(strict=True)
    if output(["git","-C",upstream,"rev-parse","HEAD"]) != PIN:
        raise ValueError("InfiniteTalk checkout differs from documented pin")
    if output(["git","-C",upstream,"status","--porcelain","--untracked-files=no"]):
        raise ValueError("InfiniteTalk tracked source is modified")
    if not 1 <= args.clip <= len(m["clips"]):
        raise ValueError("Invalid clip index")
    c = m["clips"][args.clip-1]
    stem = dest/"renders"/c["id"]
    target = stem.with_suffix(".mp4")
    if target.exists():
        raise FileExistsError(target)
    prompt = ROOT/"production/pxenrich/prompt.txt"
    if digest(prompt) != m["prompt_sha256"]:
        raise ValueError("Prompt changed after preparation")
    inp = dest/"inputs"/(c["id"]+".json")
    write_json(inp, dict(prompt=prompt.read_text().strip(),
                         cond_video=str(dest/m["portrait"]),
                         cond_audio={"person1":str(dest/"audio"/(c["id"]+".wav"))}))
    weights = upstream/"weights"
    ckpt = weights/"Wan2.1-I2V-14B-480P"
    wav2vec = weights/"chinese-wav2vec2-base"
    model = weights/"InfiniteTalk/single/infinitetalk.safetensors"
    if not ckpt.is_dir() or not wav2vec.is_dir() or not model.is_file():
        raise FileNotFoundError("Missing model weights; follow pinned upstream setup")
    cmd = [sys.executable, "generate_infinitetalk.py", "--ckpt_dir", ckpt,
           "--wav2vec_dir", wav2vec, "--infinitetalk_dir", model,
           "--input_json", inp, "--size", f"infinitetalk-{args.size}",
           "--sample_steps", "40", "--mode", "streaming", "--motion_frame", "9",
           "--base_seed", str(args.seed), "--max_frame_num", str(c["frames"]),
           "--save_file", stem]
    if args.low_vram:
        cmd += ["--num_persistent_param_in_dit", "0"]
    # No cloud APIs; capture the exact command and model identity for review.
    write_json(dest/"qc"/(c["id"]+"_render.json"),
               dict(upstream_commit=PIN, model_sha256=digest(model),
                    command=[str(x) for x in cmd], python=sys.version))
    run(cmd, cwd=upstream)
    if not target.is_file():
        raise FileNotFoundError("Backend did not produce expected video")
    print(target)


def assemble(args):
    dest = private(args.run)
    m = load(dest)
    final = dest/"candidate_1080p.mp4"
    if final.exists():
        raise FileExistsError(final)
    norm = dest/"normalized"
    norm.mkdir(exist_ok=False)
    files, records = [], []
    for c in m["clips"]:
        src = dest/"renders"/(c["id"]+".mp4")
        info = probe(src)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        # Normalize first, then trim frame indices: no crossfade or duplicated speech.
        out = norm/(c["id"]+".mp4")
        filt = (f"fps={FPS},trim=start_frame={c['trim_in']}:end_frame={c['trim_out']},"
                "setpts=PTS-STARTPTS,"
                "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1")
        ff("-i", src, "-map", "0:v:0", "-an", "-vf", filt,
           "-c:v", "libx264", "-crf", "17", "-preset", "slow",
           "-pix_fmt", "yuv420p", out)
        stream = next(s for s in probe(out, True)["streams"] if s["codec_type"]=="video")
        expected = c["trim_out"]-c["trim_in"]
        if int(stream["nb_read_frames"]) != expected:
            raise ValueError(f"{c['id']}: insufficient/incorrect frames; rerender, do not stretch")
        files.append(out)
        records.append(dict(clip=c["id"], sha256=digest(src),
                            native_width=v["width"], native_height=v["height"],
                            kept_frames=expected))
    listing = norm/"concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in files))
    ff("-f", "concat", "-safe", "1", "-i", listing, "-i", dest/"audio/master.wav",
       "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
       "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final)
    info = probe(final, True)
    video = next(s for s in info["streams"] if s["codec_type"]=="video")
    if int(video["nb_read_frames"]) != m["total_frames"]:
        raise ValueError("Final frame count mismatch")
    audio = next(s for s in info["streams"] if s["codec_type"]=="audio")
    if abs(float(audio["duration"])-m["duration_seconds"]) > 0.10:
        raise ValueError("Final audio duration mismatch")
    write_json(dest/"qc"/"assembly.json", dict(clips=records, output_sha256=digest(final),
                                              ffprobe=info, human_approval="pending"))
    # Contact sheet is deliberately private, like all inputs and renders.
    rows = max(1, math.ceil(math.ceil(m["duration_seconds"]/5)/5))
    ff("-i", final, "-vf", f"fps=1/5,scale=240:-2,tile=5x{rows}",
       "-frames:v", "1", dest/"qc"/"contact_sheet.jpg")
    print("Candidate only; review identity, lip sync and all scientific claims:", final)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("prepare")
    a.add_argument("--run", required=True)
    a.add_argument("--portrait", required=True)
    a.add_argument("--audio", required=True)
    a.set_defaults(func=prepare)
    a = sub.add_parser("render")
    a.add_argument("--run", required=True)
    a.add_argument("--upstream", required=True)
    a.add_argument("--clip", required=True, type=int)
    a.add_argument("--size", choices=["480","720"], default="480")
    a.add_argument("--seed", type=int, default=42)
    a.add_argument("--low-vram", action="store_true")
    a.set_defaults(func=render)
    a = sub.add_parser("assemble")
    a.add_argument("--run", required=True)
    a.set_defaults(func=assemble)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
