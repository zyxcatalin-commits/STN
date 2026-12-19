#!/usr/bin/env python3
"""
AI Clipper — Generator automat de clipuri scurte (9:16) pentru TikTok / Reels / Shorts.

Flux:
  1. (Opțional) Descarcă un videoclip de pe YouTube dacă este instalat `yt-dlp`.
  2. Extrage pista audio și metadatele video cu `ffmpeg` / `ffprobe`.
  3. Analizează audio-ul cu Gemini AI pentru a găsi cele mai virale momente
     și a genera subtitrări sincronizate.
  4. Taie clipurile, le convertește în format vertical 9:16 (1080x1920),
     aplică mod `blur` sau `crop` și arde subtitrări în stil TikTok (.ass).
  5. Salvează un raport `clips_report.json` cu titluri, hook-uri și scoruri.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Utilitare subprocess / ffmpeg / ffprobe
# ---------------------------------------------------------------------------

def check_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(
            f"Programul `{name}` nu este instalat sau nu este în PATH. "
            f"Instalează FFmpeg înainte de a rula scriptul."
        )
    return path


def run_cmd(cmd: list[str], capture: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        text=True,
    )
    if result.returncode != 0:
        err = (result.stderr or "").strip()
        raise RuntimeError(f"Comanda a eșuat:\n  {' '.join(cmd)}\n\nEroare:\n{err}")
    return result


def get_video_info(video_path: Path) -> dict[str, Any]:
    """Returnează durata, lățimea, înălțimea și prezența pistei audio."""
    check_binary("ffprobe")
    cmd = [
        "ffprobe",
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = run_cmd(cmd)
    data = json.loads(proc.stdout)

    duration = float(data.get("format", {}).get("duration", 0.0))
    width, height = 0, 0
    has_audio = False

    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and width == 0:
            width = int(stream.get("width", 0))
            height = int(stream.get("height", 0))
        elif stream.get("codec_type") == "audio":
            has_audio = True

    if duration <= 0 or width <= 0 or height <= 0:
        raise RuntimeError(f"Nu am putut citi metadatele video din: {video_path}")

    return {
        "duration": duration,
        "width": width,
        "height": height,
        "has_audio": has_audio,
    }


def download_youtube_video(url: str, output_dir: Path) -> Path:
    """Descarcă un videoclip cu yt-dlp dacă este instalat."""
    if not shutil.which("yt-dlp"):
        raise RuntimeError(
            "Pentru descărcare din URL trebuie instalat `yt-dlp` "
            "(pip install yt-dlp)."
        )
    out_template = str(output_dir / "source_%(id)s.%(ext)s")
    cmd = [
        "yt-dlp",
        "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format", "mp4",
        "-o", out_template,
        url,
    ]
    print(f"[1/4] Descarc videoclipul din URL: {url}")
    run_cmd(cmd, capture=False)

    candidates = sorted(output_dir.glob("source_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise RuntimeError("Descărcarea a reușit, dar nu am găsit fișierul MP4 rezultat.")
    return candidates[0]


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """Extrage o pistă audio mono ușoară (MP3 64kbps, 16kHz) pentru analiza AI."""
    check_binary("ffmpeg")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-b:a", "64k",
        str(audio_path),
    ]
    run_cmd(cmd)


# ---------------------------------------------------------------------------
# Analiză AI cu Gemini
# ---------------------------------------------------------------------------

def build_prompt(duration: float, num_clips: int, min_dur: int, max_dur: int, language: str) -> str:
    return f"""
Ești un editor video profesionist specializat în clipuri virale pentru TikTok, Instagram Reels și YouTube Shorts.

Analizează pista audio (durată totală: {duration:.1f} secunde) și identifică cele mai bune {num_clips} segmente pentru clipuri scurte.

Reguli stricte:
- Fiecare clip trebuie să aibă între {min_dur} și {max_dur} secunde.
- `start_seconds` și `end_seconds` trebuie să fie între 0 și {duration:.1f}.
- Alege momente cu un hook puternic în primele 2–3 secunde (idee surprinzătoare, sfat practic, emoție, glumă, concluzie clară).
- Evită să tai propozițiile la jumătate.
- Scrie `title`, `hook`, `reason` și subtitrările `captions` în limba: {language}.
- Pentru `captions`, împarte vorbirea din acel clip în fraze scurte (3–6 cuvinte fiecare), cu timpi `start` și `end` relativi la ÎNCEPUTUL clipului (începând de la 0.0 până la durata clipului).

