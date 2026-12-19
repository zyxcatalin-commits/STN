#!/usr/bin/env python3
"""
AI Clipper Studio — Server web local (fără dependințe externe, doar stdlib Python).

Rulează:
    python3 web_app.py
Apoi deschide în browser:
    http://localhost:8000
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import threading
import traceback
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import ai_clipper as clipper

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
JOBS_DIR = BASE_DIR / "web_jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB

JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


def set_job(job_id: str, **updates: Any) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(updates)


def get_job(job_id: str) -> dict[str, Any] | None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return dict(job) if job else None


def safe_filename(name: str) -> str:
    name = os.path.basename(name or "video.mp4")
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("._")
    return cleaned or "video.mp4"


def run_clipping_job(job_id: str, params: dict[str, Any], source_path: Path | None) -> None:
    job_dir = JOBS_DIR / job_id
    out_dir = job_dir / "output"
    tmp_dir = job_dir / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        youtube_url = (params.get("youtube_url") or "").strip()
        num_clips = max(1, min(10, int(params.get("num_clips", 3))))
        min_dur = max(3, min(180, int(params.get("min_dur", 15))))
        max_dur = max(min_dur, min(180, int(params.get("max_dur", 60))))
        layout = params.get("layout", "blur")
        if layout not in ("blur", "crop"):
            layout = "blur"
        language = (params.get("language") or "română").strip()
        model_name = (params.get("model") or "gemini-2.5-flash").strip()
        burn_captions = bool(params.get("burn_captions", True))
        demo_mode = bool(params.get("demo", False))
        api_key = (params.get("api_key") or "").strip() or os.environ.get("GEMINI_API_KEY")

        if youtube_url and source_path is None:
            set_job(job_id, status="downloading", progress=10, message="Descarc videoclipul din YouTube...")
            source_path = clipper.download_youtube_video(youtube_url, tmp_dir)

        if source_path is None or not source_path.exists():
            raise RuntimeError("Nu am primit niciun fișier video valid.")

        set_job(job_id, status="inspecting", progress=20, message="Citesc metadatele videoclipului...")
        info = clipper.get_video_info(source_path)

        if demo_mode:
            set_job(job_id, status="analyzing", progress=40, message="Mod demo activ: generez segmente automate...")
            clips = clipper.generate_demo_clips(info["duration"], num_clips, min_dur, max_dur)
        else:
            if not info["has_audio"]:
                raise RuntimeError("Videoclipul nu are pistă audio. Bifează modul Demo pentru tăiere simplă.")
            if not api_key:
                raise RuntimeError(
                    "Lipsește cheia GEMINI_API_KEY. Introdu cheia în câmpul de API Key sau activează modul Demo."
                )
            set_job(job_id, status="extracting", progress=30, message="Extrag pista audio cu FFmpeg...")
            audio_path = tmp_dir / "audio.mp3"
            clipper.extract_audio(source_path, audio_path)

            set_job(job_id, status="analyzing", progress=45, message=f"Analizez momentele virale cu Gemini ({model_name})...")
            clips = clipper.analyze_with_gemini(
                audio_path=audio_path,
                duration=info["duration"],
                num_clips=num_clips,
                min_dur=min_dur,
                max_dur=max_dur,
                language=language,
                model_name=model_name,
                api_key=api_key,
            )

        if not clips:
            raise RuntimeError("Nu am putut genera niciun clip din acest videoclip.")

        total = len(clips)
        results: list[dict[str, Any]] = []

        for idx, clip in enumerate(clips, start=1):
            pct = 55 + int(((idx - 1) / total) * 40)
            set_job(
                job_id,
                status="rendering",
                progress=pct,
                message=f"Randez clipul {idx}/{total} în format 9:16 ({layout})...",
            )

            base_name = f"clip_{idx:02d}_{clipper.slugify(clip['title'])}"
            mp4_name = f"{base_name}.mp4"
            srt_name = f"{base_name}.srt"
            mp4_path = out_dir / mp4_name
            srt_path = out_dir / srt_name
            ass_path = tmp_dir / f"{base_name}.ass"

            captions = clip.get("captions", [])
            if captions:
                clipper.write_srt_subtitles(captions, srt_path)
                clipper.write_ass_subtitles(captions, ass_path)

            clipper.render_clip(
                input_video=source_path,
                output_video=mp4_path,
                start=clip["start_seconds"],
                end=clip["end_seconds"],
                layout=layout,
                ass_path=ass_path if (burn_captions and captions) else None,
                has_audio=info["has_audio"],
            )

            results.append({
                "index": idx,
                "title": clip["title"],
                "hook": clip["hook"],
                "start_seconds": clip["start_seconds"],
                "end_seconds": clip["end_seconds"],
                "duration_seconds": round(clip["end_seconds"] - clip["start_seconds"], 2),
                "virality_score": clip["virality_score"],
                "reason": clip["reason"],
                "video_url": f"/media/{job_id}/{mp4_name}",
                "subtitle_url": f"/media/{job_id}/{srt_name}" if captions else None,
                "video_filename": mp4_name,
                "subtitle_filename": srt_name if captions else None,
                "captions_count": len(captions),
            })

        report_path = out_dir / "clips_report.json"
        report_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        set_job(
            job_id,
            status="done",
            progress=100,
            message=f"Gata! Am generat {len(results)} clipuri verticale 9:16.",
            source_info=info,
            clips=results,
            report_url=f"/media/{job_id}/clips_report.json",
        )
    except Exception as exc:
        traceback.print_exc()
        set_job(
            job_id,
            status="error",
            progress=100,
            message="Procesarea a eșuat.",
            error=str(exc),
        )
    finally:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


class ClipperHandler(BaseHTTPRequestHandler):
    server_version = "AIClipperStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[HTTP] {self.address_string()} - {format % args}")

    def send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def serve_file(self, path: Path, download: bool = False) -> None:
        if not path.exists() or not path.is_file():
            self.send_json({"error": "Fișierul nu a fost găsit."}, status=HTTPStatus.NOT_FOUND)
            return

        file_size = path.stat().st_size
        mime_type, _ = mimetypes.guess_type(str(path))
        if path.suffix.lower() == ".srt":
            mime_type = "text/plain; charset=utf-8"
        elif not mime_type:
            mime_type = "application/octet-stream"

        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes="):
            match = re.match(r"bytes=(\d*)-(\d*)", range_header)
            if match:
                start_str, end_str = match.groups()
                start = int(start_str) if start_str else 0
                end = int(end_str) if end_str else file_size - 1
                end = min(end, file_size - 1)
                if start > end or start >= file_size:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return
                length = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", mime_type)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(64 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        with path.open("rb") as f:
            shutil.copyfileobj(f, self.wfile, length=64 * 1024)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            self.serve_file(STATIC_DIR / "index.html")
            return

        if path == "/api/health":
            has_genai = True
            try:
                import google.genai  # noqa: F401
            except ImportError:
                has_genai = False
            self.send_json({
                "ok": True,
                "ffmpeg": bool(shutil.which("ffmpeg")),
                "ffprobe": bool(shutil.which("ffprobe")),
                "yt_dlp": bool(shutil.which("yt-dlp")),
                "google_genai": has_genai,
                "has_api_key": bool(os.environ.get("GEMINI_API_KEY")),
            })
            return

        if path.startswith("/api/jobs/"):
            job_id = path.split("/api/jobs/", 1)[1].strip("/")
            job = get_job(job_id)
            if not job:
                self.send_json({"error": "Job inexistent."}, status=HTTPStatus.NOT_FOUND)
                return
            self.send_json(job)
            return

        if path.startswith("/media/"):
            parts = path.split("/media/", 1)[1].split("/", 1)
            if len(parts) != 2:
                self.send_json({"error": "Cale media invalidă."}, status=HTTPStatus.BAD_REQUEST)
                return
            job_id, filename = parts[0], unquote(parts[1])
            if not re.fullmatch(r"[a-f0-9]{12}", job_id) or "/" in filename or ".." in filename:
                self.send_json({"error": "Acces interzis."}, status=HTTPStatus.FORBIDDEN)
                return
            qs = parse_qs(parsed.query)
            download = qs.get("download", ["0"])[0] == "1"
            self.serve_file(JOBS_DIR / job_id / "output" / filename, download=download)
            return

        self.send_json({"error": "Ruta nu există."}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/jobs":
            self.send_json({"error": "Ruta nu există."}, status=HTTPStatus.NOT_FOUND)
            return

        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0:
            self.send_json({"error": "Corp de cerere gol."}, status=HTTPStatus.BAD_REQUEST)
            return
        if content_length > MAX_UPLOAD_BYTES:
            self.send_json({"error": "Fișierul depășește limita de 2 GB."}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return

        job_id = uuid.uuid4().hex[:12]
        job_dir = JOBS_DIR / job_id
        input_dir = job_dir / "input"
        input_dir.mkdir(parents=True, exist_ok=True)

        source_path: Path | None = None
        params: dict[str, Any] = {}

        if content_type.startswith("application/json"):
            raw = self.rfile.read(content_length)
            try:
                params = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self.send_json({"error": "JSON invalid."}, status=HTTPStatus.BAD_REQUEST)
                return
            if not (params.get("youtube_url") or "").strip():
                self.send_json({"error": "Introdu un URL YouTube valid."}, status=HTTPStatus.BAD_REQUEST)
                return
        else:
            qs = parse_qs(parsed.query)
            filename = safe_filename(unquote(self.headers.get("X-Filename", qs.get("filename", ["video.mp4"])[0])))
            source_path = input_dir / filename

            remaining = content_length
            with source_path.open("wb") as out_f:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    out_f.write(chunk)
                    remaining -= len(chunk)

            params = {
                "num_clips": qs.get("num_clips", ["3"])[0],
                "min_dur": qs.get("min_dur", ["15"])[0],
                "max_dur": qs.get("max_dur", ["60"])[0],
                "layout": qs.get("layout", ["blur"])[0],
                "language": qs.get("language", ["română"])[0],
                "model": qs.get("model", ["gemini-2.5-flash"])[0],
                "burn_captions": qs.get("burn_captions", ["1"])[0] == "1",
                "demo": qs.get("demo", ["0"])[0] == "1",
                "api_key": self.headers.get("X-Gemini-Key", ""),
            }

        with JOBS_LOCK:
            JOBS[job_id] = {
                "id": job_id,
                "status": "queued",
                "progress": 5,
                "message": "Pregătesc procesarea videoclipului...",
                "clips": [],
                "error": None,
            }

        worker = threading.Thread(target=run_clipping_job, args=(job_id, params, source_path), daemon=True)
        worker.start()

        self.send_json({"job_id": job_id}, status=HTTPStatus.ACCEPTED)


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    server = ThreadingHTTPServer((host, port), ClipperHandler)
    url = f"http://localhost:{port}"
    print("=" * 56)
    print(f"  AI Clipper Studio rulează la: {url}")
    print("  Apasă Ctrl+C pentru a opri serverul.")
    print("=" * 56)

    if os.environ.get("NO_BROWSER", "0") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nOpresc serverul...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
