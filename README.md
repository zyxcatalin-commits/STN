# AI Clipper (Python + Gemini AI + FFmpeg)

Program automat de **AI clipping**: ia un videoclip lung (podcast, interviu, tutorial, vlog) și generează automat clipuri verticale **9:16 (1080×1920)** pentru TikTok, Instagram Reels și YouTube Shorts, cu subtitrări arse direct în video.

## Ce face
1. Extrage pista audio din videoclipul sursă (sau descarcă un link YouTube dacă ai `yt-dlp`).
2. Trimite audio-ul către **Gemini AI** (`gemini-2.5-flash`) pentru a identifica cele mai virale segmente, cu scor de viralitate, titlu, hook și subtitrări sincronizate.
3. Taie automat clipurile cu **FFmpeg**, le convertește la **1080×1920** în modul `blur` (fundal blurat + video centrat) sau `crop` (umple ecranul).
4. Arde subtitrări în stil TikTok (`.ass`) și salvează și fișierele `.srt` + un raport `clips_report.json`.

## Instalare

1. Asigură-te că ai **Python 3.10+** și **FFmpeg** instalate:
   - Windows: `winget install Gyan.FFmpeg`
   - macOS: `brew install ffmpeg`
   - Linux (Ubuntu/Debian): `sudo apt install ffmpeg`
2. Instalează dependințele Python:
   ```bash
   pip install -r requirements.txt
   ```
   *(Opțional, pentru linkuri YouTube)*:
   ```bash
   pip install yt-dlp
   ```
3. Setează cheia API Gemini (gratuită din Google AI Studio):
   - Linux / macOS:
     ```bash
     export GEMINI_API_KEY="cheia_ta_api"
     ```
   - Windows (PowerShell):
     ```powershell
     $env:GEMINI_API_KEY="cheia_ta_api"
     ```

## Utilizare ca Site (Interfață Web)

Nu trebuie să instalezi Flask sau FastAPI — serverul web folosește direct Python.

- **Windows:** dă dublu-click pe `start.bat`
- **macOS / Linux:** rulează `./start.sh` (sau `python3 web_app.py`)

Se va deschide automat în browser la: **`http://localhost:8000`**

De acolo poți face:
- Drag & drop la videoclip sau lipire link YouTube
- Alegere număr de clipuri, durată, layout (`blur`/`crop`), limbă, subtitrări arse sau mod Demo
- Previzualizare **9:16** direct în pagină, copiere hook și descărcare **MP4 / SRT / JSON**

## Utilizare din Terminal (CLI)

### 1. Clipping AI dintr-un fișier video local
```bash
python ai_clipper.py video_lung.mp4 -n 3 -o clipuri_tiktok
```

### 2. Clipping cu încadrare `crop` (full-screen vertical) și durată 20–45s
```bash
python ai_clipper.py podcast.mp4 -n 5 --min-dur 20 --max-dur 45 --layout crop --language română
```

### 3. Din link YouTube (necesită `yt-dlp`)
```bash
python ai_clipper.py "https://www.youtube.com/watch?v=ID_VIDEO" -n 3
```

### 4. Mod `--demo` (fără cheie API, doar pentru testare tăiere + subtitrări)
```bash
python ai_clipper.py video_lung.mp4 --demo -n 2 -o test_output
```

## Fișiere generate
În folderul de ieșire (`output_clips/` implicit) vei găsi:
- `clip_01_titlu.mp4` — clipul vertical 9:16 gata de postat
- `clip_01_titlu.srt` — fișierul de subtitrări separat
- `clips_report.json` — lista completă cu titluri, hook-uri, timpi și scoruri AI

## Opțiuni CLI
| Opțiune | Implicit | Descriere |
| --- | --- | --- |
| `-o, --output` | `output_clips` | Folderul unde se salvează clipurile |
| `-n, --num-clips` | `3` | Câte clipuri să genereze |
| `--min-dur` | `15` | Durata minimă per clip (secunde) |
| `--max-dur` | `60` | Durata maximă per clip (secunde) |
| `--layout` | `blur` | `blur` (fundal blurat) sau `crop` (center-crop) |
| `--language` | `română` | Limba titlurilor, hook-urilor și subtitrărilor |
| `--model` | `gemini-2.5-flash` | Modelul Gemini folosit |
| `--no-captions` | `False` | Nu arde subtitrările în video (păstrează doar `.srt`) |
| `--demo` | `False` | Rulează fără AI / API key (împărțire egală de test) |