Răspunde STRICT în format JSON valid, fără markdown, respectând exact schema:
{{
  "clips": [
    {{
      "title": "Titlu scurt și atrăgător",
      "hook": "Text scurt de hook pentru descriere",
      "start_seconds": 12.0,
      "end_seconds": 42.5,
      "virality_score": 88,
      "reason": "De ce acest moment poate prinde bine pe FYP",
      "captions": [
        {{"start": 0.0, "end": 2.2, "text": "Prima frază din clip"}},
        {{"start": 2.2, "end": 4.8, "text": "A doua frază scurtă"}}
      ]
    }}
  ]
}}
""".strip()


def parse_json_response(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def analyze_with_gemini(
    audio_path: Path,
    duration: float,
    num_clips: int,
    min_dur: int,
    max_dur: int,
    language: str,
    model_name: str,
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError(
            "Pachetul `google-genai` nu este instalat. Rulează: pip install google-genai"
        ) from exc

    key = api_key or os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=key) if key else genai.Client()

    audio_bytes = audio_path.read_bytes()
    prompt = build_prompt(duration, num_clips, min_dur, max_dur, language)

    print(f"[2/4] Analizez audio-ul cu Gemini ({model_name})...")
    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/mp3"),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.4,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini nu a returnat niciun răspuns text.")

    parsed = parse_json_response(response.text)
    clips = parsed.get("clips", [])
    if not isinstance(clips, list) or not clips:
        raise RuntimeError("Răspunsul AI nu conține niciun clip valid.")

    return sanitize_clips(clips, duration, min_dur)


def generate_demo_clips(duration: float, num_clips: int, min_dur: int, max_dur: int) -> list[dict[str, Any]]:
    """Mod offline/demo: împarte automat videoclipul în segmente egale, fără API key."""
    target_len = min(max_dur, max(min_dur, int(duration / max(num_clips, 1))))
    if duration < min_dur:
        target_len = max(1.0, duration)
        num_clips = 1

    clips: list[dict[str, Any]] = []
    step = max(1.0, (duration - target_len) / max(num_clips - 1, 1)) if num_clips > 1 else 0.0

    for i in range(num_clips):
        start = round(min(max(0.0, i * step), max(0.0, duration - 1.0)), 2)
        end = round(min(duration, start + target_len), 2)
        clip_dur = round(end - start, 2)
        if clip_dur <= 0.5:
            continue
        mid = round(clip_dur / 2, 2)
        clips.append({
            "title": f"Clip demo #{i + 1}",
            "hook": f"Segment extras automat ({start:.0f}s - {end:.0f}s)",
            "start_seconds": start,
            "end_seconds": end,
            "virality_score": 0,
            "reason": "Generat în modul --demo (fără analiză Gemini AI).",
            "captions": [
                {"start": 0.0, "end": mid, "text": f"CLIP #{i + 1} • EXEMPLU SUBTITRARE"},
                {"start": mid, "end": clip_dur, "text": "ACTIVEAZĂ GEMINI PENTRU AUTO-CAPTIONS"},
            ],
        })
    return clips


def sanitize_clips(clips: list[dict[str, Any]], duration: float, min_dur: int) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for idx, c in enumerate(clips, start=1):
        start = max(0.0, float(c.get("start_seconds", 0.0)))
        end = min(duration, float(c.get("end_seconds", start + min_dur)))
        if end - start < 2.0:
            continue
        clip_dur = end - start

        captions = []
        for cap in c.get("captions", []):
            cs = max(0.0, min(clip_dur, float(cap.get("start", 0.0))))
            ce = max(cs + 0.2, min(clip_dur, float(cap.get("end", cs + 1.5))))
            txt = str(cap.get("text", "")).strip()
            if txt:
                captions.append({"start": round(cs, 2), "end": round(ce, 2), "text": txt})

        cleaned.append({
            "title": str(c.get("title", f"Clip {idx}")).strip() or f"Clip {idx}",
            "hook": str(c.get("hook", "")).strip(),
            "start_seconds": round(start, 2),
            "end_seconds": round(end, 2),
            "virality_score": int(c.get("virality_score", 0)),
            "reason": str(c.get("reason", "")).strip(),
            "captions": captions,
        })
    return cleaned


# ---------------------------------------------------------------------------
# Subtitrări ASS (stil TikTok) + SRT
# ---------------------------------------------------------------------------

def format_ass_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hours = int(s // 3600)
    minutes = int((s % 3600) // 60)
    secs = int(s % 60)
    centis = int(round((s - int(s)) * 100))
    if centis >= 100:
        centis = 0
        secs += 1
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def format_srt_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hours = int(s // 3600)
    minutes = int((s % 3600) // 60)
    secs = int(s % 60)
    millis = int(round((s - int(s)) * 1000))
    if millis >= 1000:
        millis = 0
        secs += 1
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def write_ass_subtitles(captions: list[dict[str, Any]], out_path: Path) -> None:
    """Scrie un fișier .ass optimizat pentru video vertical 1080x1920."""
    header = """[Script Info]
