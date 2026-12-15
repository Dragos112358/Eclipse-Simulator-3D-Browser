# 3D Drone Mesh Update

Acest patch înlocuiește iconița/billboard-ul ca reprezentare principală cu un ansamblu 3D în Cesium:

- un model `SM_Drone` pentru corp;
- patru instanțe ale modelului `Prop5in1` pentru elice;
- mișcare de înclinare a corpului inspirată de `DroneMesh->SetRelativeRotation(...)` din `DronaMea.cpp`;
- rotație independentă pentru FL / FR / BL / BR, în perechi de sens opus, după logica Unreal;
- iconița 2D rămâne doar ca fallback dacă modelele nu se pot încărca.

## Unde trebuie să fie modelele

Varianta recomandată (Vite public):

```text
frontend/public/meshes/SM_Drone.glb
frontend/public/meshes/Prop5in1.glb
```

Sunt acceptate și `.gltf`, precum și aliasurile `SM_Drone2` pentru corp și `SM_Merged` pentru elice. Alternativ, Vite poate împacheta modelele dacă sunt în `frontend/src/meshes/`.

**Important:** Cesium încarcă glTF/GLB. Dacă cele două fișiere sunt `.uasset`, `.fbx` sau `.obj`, browserul nu le poate încărca direct; trebuie convertite în `.glb`. Păstrează fișierele mesh existente, patch-ul nu le șterge și nu le înlocuiește.

## Montaj / calibrare

Patch-ul creează patru poziții de rotor în ordinea FL, FR, BL, BR și derivă distanța față de centrul corpului din bounding sphere-ul mesh-ului. Presupune că pivotul corpului este în centrul dronei și pivotul mesh-ului elicei este în axul motorului, ca în atașarea la socket din Unreal.

Dacă modelul privește lateral, ajustează `DRONE_MESH_HEADING_OFFSET_DEG` (0 / 90 / -90 / 180). Dacă elicele sunt prea apropiate sau prea depărtate, ajustează `DRONE_ROTOR_SPAN_FROM_BODY_RADIUS`. Dacă axul elicei nu este pe Z în GLB, ajustează `DRONE_ROTOR_SPIN_AXIS`. Aceste valori depind de orientarea și pivoturile fișierelor reale și nu pot fi măsurate fără acces la mesh-uri.

## Ce modifică

Doar `frontend/src/App.tsx`. `.env`, backend-ul, stilurile și celelalte setări rămân intacte.
