# Eclipse Simulator — CountryPoints & City Visibility

Această actualizare adaugă fișierul original `CountryPoints.csv` și conectează lista de orașe din pagina **Eclipse Details** la solver-ele originale din `Server.py` (commit `ac1f038b2a91e40f60824c37e2bbdb77f0c949f6`). Nu înlocuiește solver-ele cu rezultate fictive și nu pornește vechiul listener UDP: FastAPI apelează direct funcțiile `solve_cities_for_eclipse()` și `solve_cities_for_lunar_eclipse()` din namespace-ul Python încărcat în siguranță de engine.

## Ce aduce

- Include `backend/original/Content/Encoder/CountryPoints.csv` exact din repository-ul original.
- Dataset verificat: 8.133 puncte (rânduri de orașe) și 245 țări; Git blob SHA-1: `2ad8fa276b3c6243bc8c08e4afee435f4a393528`.
- La `DETAILS` pentru o eclipsă solară, calculează orașele unde există eclipsă locală și include magnitudinea locală, abaterea față de maxim și ora UTC a maximului local.
- La `DETAILS` pentru o eclipsă lunară, listează orașele în care Luna este deasupra orizontului la maxim, conform funcției originale din `Server.py`.
- Căutare după oraș sau țară, paginare în loturi de 250 și export CSV/TXT.
- Cache pentru calculul fiecărui eveniment; accesul la namespace-ul Skyfield folosește același lock ca engine-ul principal.
- Dacă `Server.py`, efemeridele sau `finals2000A.all` lipsesc, interfața afișează mesajul de indisponibilitate; nu fabrică rezultate.

## Instalare în WSL

Deschide terminalul WSL și rulează:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-CountryPoints-City-Visibility-Update.zip -d .
```

Asigură-te că sursa Python originală este prezentă și este versiunea fixată. Dacă `backend/original/Server.py` lipsește, rulează scriptul inclus:

```bash
bash scripts/fetch-upstream-server.sh
```

Oprește backend-ul care rulează (`Ctrl+C`) și repornește-l dintr-un terminal:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter/backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

La pornire, logul original ar trebui să indice inițializarea cache-ului de orașe cu **8.133** intrări. Verifică API-ul într-un al doilea terminal:

```bash
curl http://127.0.0.1:8000/health/ready
curl http://127.0.0.1:8000/api/v1/eclipse/catalog/countries
```

Pornește frontend-ul într-un al treilea terminal:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter/frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Deschide catalogul, selectează o eclipsă și apasă **DETAILS**. Tabelul de orașe este calculat pentru JD(TT) al evenimentului selectat; căutarea filtrează rezultatul calculat, iar `SHOW NEXT 250` încarcă pagina următoare.

## Fișiere incluse în patch

- `backend/app/main.py`
- `backend/app/catalog.py`
- `backend/app/city_visibility.py` (nou)
- `backend/original/Content/Encoder/CountryPoints.csv` (nou)
- `backend/original/Content/Encoder/.gitignore`
- `backend/tests/test_city_visibility.py` (nou)
- `frontend/src/components/eclipse-catalog/EclipseCatalog.tsx`
- `frontend/src/components/eclipse-catalog/catalog-api.ts`
- `frontend/src/components/eclipse-catalog/types.ts`
- `frontend/src/components/eclipse-catalog/eclipse-catalog.css`
- `scripts/fetch-upstream-server.sh`

Nu modificați `.env`, `package.json`, lockfile-urile, `App.tsx`, componenta Cesium sau codul de zbor al dronei. Acest patch nu conține schimbări pentru mișcare, accelerație, viteză, orientare, tastatură, cameră sau zoom.

## Verificări efectuate

- `PYTHONPATH=. pytest -q`: 7 teste trecute.
- `python -m compileall -q app tests`: trecut.
- Dataset-ul CSV are Git blob SHA-ul upstream exact.
- Sintaxa TSX/TypeScript a componentelor modificate a fost verificată separat.

Buildul complet Vite trebuie rulat în mediul WSL al proiectului, unde sunt instalate dependențele frontend.
