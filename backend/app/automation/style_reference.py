"""Measure short windows across an uploaded video without retaining the source."""
from array import array
import math
import re
from statistics import median
import sys
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from PIL import Image, ImageChops, ImageStat


def analyze_reference(stream, name):
    with TemporaryDirectory(prefix="studio-reference-") as temp:
        source = Path(temp) / "reference"
        with source.open("wb") as output:
            shutil.copyfileobj(stream, output, 1024 * 1024)
        return measure(source, name)


def measure(source, name):
    with source.open("rb") as stream:
        header = stream.read(16)
    if header[4:8] == b"ftyp":
        demux = "mov"
    elif header.startswith(bytes.fromhex("1a45dfa3")):
        demux = "matroska"
    else:
        raise ValueError("Choose an MP4, MOV or WebM video.")
    base = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", "-max_alloc", "134217728",
            "-protocol_whitelist", "file", "-threads", "1", "-filter_threads", "1", "-f", demux]
    info = subprocess.run([*base, "-i", str(source)], capture_output=True, timeout=8).stderr.decode(errors="replace")
    duration_match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    video_match = re.search(r"Stream #\d+:\d+[^\n]*?Video:[^\n]*?\b([1-9]\d{1,4})x([1-9]\d{1,4})\b([^\n]*)", info)
    if not duration_match or not video_match:
        raise ValueError("This video has no readable duration or picture stream.")
    hours, minutes, seconds = duration_match.groups()
    duration = int(hours)*3600 + int(minutes)*60 + float(seconds)
    width, height = map(int, video_match.groups()[:2])
    if not 0 < duration <= 1800 or width * height > 4096 * 2304:
        raise ValueError("Choose a reference up to 30 minutes and 4K.")
    fps = re.search(r"([\d.]+) fps", video_match[3])
    # Full cadence for Shorts; bounded windows for longer inputs.
    continuous = duration <= 90
    spans = [(0, duration)] if continuous else [(max(0, duration - 2) * i / 5, 2) for i in range(6)]
    samples, changes, cuts = [], [], []
    size = 64 * 64 * 3
    for start, length in spans:
        command = [*base, "-v", "error", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{length:.3f}",
                   "-map", "0:v:0", "-an", "-sn", "-vf", "fps=4,scale=64:64", "-threads", "1",
                   "-frames:v", str(min(360, max(1, math.ceil(length * 4)))), "-pix_fmt", "rgb24",
                   "-f", "rawvideo", "pipe:1"]
        raw = subprocess.run(command, capture_output=True, timeout=35 if continuous else 8).stdout
        window = [Image.frombytes("RGB", (64, 64), raw[n:n+size]) for n in range(0, len(raw)-size+1, size)]
        for index, (a, b) in enumerate(zip(window, window[1:]), 1):
            score = sum(ImageStat.Stat(ImageChops.difference(a,b)).mean)/(3*255)
            timestamp = start + index / 4
            changes.append((timestamp, score))
            if score >= .17 and (not cuts or timestamp - cuts[-1] >= .5):
                cuts.append(timestamp)
        samples.extend(window)
    if not samples:
        raise ValueError("No frames could be decoded from this reference.")
    strip = Image.new("RGB", (64, 64*len(samples)))
    for i, frame in enumerate(samples):
        strip.paste(frame, (0,64*i))
    quant = strip.quantize(colors=5)
    palette = quant.getpalette()
    colors = ["#" + bytes(palette[3*i:3*i+3]).hex().upper() for count,i in sorted(quant.getcolors(), reverse=True)]
    luma = ImageStat.Stat(strip.convert("L"))
    motion = median([score for _,score in changes]) if changes else 0
    rate = f", {fps[1]} fps" if fps else ""
    guide = [f"# {name}", f"## Format\n{width} × {height}{rate}. Source duration {duration:.1f} seconds. "
             f"Compose for a {'vertical' if height>width else 'square' if height==width else 'horizontal'} frame.",
             f"## Color and light\nUse the sampled dominant palette: {', '.join(colors)}. "
             f"Average luminance {luma.mean[0]/255:.0%}; luminance standard deviation {luma.stddev[0]/255:.0%}."]
    guide.append("## Editing rhythm\n" + (
        "Candidate picture changes at " + ", ".join(f"{t:.2f}s" for t in cuts[:36]) + ". "
        if cuts else "No abrupt picture changes crossed the detection threshold in the sampled frames. ")
        + "A cue marks a large color change between quarter-second samples. Check the original for flashes, movement and actual edits.")
    if continuous and len(cuts) >= 2:
        interval = median(b-a for a,b in zip(cuts,cuts[1:]))
        guide.append(f"Start the animatic with {interval:.2f}s between major visual beats (median interior cue spacing). "
                     "Adjust the first reveal and final hold to the narration.")
    if changes:
        peak, score = max(changes,key=lambda item:item[1])
        guide.append(f"## Camera and framing\nTypical frame change {motion:.1%}. The largest change was {score:.1%} around "
                     f"{peak:.2f}s. Review that moment to choose a cut, camera move or character action. "
                     f"Use {'gentle repositioning' if motion < .08 else 'active reframing'} between reveals. "
                     "Block each shot with a readable silhouette and separate the foreground from its background.")
    # Choose a caption lane by measured texture, without inferring text or subjects.
    lanes = {"upper":(4,4,60,20), "middle":(4,24,60,40), "lower":(4,44,60,60)}
    contrast = {key:median(ImageStat.Stat(frame.crop(box).convert("L")).stddev[0] for frame in samples[::4])
                for key,box in lanes.items()}
    lane = min(contrast,key=contrast.get)
    guide.append(f"## Captions\nTry the {lane} third first: its median local luminance spread was "
                 f"{contrast[lane]/255:.0%}, the lowest of the three bands. Check subject clearance, "
                 "keep lines inside safe margins, and test the caption color against both bright and dark frames.")
    if "Audio:" in info:
        guide.append("## Audio dynamics\n" + audio_notes(base, source, min(duration,90)))
    else:
        guide.append("## Audio dynamics\nNo audio stream detected. Mark voice, music and pauses when writing the shot list.")
    guide.append("## Production checklist\n- Map the opening image, reveal and ending to narration beats.\n"
                 "- Storyboard a wide, medium or close framing for each beat; compare silhouettes at phone size.\n"
                 "- Assign a palette swatch to background, subject and accent. Check caption contrast in motion.\n"
                 "- Review candidate cuts and audio pauses in the source, then adjust holds and transitions.")
    coverage = "one continuous pass" if continuous else "six two-second windows"
    guide.append(f"## Sampling\nMeasured {len(samples)} frames at four samples per second in {coverage}. "
                 "Framing and captions are production suggestions. Identify characters, typography and dialogue during review.")
    return "\n\n".join(guide) + "\n"


