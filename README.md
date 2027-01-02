<div align="center">

# 🌑 Eclipse Simulator — 3D Browser Edition

### Explore eclipses, fly above a real 3D Earth, and observe the Solar System from your browser.

A browser-based 3D astronomy and eclipse exploration environment built with **CesiumJS**, **React**, **TypeScript**, **Python**, **FastAPI** and **Skyfield**. It combines a navigable 3D Earth, a controllable drone with ground-level and aerial observation, interactive 3D umbra and penumbra cones, eclipse-shadow geometry, diamond-ring and Baily's beads visualisation, astronomical time controls, live celestial tracking, a solar/lunar eclipse catalogue and optional video export.

The browser edition is a separate rendering and application layer related to the original Unreal Engine project. It reuses the original Python astronomy implementation through a carefully isolated backend adapter; it does **not** embed Unreal Engine in the browser.

[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![CesiumJS](https://img.shields.io/badge/CesiumJS-1.140-6CADDF)](https://cesium.com/platform/cesiumjs/)
[![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)](https://vite.dev/)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Skyfield](https://img.shields.io/badge/Astronomy-Skyfield-orange)](https://rhodesmill.org/skyfield/)
[![Platform](https://img.shields.io/badge/Platform-Web%20%2F%20Docker-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

[🌐 Original Project](https://github.com/Dragos112358/Eclipse-Simulator-3D) · [🧮 EclipseKit](https://github.com/Dragos112358/EclipseKit) · [📦 Web Starter](eclipse-web-starter/) · [🐛 Issues](https://github.com/Dragos112358/Eclipse-Simulator-3D-Browser/issues)

</div>

<!-- ACTIVE_BROWSER_LINK_START -->
## [🌐 Launch the Simulator in Your Browser](https://women-regression-away-abroad.trycloudflare.com)

Open the live simulator directly in a modern WebGL-capable browser: **click the link above — no desktop application installation is required.**
<!-- ACTIVE_BROWSER_LINK_END -->

> **Initial Cesium terrain loading:** On a typical first load, allow approximately **10–12 seconds** for terrain tiles to appear and begin refining. The exact time depends on network speed, device performance and the amount of visible 3D content.

---

## 📖 Contents

- [Art Gallery](#-art-gallery)
- [Overview](#-overview)
- [Feature tour](#-feature-tour)
- [Architecture](#-architecture)
- [Astronomy and data model](#-astronomy-and-data-model)
- [Getting started](#-getting-started)
- [Required scientific data](#-required-scientific-data)
- [Configuration](#-configuration)
- [Docker deployment](#-docker-deployment)
- [GitHub Pages deployment](#-github-pages-deployment)
- [API reference](#-api-reference)
- [Controls](#-controls)
- [Repository structure](#-repository-structure)
- [Tests and CI](#-tests-and-ci)
- [Current scope and limitations](#-current-scope-and-limitations)
- [Troubleshooting](#-troubleshooting)
- [Development notes](#-development-notes)
- [Related projects](#-related-projects)
- [Credits](#-credits)
- [Contributing](#-contributing)
- [License](#-license)

---
## 🎨 Art Gallery

A visual tour of **Eclipse Simulator — 3D Browser Edition**, presented as a sequence of full-width screenshots. Each image highlights a different part of the 3D environment, astronomical tools or user interface.

### 01 · Aerial Exploration Over a 3D City

<p align="center"><img src="docs/images/art-gallery/01.png" alt="Aerial view of a detailed 3D city with terrain and observer telemetry" width="100%" /></p>

<p align="center"><em>Aerial view across a detailed city environment. Cesium streams terrain and 3D city content while the simulator keeps observer telemetry and time controls available on screen.</em></p>

---

### 02 · Total Solar Eclipse Observation

<p align="center"><img src="docs/images/art-gallery/02.png" alt="Close-up view of a total solar eclipse with lunar and solar observation telemetry" width="100%" /></p>

<p align="center"><em>A close-up view of the eclipsed Sun, with the Moon covering the solar disc. The astronomical telemetry panel displays live information for the selected celestial body.</em></p>

---

### 03 · Local Solar Eclipse Circumstances

<p align="center"><img src="docs/images/art-gallery/03.png" alt="Local solar eclipse circumstances and contact information panel" width="100%" /></p>

<p align="center"><em>The local eclipse calculator presents the event circumstances for the observer location, including eclipse geometry, contact information (C1-C4) and related observational values.</em></p>

---

### 04 · Solar Eclipse Catalogue

<p align="center"><img src="docs/images/art-gallery/04.png" alt="Solar eclipse catalogue with event list and filtering controls" width="100%" /></p>

<p align="center"><em>Browse solar eclipse events in the catalogue, using the available filters and sorting controls to explore events across different dates and eclipse types.</em></p>

---

### 05 · Detailed Eclipse Event and City Visibility

<p align="center"><img src="docs/images/art-gallery/05.png" alt="Detailed 2026 total solar eclipse entry with event parameters and city visibility table" width="100%" /></p>

<p align="center"><em>The event details view presents the selected 2026 total solar eclipse, its main parameters and a city table for examining local visibility along the eclipse region.</em></p>

---

### 06 · Jupiter — Optical Tracking at Night

<p align="center"><img src="docs/images/art-gallery/06.png" alt="Close-up night-sky view of Jupiter with live astronomical telemetry" width="100%" /></p>

<p align="center"><em>A close optical view of Jupiter during total solar eclipse from August 12, 2026. The selected planet is accompanied by live astronomical telemetry and the simulator’s observation controls.</em></p>

---

### 07 · Jupiter — Daylight Observation

<p align="center"><img src="docs/images/art-gallery/07.png" alt="Jupiter selected as an optical target against a bright daytime sky" width="100%" /></p>

<p align="center"><em>Jupiter remains available as an optical target against a bright daytime background, demonstrating celestial target selection and tracking in daylight conditions.</em></p>

---

### 08 · Dense Star Field Above the Horizon

<p align="center"><img src="docs/images/art-gallery/08.png" alt="Dense star field rendered above a 3D city horizon" width="100%" /></p>

<p align="center"><em>A rich star field fills the sky above the 3D city scene, showing the simulator’s celestial background from a ground-level observation perspective. Users can choose star light intensity from 1 to 500.000. (around 1000 the sky becomes realistic)</em></p>

---

### 09 · Constellations and Star Identification

<p align="center"><img src="docs/images/art-gallery/09.png" alt="Constellation artwork, star labels and connecting lines in the 3D sky" width="100%" /></p>

<p align="center"><em>The sky view combines stars with constellation artwork, connecting lines and labels to make the celestial field easier to explore and identify.</em></p>

---

### 10 · Atmospheric Conditions Controls

<p align="center"><img src="docs/images/art-gallery/10.png" alt="Atmospheric conditions panel with cloud and fog adjustment controls" width="100%" /></p>

<p align="center"><em>The atmospheric conditions panel exposes adjustable cloud and fog parameters, allowing the appearance of the local environment to be modified during a session.</em></p>

---

### 11 · Earth Against the Star Field

<p align="center"><img src="docs/images/art-gallery/11.png" alt="Earth viewed from space against a dense star field" width="100%" /></p>

<p align="center"><em>A wide view of Earth surrounded by a dense star field, illustrating the simulator’s transition from local observation to a global perspective.</em></p>

---

### 12 · Global Solar Eclipse Path

<p align="center"><img src="docs/images/art-gallery/12.png" alt="Earth globe with the central solar eclipse path displayed across its surface" width="100%" /></p>

<p align="center"><em>The globe displays the calculated central eclipse path across Earth’s surface during the total solar eclipse from August 2, 2027, providing a geographic overview of the event’s track.</em></p>

---
---

## 🌌 A Massive 30,000-Year Eclipse Catalogue

**Explore 143,536 solar and lunar eclipses spanning 13,000 BC to 17,000 AD.**

- **71,264 solar eclipses**
- **72,272 lunar eclipses**
- Based on the **John Irwin 2021 catalogue**.
- A searchable, filterable and sortable catalogue browser lets you explore this enormous historical and future dataset by eclipse type, date range, magnitude/coverage, Saros series and available location filters.

This long-term catalogue is one of the simulator's key features: it brings more than thirty millennia of solar and lunar eclipse events into one interactive astronomy environment.

---

## 🌍 Overview

**Eclipse Simulator — 3D Browser Edition** is an interactive web application for exploring the Earth, observing celestial bodies and investigating solar and lunar eclipses. The experience brings eclipse geometry into an explorable 3D environment, including 3D umbra and penumbra cones, ground-level drone observation, and visual details of totality such as the diamond ring and Baily's beads.

The application combines a CesiumJS 3D globe with a React interface and a Python astronomy backend. The frontend is responsible for the scene, camera, drone movement, time controls, user interface and visual presentation. The backend provides calculations that are not suitable for being duplicated in the browser: eclipse circumstances, the global central eclipse path, catalogue parsing and apparent celestial positions.

The project is designed around three complementary activities:

1. **Explore the Earth.** Navigate a geospatial 3D globe, move a drone over streamed terrain, choose observation perspectives and set precise observer coordinates.
2. **Explore the sky.** Advance or reverse astronomical time, select the Sun, Moon or planets, follow celestial targets and inspect live observational telemetry.
3. **Explore eclipses.** Inspect the 3D umbra and penumbra cones and their ground projection, observe eclipse geometry from the drone near the surface, explore the diamond-ring effect and Baily's beads, calculate local solar-eclipse circumstances, browse historical solar and lunar events, and display the central eclipse path on the globe.

The browser edition is intended for educational exploration, visual demonstration, astronomy enthusiasts, eclipse planning and continued development of the original simulator in a web-native environment.

> **Important distinction:** this repository contains the browser application, backend adapter, supporting assets and a collection of desktop-project patch/install scripts. It is not the complete Unreal Engine desktop project. The original Unreal application and the browser edition are related projects with different frontends and deployment requirements.

## ✨ Feature tour

### 🛰️ 1. Interactive Earth and terrain

- CesiumJS globe and camera integration.
- Cesium World Terrain and global imagery through Cesium ion.
- OpenStreetMap imagery fallback in the frontend.
- WGS84-based geospatial positioning.
- Terrain-aware observer and drone elevation handling.
- Blue Marble map fallback in the Location Placement interface.
- Camera movement from low altitude to a global Earth view.
- Map and scene interaction, including point selection and teleportation.
- Ground-level and aerial viewpoints for examining the terrain and eclipse environment.

Terrain and imagery are external streamed resources. A Cesium ion token is required for the ion-hosted terrain and imagery assets; the browser can still use the configured fallback imagery when ion resources are unavailable.

### 🚁 2. Drone flight

The browser scene includes a 3D drone model loaded from `frontend/public/meshes/drone.glb`.

The GLB contains the imported component hierarchy:

`DroneRoot → Body → Rotor_FL / Rotor_FR / Rotor_BL / Rotor_BR`

The rotor nodes are animated independently. Flight uses a local tangent frame to translate movement into geographic position changes.

The movement model includes:

- Forward and backward thrust.
- Left and right lateral movement.
- Independent vertical climb and descent.
- Acceleration and air drag.
- Braking when no thrust is applied.
- A configured maximum speed of 100 m/s.
- Boost input using Shift.
- Mouse-look control and camera zoom.
- Terrain-aware ground clearance and altitude telemetry.

The flight model is implemented in the browser frontend. It does not require the Python astronomy backend to integrate every movement frame.

### 🎥 3. Camera perspectives

The browser build defines six observation modes:

| Perspective | Description |
|---|---|
| **FOLLOW / Ground** | Chase-style camera following the drone near the surface. |
| **FPV** | First-person observation from the drone. |
| **CINEMATIC / Orbit** | An orbit-style camera mode. |
| **SATELLITE / Overhead** | Top-down view useful for map inspection and location selection. |
| **LEO** | Low Earth orbit mode configured at approximately 550 km altitude. |
| **GEO** | Geostationary-altitude mode using a circular two-body model whose angular rate matches Earth's rotation. |

The orbital modes are simplified circular-orbit visualisations. They are intended for interactive observation, not as high-fidelity spacecraft mission-design or perturbation models.

### ⏱️ 4. Astronomical time control

The time-control interface provides:

- Calendar navigation and direct date entry.
- Local mean solar time and UTC fields.
- Forward playback.
- Reverse playback.
- Pause and resume.
- Configurable simulation speed.
- A live simulation clock.
- A toolbar shortcut for quick playback control.

The default simulation rate in the frontend is 300 simulated seconds per real second. The time-control panel allows the user to change the playback multiplier.

**UTC and mean solar time are not the same thing.** The application derives mean solar time from the observer's longitude. It does not treat longitude-based solar time as a civil time zone and does not apply daylight-saving rules to it.

### ☀️ 5. Local solar eclipse circumstances

The local calculator evaluates solar-eclipse circumstances for the observer's current position and the requested date/time.

The structured response includes:

- Whether an eclipse is visible at the observer location.
- Eclipse type.
- Maximum time in UTC.
- Magnitude and obscuration percentage.
- Solar altitude and azimuth.
- Apparent solar and lunar radii.
- Angular separation and position angle.
- Available contact times (C1–C4).
- The original formatted calculation report.

The backend uses the original astronomy helper functions from the pinned upstream `Server.py` source. The adapter exposes a machine-readable HTTP response while retaining the original report text.

### 🗺️ 6. Global central eclipse path

The path calculator searches the selected UTC date and returns a GeoJSON `FeatureCollection`.

Where a central solar path exists, the frontend can display the returned geometry on the Cesium globe. The path interface exposes separate visibility switches for:

- The central shadow corridor / totality-annularity band.
- The central shadow axis.

The path is a calculated geographic result, not a decorative fixed-width line. The backend returns WGS84 ground geometry and associated path metadata.

A central band is only available for dates where a central solar eclipse path intersects Earth. A partial-only event does not produce a central totality/annularity corridor.

### 🌞 7. Live celestial positions

The backend endpoint `/api/v1/celestial/positions` calculates apparent, topocentric information for:

- Sun
- Moon
- Mercury
- Venus
- Mars
- Jupiter
- Saturn
- Uranus
- Neptune

For each body, the response includes available observational and geometric properties such as altitude and azimuth, observer-to-body distance, physical radius, angular diameter, right ascension, declination, direction and derivative telemetry, global ECEF position samples, and whether the apparent body is above the observer's horizon.

The frontend uses these samples to position celestial objects in the scene and interpolate their apparent motion between API updates.

**Reference-frame note:** for Jupiter, Saturn, Uranus and Neptune, the DE441 target names used by this implementation are planetary-system barycentres. The response identifies these using `position_reference`; they should not be mistaken for separate planet-centre SPK solutions.

Saturn also includes ring-orientation telemetry derived from the adopted pole model.

### 🔭 8. Optics and telescope interaction

The browser interface provides target selection for the Sun, Moon and planets, with camera tracking and optical field-of-view controls.

Available interaction includes:

- Selecting a celestial target.
- Releasing target tracking with the Free option.
- Adjusting camera field of view numerically or with a slider.
- Zooming in and out.
- Fitting a selected target to viewport width or height.
- Resetting the field of view.
- Reading live target telemetry.

The application uses physical body radii and observer distances from the astronomy backend for apparent angular size. It does not enlarge planets artificially; distant objects can therefore be very small at wide fields of view.

### 📚 9. Solar and lunar eclipse catalogue

The catalogue browser supports both solar and lunar events.

The catalogue is built around the John Irwin 2021 catalogue and covers **71,264 solar eclipses** and **72,272 lunar eclipses**, spanning **13,000 BC to 17,000 AD** — a total of **143,536 eclipse events**. Its searchable, filterable and sortable interface makes this extensive dataset practical to explore.


**Solar eclipse classes:** Total, Annular, Hybrid and Partial.

**Lunar eclipse classes:** Penumbral Partial, Penumbral Total, Umbral Partial, Umbral Total and Umbral Central.

Catalogue capabilities include:

- Solar / lunar catalogue switching.
- Filtering by eclipse type.
- Minimum and maximum year.
- Date and magnitude/coverage sorting.
- Saros series filtering.
- Location-related filters for solar catalogue entries.
- Country selection where the corresponding data is available.
- Server-side pagination.
- Event details.
- Navigation to a selected event in the simulator.
- City visibility details when the original city dataset and solver are available.

The catalogue parser reads the original text catalogue format and preserves fields used by the upstream application, including Saros identifiers, magnitude information and Besselian coefficients for solar events.

The original catalogue data files are not included in the Git repository; see [Required scientific data](#-required-scientific-data).

### 📍 10. Location Placement

The Location Placement interface can be used to set the observer or drone location.

It supports:

- Search by city or country through the backend city index.
- Browser geolocation where the browser grants permission.
- Manual latitude and longitude entry.
- Decimal degrees.
- Degrees and decimal minutes.
- Degrees, minutes and seconds.
- North / South and East / West hemisphere selection.
- Altitude entry.
- Map click to select coordinates.
- Map drag to pan.
- Cursor-anchored mouse-wheel zoom.
- Zoom buttons.
- Applying the selected location to the active simulator.

The city search uses `CountryPoints.csv` on the backend. The city dataset is not bundled into the browser JavaScript.

### 🔖 11. Browser bookmarks and preferences

The browser application provides a bookmark manager. Bookmarks are stored in browser local storage and can be exported and imported.

Simulator preferences are also stored locally in the browser. Settings include display mode and quality preset, terrain quality and tile cache configuration, frame-rate limit and resolution scale, brightness and scene lighting, ground atmosphere and water effect, drone visibility and Hide UI, mouse sensitivity and default field of view, Cesium ion token, and default start latitude, longitude and altitude offset.

These are browser-local preferences. They are not synchronised to a user account or shared automatically between devices.

### 🎞️ 12. Video and screenshot export

The export interface supports two recording workflows:

| Mode | Purpose |
|---|---|
| **Timelapse** | Record a selected UTC interval while the simulation advances at a configured multiplier. |
| **Live recording** | Record the current scene manually. |

The code provides controls for 1920 × 1080 and 3840 × 2160 output, 30 or 60 FPS selection, automatic format selection, WEBM or MP4 when supported by the browser, UTC start/stop times, timelapse speed, observer position, camera target and FOV, drone visibility in the recording, and still-image screenshots.

Video capture uses browser media APIs, including `canvas.captureStream()` and `MediaRecorder`. Actual format availability depends on the browser and operating system. MP4 is not guaranteed.

The recorded output is a capture of the Cesium scene, not a recording of the HTML menus.

### 🧭 13. Help search and in-app guide

The Help interface includes searchable entries and guide sections for the main browser controls. It also distinguishes controls that exist in the Unreal desktop project but have not been ported to the browser edition.

This is intentional: the web UI should not advertise inactive controls as working features.


---

## 🧩 Architecture

The application is split into two independently understandable layers:

- **Frontend:** the interactive 3D experience and browser interface.
- **Backend:** ephemeris access, eclipse calculations, catalogue parsing and city-visibility calculations.

```text
┌───────────────────────────────────────────────────────────────┐
│                        Web Browser                             │
│   React 19 + TypeScript + Vite                                │
│   ┌───────────────────────────────────────────────────────┐   │
│   │ CesiumJS Viewer                                       │   │
│   │ 3D Earth · Terrain · Drone · Camera · Celestial Meshes │   │
│   └───────────────────────────────────────────────────────┘   │
│   UI: Time · Location · Optics · Catalogue · Settings         │
│                         HTTP / JSON                            │
└───────────────────────────────┬───────────────────────────────┘
                                │ /api/v1/...
                                ▼
┌───────────────────────────────────────────────────────────────┐
│                    Python 3.11 / FastAPI                      │
│  ┌─────────────────────┐   ┌────────────────────────────────┐ │
│  │ Eclipse Engine      │   │ Celestial Positions             │ │
│  │ Original Server.py  │   │ Skyfield + JPL DE441            │ │
│  │ safely loaded       │   │ Topocentric apparent positions  │ │
│  └─────────────────────┘   └────────────────────────────────┘ │
│  Eclipse Catalogue · City Visibility · Location Search        │
│  DE441 · finals2000A · catalogue text files                   │
└───────────────────────────────────────────────────────────────┘
```

### Why a Python backend?

The original astronomy implementation already contains numerical procedures used by the desktop application. Keeping those calculations in Python avoids a second, divergent implementation in TypeScript and allows the browser to request structured results over HTTP.

### Safe loading of the original astronomy source

The original desktop `Server.py` was written as a long-running UDP service. Importing it normally would execute top-level startup code, bind sockets, start listeners and enter its original service loop.

The web backend therefore does **not** import the file as a normal Python module. `backend/app/engine.py` parses the pinned source using Python's AST and evaluates only approved imports, literal constant assignments, function definitions and class definitions. The original UDP startup and infinite-loop code are excluded.

The backend also checks the Git blob SHA of the original source before loading it. This prevents a different or silently modified `Server.py` from being treated as the reviewed source.

### HTTP API instead of the legacy UDP bridge

The browser communicates with FastAPI using JSON HTTP requests. It does not use the original Unreal-to-Python UDP packet protocol.

The backend retains a shared lock around access to Skyfield objects and original solver functions. This avoids concurrent mutation of shared astronomy state when API requests overlap.

## 🪐 Astronomy and data model

### Ephemeris

The browser starter defaults to **JPL DE441** and validates celestial-position requests to -13200–17191 using astronomical year numbering (year 0 = 1 BCE).

The ephemeris file is loaded through Skyfield. The Earth-orientation file `finals2000A.all` is also required by the configured timescale.

The backend can be configured to download missing ephemeris files, but the recommended deployment workflow is to stage them deliberately and keep automatic downloads disabled in production.

### Apparent celestial positions

The celestial endpoint computes apparent observer-to-body positions using a WGS84 observer location and the loaded Skyfield ephemeris. The observer input includes latitude, longitude, elevation and UTC date/time.

The backend calculates a set of time samples around the requested instant. The frontend uses those samples to interpolate scene positions between API updates. This is especially important when the simulation clock is accelerated.

### Local eclipse circumstances

The local eclipse calculator searches around the requested instant, refines the closest Sun–Moon separation and solves the available contact times. The result is tied to the selected observer location and elevation.

The result should be interpreted with the configured ephemeris, time-scale assumptions and source solver in mind. It is not a guarantee of observational conditions such as cloud cover, visibility obstruction or atmospheric transparency.

### Global path geometry

The global path endpoint evaluates the selected date, searches for the central event and returns GeoJSON geometry derived from the original shadow-path calculation and a WGS84 ground corridor.

The path overlay is a geographic visualisation of the returned central path. It should not be confused with the full physical 3D umbra/penumbra cone renderer available in the original Unreal desktop edition.

### Catalogue times and calendars

The catalogue reader supports negative years and the historical solar/lunar catalogue formats. It includes calendar and ΔT conversion logic required to interpret the source catalogue records.

Historical and far-future eclipse dates are subject to the underlying catalogue, Earth-rotation model and ephemeris uncertainties. The fact that the catalogue spans a long interval does not imply uniform second-level predictive accuracy throughout that interval.

### Planetary-system barycentres

The selected DE441 targets for Jupiter, Saturn, Uranus and Neptune correspond to planetary-system barycentres in this implementation. The API labels those results accordingly. They are useful for the browser's planetary observation scene, but should not be described as separate high-precision planet-centre ephemerides.

---

## 🛠️ Getting started

### Requirements

| Component | Requirement |
|---|---|
| Operating system | Windows, macOS or Linux for local development; Linux is used by the supplied Docker/CI setup. |
| Node.js | Node.js 22 recommended (the GitHub Pages workflow uses Node 22). |
| npm | npm compatible with the installed Node.js version. |
| Python | Python 3.11 for the backend and Docker runtime. |
| Browser | A modern WebGL-capable browser with support for CesiumJS and required MediaRecorder features. |
| GPU | A GPU capable of running a real-time CesiumJS 3D scene. |
| Network | Internet access for Cesium ion terrain/imagery and any browser-loaded remote map resources. |
| Scientific data | DE441 and `finals2000A.all`; original catalogue/source data for the corresponding features. |

### 1. Clone the repository

```bash
git clone https://github.com/Dragos112358/Eclipse-Simulator-3D-Browser.git
cd Eclipse-Simulator-3D-Browser
```

The browser application is inside `eclipse-web-starter/`.

### 2. Install frontend dependencies

```bash
cd eclipse-web-starter/frontend
npm install
```

### 3. Configure the frontend environment

Create a `.env` file in `eclipse-web-starter/frontend/` (copy the example if needed):

```bash
cp .env.example .env
```

The frontend supports:

```dotenv
VITE_CESIUM_ION_TOKEN=
VITE_API_BASE=
```

`VITE_CESIUM_ION_TOKEN` is optional at build time, but a working Cesium ion token is needed for the ion-hosted terrain and imagery assets configured by the application.

`VITE_API_BASE` is optional. Leave it empty when the frontend and API are served from the same origin. Set it to the backend origin when the frontend is served separately.

**Vite environment variables are embedded into the client bundle.** Do not put database passwords, private API keys or other server secrets in variables prefixed with `VITE_`. Use a Cesium ion token scoped to the intended application/domain and review its allowed assets and permissions.

### 4. Install backend dependencies

Open a second terminal:

```bash
cd eclipse-web-starter/backend
python -m venv .venv
```

Activate the environment:

**Windows PowerShell**

```powershell
.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

Install requirements:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 5. Install the pinned original astronomy source and catalogue files

The backend requires the original `Server.py` source and configured scientific data files. See [Required scientific data](#-required-scientific-data).

### 6. Start the backend

From `eclipse-web-starter/backend/`:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API should become available at:

- API root: `http://127.0.0.1:8000/`
- Health (process): `http://127.0.0.1:8000/health/live`
- Health (ready): `http://127.0.0.1:8000/health/ready`
- Interactive API docs: `http://127.0.0.1:8000/docs`

Readiness returns HTTP 503 when the astronomy engine could not initialize. This is expected until the required original source and ephemeris data are present.

### 7. Start the frontend

From `eclipse-web-starter/frontend/`:

```bash
npm run dev -- --host 127.0.0.1
```

Open the local URL printed by Vite (normally `http://127.0.0.1:5173/`).

### 8. Build the frontend

```bash
npm run build
```

The build script runs TypeScript project checks and then Vite (`tsc -b && vite build`). The production output is written to `frontend/dist/`.

---

## 📦 Required scientific data

The Git repository intentionally does not commit the large ephemeris kernels and original catalogue datasets. They must be staged outside the frontend bundle.

### Data files

| File | Purpose | Default location |
|---|---|---|
| `de441.bsp` | JPL planetary/lunar ephemeris used by the backend | `eclipse-web-starter/data/` |
| `finals2000A.all` | Earth-orientation parameters used by the Skyfield timescale | `eclipse-web-starter/data/` |
| `Server.py` | Pinned original astronomy implementation used by the safe loader | `eclipse-web-starter/backend/original/Server.py` |
| `Eclipse_de_soare.txt` | Original solar eclipse catalogue | `eclipse-web-starter/backend/original/Content/Encoder/` |
| `Eclipse_de_luna.txt` | Original lunar eclipse catalogue | `eclipse-web-starter/backend/original/Content/Encoder/` |
| `CountryPoints.csv` | City coordinate/elevation dataset used by location search and city visibility | `eclipse-web-starter/backend/original/Content/Encoder/` |

### Download the ephemerides

From `eclipse-web-starter/`:

```bash
python scripts/fetch-ephemerides.py --directory ./data
```

The script uses Skyfield's loader to download `de441.bsp` and `finals2000A.all`. It reports files that are already present and skips downloading them again.

The default `.env.example` expects the data directory to be `./data` when starting from the `eclipse-web-starter/` root. For a different location, set `ECLIPSE_DATA_DIR` to the directory containing both files.

### Download the original catalogue files

From `eclipse-web-starter/`:

```bash
bash scripts/fetch-upstream-catalogs.sh
```

The script downloads the original catalogue and city files from a pinned upstream commit, then verifies each file against its expected Git blob SHA. Files are placed in `backend/original/Content/Encoder/`.

The script fetches `Eclipse_de_soare.txt`, `Eclipse_de_luna.txt` and `CountryPoints.csv`.

If the script reports a SHA mismatch, do not ignore it or use the downloaded files as trusted input. Investigate the changed upstream content first.

### Obtain the pinned original `Server.py`

The backend safe loader expects the exact source revision documented in `backend/original/SOURCE_ORIGIN.md`.

Use the included fetch script:

```bash
bash scripts/fetch-upstream-server.sh
```

A Windows PowerShell equivalent is also included:

```powershell
.\scripts\fetch-upstream-server.ps1
```

The backend checks the Git blob SHA at startup. If the file does not match the pinned version, initialization fails with an explicit error.

### Keep the scientific data separate from static assets

Do not copy `.bsp` files or the full city/catalogue datasets into `frontend/public/`. They are backend data, not browser assets. The frontend should receive only the structured results it needs through the API.

---

## ⚙️ Configuration

The backend reads environment variables at startup.

| Variable | Default | Description |
|---|---|---|
| `ECLIPSE_DATA_DIR` | `./data` | Directory containing the ephemeris and Earth-orientation files. |
| `ECLIPSE_EPHEMERIS` | `de441.bsp` | Skyfield ephemeris filename. |
| `ECLIPSE_FINALS_FILE` | `finals2000A.all` | Earth-orientation data filename. |
| `ECLIPSE_ALLOW_DOWNLOAD` | `0` | Allow the backend to download missing ephemeris files at startup. |
| `ECLIPSE_ORIGINAL_SERVER` | Backend's `original/Server.py` | Path to the pinned upstream astronomy source. |
| `ECLIPSE_CATALOG_DIR` | `backend/original/Content/Encoder/` | Directory containing the original eclipse catalogue and city files. |
| `ECLIPSE_FRONTEND_DIR` | `./static` | Static frontend directory when FastAPI serves the built app. |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed browser origins. |

Example backend environment:

```dotenv
ECLIPSE_DATA_DIR=./data
ECLIPSE_EPHEMERIS=de441.bsp
ECLIPSE_FINALS_FILE=finals2000A.all
ECLIPSE_ALLOW_DOWNLOAD=0
ECLIPSE_ORIGINAL_SERVER=./original/Server.py
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

### Production recommendation

Set `ECLIPSE_ALLOW_DOWNLOAD=0` in production and stage the scientific data deliberately. This avoids an application startup unexpectedly downloading large data files and makes deployments reproducible.

Set `CORS_ORIGINS` to the exact frontend origins that should be allowed to call the API. Do not leave broad origins in a public deployment unless that is intentional.

---

## 🐳 Docker deployment

The starter includes a single-container Dockerfile and `docker-compose.yml`. The image builds the frontend and then serves the generated static files and FastAPI API from one Python runtime.

### 1. Prepare data

Download the ephemerides and original source/catalogue data first.

The host data directory must contain:

```text
data/
├── de441.bsp
└── finals2000A.all
```

The backend original files should remain in their repository paths.

### 2. Configure environment

From `eclipse-web-starter/`:

```bash
cp .env.example .env
```

Set at least the host path for the ephemerides and, where required, the Cesium ion token.

### 3. Build and launch

```bash
docker compose build
docker compose up -d
```

Open `http://localhost:8000/` and check readiness:

```bash
curl http://localhost:8000/health/ready
```

### Docker notes

- The container exposes port `8000`.
- The compose file mounts the host data directory read-only at `/opt/eclipse/data`.
- `ECLIPSE_ALLOW_DOWNLOAD` is set to `0` in the supplied compose configuration.
- `VITE_CESIUM_ION_TOKEN` is a build argument because Vite embeds it in the browser build.
- The supplied compose file configures a local CORS origin; revise it if the deployment origin changes.
- Use one Uvicorn worker for this configuration. The astronomy engine and its shared Skyfield state are process-local and protected by an in-process lock; multiple workers would each initialise their own engine.

---

## 🌐 GitHub Pages deployment

A workflow is included at `eclipse-web-starter/.github/workflows/pages.yml`. It builds the Vite frontend and deploys `frontend/dist/` to GitHub Pages when frontend files or the workflow change on `main`, or when manually triggered.

### Configure repository variables

In GitHub, open **Settings → Secrets and variables → Actions → Variables** and configure:

| Variable | Purpose |
|---|---|
| `VITE_API_BASE` | Public base URL of the separately hosted FastAPI backend. |
| `VITE_CESIUM_ION_TOKEN` | Cesium ion token embedded into the browser bundle. |

For a GitHub Pages project site, the workflow sets `VITE_BASE=/<repository-name>/`.

The frontend is static, so **GitHub Pages does not host the Python API**. A backend must be deployed separately and `VITE_API_BASE` must point to it. Configure the backend's `CORS_ORIGINS` to include the exact GitHub Pages origin.

The Pages workflow does not deploy the FastAPI backend.

---

## 🔌 API reference

All endpoints are defined by FastAPI in `backend/app/main.py`. Open `/docs` on a running backend for the live OpenAPI schema.

### Health endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health/live` | Confirms that the API process is alive. |
| `GET` | `/health/ready` | Confirms that the astronomy engine has initialized and reports the loaded ephemeris. |

### Eclipse calculations

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/eclipse/local` | Calculate local solar-eclipse circumstances for a date/time and observer location. |
| `POST` | `/api/v1/eclipse/path` | Calculate a global central solar-eclipse path for a UTC date/time. |

Example local calculation:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/eclipse/local \\
  -H "Content-Type: application/json" \\
  -d '{
    "date": "2026-08-12",
    "latitude": 41.64714,
    "longitude": -0.88565,
    "elevation_m": 230,
    "hour": 12,
    "minute": 0,
    "second": 0,
    "language": "English"
  }'
```

Example path calculation:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/eclipse/path \\
  -H "Content-Type: application/json" \\
  -d '{
    "date": "2026-08-12",
    "hour": 12,
    "minute": 0,
    "second": 0
  }'
```

The path response is a GeoJSON `FeatureCollection`. When no central path intersects Earth on the selected date, the endpoint can return an empty feature list and an explanatory message.

### Celestial positions

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/celestial/positions` | Return apparent positions and telemetry for the supported celestial bodies. |

The request contains UTC date/time and observer latitude, longitude and elevation. The year is validated against the DE441 range (-13200–17191, astronomical year numbering; year 0 = 1 BCE).

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/celestial/positions \\
  -H "Content-Type: application/json" \\
  -d '{
    "year": 2026,
    "month": 8,
    "day": 12,
    "hour": 12,
    "minute": 0,
    "second": 0,
    "latitude": 41.64714,
    "longitude": -0.88565,
    "elevation_m": 230
  }'
```

### Location search

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/location/search?q=<query>&limit=12` | Search city and country names in `CountryPoints.csv`. |

The query must contain at least two characters. The result includes city, country, latitude, longitude and elevation.

### Eclipse catalogue

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/eclipse/catalog` | Filter, sort and paginate solar or lunar catalogue events. |
| `GET` | `/api/v1/eclipse/catalog/countries` | Return the available country names. |
| `GET` | `/api/v1/eclipse/catalog/{event_id}/details` | Return event details and city-visibility summary metadata. |
| `GET` | `/api/v1/eclipse/catalog/{event_id}/cities` | Return a paginated, searchable list of cities for the event. |

The catalogue query supports parameters including `kind` (`solar` or `lunar`), `min_year`, `max_year`, `sort` (`date_asc`, `date_desc`, `coverage_desc` or `magnitude_desc`), `types`, `saros`, `offset`, `limit`, `location` (`all`, `drone` or `country`), `latitude`, `longitude`, `elevation_m` and `country`.

Example:

```text
/api/v1/eclipse/catalog?kind=solar&min_year=2026&max_year=2030&sort=date_asc&types=total,annular&offset=0&limit=50
```

The catalogue endpoints depend on the original catalogue text files. City rows additionally depend on the original `CountryPoints.csv` and the city solvers in the pinned `Server.py` source. If those resources are unavailable, the API reports an explicit unavailable state.

---

## 🎮 Controls

The browser interface provides keyboard, mouse and in-app controls. The following table describes the primary flight bindings used by the frontend.

### Drone movement

| Key | Action |
|---|---|
| `W` | Fly forward. |
| `S` | Fly backward. |
| `A` | Move left. |
| `D` | Move right. |
| `E` | Climb. |
| `Q` | Descend. |
| `Shift` | Boost thrust. |

### Mouse and scene interaction

| Input | Action |
|---|---|
| Hold left mouse button and move | Control the drone's look direction in free-flight modes. |
| Mouse wheel | Adjust scene/optical zoom when the pointer is not over an interactive panel. |
| Click a location in the Cesium scene | Teleport/select the observer location according to the active scene interaction. |
| Click a celestial body | Select it for live astronomical telemetry. |
| Right-click in the scene | Select a celestial body where picking succeeds; this is separate from the left-click teleport action. |

### Interface controls

The in-app toolbar and menus expose controls for the main menu, top-down/satellite view, play/pause, Time Control, Eclipse Catalogue, Location Placement, Optics & Telescope, Live Telemetry, Settings / Performance, local solar circumstances, global eclipse path, bookmarks, Help search and video/screenshot export.

Use the in-app Help interface for current labels and contextual explanations. Some shortcut labels and panel layouts may change as the browser edition evolves.

---

## 📂 Repository structure

```text
Eclipse-Simulator-3D-Browser/
│
├── README.md
├── apply_city_teleport.py
├── fix_celestial_click.py
├── install_location_placement.py
├── install_optics_telescope.py
├── install_time_control.py
├── upgrade_location_map_navigation.py
│
└── eclipse-web-starter/
    ├── README.md
    ├── Dockerfile
    ├── docker-compose.yml
    ├── .env.example
    ├── backend/
    │   ├── app/
    │   │   ├── main.py
    │   │   ├── settings.py
    │   │   ├── engine.py
    │   │   ├── celestial.py
    │   │   ├── catalog.py
    │   │   └── city_visibility.py
    │   ├── original/
    │   │   ├── SOURCE_ORIGIN.md
    │   │   └── LICENSE
    │   ├── tests/
    │   └── requirements.txt
    ├── frontend/
    │   ├── public/
    │   │   ├── meshes/drone.glb
    │   │   └── textures/planets/
    │   ├── src/
    │   │   ├── App.tsx
    │   │   ├── api.ts
    │   │   ├── celestial-textures.ts
    │   │   ├── components/
    │   │   │   ├── bookmarks/
    │   │   │   ├── eclipse-catalog/
    │   │   │   ├── help-search/
    │   │   │   └── location-placement/
    │   │   ├── simulator-menus.css
    │   │   └── style.css
    │   ├── package.json
    │   ├── vite.config.ts
    │   └── README-RO.txt
    ├── scripts/
    │   ├── fetch-ephemerides.py
    │   ├── fetch-upstream-catalogs.sh
    │   ├── fetch-upstream-server.sh
    │   └── fetch-upstream-server.ps1
    └── .github/workflows/
        ├── backend-tests.yml
        └── pages.yml
```

The tree highlights the main maintained application files. The repository also contains additional focused fix scripts, upgrade scripts, patch notes and backup artifacts.

### Root-level Python scripts

The scripts at the repository root are primarily targeted patch/install utilities for an existing compatible project workspace. They are not the normal application entry points.

| Script | Purpose |
|---|---|
| `install_location_placement.py` | Installs the Location Placement component and API integration into a compatible workspace. |
| `install_optics_telescope.py` | Applies the Optics & Telescope interface patch. |
| `install_time_control.py` | Installs the Time Control interface patch. |
| `upgrade_location_map_navigation.py` | Upgrades Location Placement map panning and cursor-anchored zoom. |
| `apply_city_teleport.py` | Applies city-selection / teleport integration. |
| `fix_celestial_click.py` | Applies a Cesium celestial-picking fix. |

These scripts search for expected project files and source anchors before writing changes. Some create backups outside the project directory. Read each script's header and output before running it: they are designed for a compatible existing workspace, not as generic commands for every clone.

---

## 🧪 Tests and CI

### Backend tests

From `eclipse-web-starter/backend/`:

```bash
python -m pytest -q
```

The tests include checks for solar and lunar catalogue parsing, Julian Date/calendar conversion round trips, catalogue filtering/sorting/pagination, explicit handling of missing catalogue data, city-visibility adapter indexing and search, pinned `CountryPoints.csv` content hash and record structure, and safe AST loading that excludes original top-level UDP loops and socket startup.

### Python syntax compilation

```bash
python -m compileall -q app tests
```

### Frontend production build

From `eclipse-web-starter/frontend/`:

```bash
npm run build
```

This runs TypeScript's project build check and Vite production bundling.

### Continuous integration

The repository includes a backend tests workflow that runs on relevant backend pushes and pull requests using Python 3.11, and a GitHub Pages workflow that builds and deploys the frontend when relevant frontend files change on `main`, or when manually dispatched.

The Pages workflow does not deploy the FastAPI backend.

---

## ⚠️ Current scope and limitations

The browser edition is an active port and has a deliberately narrower feature set than the native Unreal application.

### Features not yet ported from the Unreal edition

The in-app Help guide explicitly identifies several desktop capabilities that are not currently exposed as functioning browser controls:

- The physical 3D umbra and penumbra cone renderer.
- The corresponding full 3D ground-projection geometry.
- Umbra and penumbra colour customisation.
- Dedicated weather controls such as fog, rain and snow.
- The desktop constellation artwork, celestial grids and extended overlay controls.
- Dedicated solar-filter, diamond-ring and corona intensity controls.
- Moon-surface flight mode.
- The original desktop multi-entry saved-location library (the browser version has its own bookmark manager and persistent launch settings).

The browser experience includes the physical 3D umbra and penumbra cone visualisation, 3D ground-projection geometry, drone-based observation from near ground level, and the diamond-ring and Baily's beads effects. These are part of the interactive eclipse-observation experience, rather than being limited to a 2D central eclipse path overlay.

### Data availability

- The JPL ephemeris and Earth-orientation files are not committed to this repository.
- The original solar/lunar catalogue text files and city dataset are fetched separately.
- The backend checks the pinned `Server.py` source revision.
- Catalogue and city endpoints cannot return real data until their source files are staged.
- City visibility uses the original solver and dataset; it should not be interpreted as a complete gazetteer of every settlement on Earth.

### Ephemeris range

The browser starter defaults to DE441 and validates celestial-position requests to **-13200–17191**. Do not advertise the browser edition as supporting the full 13,000 BC–17,000 AD desktop Full Edition range without changing the configured kernel, validation rules and data pipeline.

### Accuracy and interpretation

Astronomical accuracy depends on the selected ephemeris, source solver, time scales, Earth-orientation inputs and observer data. Historical and far-future dates have additional uncertainties, particularly from Earth's long-term rotational history.

The orbital camera modes are simplified visual modes, not a full numerical spacecraft simulator. Weather, cloud cover and local obstructions are not evaluated by the eclipse calculator.

### Browser and rendering constraints

- CesiumJS needs a WebGL-capable browser and capable GPU for smooth interaction.
- Terrain/imagery streaming requires network access and valid provider configuration.
- Browser media recording depends on supported codecs and the browser's `MediaRecorder` implementation.
- High-resolution recording can consume substantial GPU memory, system memory and disk space.
- A public Cesium ion token is embedded in the frontend bundle at build time. Restrict its allowed domains/assets and never treat it as a server secret.

---

## 🧰 Troubleshooting

<details>
<summary><b>The globe loads, but terrain or imagery is missing</b></summary>

Check that the browser has network access, `VITE_CESIUM_ION_TOKEN` contains a valid token if using Cesium ion resources, the token is authorised for the required terrain and imagery assets, and the browser developer console does not show Cesium ion or WebGL errors. Confirm that the configured OSM fallback is reachable if ion imagery is unavailable.

A missing Cesium terrain token does not imply that the Python astronomy calculations are broken; those are separate application layers.

</details>

<details>
<summary><b>The frontend displays API errors or a 503 response</b></summary>

Check backend readiness:

```bash
curl http://127.0.0.1:8000/health/ready
```

A 503 response means the engine did not finish initialisation. Verify that `backend/original/Server.py` exists and matches the pinned Git blob, `ECLIPSE_DATA_DIR` points to a directory containing `de441.bsp`, `finals2000A.all` exists in the same data directory, the backend process has read permission for the files, and the configured filenames match the files staged.

Read the backend terminal output for the original startup exception.

</details>

<details>
<summary><b>The eclipse catalogue is empty or reports unavailable data</b></summary>

The catalogue text files are not bundled in the normal source tree. From `eclipse-web-starter/`, run:

```bash
bash scripts/fetch-upstream-catalogs.sh
```

Then restart the backend and check the catalogue endpoint again.

</details>

<details>
<summary><b>The city search or city visibility list is unavailable</b></summary>

Verify that `CountryPoints.csv` is present in `backend/original/Content/Encoder/CountryPoints.csv`. Also verify that the pinned `Server.py` source is present and the backend has initialised. City visibility uses the original city solvers; it is not produced by a frontend-only approximation.

</details>

<details>
<summary><b>The browser cannot find the drone model</b></summary>

The frontend loads the model from `/meshes/drone.glb`. Confirm that the file exists at `frontend/public/meshes/drone.glb`.

With Vite running locally, open `http://127.0.0.1:5173/meshes/drone.glb`. The browser should receive the GLB asset, not the Vite HTML fallback page.

</details>

<details>
<summary><b>Video export reports that a format is unsupported</b></summary>

The browser decides which MediaRecorder MIME types it supports. Try AUTO format selection, WEBM where available, a current browser release, or a lower recording resolution if the scene runs out of GPU or memory resources.

MP4 encoding is not guaranteed by the application; codec support varies across browser builds and operating systems.

</details>

<details>
<summary><b>GitHub Pages shows the frontend but eclipse data does not work</b></summary>

GitHub Pages hosts static files only. It does not run FastAPI. Deploy the backend separately, set the Pages variable `VITE_API_BASE` to the backend's public URL, and add the GitHub Pages origin to the backend's `CORS_ORIGINS`.

</details>

---

## 🧑‍💻 Development notes

### Frontend

The frontend is a Vite application. Its principal dependencies are React 19, React DOM 19, TypeScript 5.7, CesiumJS 1.140, Vite 6, the Vite React plugin and the Vite static-copy plugin for Cesium workers, assets, widgets and third-party runtime files.

Cesium's runtime assets are copied into the production bundle under the configured `cesium/` base path. The Vite config also deduplicates Cesium engine packages to avoid loading inconsistent internal copies.

Useful commands:

```bash
npm run dev
npm run build
npm run preview
```

### Backend

The backend is a FastAPI application served with Uvicorn. Its principal runtime dependencies include Skyfield, jplephem, NumPy, sgp4, Pydantic and GeoPy. Pytest and httpx are included for tests.

Useful commands:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
python -m pytest -q
python -m compileall -q app tests
```

### API concurrency

The current Docker configuration starts a single Uvicorn worker. The engine serializes access to its shared Skyfield state using a lock. If you change worker count or introduce background tasks/processes, review the lifecycle and data-loading model carefully; each process would have its own engine state.

### Keep upstream source and data pinned

The project records the upstream `Server.py` origin and verifies its exact source blob. Catalogue download scripts similarly pin and verify the source data. If updating the upstream source or data, update the expected hashes and tests/documentation together.

---

## 🔗 Related projects

The browser edition is part of a wider project lineage.

| Project | Role | Technology |
|---|---|---|
| [3D Eclipse Simulator](https://github.com/Dragos112358/Eclipse-Simulator-3D) | Original interactive desktop application and source astronomy implementation | Unreal Engine 5, C++, Cesium for Unreal, Python/Skyfield |
| **[Eclipse Simulator 3D Browser](https://github.com/Dragos112358/Eclipse-Simulator-3D-Browser)** | Browser-based 3D application and HTTP astronomy adapter | React, TypeScript, CesiumJS, FastAPI, Skyfield |
| [EclipseKit](https://github.com/Dragos112358/EclipseKit) | Reusable Python eclipse-calculation library | Python, Skyfield and scientific computing tools |

The browser edition is not a replacement for the Unreal application. It explores a web-native rendering and interaction path while retaining selected numerical calculations and data formats from the original project.

---

## 🙏 Credits
### Software and scientific infrastructure

- [CesiumJS](https://cesium.com/platform/cesiumjs/) and [Cesium ion](https://ion.cesium.com/) for the web globe, terrain and imagery infrastructure.
- [Skyfield](https://rhodesmill.org/skyfield/) by Brandon Rhodes for astronomical calculations.
- [NASA/JPL NAIF](https://naif.jpl.nasa.gov/) for planetary ephemeris data.
- [IERS](https://www.iers.org/) for Earth-orientation data.
- [FastAPI](https://fastapi.tiangolo.com/), [Pydantic](https://docs.pydantic.dev/), [NumPy](https://numpy.org/), [GeoPy](https://geopy.readthedocs.io/), [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vite.dev/) and [Docker](https://www.docker.com/).

### Astronomy catalogues and visual assets

The project lineage uses source material and datasets including the historical solar eclipse catalogue compiled by John Irwin, HYG star database by David Nash / Astronexus, NASA Scientific Visualization Studio imagery, NASA and USGS planetary/lunar data products, SolarSystemScope planetary textures, OpenStreetMap map data and Nominatim geocoding, Stellarium western sky-culture constellation artwork, and the DJI FPV 3D model credited in the project asset documentation.

Exact asset attribution and licence details should be reviewed in the relevant upstream/project licence and attribution files before redistributing assets independently. The browser frontend also includes its own third-party credits interface.

---

## 🤝 Contributing

Contributions are welcome, especially in browser compatibility, CesiumJS rendering and camera improvements, astronomy API tests and validation, catalogue parsing and data integrity, accessibility, documentation, reproducible demos, and deployment.

### Suggested contribution workflow

1. Fork the repository.
2. Create a focused feature or fix branch.
3. Keep frontend and backend changes separated where practical.
4. Add or update tests for changes to scientific calculations or API behaviour.
5. Run the backend test suite and frontend production build.
6. Document any new external data requirement or environment variable.
7. Open a pull request with a clear explanation and test results.

For changes that touch the original astronomy source or pinned datasets, include the source revision and updated verification hashes. Avoid silently replacing scientific inputs.

---

## 📜 License

The repository contains an Apache License 2.0 copy for the original astronomy source adapter. Consult the repository's `LICENSE`, `NOTICE` (where present), `backend/original/LICENSE`, third-party attribution material and the licence of each bundled or downloaded asset before redistribution.

Third-party data, imagery, textures, models, map tiles and software dependencies may be subject to their own licences and attribution requirements. The existence of an Apache-licensed source file does not automatically relicense every external asset.

---

<div align="center">

**Explore the Earth. Follow the sky. Understand the geometry of eclipses.**

🌑 ☀️ 🌍 🌙

[Back to top](#-eclipse-simulator--3d-browser-edition)

</div>
