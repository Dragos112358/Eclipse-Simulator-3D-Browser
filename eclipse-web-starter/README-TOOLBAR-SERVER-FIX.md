# Eclipse Simulator – Toolbar Layout & Server.py Fix

This update fixes two issues:

1. The standalone **MENU** button and the four simulator controls now share one horizontal row. The four controls start immediately to the right of MENU instead of being covered by it.
2. The FastAPI backend resolves the original Python engine source from `backend/original/Server.py`, regardless of whether Uvicorn is launched from the project root or the `backend/` directory. Relative `ECLIPSE_ORIGINAL_SERVER` settings are also resolved against the working directory first and then `backend/`.

## Install

Extract this ZIP into the project root, preserving paths. Do not replace `.env`, `package.json`, the lockfile, or Cesium configuration.

From WSL, in the project root:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Toolbar-Server-Fix.zip -d .
bash scripts/fetch-upstream-server.sh
```

The script downloads the original `Server.py` and its `LICENSE` from the pinned upstream commit and verifies their Git blob SHA-1 hashes before accepting them. Files are placed in `backend/original/`.

Restart the backend after the fetch:

```bash
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Check backend readiness:

```bash
curl -i http://127.0.0.1:8000/health/ready
```

A successful response is `200 OK`. If it now reports missing `de440.bsp` or `finals2000A.all`, those are separate Skyfield ephemeris data files and must be staged in `ECLIPSE_DATA_DIR` or downloaded using the project's existing ephemeris setup. This patch does not change `.env` or enable automatic downloads.

## Files in this patch

- `frontend/src/App.tsx` – toolbar/menu DOM layout only; existing menu actions and local calculation API call are retained.
- `frontend/src/simulator-menus.css` – horizontal placement of MENU and the four controls; responsive overflow behavior on narrow screens.
- `backend/app/main.py` – robust resolution of the original engine path.
- `scripts/fetch-upstream-server.sh` and `.ps1` – pinned upstream source downloader and hash verification.

No drone flight physics, movement keys, `stepDrone`, velocity, heading, mouse-look, zoom, camera anchor or drone model orientation code is changed.