def audio_notes(base, source, length):
    command = [*base,"-v","error","-i",str(source),"-t",f"{length:.3f}","-map","0:a:0","-vn","-sn",
               "-ac","1","-ar","8000","-f","s16le","pipe:1"]
    try:
        raw = subprocess.run(command,capture_output=True,timeout=10).stdout
    except subprocess.TimeoutExpired:
        return "Audio decoding exceeded the analysis budget. Mark pauses during review."
    pcm = array("h")
    pcm.frombytes(raw[:len(raw)//2*2])
    if sys.byteorder != "little":
        pcm.byteswap()
    levels = []
    for start in range(0,len(pcm),4000):
        block = pcm[start:start+4000]
        rms = math.sqrt(sum(sample*sample for sample in block)/len(block))/32768
        levels.append(20*math.log10(max(rms,1e-6)))
    if not levels:
        return "No PCM samples could be decoded. Mark pauses during review."
    ordered = sorted(levels)
    threshold = max(-55, min(-35, median(levels)-15))
    quiet = []
    start = None
    for index, level in enumerate([*levels, 1]):
        if level <= threshold and start is None:
            start = index
        elif level > threshold and start is not None:
            quiet.append(f"{start/2:.1f}–{min(length,index/2):.1f}s")
            start = None
    intervals = ", ".join(quiet[:12]) or "none"
    return (f"Measured {min(length,len(pcm)/8000):.1f}s of mono audio in half-second blocks. Median RMS "
            f"{median(levels):.1f} dBFS; 10th–90th percentile {ordered[int(.1*(len(levels)-1))]:.1f} to "
            f"{ordered[int(.9*(len(levels)-1))]:.1f} dBFS. Low-energy intervals (≤{threshold:.0f} dBFS): {intervals}. "
            "Audition these points for breath space or a reveal. Levels include all mixed audio.")


def reference_palette(markdown):
    """Read the editable palette directive emitted by this analyzer."""
    match = re.search(r"(?m)^Use the sampled dominant palette: ((?:#[0-9a-fA-F]{6}(?:, )?){1,6})\.", markdown)
    if not match:
        return None
    colors = re.findall(r"#[0-9a-fA-F]{6}",match[1])
    return (colors + [colors[-1]]*2)[:max(3,len(colors))]
