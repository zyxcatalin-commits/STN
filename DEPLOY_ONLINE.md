# Cum pui AI Clipper Studio online (direct de pe iPhone)

Acest ghid îți arată cum să publici aplicația pe internet folosind **GitHub + Render**, astfel încât să primești un link real de tipul:
`https://ai-clipper-studio.onrender.com`

Poți face totul direct din **Safari pe iPhone**.

---

## De ce ai nevoie (toate gratuite la început)
1. Un cont pe **GitHub** (`https://github.com`)
2. Un cont pe **Render** (`https://render.com` — te poți loga direct cu GitHub)
3. O cheie API **Gemini** (`https://aistudio.google.com/apikey`)

---

## Pasul 1 — Descarcă proiectul pe iPhone
1. În interfața curentă, mergi la **Run settings → Environment → Download**.
2. Salvează arhiva în aplicația **Files (Fișiere)** de pe iPhone.
3. Apasă o dată pe arhiva `.zip` ca să o dezarhivezi și intră în folderul **`ai-clipper`**.

---

## Pasul 2 — Urcă fișierele pe GitHub (din Safari)
1. Deschide `https://github.com` în Safari și loghează-te.
2. Apasă **`+`** (dreapta sus) → **New repository**.
3. Pune un nume, de ex. **`ai-clipper-studio`**, alege **Private** (recomandat) și apasă **Create repository**.
4. Pe pagina nouă, apasă **uploading an existing file** (sau **Add file → Upload files**).
5. Selectează și încarcă fișierele din folderul `ai-clipper`:
   - `ai_clipper.py`
   - `web_app.py`
   - `requirements.txt`
   - `Dockerfile`
   - `render.yaml`
   - `.dockerignore`
   - `README.md`
   - **Important:** pe GitHub trebuie să urci și folderul `static` cu `index.html` în interior.
     - Dacă de pe iPhone Safari nu te lasă să urci un folder întreg odată: apasă **Add file → Create new file**, scrie la nume exact **`static/index.html`**, apoi lipește conținutul din `index.html` și apasă **Commit changes**.
6. Apasă **Commit changes**.

---

## Pasul 3 — Publică site-ul pe Render
1. Intră pe `https://render.com` și apasă **Get Started / Sign in with GitHub**.
2. Apasă **New +** → **Web Service** (sau **Blueprint** dacă vrei configurare automată din `render.yaml`).
3. Alege repository-ul **`ai-clipper-studio`** (dacă nu apare, apasă *Configure account* și dă acces la repository).
4. Verifică setările:
   - **Language / Runtime:** `Docker` (Render îl detectează automat din `Dockerfile`)
   - **Instance Type:** `Free`
5. La secțiunea **Environment Variables**, apasă **Add Environment Variable**:
   - **Key:** `GEMINI_API_KEY`
   - **Value:** lipește cheia ta API din Google AI Studio
   - *(Opțional: `NO_BROWSER` = `1` și `HOST` = `0.0.0.0` sunt deja în `Dockerfile`.)*
6. Apasă **Create Web Service** (sau **Deploy**).

---

## Pasul 4 — Așteaptă build-ul și deschide linkul pe iPhone
1. Primul build durează **3–5 minute** (instalează Python, FFmpeg, fonturile și `google-genai`).
2. Când vezi statusul **Live** (verde), copiază linkul afișat sus (de forma `https://ai-clipper-studio-xxxx.onrender.com`).
3. Deschide-l în **Safari**!
4. Ca să îl ai ca aplicație pe telefon: în Safari apasă **Share (butonul cu săgeată sus) → Add to Home Screen**.

---

## Alternativă rapidă: Railway
Dacă preferi **Railway** (`https://railway.com`):
1. Loghează-te cu GitHub → **New Project → Deploy from GitHub repo** → alege `ai-clipper-studio`.
2. Railway detectează automat `Dockerfile`.
3. La **Variables**, adaugă `GEMINI_API_KEY`.
4. La **Settings → Networking**, apasă **Generate Domain** ca să primești linkul `https://...`.

---

## Lucruri importante de știut pe planul gratuit
* **Somn automat:** pe planul Free de la Render, site-ul adoarme dacă nu îl folosești 15 minute; când intri iar, prima încărcare durează ~30–60 secunde.
* **Descarcă clipurile imediat:** pe serverele gratuite, fișierele temporare se șterg la restart — după ce se generează clipul, apasă **Descarcă MP4**.
* **Linkuri YouTube vs. Upload video:** pe IP-urile serverelor cloud, YouTube poate bloca uneori descărcarea prin `yt-dlp`. Cel mai sigur este să folosești tab-ul **Încarcă video** (MP4 din galeria iPhone-ului).
* **Securitate:** nu lipi niciodată cheia `GEMINI_API_KEY` direct în fișierele de pe GitHub — pune-o doar la **Environment Variables** în Render/Railway.
