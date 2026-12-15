# Unreal drone mesh integration (CesiumJS)

This patch replaces the temporary billboard / two-file mesh loader with one GLB assembled from the two FBX files supplied from Unreal:

- `drone_body.FBX` (`SM_Drone2` geometry)
- `proppeler.FBX` (`SM_Merged` geometry)

## Included project files

```text
frontend/
├── public/
│   └── meshes/
│       └── drone.glb
└── src/
    └── App.tsx
```

The original FBX files in `frontend/src/Meshes` can remain where they are. The browser does not load FBX; Cesium loads the generated `/meshes/drone.glb`.

## Model hierarchy

```text
DroneRoot
└── Body
    ├── Rotor_FL
    ├── Rotor_FR
    ├── Rotor_BL
    └── Rotor_BR
```

The four propeller nodes are children of `Body`, mirroring the Unreal component attachment (`PropComp->SetupAttachment(DroneMesh, SocketName)`). `App.tsx` finds these named nodes through `Model.getNode()` and animates each node's matrix independently. FL/BR spin in one direction; FR/BL spin in the opposite direction.

## Coordinate and scale handling

- The FBX exports identify Z as the up axis and -Y as the forward axis. The GLB root converts this to glTF's Y-up / +Z-forward convention.
- FBX geometry units are centimetres. The body node applies the Unreal body scale of 0.5 plus cm-to-metre conversion.
- Each rotor applies the Unreal relative scale of 0.2 under the body, so the effective rotor scale also includes the parent's 0.5 scale.
- The body uses the eight-colour roughness-1 palette from the supplied `DronaMea.cpp`; the propellers use its dark matte colour. The FBX files did not include the Unreal material assets/textures, so this preserves the source's explicit colour palette rather than proprietary material graphs.
- Unreal Static Mesh FBX exports do not include the named socket transforms from `DronaMea.cpp`. The four rotor pivots are aligned to the corresponding motor-cap centres measured in the body geometry. They are close geometric placements, not a byte-for-byte export of the Unreal sockets; small position tuning may still be needed after viewing the model in Cesium.

## Install

From the project root in WSL:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Unreal-Drone-GLB-Patch.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

The application now requests `http://127.0.0.1:5173/meshes/drone.glb`. Keep `.env`, `package.json`, Vite configuration, the backend, and the original FBX files unchanged.

If the model does not appear, open this URL directly in the browser:

`http://127.0.0.1:5173/meshes/drone.glb`

A successful response should download/display binary GLB data, not return the Vite `index.html` page.
