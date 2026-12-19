#!/usr/bin/env python3
"""Install real-angular-size Sun/Moon textures and total-eclipse optical effects.

Run from eclipse-web-starter/frontend:
    python3 install_realistic_sun_moon_and_eclipse_optics.py

Downloads Solar System Scope 2K equirectangular Sun/Moon maps (CC BY 4.0),
adds a small Cesium billboard renderer for Bailey's beads, diamond-ring flash,
and totality corona, and patches App.tsx to hide Cesium's duplicate default Sun.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

MARKER = "REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1"
SUN_URL = "https://upload.wikimedia.org/wikipedia/commons/c/cb/Solarsystemscope_texture_2k_sun.jpg"
MOON_URL = "https://upload.wikimedia.org/wikipedia/commons/2/26/Solarsystemscope_texture_2k_moon.jpg"

OPTICS_MODULE = r'''import {
  BillboardCollection,
  Cartesian3,
  Color,
  HorizontalOrigin,
  VerticalOrigin,
  type Viewer,
} from 'cesium';

/**
 * Camera-proxy depth keeps the physical Sun behind the Moon during an eclipse.
 * The proxy's radius is scaled by the same factor, so its angular diameter is
 * unchanged. This is only a rendering offset; DE440 positions remain physical.
 */
export const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;

const PI = Math.PI;
const DEG = PI / 180;
const BEAD_POSITION_ANGLES_DEG = [10, -5, 22, -23, 32, -31] as const;
const DIAMOND_EDGE_OFFSET_DEG = 0.3; // Exact angular offset used by the Unreal implementation.
const BAILEY_EDGE_OFFSET_DEG = 0.28; // Exact angular offset used by the Unreal implementation.
const DIAMOND_START_COVERAGE = 0.997;   // 99.7%, matching the supplied Unreal logic.
const BEADS_START_COVERAGE = 0.99925;   // 99.925%, matching the supplied Unreal logic.
const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;
const CORONA_START_COVERAGE = 0.998;

type EclipseOpticalUpdate = {
  cameraPositionEcef: Cartesian3;
  observerPositionEcef: Cartesian3;
  sunEcef: Cartesian3;
  moonEcef: Cartesian3;
  sunRadiusKm: number;
  moonRadiusKm: number;
  visualDistanceM: number;
  enabled: boolean;
};

type EclipseBillboard = ReturnType<BillboardCollection['add']>;

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}

function createCanvas(size: number, draw: (ctx: CanvasRenderingContext2D, size: number) => void): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas 2D context is unavailable for solar-eclipse optical effects.');
  draw(context, size);
  return canvas;
}

function createDiamondCanvas(): HTMLCanvasElement {
  return createCanvas(192, (ctx, size) => {
    const c = size / 2;
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c * 0.98);
    glow.addColorStop(0, 'rgba(255,255,255,1)');
    glow.addColorStop(0.055, 'rgba(255,255,246,0.98)');
    glow.addColorStop(0.16, 'rgba(255,238,190,0.74)');
    glow.addColorStop(0.36, 'rgba(255,218,140,0.2)');
    glow.addColorStop(1, 'rgba(255,210,120,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);
    ctx.save();
    ctx.translate(c, c);
    ctx.globalCompositeOperation = 'lighter';
    for (let i = 0; i < 12; i += 1) {
      const angle = (i / 12) * Math.PI * 2;
      const longRay = i % 3 === 0;
      const length = longRay ? c * 0.9 : c * 0.47;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(Math.cos(angle) * length, Math.sin(angle) * length);
      ctx.strokeStyle = longRay ? 'rgba(255,255,245,0.62)' : 'rgba(255,239,205,0.24)';
      ctx.lineWidth = longRay ? 2.0 : 1.1;
      ctx.stroke();
    }
    const core = ctx.createRadialGradient(0, 0, 0, 0, 0, c * 0.16);
    core.addColorStop(0, 'rgba(255,255,255,1)');
    core.addColorStop(0.45, 'rgba(255,252,226,0.96)');
    core.addColorStop(1, 'rgba(255,226,160,0)');
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, 0, c * 0.16, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  });
}

function createBeadCanvas(): HTMLCanvasElement {
  return createCanvas(96, (ctx, size) => {
    const c = size / 2;
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c);
    glow.addColorStop(0, 'rgba(255,255,255,1)');
    glow.addColorStop(0.12, 'rgba(255,255,246,0.98)');
    glow.addColorStop(0.28, 'rgba(255,239,194,0.82)');
    glow.addColorStop(0.55, 'rgba(255,205,122,0.24)');
    glow.addColorStop(1, 'rgba(255,190,100,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);
  });
}

function createCoronaCanvas(): HTMLCanvasElement {
  return createCanvas(512, (ctx, size) => {
    const c = size / 2;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Soft, structured ring. The dark centre is deliberately transparent so
    // the foreground Moon proxy supplies the real lunar silhouette.
    const ring = ctx.createRadialGradient(c, c, c * 0.28, c, c, c * 0.56);
    ring.addColorStop(0, 'rgba(255,255,255,0)');
    ring.addColorStop(0.20, 'rgba(255,255,255,0)');
    ring.addColorStop(0.37, 'rgba(255,246,222,0.10)');
    ring.addColorStop(0.46, 'rgba(255,250,238,0.92)');
    ring.addColorStop(0.53, 'rgba(211,224,255,0.24)');
    ring.addColorStop(0.72, 'rgba(255,234,201,0.05)');
    ring.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = ring;
    ctx.fillRect(0, 0, size, size);

    // Fine, uneven coronal streamers, intentionally subtle rather than a solid halo.
    for (let i = 0; i < 88; i += 1) {
      const angle = (i / 88) * Math.PI * 2;
      const jitter = 0.04 * Math.sin(i * 2.173) + 0.025 * Math.cos(i * 1.317);
      const inner = c * (0.405 + jitter * 0.2);
      const outer = c * (0.52 + 0.13 * (0.5 + 0.5 * Math.sin(i * 1.91)));
      ctx.beginPath();
      ctx.moveTo(c + Math.cos(angle) * inner, c + Math.sin(angle) * inner);
      ctx.lineTo(c + Math.cos(angle) * outer, c + Math.sin(angle) * outer);
      ctx.strokeStyle = `rgba(255,246,224,${0.06 + 0.16 * (0.5 + 0.5 * Math.sin(i * 1.71))})`;
      ctx.lineWidth = 0.8 + (i % 4) * 0.45;
      ctx.stroke();
    }

    const centreGlow = ctx.createRadialGradient(c, c, c * 0.28, c, c, c * 0.47);
    centreGlow.addColorStop(0, 'rgba(255,255,255,0)');
    centreGlow.addColorStop(0.76, 'rgba(255,249,238,0.02)');
    centreGlow.addColorStop(0.93, 'rgba(255,250,240,0.45)');
    centreGlow.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = centreGlow;
    ctx.fillRect(0, 0, size, size);
    ctx.restore();
  });
}

function circleOverlapArea(r1: number, r2: number, separation: number): number {
  if (separation >= r1 + r2) return 0;
  if (separation <= Math.abs(r1 - r2)) {
    const contained = Math.min(r1, r2);
    return PI * contained * contained;
  }
  const d = Math.max(separation, 1e-12);
  const r12 = r1 * r1;
  const r22 = r2 * r2;
  const x1 = (d * d + r12 - r22) / (2 * d);
  const x2 = d - x1;
  const h = Math.sqrt(Math.max(0, r12 - x1 * x1));
  return Math.max(0, r12 * Math.atan2(h, x1) + r22 * Math.atan2(h, x2) - d * h);
}

function rotateAroundAxis(vector: Cartesian3, axis: Cartesian3, angle: number): Cartesian3 {
  const cosine = Math.cos(angle);
  const sine = Math.sin(angle);
  const first = Cartesian3.multiplyByScalar(vector, cosine, new Cartesian3());
  const cross = Cartesian3.cross(axis, vector, new Cartesian3());
  Cartesian3.multiplyByScalar(cross, sine, cross);
  const third = Cartesian3.multiplyByScalar(
    axis,
    Cartesian3.dot(axis, vector) * (1 - cosine),
    new Cartesian3(),
  );
  Cartesian3.add(first, cross, first);
  Cartesian3.add(first, third, first);
  return Cartesian3.normalize(first, first);
}

function pointOnProxySphere(camera: Cartesian3, direction: Cartesian3, distance: number): Cartesian3 {
  return Cartesian3.add(
    camera,
    Cartesian3.multiplyByScalar(direction, distance, new Cartesian3()),
    new Cartesian3(),
  );
}

/**
 * Adds screen-faithful, metre-sized optical details to the same DE440 camera
 * proxies as the Sun and Moon. It never changes physical ephemeris positions.
 */
export class EclipseOpticalEffects {
  private readonly viewer: Viewer;
  private readonly collection: BillboardCollection;
  private readonly corona: EclipseBillboard;
  private readonly diamond: EclipseBillboard;
  private readonly beads: EclipseBillboard[];
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.collection = viewer.scene.primitives.add(new BillboardCollection());
    this.corona = this.collection.add({
      image: createCoronaCanvas(),
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    this.diamond = this.collection.add({
      image: createDiamondCanvas(),
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    const beadImage = createBeadCanvas();
    this.beads = BEAD_POSITION_ANGLES_DEG.map(() => this.collection.add({
      image: beadImage,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    }));
  }

  update(input: EclipseOpticalUpdate): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!input.enabled || !(input.visualDistanceM > 0)) {
      this.hide();
      return;
    }

    const observerToSun = Cartesian3.subtract(input.sunEcef, input.observerPositionEcef, new Cartesian3());
    const observerToMoon = Cartesian3.subtract(input.moonEcef, input.observerPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(observerToSun);
    const moonDistance = Cartesian3.magnitude(observerToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(observerToSun, sunDistance, observerToSun);
    Cartesian3.divideByScalar(observerToMoon, moonDistance, observerToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(observerToSun, observerToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(observerToSun, observerToMoon), -1, 1),
    );
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / sunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / moonDistance, 0, 0.999999999));
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    const totalityCapable = moonAngularRadius >= sunAngularRadius;
    const isTotality = totalityCapable && separation + sunAngularRadius <= moonAngularRadius + 1e-11;

    if (coverage < DIAMOND_START_COVERAGE || !totalityCapable) {
      this.hide();
      return;
    }

    const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(input.moonEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraSunDistance = Cartesian3.magnitude(cameraToSun);
    const cameraMoonDistance = Cartesian3.magnitude(cameraToMoon);
    if (!(cameraSunDistance > sunRadiusM && cameraMoonDistance > moonRadiusM)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(cameraToSun, cameraSunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, cameraMoonDistance, cameraToMoon);

    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(Math.asin(clamp(sunRadiusM / cameraSunDistance, 0, 0.999999999))) * sunProxyDistance;
    const moonProxyRadius = Math.tan(Math.asin(clamp(moonRadiusM / cameraMoonDistance, 0, 0.999999999))) * input.visualDistanceM;
    const moonProxyCenter = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, input.visualDistanceM);

    // The totality corona sits behind the Moon so the lunar disc naturally masks
    // its centre through Cesium's depth buffer.
    const coronaTotalAlpha = isTotality
      ? 0.96 * clamp((coverage - CORONA_START_COVERAGE) / (1.0 - CORONA_START_COVERAGE), 0, 1)
      : 0;
    if (coronaTotalAlpha > 0) {
      this.corona.show = true;
      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, sunProxyDistance + moonProxyRadius * 2.1);
      this.corona.width = Math.max(1, 2 * moonProxyRadius * 1.85);
      this.corona.height = this.corona.width;
      this.corona.color = new Color(1, 1, 1, coronaTotalAlpha);
    } else {
      this.corona.show = false;
    }

    // Reproduce the supplied Unreal thresholds exactly: diamond flash from
    // 99.700% to 99.925%; six Bailey beads from 99.925% to 99.999%.
    const showDiamond = coverage >= DIAMOND_START_COVERAGE && coverage < BEADS_START_COVERAGE && !isTotality;
    if (showDiamond) {
      const alphaT = clamp((coverage - DIAMOND_START_COVERAGE) /
        (BEADS_START_COVERAGE - DIAMOND_START_COVERAGE), 0, 1);
      const pulse = Math.sin(alphaT * PI);
      const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
      if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) Cartesian3.normalize(rotationAxis, rotationAxis);
      else {
        const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
        Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
      }
      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, DIAMOND_EDGE_OFFSET_DEG * DEG);
      this.diamond.show = pulse > 0.001;
      this.diamond.position = pointOnProxySphere(input.cameraPositionEcef, diamondDirection, input.visualDistanceM + 2_500);
      // Larger than the photosphere so the star-shaped flash extends beyond the limb.
      this.diamond.width = Math.max(1, 2 * sunProxyRadius * 1.75);
      this.diamond.height = this.diamond.width;
      this.diamond.color = new Color(1, 0.98, 0.88, clamp(pulse, 0, 1));
      this.diamond.scale = 0.72 + pulse * 0.55;
    } else {
      this.diamond.show = false;
    }

    const showBeads = coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE && !isTotality;
    if (showBeads) {
      const beadT = clamp((coverage - BEADS_START_COVERAGE) /
        (OPTICAL_EFFECTS_END_COVERAGE - BEADS_START_COVERAGE), 0, 1);
      const beadCurve = Math.sin(beadT * PI);
      const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
      if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) Cartesian3.normalize(rotationAxis, rotationAxis);
      else {
        const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
        Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
      }
      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, BAILEY_EDGE_OFFSET_DEG * DEG);
      const timeSeconds = performance.now() / 1000;
      const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.12);
      for (let i = 0; i < this.beads.length; i += 1) {
        const beadDirection = rotateAroundAxis(baseDirection, cameraToMoon, BEAD_POSITION_ANGLES_DEG[i] * DEG);
        const flicker = 0.8 + 0.2 * Math.abs(Math.sin(timeSeconds * (10 + i * 2)));
        const alpha = clamp(beadCurve * flicker, 0, 1);
        const bead = this.beads[i];
        bead.show = alpha > 0.001;
        bead.position = pointOnProxySphere(input.cameraPositionEcef, beadDirection, input.visualDistanceM + 2_500);
        bead.width = beadWidth;
        bead.height = beadWidth;
        bead.color = new Color(1, 0.96, 0.82, alpha);
      }
    } else {
      for (const bead of this.beads) bead.show = false;
    }

    this.viewer.scene.requestRender();
  }

  hide(): void {
    if (this.destroyed) return;
    this.corona.show = false;
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) this.viewer.scene.primitives.remove(this.collection);
  }
}
'''


def fail(message: str) -> None:
    print(f"INSTALL FAILED: {message}", file=sys.stderr)
    raise SystemExit(1)


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def backup(path: Path) -> Path:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.backup-solar-optics-{stamp}")
    shutil.copy2(path, candidate)
    return candidate


def download_asset(url: str, destination: Path, label: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 100_000:
        print(f"  {label}: existing {destination.relative_to(ROOT)}")
        return
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "EclipseSimulator/1.0 (solar/lunar texture asset installer)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except Exception as exc:
        raise RuntimeError(f"Could not download {label} from Wikimedia Commons: {exc}") from exc
    if len(data) < 100_000 or not data.startswith(b"\xff\xd8"):
        raise RuntimeError(f"Downloaded {label} is not a valid JPEG texture (received {len(data)} bytes).")
    destination.write_bytes(data)
    print(f"  {label}: downloaded {len(data):,} bytes")


def main() -> None:
    global ROOT
    ROOT = Path(__file__).resolve().parent
    source_dir = ROOT / "src"
    app_path = source_dir / "App.tsx"
    texture_map_path = source_dir / "celestial-textures.ts"
    if not app_path.exists() or not texture_map_path.exists():
        fail("Run this script from eclipse-web-starter/frontend; src/App.tsx or src/celestial-textures.ts was not found.")

    app_original = app_path.read_text(encoding="utf-8")
    texture_map_original = texture_map_path.read_text(encoding="utf-8")
    module_path = source_dir / "eclipse-optical-effects.ts"
    module_original = module_path.read_text(encoding="utf-8") if module_path.exists() else None

    if MARKER in app_original and MARKER in texture_map_original and module_original and MARKER in module_original:
        # Re-check assets and report idempotent success.
        pass

    texture_dir = ROOT / "public" / "textures" / "planets"
    try:
        download_asset(SUN_URL, texture_dir / "Sun.jpg", "Solar photosphere texture")
        download_asset(MOON_URL, texture_dir / "Moon.jpg", "Lunar surface texture")
    except Exception as exc:
        fail(f"{exc}\nNo TypeScript/React files have been changed. Check internet access and run again.")

    credits_path = texture_dir / "SUN_MOON_TEXTURE_CREDITS.md"
    credits = """# Sun and Moon texture credits\n\n- **Sun surface map:** Solar System Scope, *Solarsystemscope texture 2k sun.jpg*, 2048×1024, sourced via Wikimedia Commons. CC BY 4.0.\n  - Source: https://commons.wikimedia.org/wiki/File:Solarsystemscope_texture_2k_sun.jpg\n  - License: https://creativecommons.org/licenses/by/4.0/\n- **Moon surface map:** Solar System Scope, *Solarsystemscope texture 2k moon.jpg*, 2048×1024, sourced via Wikimedia Commons. CC BY 4.0.\n  - Source: https://commons.wikimedia.org/wiki/File:Solarsystemscope_texture_2k_moon.jpg\n  - License: https://creativecommons.org/licenses/by/4.0/\n\nThe downloaded texture files are stored unmodified. They are used as equirectangular maps on the corresponding DE440 celestial-body proxies.\n"""
    if not credits_path.exists():
        credits_path.write_text(credits, encoding="utf-8")

    texture_map = texture_map_original
    if "Sun: '/textures/planets/Sun.jpg'" not in texture_map:
        texture_map = replace_once(
            texture_map,
            "export const PLANET_TEXTURES: Record<string, string> = {\n",
            "export const PLANET_TEXTURES: Record<string, string> = {\n  Sun: '/textures/planets/Sun.jpg',\n  Moon: '/textures/planets/Moon.jpg',\n",
            "Add Sun/Moon texture mappings",
        )

    app = app_original
    if MARKER not in app:
        app = replace_once(
            app,
            "import { SolarEclipseShadowCones } from './solar-eclipse-cones';\n",
            "import { SolarEclipseShadowCones } from './solar-eclipse-cones';\nimport { EclipseOpticalEffects, SOLAR_PROXY_DEPTH_OFFSET_M } from './eclipse-optical-effects';\n",
            "Import eclipse optical effects",
        )
        app = replace_once(
            app,
            "  const solarEclipseShadowRef = useRef<SolarEclipseShadowCones | null>(null);\n",
            "  const solarEclipseShadowRef = useRef<SolarEclipseShadowCones | null>(null);\n  const eclipseOpticalEffectsRef = useRef<EclipseOpticalEffects | null>(null);\n",
            "Add optical-effects ref",
        )
        app = replace_once(
            app,
            "      viewerRef.current = viewer;\n",
            "      viewerRef.current = viewer;\n      // Cesium's own Sun billboard has a large default lens flare and uses its\n      // internal clock; the default Moon also uses a separate analytic ephemeris.\n      viewer.scene.sun.show = false;\n      viewer.scene.sun.glowFactor = 0.0;\n      viewer.scene.moon.show = false;\n      eclipseOpticalEffectsRef.current = new EclipseOpticalEffects(viewer);\n",
            "Disable duplicate Cesium Sun and initialise DE440 optical effects",
        )
        app = replace_once(
            app,
            "          const proxyPosition = Cartesian3.add(\n            cameraWorldPosition,\n            Cartesian3.multiplyByScalar(cameraToBody, visualDistance, new Cartesian3()),\n            new Cartesian3(),\n          );\n",
            "          // Keep the Sun proxy slightly behind the Moon proxy. The tiny\n          // depth offset restores real foreground/background occlusion during\n          // eclipses; the radius is scaled by the same distance, so angular size\n          // remains exactly physical.\n          const bodyVisualDistance = bodyName === 'Sun'\n            ? visualDistance + SOLAR_PROXY_DEPTH_OFFSET_M\n            : visualDistance;\n          const proxyPosition = Cartesian3.add(\n            cameraWorldPosition,\n            Cartesian3.multiplyByScalar(cameraToBody, bodyVisualDistance, new Cartesian3()),\n            new Cartesian3(),\n          );\n",
            "Place the solar proxy behind the lunar proxy",
        )
        app = replace_once(
            app,
            "            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * visualDistance);\n",
            "            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);\n",
            "Preserve exact angular size after the solar depth offset",
        )
        app = replace_once(
            app,
            "        }\n\n        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.\n",
            "        }\n\n        // Update the eclipse optical details from the same frame's physical\n        // DE440 targets and actual observer position. The effects are placed\n        // on the camera proxy sphere, while coverage is computed at the observer.\n        const liveObserver = droneStateRef.current;\n        if (targets.Sun && targets.Moon && liveObserver) {\n          const observerEcef = Cartesian3.fromDegrees(\n            liveObserver.longitude, liveObserver.latitude, liveObserver.altitude,\n            Ellipsoid.WGS84, new Cartesian3(),\n          );\n          eclipseOpticalEffectsRef.current?.update({\n            cameraPositionEcef: cameraWorldPosition,\n            observerPositionEcef: observerEcef,\n            sunEcef: targets.Sun,\n            moonEcef: targets.Moon,\n            sunRadiusKm: celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,\n            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,\n            visualDistanceM: visualDistance,\n            enabled: cameraModeRef.current !== 'overhead',\n          });\n        } else {\n          eclipseOpticalEffectsRef.current?.hide();\n        }\n\n        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.\n",
            "Update Bailey beads, diamond ring and totality corona each frame",
        )
        app = replace_once(
            app,
            "      solarEclipseShadowRef.current?.destroy();\n      solarEclipseShadowRef.current = null;\n",
            "      eclipseOpticalEffectsRef.current?.destroy();\n      eclipseOpticalEffectsRef.current = null;\n      solarEclipseShadowRef.current?.destroy();\n      solarEclipseShadowRef.current = null;\n",
            "Destroy eclipse optical effects",
        )

    # Use atan2(|cross|, dot) instead of acos(dot) for sub-degree Sun/Moon separation.
    old_sep = "  const separation = CesiumMath.toDegrees(Math.acos(dot));\n"
    if old_sep in app:
        app = replace_once(
            app,
            old_sep,
            "  const crossX = sun.direction_enu[1] * moon.direction_enu[2] - sun.direction_enu[2] * moon.direction_enu[1];\n  const crossY = sun.direction_enu[2] * moon.direction_enu[0] - sun.direction_enu[0] * moon.direction_enu[2];\n  const crossZ = sun.direction_enu[0] * moon.direction_enu[1] - sun.direction_enu[1] * moon.direction_enu[0];\n  const separation = CesiumMath.toDegrees(Math.atan2(Math.hypot(crossX, crossY, crossZ), dot));\n",
            "Use stable angular separation for near-totality contacts",
        )

    if MARKER not in app:
        # App.tsx legitimately contains this cone marker in several places
        # (module header, refs, and viewer setup). Anchor to the unique pair
        # of top-level module comments instead of matching the short marker.
        unique_header = (
            "// SOLAR_ECLIPSE_SHADOW_CONES_V1\n"
            "// SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1\n"
        )
        if app.count(unique_header) != 1:
            raise RuntimeError(
                "Mark optical-effects installation for safe re-runs: "
                f"expected one unique App.tsx module header, found {app.count(unique_header)}."
            )
        app = app.replace(
            unique_header,
            unique_header + "// " + MARKER + "\n",
            1,
        )

    module = OPTICS_MODULE
    if module_path.exists() and MARKER in module_original:
        module = module_original
    module = module.replace("/**\n * Camera-proxy depth", "/**\n * " + MARKER + "\n * Camera-proxy depth", 1)

    # Validate that all intended app hooks landed before touching project sources.
    required_app = [
        "import { EclipseOpticalEffects, SOLAR_PROXY_DEPTH_OFFSET_M } from './eclipse-optical-effects';",
        "viewer.scene.sun.show = false;",
        "viewer.scene.moon.show = false;",
        "new EclipseOpticalEffects(viewer)",
        "bodyVisualDistance = bodyName === 'Sun'",
        "eclipseOpticalEffectsRef.current?.update({",
        "eclipseOpticalEffectsRef.current?.destroy();",
    ]
    missing = [needle for needle in required_app if needle not in app]
    if missing:
        fail("Internal validation failed; missing patch fragments: " + ", ".join(missing))
    if "Sun: '/textures/planets/Sun.jpg'" not in texture_map or "Moon: '/textures/planets/Moon.jpg'" not in texture_map:
        fail("Internal validation failed; Sun/Moon texture mappings were not added.")

    files_to_write = [
        (app_path, app_original, app),
        (texture_map_path, texture_map_original, texture_map),
        (module_path, module_original, module),
    ]
    changed = [(p, old, new) for p, old, new in files_to_write if old != new]
    if not changed:
        print("Solar/lunar textures and optical effects are already installed; no source changes needed.")
        print("Assets:", texture_dir / "Sun.jpg", texture_dir / "Moon.jpg")
        return

    backups = []
    for path, old, new in changed:
        if path.exists():
            backups.append(backup(path))
    for path, old, new in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new, encoding="utf-8")

    print("\nSolar/lunar appearance patch installed successfully.")
    print("Changes:")
    print("  - Disabled Cesium's duplicate built-in Sun (large default glow) and Moon.")
    print("  - Added 2K equirectangular Sun and Moon surface textures (CC BY 4.0).")
    print("  - Preserved DE440 angular diameters and placed the Sun proxy behind the Moon proxy for real occlusion.")
    print("  - Added Bailey's beads at 99.925%-99.999% coverage, using the six Unreal limb angles and 0.28-degree limb offset.")
    print("  - Added the diamond-ring flash at 99.700%-99.925% (0.30-degree offset) and a corona behind the Moon at totality.")
    print("  - Uses frame-interpolated DE440 positions; optical effects update with the current observer/camera.")
    if backups:
        print("Backups:")
        for path in backups:
            print("  -", path.name)
    print("\nNext: npm run build && npm run dev")


ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        fail(str(exc))
