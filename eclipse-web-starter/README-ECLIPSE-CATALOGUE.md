# Eclipse Simulator — Eclipse Catalogue patch

Acest ZIP adaugă primul modul de meniu portat din `EclipseBrowserWidget.cpp`: catalogul de eclipse solare și lunare, filtre, sortare, interval de ani, filtru de locație solar, paginare de 50 de evenimente și ecranul de detalii.

## Regula privind drona

**Nu este modificată logica de zbor.** În `App.tsx`, blocurile pentru maparea tastelor, `stepDrone`, pointer/mouse look și zoom-ul roții sunt păstrate identic față de fișierul furnizat înainte de patch. Acțiunea `VIEW` schimbă numai ceasul simulării și câmpurile de dată/oră ale calculatorului. Nu teleportează drona și nu schimbă poziția, viteza, accelerația, heading-ul sau camera acesteia.

## Instalare în proiectul existent

Deschide WSL și intră în folderul rădăcină al proiectului:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter
```

Extrage ZIP-ul peste proiect (păstrează structura de directoare din arhivă):

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Eclipse-Catalogue-Update.zip -d .
```

Descarcă cele trei fișiere originale de catalog în backend. Scriptul este fixat la commit-ul upstream `ac1f038b2a91e40f60824c37e2bbdb77f0c949f6` și verifică Git blob SHA pentru fiecare fișier:

```bash
bash scripts/fetch-upstream-catalogs.sh
```

Fișierele mari sunt salvate în `backend/original/Content/Encoder/` și nu sunt incluse în ZIP sau bundle-ul browserului. Sunt ignorate de Git prin `.gitignore`.

Build și pornire frontend:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Pornește backendul în terminalul separat, după instrucțiunile proiectului tău (FastAPI/Uvicorn, portul 8000). Catalogul este citit de backend la prima cerere și păstrat în cache pentru cererile următoare.

## Ce include

- `frontend/src/App.tsx` — conectează butonul `ECLIPSE DATA` la fereastra nouă și păstrează formularul existent de calcul Python ca sub-pagină accesibilă din catalog.
- `frontend/src/components/eclipse-catalog/` — componenta React, tipurile, clientul API și CSS-ul catalogului.
- `backend/app/catalog.py` — cititorul server-side pentru cataloagele originale și parser-ele solare/lunare.
- `backend/app/main.py` — endpointurile catalogului.
- `backend/tests/test_catalog.py` — teste de parser, sortare, filtre și paginare.
- `scripts/fetch-upstream-catalogs.sh` — descărcare verificată a catalogului solar, lunar și a punctelor geografice.

## Endpointuri adăugate

- `GET /api/v1/eclipse/catalog` — filtrează, sortează și paginează câte 50 de eclipse.
- `GET /api/v1/eclipse/catalog/countries` — returnează țările din `CountryPoints.csv`.
- `GET /api/v1/eclipse/catalog/{event_id}/details` — returnează statisticile evenimentului.

Exemplu:

```text
/api/v1/eclipse/catalog?kind=solar&min_year=2026&max_year=2030&sort=date_asc&types=total,annular&offset=0&limit=50
```

## Limitări explicite în această etapă

- `DETAILS` afișează statisticile catalogului original, dar tabelul „Cities Along Path” rămâne marcat ca indisponibil. În versiunea Unreal, acel tabel este alimentat printr-un serviciu UDP vechi; proiectul web nu are încă un endpoint HTTP echivalent. Nu sunt fabricate orașe sau rezultate.
- Exporturile CSV/TXT din pagina de orașe rămân dezactivate până la conectarea acelui serviciu.
- `VIEW SAROS` filtrează catalogul după seria Saros. Pentru revenire există butonul de închidere a modului Saros.

## Verificări

Patch-ul include teste backend pentru parsarea formatelor originale și verificarea filtrării/paginării. Verificarea completă a buildului React trebuie executată în proiectul tău WSL cu `npm run build`, unde se află dependențele instalate și fișierul `.env` existent. ZIP-ul nu conține și nu modifică `.env`, `package.json`, `package-lock.json`, setările Vite sau modelul dronei.
