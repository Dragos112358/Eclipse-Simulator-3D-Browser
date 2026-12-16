ECLIPSE SIMULATOR WEB — PATCH DE440 CELESTIAL TRACKING (V2)

CE ADAUGA
- Endpoint FastAPI POST /api/v1/celestial/positions, calculat cu Skyfield si kernelul DE440 deja incarcat de backend.
- Pozitii aparente topocentrice pentru Soare, Luna si cele opt planete, raportate la timpul simulatiei si pozitia/altitudinea dronei.
- Distante observator-corp si raze fizice reale; obiectele sunt entitati 3D Cesium plasate la aceste distante.
- Actualizare continua cu interpolare de ordinul al doilea pentru redare fluida si la viteze accelerate ale ceasului.
- Camera urmareste tinta aleasa din meniul Optics & Telescope.
- Fit Width / Fit Height calculeaza FOV din diametrul unghiular furnizat de DE440.
- Texturi extrase din fisierele .uasset furnizate: Mercur, Venus, Marte, Jupiter, Uranus, Neptun si inelele lui Saturn.

CE NU CONTINE INCA
Nu au fost furnizate texturi de suprafata pentru Soare, Luna sau discul planetei Saturn. Aceste trei corpuri folosesc momentan materiale de rezerva. Fisierele Saturn2.uasset si Saturn_rings.uasset contin imagini de inele, nu o harta a suprafetei planetei Saturn.

REFERINTELE PLANETELOR GIGANTE
DE440 furnizeaza centrele de masa ale sistemelor Jupiter, Saturn, Uranus si Neptun, nu segmente separate pentru centrele fizice ale planetelor. Patch-ul marcheaza explicit aceste patru pozitii ca system barycentre; pentru precizie sub-arcsecundara la centrul discului ar trebui adaugate kerneluri SPK ale satelitilor (offset centru-de-masa -> centru planeta). Pentru afisarea telescopica obisnuita, diferenta ramane sub-arcsecundara. Mercur, Venus si Marte folosesc segmentele corpului, iar Soarele si Luna folosesc pozitiile lor aparente topocentrice.

INSTALARE
1. Inlocuieste fisierele din arhiva veche cu cele din aceasta arhiva V2 (Extract Here / overwrite). Opreste backend-ul si Vite daca ruleaza.
2. Extrage continutul arhivei fie in radacina eclipse-web-starter (folderul care contine backend/ si frontend/), fie direct in frontend/.
3. Deschide terminalul WSL in proiect si ruleaza:

   python3 install_de440_celestial_tracking.py

   Pastreaza install_de440_celestial_tracking.py, celestial.py si folderul planet-textures impreuna in acelasi director. Scriptul cauta automat radacina proiectului, face backup in:
   ~/.eclipse-simulator-backups/
   si apoi aplica modificarile. In V2, textele decorative din antetul Optics nu mai blocheaza instalarea daca au fost traduse sau editate. Ancorele structurale raman validate inainte de orice scriere.

4. Construieste frontend-ul:

   cd frontend
   npm run build

   Daca terminalul este deja in frontend/, ruleaza direct npm run build.

5. Reporneste backend-ul FastAPI si frontend-ul Vite. Endpoint-ul foloseste acelasi kernel DE440 pe care il foloseste deja motorul astronomic.
6. Verifica backend-ul:

   curl http://127.0.0.1:8000/health/ready

   Raspunsul trebuie sa indice ephemeris: de440.bsp.

7. Test optional al noului endpoint:

   curl -X POST http://127.0.0.1:8000/api/v1/celestial/positions \
     -H "Content-Type: application/json" \
     -d '{"year":2026,"month":8,"day":12,"hour":12,"minute":0,"second":0,"latitude":41.64714,"longitude":-0.88565,"elevation_m":233}'

LIMITA DE DATE
Endpoint-ul valideaza anii 1550–2650, intervalul DE440. Pentru ani in afara acestui interval trebuie folosit un alt kernel (de exemplu DE441) si ajustata validarea; patch-ul nu descarca si nu inlocuieste automat fisierele BSP.

NOTE DESPRE SCARA
Raza sferelor si distantele sunt exprimate in metri in Cesium, astfel incat dimensiunea unghiulara rezulta din geometrie. La FOV larg, planetele indepartate sunt inevitabil foarte mici; functiile Fit si Zoom sunt necesare pentru observarea discului lor. Nu sunt marite artificial.

VERIFICARE
Installer-ul este verificat sintactic si testat pe un fixture de structura a proiectului. Nu a fost posibil sa rulez npm run build pe clonarea ta locala sau sa verific vizual scena in browser din acest mediu; ruleaza build-ul dupa instalare si trimite eventualele erori exacte.
