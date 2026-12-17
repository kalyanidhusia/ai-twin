# Private video production: pxEnrich AIagent

This branch extends the original AI-Twin workflow without replacing the working Chatterbox, MuseTalk or LivePortrait environments. The production workflow is audio-first; the actual narration duration determines the segments. No commercial API, GPU rental or upload is invoked by this code.

**Status:** engineering implementation and timeline tests supplied; actual portrait animation, GPU inference, and publication-quality assessment remain unverified until a pilot is rendered. Do not confuse 1080p delivery with native 1080p model generation.

## 1. Inputs and local preparation (Mac or Linux)

Keep portrait, voice and outputs in a restricted directory outside this public repo. The portrait must be yours or used with explicit consent. Reuse your working voice environment to generate narration from [narration.txt](pxenrich/narration.txt), or record the approved narration yourself. A natural recording is the best reference for scientific pronunciation. Do not use the historical passthrough watermark fallback in the old notebook: preserve the voice watermark or use real narration. Listen to every line before rendering. Say P-X Enrich, E-R, HER two, S-D-R-F, pride, massive.

First render only a 10–15 second recording of the opening. A pilot and final production must use different run directories. Requires Python 3.9+, FFmpeg and ffprobe; no new Python packages for preparation and assembly.

```bash
python -m unittest discover -s production -p 'test_*.py' -v
python production/render.py prepare \
  --run ../ai-twin-private/pxenrich-pilot-01 \
  --portrait /absolute/path/to/portrait.png \
  --audio /absolute/path/to/pilot.wav
```

The run folder must not exist. It contains a master PCM WAV, exact frame-indexed segments (max 30 seconds, 2 seconds overlap), a manifest and the original portrait. All segments are derived from the SAME narration with overlap audio duplicated only for inference; assembly discards the duplicate frames. No speech generation, stretching, or crossfade during assembly.

### Generate the pilot narration locally

Use the existing ai-twin-voice environment. The reference voice recording is not the narration itself. Save files outside Git.

```bash
conda activate ai-twin-voice
python production/narrate.py \
  --reference ../ai-twin-private/ref_en.wav \
  --output ../ai-twin-private/pxenrich_pilot.wav
```

Default text is [pilot.txt](pxenrich/pilot.txt). Use `--script production/pxenrich/narration.txt` with a new output filename for the full script after the pilot is approved. The CLI reuses the existing multilingual model, refuses the historical watermark bypass, and saves a private take record. Listen to every generated line: the code does not verify speech transcription or guarantee voice fidelity.

## 2. GPU inference (candidate: InfiniteTalk)

Use an authorized NVIDIA CUDA Linux machine (e.g. institutional GPU/NRP only if approved for personal biometric data). This is not a verified Apple Silicon backend. Prefer a high-memory GPU and start at 480p. There is no claim that a particular GPU or free quota will suffice.

External model repo: https://github.com/MeiGen-AI/InfiniteTalk
Pinned code: 50aa0a94184315407a991ae804d9b58d6d311ba8
Setup and model download instructions: https://github.com/MeiGen-AI/InfiniteTalk/blob/50aa0a94184315407a991ae804d9b58d6d311ba8/README.md

```bash
# On authorized GPU host, separately from ai-twin (not inside the public repo).
git clone https://github.com/MeiGen-AI/InfiniteTalk.git
cd InfiniteTalk
git checkout --detach 50aa0a94184315407a991ae804d9b58d6d311ba8
# Follow pinned upstream installation and model download instructions.
# Use a separate conda environment; do not modify ai-twin-voice or ai-twin-avatar.
```

Record environment and model weight revisions/checksums in private run records. The wrapper checks the code pin and hashes the single-person conditioning weights, but does not lock every upstream dependency or base-model shard. Review upstream and weights licenses before public release.

After transferring the private run folder securely, activate the upstream CUDA environment and run from the ai-twin checkout:

```bash
python production/render.py render \
  --run /private/path/pxenrich-pilot-01 \
  --upstream /absolute/path/InfiniteTalk \
  --clip 1 --size 480
```

The wrapper uses the documented single-GPU streaming interface, the original portrait every time, fixed seed, 40 sampling steps and original segment audio. Use --low-vram only if required; --size 720 after approving a pilot. No automatic full production: run each segment individually. For a retry preserve failed outputs and use a fresh run folder (do not overwrite research records). Model inference may yield too few frames or identity drift; assembly fails on insufficient kept frames. Inspect lips and identity, not just whether it produced a file.

**Alternative:** the existing real-footage + MuseTalk route remains available. Or record yourself reading the approved narration. External renderers can be used by placing matching-timebase videos in the run's renders/ folder with clip_01.mp4 etc. No cloud uploads are made by this workflow.

## 3. Assemble and review

```bash
python production/render.py assemble --run /private/path/pxenrich-pilot-01
```

The result is candidate_1080p.mp4 (H.264, 1920x1080, 25 fps, AAC 48 kHz). The original audio timeline is used once. A frame-count check and audio-duration check run before the candidate is accepted for visual review. Native model output may be 480p or 720p; scaling is not restoration. The private qc/ folder contains render provenance and assembly checks, including native dimensions. Contact sheets are private too.

Once the pilot passes, use the full approved narration in a new run directory and repeat. Plan segment count from manifest.json; no assumed 114-second duration. Use [storyboard.md](pxenrich/storyboard.md) for an editorial pass in a video editor: real product captures, animated diagrams, accurately timed captions, and cutaways over visible joins. Export a high-quality distribution MP4 and keep the original render files. The assembly script does not automate that editorial pass or invent UI results.

## 4. Release checklist

- Compare identity and natural movement to original portrait; check lips on technical terms and silence; watch entire clip at normal speed.
- Verify no duplicated or missing narration; independently review sync at each cut.
- Compare the same audio/reference against the MuseTalk baseline if useful; record judgments, native resolution, hardware, elapsed time and failures. Do not claim a winner before reviewing output.
- Confirm research claims, actual product screens, student/collaborator attribution, funding/disclaimer and permission to use institutional marks.
- Add a visible disclosure of AI-generated presenter/voice as applicable. Publish only an approved edit, not private biometric assets or failed renders.

The original project currently has no repository LICENSE; this branch does not assign a license on the author's behalf. Existing tools retain their upstream licenses. InfiniteTalk is described in Yang et al., arXiv:2508.14033; upstream states Apache-2.0 for its models. Check the base model and audio encoder separately.
