#!/usr/bin/env python3
"""Generate private English narration with the existing Chatterbox environment."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def private_output(value):
    p = Path(value).expanduser().resolve()
    if p == ROOT or ROOT in p.parents:
        raise ValueError("Narration must be saved outside the public repo")
    if p.suffix.lower() != ".wav":
        raise ValueError("Output must be a WAV")
    return p


def pronunciation(text):
    for pattern, replacement in [
        (r"\bpxEnrich\b", "P X Enrich"),
        (r"\bAIagent\b", "AI agent"),
        (r"\bER(?=-|\b)", "E R"),
        (r"\bHER2\b", "her two"),
        (r"\bSDRF\b", "S D R F"),
        (r"\bPRIDE\b", "pride"),
        (r"\bMassIVE\b", "massive"),
    ]:
        text = re.sub(pattern, replacement, text)
    return text


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", required=True)
    p.add_argument("--script", default=str(ROOT/"production/pxenrich/pilot.txt"))
    p.add_argument("--output", required=True)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    ref = Path(args.reference).expanduser().resolve(strict=True)
    source = Path(args.script).expanduser().resolve(strict=True)
    dest = private_output(args.output)
    sidecar = dest.with_suffix(".json")
    if dest.exists() or sidecar.exists():
        raise FileExistsError("Use a new output filename; never overwrite a take")
    text = source.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("Empty narration")
    import torch
    import torchaudio
    import perth
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    from importlib.metadata import version

    if getattr(perth, "PerthImplicitWatermarker", None) is None:
        raise RuntimeError("Perth unavailable; repair the voice environment (setuptools<81) before rendering. No bypass.")
    device = "cuda" if torch.cuda.is_available() else (
        "mps" if torch.backends.mps.is_available() else "cpu")
    torch.manual_seed(args.seed)
    old_load = torch.load
    if device != "cuda":
        def mapped_load(*a, **kw):
            kw.setdefault("map_location", torch.device(device))
            return old_load(*a, **kw)
        torch.load = mapped_load
    try:
        model = ChatterboxMultilingualTTS.from_pretrained(device=device)
    finally:
        torch.load = old_load
    # Small paragraphs prevent a long-form generation from being silently cut off.
    # A pilot is one take; long scripts use blocks <= ~45 words.
    spoken = pronunciation(text)
    sentences = re.split(r"(?<=[.!?])\s+", spoken)
    blocks, current = [], ""
    for s in sentences:
        if current and len((current+" "+s).split()) > 45:
            blocks.append(current)
            current = ""
        current = (current+" "+s).strip()
    if current:
        blocks.append(current)
    parts = []
    for i, block in enumerate(blocks):
        print(f"Generating block {i+1}/{len(blocks)}", flush=True)
        wav = model.generate(block, language_id="en",
                             audio_prompt_path=str(ref),
                             exaggeration=0.5, cfg_weight=0.4).detach().cpu()
        if wav.ndim == 1:
            wav = wav.unsqueeze(0)
        if wav.ndim != 2 or wav.shape[-1] == 0 or not torch.isfinite(wav).all():
            raise RuntimeError("Invalid generated waveform")
        if parts:
            parts.append(torch.zeros((wav.shape[0], round(model.sr*0.22)), dtype=wav.dtype))
        parts.append(wav)
    dest.parent.mkdir(parents=True, exist_ok=True)
    audio = torch.cat(parts, dim=-1)
    torchaudio.save(str(dest), audio, model.sr)
    record = dict(chatterbox=version("chatterbox-tts"), torch=torch.__version__,
                  python=sys.version, device=device, seed=args.seed, language="en",
                  exaggeration=0.5, cfg_weight=0.4, blocks=blocks,
                  reference_sha256=hashlib.sha256(ref.read_bytes()).hexdigest(),
                  script_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                  output_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
                  duration_seconds=audio.shape[-1]/model.sr,
                  human_audio_review="pending")
    with sidecar.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    print(dest)
    print(f"Duration: {record['duration_seconds']:.2f}s. Listen and confirm all words before rendering.")


if __name__ == "__main__":
    main()
