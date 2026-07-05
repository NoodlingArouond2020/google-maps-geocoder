# Google Maps Geocoder

Convert latitude/longitude CSV files into addresses with clickable Google Maps links.

## Use online (Render)

1. Open your Render URL in any browser
2. Sign in with your username and password
3. Upload a CSV, click **Process & Export**, then **Download Excel**

## Use locally (desktop)

Double-click `run.bat` or run:

```powershell
pip install -r requirements-desktop.txt
python -m playwright install chromium
python app.py
```

## Deploy to GitHub + Render

### 1. Push to GitHub

```powershell
cd "C:\Users\James D. Everett\Desktop\Cursor New Google Maps Program"
git init
git add .
git commit -m "Initial commit: Google Maps geocoder web app"
```

Create a new repository at [github.com/new](https://github.com/new), then:

```powershell
git remote add origin https://github.com/YOUR_USERNAME/google-maps-geocoder.git
git branch -M main
git push -u origin main
```

### 2. Deploy on Render

1. Go to [render.com](https://render.com) and sign up / log in
2. Click **New +** → **Blueprint**
3. Connect your GitHub account and select the repository
4. Render reads `render.yaml` automatically
5. Set **APP_PASSWORD** to a strong password when prompted
6. Optionally set **GOOGLE_MAPS_API_KEY** for faster geocoding
7. Click **Apply** — your app will be live at `https://google-maps-geocoder.onrender.com` (or similar)

### Environment variables (Render)

| Variable | Required | Description |
|----------|----------|-------------|
| `APP_PASSWORD` | Yes | Login password |
| `APP_USERNAME` | No | Login username (default: `admin`) |
| `SECRET_KEY` | Auto | Session encryption (auto-generated) |
| `GOOGLE_MAPS_API_KEY` | No | Faster Google geocoding |

## Input CSV format

```csv
latitude,longitude
35.117546,-80.725833
35.122189,-80.706514
```

## Output

Excel `.xlsx` file with **Address** and clickable **Open in Google Maps** links.