Title: AI Clipper Captions
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TikTok,DejaVu Sans,64,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for cap in captions:
        start = format_ass_time(cap["start"])
        end = format_ass_time(cap["end"])
        txt = escape_ass_text(cap["text"].upper())
        lines.append(f"Dialogue: 0,{start},{end},TikTok,,0,0,0,,{txt}\n")
    out_path.write_text("".join(lines), encoding="utf-8")


def write_srt_subtitles(captions: list[dict[str, Any]], out_path: Path) -> None:
    blocks = []
    for idx, cap in enumerate(captions, start=1):
        blocks.append(
            f"{idx}\n"
            f"{format_srt_time(cap['start'])} --> {format_srt_time(cap['end'])}\n"
            f"{cap['text']}\n"
        )
    out_path.write_text("\n".join(blocks), encoding="utf-8")


def slugify(text: str, max_len: int = 40) -> str:
    s = text.lower()
    s = re.sub(r"[^a-z0-9ăâîșț_-]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return (s or "clip")[:max_len]


# ---------------------------------------------------------------------------
# Randare video 9:16 cu FFmpeg
# ---------------------------------------------------------------------------

def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape pentru argumentul `ass='...'` din FFmpeg."""
    return str(path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def render_clip(
    input_video: Path,
    output_video: Path,
    start: float,
    end: float,
    layout: str,
    ass_path: Path | None,
    has_audio: bool,
) -> None:
    check_binary("ffmpeg")
    duration = max(0.5, end - start)

    # Construiește filtrul video 1080x1920
    if layout == "blur":
        base_filter = (
            "[0:v]split=2[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=25:5[bg2];"
            "[fg]scale=1080:-2:force_original_aspect_ratio=decrease[fg2];"
            "[bg2][fg2]overlay=(W-w)/2:(H-h)/2[vbase]"
        )
    else:  # crop
        base_filter = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920[vbase]"
        )

    if ass_path is not None and ass_path.exists():
        escaped = escape_ffmpeg_filter_path(ass_path)
        filter_complex = f"{base_filter};[vbase]ass='{escaped}'[vout]"
    else:
        filter_complex = f"{base_filter};[vbase]null[vout]"

    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{start:.2f}",
        "-i", str(input_video),
        "-t", f"{duration:.2f}",
        "-filter_complex", filter_complex,
        "-map", "[vout]",
    ]
    if has_audio:
        cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-an"]

    cmd += [
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output_video),
    ]
    run_cmd(cmd)


# ---------------------------------------------------------------------------
# CLI principal
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI Clipper — taie automat un video lung în clipuri verticale 9:16 cu subtitrări."
    )
    parser.add_argument("input", help="Calea către fișierul video local sau un URL YouTube (cu yt-dlp).")
    parser.add_argument("-o", "--output", default="output_clips", help="Folderul de ieșire (implicit: output_clips).")
    parser.add_argument("-n", "--num-clips", type=int, default=3, help="Numărul de clipuri de generat (implicit: 3).")
    parser.add_argument("--min-dur", type=int, default=15, help="Durata minimă per clip în secunde (implicit: 15).")
    parser.add_argument("--max-dur", type=int, default=60, help="Durata maximă per clip în secunde (implicit: 60).")
    parser.add_argument("--layout", choices=["blur", "crop"], default="blur", help="Stil încadrare 9:16: blur sau crop (implicit: blur).")
    parser.add_argument("--language", default="română", help="Limba pentru titluri, hook-uri și subtitrări (implicit: română).")
    parser.add_argument("--model", default="gemini-2.5-flash", help="Modelul Gemini folosit (implicit: gemini-2.5-flash).")
    parser.add_argument("--no-captions", action="store_true", help="Nu arde subtitrările în video (salvează doar .srt).")
    parser.add_argument("--demo", action="store_true", help="Rulează fără API key (împarte automat clipul în segmente egale).")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    is_url = args.input.startswith(("http://", "https://"))

    with tempfile.TemporaryDirectory(prefix="ai_clipper_") as tmp_str:
        tmp_dir = Path(tmp_str)

        if is_url:
            video_path = download_youtube_video(args.input, tmp_dir)
        else:
            video_path = Path(args.input).resolve()
            if not video_path.exists():
                print(f"Eroare: fișierul nu există: {video_path}", file=sys.stderr)
                return 1

        info = get_video_info(video_path)
        print(
            f"Video sursă: {video_path.name} "
            f"({info['width']}x{info['height']}, {info['duration']:.1f}s, "
            f"audio={'da' if info['has_audio'] else 'nu'})"
        )

        if args.demo:
            print("[2/4] Mod --demo activ: generez segmente automate fără AI.")
            clips = generate_demo_clips(info["duration"], args.num_clips, args.min_dur, args.max_dur)
        else:
            if not info["has_audio"]:
                print("Eroare: videoclipul nu are pistă audio pentru analiza AI. Folosește --demo pentru tăiere simplă.", file=sys.stderr)
                return 1
            audio_path = tmp_dir / "audio.mp3"
            print("[1/4] Extrag pista audio cu ffmpeg...")
            extract_audio(video_path, audio_path)
            clips = analyze_with_gemini(
                audio_path=audio_path,
                duration=info["duration"],
                num_clips=args.num_clips,
                min_dur=args.min_dur,
                max_dur=args.max_dur,
                language=args.language,
                model_name=args.model,
            )

        print(f"[3/4] Randez {len(clips)} clipuri în format 9:16 ({args.layout})...")
        report: list[dict[str, Any]] = []

        for idx, clip in enumerate(clips, start=1):
            base_name = f"clip_{idx:02d}_{slugify(clip['title'])}"
            mp4_path = out_dir / f"{base_name}.mp4"
            srt_path = out_dir / f"{base_name}.srt"
            ass_path = tmp_dir / f"{base_name}.ass"

            captions = clip.get("captions", [])
            if captions:
                write_srt_subtitles(captions, srt_path)
                write_ass_subtitles(captions, ass_path)

            print(
                f"  -> {mp4_path.name} "
                f"({clip['start_seconds']:.1f}s - {clip['end_seconds']:.1f}s | scor: {clip['virality_score']})"
            )
            render_clip(
                input_video=video_path,
                output_video=mp4_path,
                start=clip["start_seconds"],
                end=clip["end_seconds"],
                layout=args.layout,
                ass_path=None if (args.no_captions or not captions) else ass_path,
                has_audio=info["has_audio"],
            )

            report.append({
                "index": idx,
                "title": clip["title"],
                "hook": clip["hook"],
                "start_seconds": clip["start_seconds"],
                "end_seconds": clip["end_seconds"],
                "duration_seconds": round(clip["end_seconds"] - clip["start_seconds"], 2),
                "virality_score": clip["virality_score"],
                "reason": clip["reason"],
                "video_file": str(mp4_path),
                "subtitle_file": str(srt_path) if captions else None,
            })

        report_path = out_dir / "clips_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"\n[4/4] Gata! Clipurile și raportul au fost salvate în: {out_dir}")
        print(f"      Raport metadata: {report_path}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
