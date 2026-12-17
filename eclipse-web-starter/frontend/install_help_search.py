#!/usr/bin/env python3
"""Install the browser-edition Help & Quick Search menu.

Run from eclipse-web-starter/frontend:
    python3 install_help_search.py

The installer only edits src/App.tsx and creates two Help Search component files.
It makes timestamped backups, validates every required anchor before writing,
uses atomic file replacement, and is safe to run more than once.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARKER = "HELP_SEARCH_WEB_V1"

HELP_COMPONENT = r'''import { useMemo, useState } from 'react';
import './help-search.css';

export type HelpNavigation = {
  target: 'settings' | 'time' | 'optics' | 'location' | 'camera' | 'live' | 'catalog' | 'map' | 'export' | 'local-data';
  section?: 'performance' | 'cesium' | 'flight' | 'location' | 'shadows' | 'credits';
};

type HelpEntry = {
  title: string;
  description: string;
  keywords: string;
  category: 'PERFORMANCE' | 'FLIGHT' | 'ASTRONOMY' | 'MAP & LOCATION' | 'EXPORT' | 'INTERFACE';
  navigation?: HelpNavigation;
  availability: 'AVAILABLE' | 'PARTIAL' | 'NOT IN WEB EDITION';
  availabilityNote?: string;
};

type Props = {
  onClose: () => void;
  onNavigate: (destination: HelpNavigation) => void;
};

const HELP_ENTRIES: HelpEntry[] = [
  {
    title: 'Graphics Settings & FPS',
    description: 'Choose a performance preset, cap the frame rate, change the Cesium render resolution, tune terrain detail and tile cache, and adjust scene brightness.',
    keywords: 'fps frame rate lag stutter slow graphics quality performance resolution scale terrain lod cache tiles brightness setari grafice performanta sacadeaza rezolutie calitate teren memorie',
    category: 'PERFORMANCE', navigation: { target: 'settings', section: 'performance' }, availability: 'AVAILABLE',
  },
  {
    title: 'Cesium ion Token & 3D Terrain',
    description: 'Configure the Cesium ion access token used for the global terrain and imagery. A changed token is saved in this browser and the simulator reloads to initialise Cesium again.',
    keywords: 'cesium ion api key token terrain world terrain map blurry blur missing imagery globe earth tileset access token cheie api teren harta nu merge blurata',
    category: 'PERFORMANCE', navigation: { target: 'settings', section: 'cesium' }, availability: 'AVAILABLE',
  },
  {
    title: 'Drone Controls, Camera & Interface',
    description: 'Adjust mouse-look sensitivity, the default camera field of view, drone visibility and HUD visibility. Audio controls and Y-axis inversion are not part of this browser build.',
    keywords: 'drone controls mouse sensitivity fov field of view hide ui hud show drone camera control invert y audio sound volum sensibilitate ascunde interfata',
    category: 'FLIGHT', navigation: { target: 'settings', section: 'flight' }, availability: 'PARTIAL',
    availabilityNote: 'Mouse sensitivity, FOV, drone visibility and Hide UI are available. Audio and Y-axis inversion are not ported.',
  },
  {
    title: 'Eclipse Shadow Colours & Ground Projection',
    description: 'The desktop edition can customise umbra and penumbra colours. The browser edition has not yet ported the 3D shadow-cone renderer or its ground-projection geometry.',
    keywords: 'shadow shadows umbra penumbra colour color rgba opacity alpha projection ground cone umbra penumbra culoare umbra con proiectie sol',
    category: 'ASTRONOMY', navigation: { target: 'settings', section: 'shadows' }, availability: 'PARTIAL',
    availabilityNote: 'The Settings section explains this limitation. Colour controls are intentionally not exposed until they affect real Cesium geometry.',
  },
  {
    title: 'Flight Start Location & Saved Spawn',
    description: 'Choose the next launch point from Settings. Search for a city, enter exact coordinates or open the 2D map. Press APPLY SETTINGS to persist the launch point for the next run.',
    keywords: 'spawn start location launch home starting position city coordinates gps latitude longitude altitude map picker saved next run start point locatie spawn oras coordonate latitudine longitudine altitudine',
    category: 'MAP & LOCATION', navigation: { target: 'settings', section: 'location' }, availability: 'AVAILABLE',
  },
  {
    title: 'Location Placement & Teleport',
    description: 'Open the interactive world map to search for a city, enter latitude and longitude, set altitude, click the map, pan by dragging and zoom with the wheel. Applying the picker moves the active drone now.',
    keywords: 'location placement map picker teleport city search gps click map drag pan zoom wheel coordinates altitude current location get current location oras harta muta drona teleportare',
    category: 'MAP & LOCATION', navigation: { target: 'location' }, availability: 'AVAILABLE',
  },
  {
    title: 'Time Control, Playback & Speed',
    description: 'Pause or resume the astronomical clock, choose forward or reverse playback, and change the time multiplier. The toolbar Play/Pause button is the quick control.',
    keywords: 'time control pause play speed multiplier reverse rewind fast forward playback clock timp viteza pauza derulare inainte inapoi',
    category: 'ASTRONOMY', navigation: { target: 'time' }, availability: 'AVAILABLE',
  },
  {
    title: 'UTC Time vs Mean Solar Time',
    description: 'UTC is the global reference time. Mean solar time is calculated from the observer longitude (15 degrees per hour); it is not the civil time zone and does not apply daylight-saving rules.',
    keywords: 'utc solar time local time mean solar timezone daylight saving longitude hour clock ora utc timp solar timp local meridian longitudine fus orar ora de vara',
    category: 'ASTRONOMY', navigation: { target: 'time' }, availability: 'AVAILABLE',
  },
  {
    title: 'Astronomical Calendar & Date',
    description: 'Move between months, select a calendar day or enter day, month and year directly. Apply the date and time to update the simulation clock and celestial positions.',
    keywords: 'calendar date day month year past future history select apply data calendar zi luna an trecut viitor',
    category: 'ASTRONOMY', navigation: { target: 'time' }, availability: 'AVAILABLE',
  },
  {
    title: 'Optical Zoom & Auto-Fit',
    description: 'Select the Sun, Moon or a planet, adjust the camera FOV numerically or with the slider, zoom in/out, fit the selected target to the viewport width or height, or reset to 90 degrees.',
    keywords: 'zoom optical telescope fov field of view fit auto fit width height magnify sun moon planet incadrare mareste telescop lentila',
    category: 'ASTRONOMY', navigation: { target: 'optics' }, availability: 'AVAILABLE',
  },
  {
    title: 'Automatic Celestial Tracking',
    description: 'Choose Sun, Moon or a planet in Optics & Telescope. The astronomical target can be tracked from the live DE440 ephemeris; selecting Free releases the target lock.',
    keywords: 'tracking auto track target lock sun moon mercury venus mars jupiter saturn uranus neptune urmarire tinta blocare planeta',
    category: 'ASTRONOMY', navigation: { target: 'optics' }, availability: 'AVAILABLE',
  },
  {
    title: 'Local Solar Eclipse Data & Contacts',
    description: 'Calculate local circumstances for the drone position and current simulation time. The report includes eclipse type, magnitude, obscuration, solar altitude/azimuth and available contacts C1–C4.',
    keywords: 'local data local circumstances eclipse contact c1 c2 maximum max c3 c4 magnitude obscuration solar altitude azimuth report csv txt eclipsa locala circumstante contacte acoperire magnitudine',
    category: 'ASTRONOMY', navigation: { target: 'local-data' }, availability: 'AVAILABLE',
  },
  {
    title: '2D Eclipse Path & Totality Band',
    description: 'Calculate the global central path for the simulation date. Toggle the totality/annularity corridor and central axis separately, then load the selected GeoJSON geometry onto the Cesium globe.',
    keywords: '2d eclipse path map totality annularity band centreline central axis shadow corridor geojson cesium ground path eclipsa banda totalitate inelaritate axa centrala harta',
    category: 'MAP & LOCATION', navigation: { target: 'map' }, availability: 'AVAILABLE',
  },
  {
    title: 'Top-Down / Satellite View',
    description: 'Use the Top View toolbar control or open Camera Perspectives and choose SATELLITE. The top-down view is useful for inspecting terrain and selecting a point on Earth.',
    keywords: 'top view overhead satellite nadir globe map top down vedere de sus satelit vertical camera',
    category: 'MAP & LOCATION', navigation: { target: 'camera' }, availability: 'AVAILABLE',
  },
  {
    title: 'Camera Perspectives: FOLLOW, FPV, Cinematic, LEO & GEO',
    description: 'Choose from six observation modes: FOLLOW, FPV, CINEMATIC, SATELLITE, LEO at 550 km or GEO at geostationary altitude. Selecting a mode changes the camera/drone observation frame.',
    keywords: 'camera perspective follow fpv cockpit cinematic orbit satellite overhead leo geo orbit perspective view camera mode perspectiva camera moduri',
    category: 'FLIGHT', navigation: { target: 'camera' }, availability: 'AVAILABLE',
  },
  {
    title: 'Live Planet & Moon Telemetry',
    description: 'Open Live Telemetry, then click a celestial body in the scene. The panel displays its topocentric direction, altitude, azimuth, distance, angular diameter and other available ephemeris data.',
    keywords: 'live telemetry planet moon sun click select distance au km angular diameter altitude azimuth declination ascension ra iluminare elongatie telemetrie live planeta luna',
    category: 'ASTRONOMY', navigation: { target: 'live' }, availability: 'AVAILABLE',
  },
  {
    title: 'NASA Eclipse Catalog',
    description: 'Browse the eclipse catalogue, search and filter events, inspect event details and view candidate cities. Use the catalogue actions to view an event or move the observer to a selected city.',
    keywords: 'nasa eclipse catalog browser saros event city search filter total annular partial lunar solar nasa catalog eclipsa baza date serie saros oras filtru',
    category: 'ASTRONOMY', navigation: { target: 'catalog' }, availability: 'AVAILABLE',
  },
  {
    title: 'Video, Timelapse & Screenshot Export',
    description: 'Set a UTC start/stop interval for a timelapse or start a manual live recording. Choose resolution, frame rate and output format. Screenshot capture exports a still image of the Cesium scene.',
    keywords: 'video export timelapse mp4 webm recording live record screenshot photo image png jpg jpeg webp fps framerate resolution exporta video inregistrare poza captura ecran',
    category: 'EXPORT', navigation: { target: 'export' }, availability: 'AVAILABLE',
  },
  {
    title: 'Credits, Data Sources & Licences',
    description: 'Open the project credits to review contributors, astronomy data providers, software dependencies, visual assets, attribution links and third-party licence notes.',
    keywords: 'credits licenses licences attribution team authors contributors nasa jpl skyfield cesium source licenta credite echipa autori surse',
    category: 'INTERFACE', navigation: { target: 'settings', section: 'credits' }, availability: 'AVAILABLE',
  },
  {
    title: 'Weather: Fog, Rain & Snow',
    description: 'The Unreal desktop edition contains atmospheric weather controls. Fog, rain, snow and volumetric-weather controls are not yet implemented in this browser edition.',
    keywords: 'weather fog rain snow precipitation atmosphere cloud vreme ceata ploaie ninsoare precipitatii',
    category: 'INTERFACE', availability: 'NOT IN WEB EDITION',
  },
  {
    title: 'Overlays: Constellations, Grids & Labels',
    description: 'The desktop edition includes celestial grids, constellation artwork, star labels and additional overlays. These dedicated overlay controls have not yet been ported to the browser edition.',
    keywords: 'overlay overlays constellation zodiac stars grid azimuth equator labels planet moon label grila constelatii stele zodiac etichete',
    category: 'ASTRONOMY', availability: 'NOT IN WEB EDITION',
  },
  {
    title: 'VFX: Solar Filter, Exposure & Corona',
    description: 'Solar-filter, exposure, diamond-ring and corona intensity controls from the Unreal edition are not yet available as separate browser controls.',
    keywords: 'vfx graphics solar filter exposure bloom diamond ring corona eclipse effects efecte eclipsa filtru solar expunere',
    category: 'ASTRONOMY', availability: 'NOT IN WEB EDITION',
  },
  {
    title: 'Saved Locations & Bookmarks',
    description: 'The native edition stores camera and location bookmarks. A dedicated bookmark manager is not yet available in the browser edition. The persistent launch point can be configured in Settings.',
    keywords: 'saved locations bookmarks favorites save location bookmark favorite locatie salvata favorite marcaje',
    category: 'MAP & LOCATION', navigation: { target: 'settings', section: 'location' }, availability: 'PARTIAL',
    availabilityNote: 'Persistent next-launch location is available in Settings. A multi-bookmark library is not yet ported.',
  },
  {
    title: 'Moon-Surface Flight',
    description: 'The Unreal edition has a Moon-surface flight mode. The browser simulator currently provides Earth-based drone navigation and astronomical observation, not a lunar-surface flight mode.',
    keywords: 'moon surface lunar flight apollo landing luna suprafata zbor lunar',
    category: 'FLIGHT', availability: 'NOT IN WEB EDITION',
  },
  {
    title: 'Exit Application',
    description: 'A browser tab cannot be closed reliably by a web page unless it was opened by script. Close the simulator tab or browser window using the browser controls.',
    keywords: 'exit quit close application desktop inchide iesire aplicatie',
    category: 'INTERFACE', availability: 'NOT IN WEB EDITION',
  },
];

const GUIDE_SECTIONS = [
  {
    title: '1. GETTING STARTED & THE MAIN HUD',
    paragraphs: [
      'Use MENU in the upper-left corner to open the simulator navigation. The top toolbar provides quick access to the ground/top view toggle, Local Data, Play/Pause and Camera Perspectives.',
      'The flight HUD reports the simulation clock, drone speed, altitude, latitude/longitude, heading, vertical speed and active camera mode. The imagery and terrain status labels at the bottom identify the current map providers.',
    ],
  },
  {
    title: '2. DRONE FLIGHT CONTROLS',
    paragraphs: [
      'W / S move forward and backward relative to the drone heading. A / D move left and right. E climbs and Q descends. Hold either Shift key to apply the flight boost (twice the normal thrust). Release the keys to let the flight model brake the drone.',
      'The flight keys are active only when focus is not inside a text field, search box or other typing control. The simulator clears held keys when the browser loses focus or the tab becomes hidden.',
    ],
  },
  {
    title: '3. CAMERA PERSPECTIVES',
    paragraphs: [
      'FOLLOW uses the third-person chase camera. FPV is the pilot/cockpit view. CINEMATIC uses a longer chase view. SATELLITE is the vertical top-down observation mode. LEO places the observer in a low Earth orbit at approximately 550 km; GEO uses a geostationary orbit.',
      'Open Camera Perspectives from the toolbar or MENU. The selected mode controls how you observe the same simulated Earth/drone state; it is not a separate saved scene.',
    ],
  },
  {
    title: '4. LOCATION PLACEMENT & START LOCATION',
    paragraphs: [
      'MENU → Location Placement opens the interactive 2D world map. Search for a city/country, enter latitude and longitude (including hemisphere), set altitude, click the map, drag to pan, and use the mouse wheel or zoom controls. Applying this picker moves the active drone to the chosen point.',
      'To choose where the drone should start the next time the simulator launches, open MENU → Settings / Performance → Flight Start Location → Open Interactive Map. Press APPLY SETTINGS to persist those coordinates in this browser. Choosing a location in the live Location Placement menu is an immediate teleport, not a replacement for the saved launch setting.',
    ],
  },
  {
    title: '5. ASTRONOMICAL TIME & PLAYBACK',
    paragraphs: [
      'The top Play/Pause button starts or pauses the Cesium simulation clock. MENU → Time Control provides a calendar, direct date fields, UTC time fields and mean solar-time fields, plus forward/reverse playback and a time multiplier.',
      'Mean solar time is derived from observer longitude: 15 degrees corresponds to one hour. It is not a civil time zone and does not include daylight-saving adjustments. UTC remains the global reference used by the astronomy calculations.',
    ],
  },
  {
    title: '6. LOCAL ECLIPSE DATA & THE ECLIPSE CATALOG',
    paragraphs: [
      'LOCAL DATA calculates circumstances for the drone’s current observer position and the current simulation time. Depending on the event and location, the report includes eclipse type, magnitude, obscuration, solar altitude and azimuth, maximum time and contact times C1, C2, MAX, C3 and C4. Available reports can be exported as CSV or TXT.',
      'Eclipse Catalog is for finding events in the catalogue. Open an event to inspect its details and visibility information; catalogue city actions can show an observer at a selected city. The catalogue event date and local circumstances are different workflows: the first finds events, the second calculates from the active observer and clock.',
    ],
  },
  {
    title: '7. 2D ECLIPSE PATH & THE 3D GLOBE BAND',
    paragraphs: [
      'MENU → 2D Eclipse Path Map requests the global solar-eclipse path from the Python/Skyfield backend for the current simulation date and time. The map can display the central axis and, when a central total or annular path exists, the corresponding ground corridor.',
      'Use the two visibility checkboxes independently. SHOW BAND ON 3D GLOBE adds the selected GeoJSON corridor as a dedicated Cesium data source clamped to the terrain; removing it does not remove other scene content. A partial eclipse without a central totality/annularity path has no central band to display.',
    ],
  },
  {
    title: '8. OPTICS & LIVE PLANET TELEMETRY',
    paragraphs: [
      'Optics & Telescope lets you choose the Sun, Moon or a planet as a tracked target. Adjust FOV with the slider or numeric field, use Zoom In/Out, fit the selected body to the viewport width or height, or reset the FOV. The target positions and physical sizes are supplied by the DE440/Skyfield ephemeris pipeline.',
      'Live Telemetry is different from tracking: open it, then click a celestial body in the 3D scene. The panel reports observer-relative measurements such as direction, altitude, azimuth, distance and angular diameter for the selected body.',
    ],
  },
  {
    title: '9. SETTINGS, CESIUM & SAVED PREFERENCES',
    paragraphs: [
      'Settings / Performance includes display mode, quality presets, FPS limit, render-resolution scale, brightness, terrain quality and terrain tile-cache size, lighting, atmosphere, water effect, Cesium ion token, drone visibility, mouse sensitivity, default FOV and the saved launch location.',
      'Settings are saved to localStorage in the current browser profile when APPLY SETTINGS is pressed. They persist across runs in that same browser/profile. Changing the Cesium ion token triggers a reload so Cesium can initialise with the new token. Treat the token as a browser-visible credential; do not put a privileged secret there.',
    ],
  },
  {
    title: '10. VIDEO, TIMELAPSE & SCREENSHOTS',
    paragraphs: [
      'Video / Timelapse Export supports an automatically timed interval or a manual live recording. Choose the output resolution, frame rate, format and file name. The recorder captures the Cesium scene canvas rather than the HTML menus. Screenshot capture saves a still image in the selected image format.',
      'Browser recording and encoding depend on browser support, available GPU memory and disk space. If capture fails, reduce resolution or frame rate and close other GPU-heavy tabs.',
    ],
  },
  {
    title: '11. PERFORMANCE & TROUBLESHOOTING',
    paragraphs: [
      'If frame rate is low, choose Low / Performance, reduce 3D resolution scale, reduce terrain detail or cache size, and lower the FPS limit. A higher terrain-cache value retains more tiles but uses more memory. FPS limiting does not make the GPU render more efficiently; it caps the update rate.',
      'If terrain or ion imagery is missing or unavailable, check the browser network connection and Cesium ion token in Settings. OpenStreetMap may appear as a fallback for imagery; it is not the same as Cesium World Terrain.',
      'If the Eclipse Path map reports no central band, verify the simulation date and that the Python backend is running and ready. Partial solar eclipses do not have a central totality/annularity corridor.',
    ],
  },
  {
    title: '12. FEATURES NOT YET PORTED TO THE WEB EDITION',
    paragraphs: [
      'The original Unreal menu also contains weather controls (fog/rain/snow), audio controls, full shadow-cone meshes and ground projections, shadow colour customisation, additional celestial grids/constellation artwork, solar-filter/VFX controls, Moon-surface flight, and a multi-entry bookmark library. These are not currently exposed as functioning browser controls.',
      'The Help Search marks these entries as NOT IN WEB EDITION rather than pretending that a similar-looking web control exists. The browser edition is a CesiumJS/React implementation and does not run the Unreal runtime.',
    ],
  },
];

function normalise(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

export function HelpSearch({ onClose, onNavigate }: Props) {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('ALL');
  const [showGuide, setShowGuide] = useState(false);

  const results = useMemo(() => {
    const tokens = normalise(query).trim().split(/\s+/).filter(Boolean);
    return HELP_ENTRIES.filter((entry) => {
      if (category !== 'ALL' && entry.category !== category) return false;
      if (!tokens.length) return true;
      const searchable = normalise(`${entry.title} ${entry.description} ${entry.keywords} ${entry.category}`);
      return tokens.every((token) => searchable.includes(token));
    });
  }, [query, category]);

  return (
    <section className="help-search-overlay" role="dialog" aria-modal="true" aria-label="Help and quick search">
      <div className="help-search-window">
        <header className="help-search-header">
          <div>
            <span className="help-search-kicker">ECLIPSE SIMULATOR · BROWSER EDITION</span>
            <h2>{showGuide ? 'USER GUIDE & INSTRUCTIONS' : 'HELP AND QUICK SEARCH'}</h2>
          </div>
          <button type="button" className="help-search-close" onClick={onClose} aria-label="Close help">×</button>
        </header>

        {showGuide ? (
          <>
            <div className="help-guide-toolbar">
              <div><strong>SIMULATOR MANUAL</strong><span>How the browser edition works</span></div>
              <button type="button" onClick={() => setShowGuide(false)}>‹ BACK TO SEARCH</button>
            </div>
            <div className="help-guide-scroll">
              {GUIDE_SECTIONS.map((section) => (
                <section className="help-guide-section" key={section.title}>
                  <h3>{section.title}</h3>
                  {section.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
                </section>
              ))}
            </div>
          </>
        ) : (
          <>
            <div className="help-search-controls">
              <label className="help-search-input-wrap">
                <span aria-hidden="true">⌕</span>
                <input
                  autoFocus
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Search settings, keywords, options… (e.g. FPS, Zoom, Time, token)"
                  aria-label="Search help topics"
                />
                {query && <button type="button" onClick={() => setQuery('')} aria-label="Clear search">×</button>}
              </label>
              <button type="button" className="help-guide-button" onClick={() => setShowGuide(true)}>USER GUIDE (INSTRUCTIONS)</button>
              <div className="help-search-filter-row" aria-label="Filter help topics">
                {['ALL', 'PERFORMANCE', 'FLIGHT', 'ASTRONOMY', 'MAP & LOCATION', 'EXPORT', 'INTERFACE'].map((item) => (
                  <button type="button" key={item} className={category === item ? 'active' : ''} onClick={() => setCategory(item)}>{item}</button>
                ))}
                <span className="help-search-count">{results.length} / {HELP_ENTRIES.length}</span>
              </div>
            </div>
            <div className="help-search-results" aria-live="polite">
              {results.length ? results.map((entry) => (
                <article className="help-search-result" key={entry.title}>
                  <div className="help-search-result-copy">
                    <div className="help-search-result-heading">
                      <h3>{entry.title}</h3>
                      <span className={`help-search-status ${entry.availability === 'AVAILABLE' ? 'is-available' : entry.availability === 'PARTIAL' ? 'is-partial' : 'is-unavailable'}`}>{entry.availability}</span>
                    </div>
                    <p>{entry.description}</p>
                    {entry.availabilityNote && <small>{entry.availabilityNote}</small>}
                  </div>
                  {entry.navigation ? (
                    <button type="button" className="help-search-go" onClick={() => onNavigate(entry.navigation!)}>GO THERE</button>
                  ) : (
                    <span className="help-search-unavailable-action">NOT PORTED</span>
                  )}
                </article>
              )) : (
                <div className="help-search-empty">
                  <strong>NO RESULTS FOUND</strong>
                  <span>Try another phrase, a shorter keyword or a Romanian / English synonym.</span>
                  <button type="button" onClick={() => { setQuery(''); setCategory('ALL'); }}>SHOW ALL TOPICS</button>
                </div>
              )}
            </div>
            <footer className="help-search-footer">
              <span>SEARCH MATCHES TITLES, DESCRIPTIONS AND ROMANIAN / ENGLISH KEYWORDS</span>
              <span>WEB EDITION · LIVE MENU LINKS</span>
            </footer>
          </>
        )}
      </div>
    </section>
  );
}
'''

HELP_CSS = r'''/* HELP_SEARCH_WEB_V1 */
.help-search-overlay {
  position: fixed;
  inset: 0;
  z-index: 1250;
  display: grid;
  place-items: center;
  padding: clamp(10px, 2.5vw, 28px);
  background: rgba(3, 8, 17, .68);
  backdrop-filter: blur(3px);
}
.help-search-window {
  width: min(840px, 96vw);
  height: min(720px, 88vh);
  min-height: 420px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  color: #eef4fa;
  background: #28283b;
  border: 1px solid rgba(146, 174, 198, .42);
  border-radius: 5px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, .56);
  font-family: Inter, "DM Sans", system-ui, sans-serif;
}
.help-search-header {
  min-height: 64px;
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 11px 18px;
  background: #5b5c6b;
  border-bottom: 1px solid rgba(255,255,255,.09);
}
.help-search-kicker {
  display: block;
  margin-bottom: 3px;
  color: #a9d8e8;
  font: 800 9px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing: .14em;
}
.help-search-header h2 {
  margin: 0;
  color: #fff;
  font-size: 16px;
  line-height: 1.25;
  font-weight: 850;
  letter-spacing: .025em;
}
.help-search-close {
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border: 1px solid rgba(255,255,255,.2);
  border-radius: 3px;
  color: #fff;
  background: #ad353b;
  font-size: 25px;
  line-height: 1;
  cursor: pointer;
}
.help-search-controls {
  flex: 0 0 auto;
  padding: 15px 18px 10px;
  border-bottom: 1px solid rgba(140,160,185,.16);
}
.help-search-input-wrap {
  height: 45px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 12px;
  border: 1px solid rgba(169,185,204,.24);
  border-radius: 3px;
  background: #414151;
  color: #aebac7;
}
.help-search-input-wrap > span { font-size: 24px; line-height: 1; }
.help-search-input-wrap input {
  min-width: 0;
  flex: 1;
  height: 100%;
  border: 0;
  outline: 0;
  color: #fff;
  background: transparent;
  font: 500 14px/1.4 Inter, "DM Sans", system-ui, sans-serif;
}
.help-search-input-wrap input::placeholder { color: #b7b7c3; opacity: .8; }
.help-search-input-wrap input::-webkit-search-cancel-button { display: none; }
.help-search-input-wrap button {
  border: 0;
  color: #d7e4ef;
  background: transparent;
  font-size: 19px;
  cursor: pointer;
}
.help-guide-button {
  width: 100%;
  min-height: 34px;
  margin-top: 10px;
  border: 1px solid rgba(157,205,225,.35);
  border-radius: 3px;
  color: #f0f7fc;
  background: #405c70;
  font-size: 11px;
  font-weight: 850;
  cursor: pointer;
}
.help-guide-button:hover, .help-guide-toolbar button:hover { background: #4a7390; }
.help-search-filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: 10px;
}
.help-search-filter-row button {
  min-height: 24px;
  padding: 4px 7px;
  border: 1px solid rgba(160,177,197,.18);
  border-radius: 3px;
  color: #c3cfda;
  background: #353548;
  font-size: 8px;
  font-weight: 800;
  letter-spacing: .035em;
  cursor: pointer;
}
.help-search-filter-row button.active { color: #fff; border-color: #69a6ca; background: #315d78; }
.help-search-count {
  margin-left: auto;
  color: #9cabb8;
  font: 700 10px ui-monospace, SFMono-Regular, Menlo, monospace;
}
.help-search-results, .help-guide-scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  padding: 2px 18px 14px;
  scrollbar-color: #818594 #29293d;
  scrollbar-width: thin;
}
.help-search-result {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 7px;
  padding: 10px 10px 10px 12px;
  border: 1px solid rgba(158,174,197,.12);
  border-radius: 2px;
  background: #454552;
}
.help-search-result-copy { flex: 1 1 auto; min-width: 0; }
.help-search-result-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 7px 10px; }
.help-search-result h3 { margin: 0; color: #f5f6fa; font-size: 12px; line-height: 1.35; font-weight: 850; }
.help-search-result p { margin: 3px 0 0; color: #c3c4ce; font-size: 10px; line-height: 1.45; }
.help-search-result small { display: block; margin-top: 5px; color: #e2c78c; font-size: 9px; line-height: 1.4; }
.help-search-status {
  display: inline-flex;
  padding: 2px 5px;
  border-radius: 2px;
  font: 800 7px/1.3 ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing: .06em;
  white-space: nowrap;
}
.help-search-status.is-available { color: #a8e4c2; background: rgba(28,114,77,.24); }
.help-search-status.is-partial { color: #f0d48e; background: rgba(135,99,31,.27); }
.help-search-status.is-unavailable { color: #edb0b3; background: rgba(140,48,54,.25); }
.help-search-go {
  flex: 0 0 104px;
  min-height: 38px;
  padding: 0 10px;
  border: 1px solid rgba(180,220,239,.36);
  border-radius: 3px;
  color: #f7fbff;
  background: #397da5;
  font-size: 10px;
  font-weight: 900;
  letter-spacing: .025em;
  cursor: pointer;
}
.help-search-go:hover { background: #4796c2; }
.help-search-unavailable-action {
  flex: 0 0 104px;
  padding: 9px 5px;
  border: 1px solid rgba(199,133,138,.22);
  border-radius: 3px;
  color: #d99a9d;
  font: 800 8px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
  text-align: center;
}
.help-search-empty {
  min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #aeb9c4;
  text-align: center;
}
.help-search-empty strong { color: #fff; font-size: 13px; }
.help-search-empty span { font-size: 11px; }
.help-search-empty button, .help-guide-toolbar button {
  padding: 8px 12px;
  border: 1px solid rgba(157,205,225,.3);
  border-radius: 3px;
  color: #f0f7fc;
  background: #405c70;
  font-size: 9px;
  font-weight: 850;
  cursor: pointer;
}
.help-search-footer {
  min-height: 31px;
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 13px;
  border-top: 1px solid rgba(140,160,185,.18);
  color: #9ab0bd;
  background: #252538;
  font: 700 8px/1.3 ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing: .035em;
}
.help-guide-toolbar {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 18px;
  background: #343447;
  border-bottom: 1px solid rgba(140,160,185,.18);
}
.help-guide-toolbar div { display: flex; flex-direction: column; gap: 3px; }
.help-guide-toolbar strong { color: #eaf3f9; font-size: 12px; }
.help-guide-toolbar span { color: #9eacb9; font-size: 10px; }
.help-guide-scroll { padding-top: 5px; }
.help-guide-section {
  padding: 14px 2px 12px;
  border-bottom: 1px solid rgba(146,165,190,.2);
}
.help-guide-section h3 {
  margin: 0 0 8px;
  color: #e5c777;
  font-size: 11px;
  line-height: 1.4;
  font-weight: 900;
  letter-spacing: .035em;
}
.help-guide-section p {
  margin: 0 0 8px;
  color: #d0d5df;
  font-size: 11px;
  line-height: 1.65;
}
.help-guide-section p:last-child { margin-bottom: 0; }
@media (max-width: 680px) {
  .help-search-window { width: 100%; height: 94vh; min-height: 0; }
  .help-search-header { min-height: 58px; padding: 9px 12px; }
  .help-search-controls { padding: 11px 12px 8px; }
  .help-search-results, .help-guide-scroll { padding-left: 12px; padding-right: 12px; }
  .help-search-result { align-items: flex-start; gap: 8px; padding: 9px; }
  .help-search-go, .help-search-unavailable-action { flex-basis: 84px; min-height: 34px; font-size: 8px; }
  .help-search-result h3 { font-size: 11px; }
  .help-search-result p { font-size: 9px; }
  .help-search-footer { align-items: flex-start; flex-direction: column; }
}
'''


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def find_frontend() -> Path:
    candidates = [Path.cwd(), Path(__file__).resolve().parent]
    for base in candidates:
        if (base / "src" / "App.tsx").is_file() and (base / "package.json").is_file():
            return base.resolve()
        nested = base / "eclipse-web-starter" / "frontend"
        if (nested / "src" / "App.tsx").is_file() and (nested / "package.json").is_file():
            return nested.resolve()
    fail("Nu gasesc frontend-ul. Ruleaza scriptul din eclipse-web-starter/frontend (langa package.json).")


def replace_exact_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        fail(f"Ancora '{label}' trebuia sa apara o singura data, dar apare de {count} ori. Nu am scris niciun fisier.")
    return text.replace(old, new, 1)


def main() -> None:
    frontend = find_frontend()
    app_path = frontend / "src" / "App.tsx"
    component_dir = frontend / "src" / "components" / "help-search"
    component_path = component_dir / "HelpSearch.tsx"
    css_path = component_dir / "help-search.css"
    app = app_path.read_text(encoding="utf-8")

    if MARKER in app or component_path.exists() and MARKER in component_path.read_text(encoding="utf-8"):
        print("Help & Quick Search este deja instalat. Nu am modificat fisiere.")
        return

    # Verify all existing app anchors before preparing any writes.
    required = [
        ("LocationPlacement import", "import { LocationPlacement } from './components/location-placement/LocationPlacement';"),
        ("settings location picker state", "  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);"),
        ("help menu entry", "  { id: 'help', label: 'Help / Search', icon: '?' },"),
        ("help menu insertion point", "    if (entry.id === 'catalog') {"),
        ("navigation callback insertion point", "  const exportLocalCircumstances = useCallback((format: 'csv' | 'txt') => {"),
        ("main menu render insertion point", "      {eclipsePathOpen && ("),
    ]
    for label, anchor in required:
        count = app.count(anchor)
        if count != 1:
            fail(f"Nu pot instala patch-ul: ancora '{label}' apare de {count} ori. Nu am scris niciun fisier.")

    if component_dir.exists() and any(component_dir.iterdir()):
        fail(f"Folderul {component_dir} exista si nu este gol, dar markerul patch-ului lipseste. Nu suprascriu fisiere existente.")

    updated = app
    updated = replace_exact_once(
        updated,
        "import { LocationPlacement } from './components/location-placement/LocationPlacement';",
        "import { LocationPlacement } from './components/location-placement/LocationPlacement';\nimport { HelpSearch, type HelpNavigation } from './components/help-search/HelpSearch';",
        "LocationPlacement import",
    )
    updated = replace_exact_once(
        updated,
        "  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);",
        "  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);\n  // HELP_SEARCH_WEB_V1\n  const [helpSearchOpen, setHelpSearchOpen] = useState(false);",
        "settings location picker state",
    )

    help_branch = r'''    if (entry.id === 'help') {
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      setSettingsCreditsOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setLocalCircumstancesOpen(false);
      setEclipsePathOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setHelpSearchOpen(true);
      return;
    }

'''
    updated = replace_exact_once(updated, "    if (entry.id === 'catalog') {", help_branch + "    if (entry.id === 'catalog') {", "help menu route")

    navigation_callback = r'''  // HELP_SEARCH_WEB_V1: every GO THERE action routes to an existing browser menu.
  const navigateFromHelp = useCallback((destination: HelpNavigation) => {
    setHelpSearchOpen(false);

    if (destination.target === 'local-data') {
      void toggleLocalCircumstances();
      return;
    }

    const menuEntries: Record<Exclude<HelpNavigation['target'], 'local-data'>, MainMenuEntry> = {
      settings: { id: 'settings', label: 'Settings / Performance', icon: '⚙' },
      time: { id: 'time', label: 'Time Control', icon: '◷' },
      optics: { id: 'optics', label: 'Optics & Telescope', icon: '◎' },
      location: { id: 'location', label: 'Location Placement', icon: '⌖' },
      camera: { id: 'camera', label: 'Camera Perspectives', icon: '◉' },
      live: { id: 'live', label: 'Live Telemetry', icon: '⌁' },
      catalog: { id: 'catalog', label: 'Eclipse Catalog', icon: '☼' },
      map: { id: 'map', label: '2D Eclipse Path Map', icon: '▱' },
      export: { id: 'export', label: 'Video / Timelapse Export', icon: '▣' },
    };

    selectMainMenuEntry(menuEntries[destination.target]);

    if (destination.section === 'credits') {
      window.requestAnimationFrame(() => setSettingsCreditsOpen(true));
      return;
    }
    if (destination.section) {
      const sectionId = `help-anchor-${destination.section}`;
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
        document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }));
    }
  }, [selectMainMenuEntry, toggleLocalCircumstances]);

'''
    updated = replace_exact_once(updated, "  const exportLocalCircumstances = useCallback((format: 'csv' | 'txt') => {", navigation_callback + "  const exportLocalCircumstances = useCallback((format: 'csv' | 'txt') => {", "help navigation callback insertion point")

    # Give Settings sections stable anchors used by GO THERE.
    section_patches = [
        (
            '<section className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>01</span><h3>DISPLAY &amp; PERFORMANCE</h3></div>',
            '<section id="help-anchor-performance" data-help-section="performance" className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>01</span><h3>DISPLAY &amp; PERFORMANCE</h3></div>',
            "Settings performance section",
        ),
        (
            '<section className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>02</span><h3>CESIUM WORLD &amp; ENVIRONMENT</h3></div>',
            '<section id="help-anchor-cesium" data-help-section="cesium" className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>02</span><h3>CESIUM WORLD &amp; ENVIRONMENT</h3></div>',
            "Settings Cesium section",
        ),
        (
            '<section className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>03</span><h3>FLIGHT, CAMERA &amp; INTERFACE</h3></div>',
            '<section id="help-anchor-flight" data-help-section="flight" className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>03</span><h3>FLIGHT, CAMERA &amp; INTERFACE</h3></div>',
            "Settings flight section",
        ),
        (
            '<section className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>04</span><h3>FLIGHT START LOCATION</h3></div>',
            '<section id="help-anchor-location" data-help-section="location" className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>04</span><h3>FLIGHT START LOCATION</h3></div>',
            "Settings launch location section",
        ),
        (
            '<section className="simulator-settings-section simulator-settings-unavailable">\n                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3></div>',
            '<section id="help-anchor-shadows" data-help-section="shadows" className="simulator-settings-section simulator-settings-unavailable">\n                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3></div>',
            "Settings shadow section",
        ),
        (
            '<section className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>',
            '<section id="help-anchor-credits" data-help-section="credits" className="simulator-settings-section">\n                <div className="simulator-settings-section-title"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>',
            "Settings credits section",
        ),
    ]
    for old, new, label in section_patches:
        updated = replace_exact_once(updated, old, new, label)

    help_render = r'''      {helpSearchOpen && (
        <HelpSearch onClose={() => setHelpSearchOpen(false)} onNavigate={navigateFromHelp} />
      )}

'''
    updated = replace_exact_once(updated, "      {eclipsePathOpen && (", help_render + "      {eclipsePathOpen && (", "Help Search JSX insertion point")

    # Sanity-check the output markers and all six Settings anchors.
    for marker in [
        "import { HelpSearch, type HelpNavigation }",
        "// HELP_SEARCH_WEB_V1",
        "if (entry.id === 'help')",
        "const navigateFromHelp = useCallback",
        "<HelpSearch onClose=",
        "id=\"help-anchor-performance\"",
        "id=\"help-anchor-cesium\"",
        "id=\"help-anchor-flight\"",
        "id=\"help-anchor-location\"",
        "id=\"help-anchor-shadows\"",
        "id=\"help-anchor-credits\"",
    ]:
        if marker not in updated:
            fail(f"Verificarea finala a esuat pentru '{marker}'. Nu am scris niciun fisier.")

    # A backup is created only after every anchor has been validated.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = frontend / ".help-search-backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(app_path, backup_dir / "App.tsx")

    component_dir.mkdir(parents=True, exist_ok=True)
    try:
        # Atomic writes prevent partially written source files if the process is interrupted.
        for path, content in [
            (component_path, HELP_COMPONENT),
            (css_path, HELP_CSS),
            (app_path, updated),
        ]:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(content, encoding="utf-8", newline="\n")
            os.replace(tmp, path)
    except Exception:
        # Restore App.tsx if a file-system error occurs during installation.
        shutil.copy2(backup_dir / "App.tsx", app_path)
        for path in (component_path, css_path):
            if path.exists():
                path.unlink()
        raise

    print("HELP & QUICK SEARCH instalat cu succes.")
    print(f"Frontend: {frontend}")
    print(f"Component: {component_path.relative_to(frontend)}")
    print(f"Styles: {css_path.relative_to(frontend)}")
    print(f"Backup: {backup_dir}")
    print("Navigarea GO THERE este conectata la meniurile existente; functiile neportate sunt marcate explicit.")
    print("Urmatorul pas: npm run build")


if __name__ == "__main__":
    main()
