#!/usr/bin/env python3
"""Safely enable total-eclipse corona in the current Cesium optical-effects renderer.

Place this script in frontend/ and run: python3 install_totality_optical_effects_v1.py
It changes only src/eclipse-optical-effects.ts and creates a timestamped backup.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

UPDATED_SOURCE = r'''import {
  BillboardCollection,
  Cartesian3,
  Color,
  HorizontalOrigin,
  VerticalOrigin,
  type Viewer,
} from 'cesium';

/**
 * REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1
 * REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
 * Camera-proxy depth keeps the physical Sun behind the Moon during an eclipse.
 * The proxy's radius is scaled by the same factor, so its angular diameter is
 * unchanged. This is only a rendering offset; DE440 positions remain physical.
 */
// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3
export const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;

const PI = Math.PI;
const DEG = PI / 180;
const BEAD_POSITION_ANGLES_DEG = [10, -5, 22, -23, 32, -31] as const;
const DIAMOND_EDGE_OFFSET_DEG = 0.3; // Exact angular offset used by the Unreal implementation.
const BAILEY_EDGE_OFFSET_DEG = 0.28; // Exact angular offset used by the Unreal implementation.
const DIAMOND_START_COVERAGE = 0.997;   // 99.7%, matching the supplied Unreal logic.
const BEADS_START_COVERAGE = 0.99925;   // 99.925%, matching the supplied Unreal logic.
const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;
// The outer coronal streamers extend to 1.85 apparent solar radii.
const CORONA_OUTER_RADIUS_IN_SOLAR_RADII = 1.85;
const CORONA_STREAMER_OUTER_RADIUS_FRACTION = 0.65;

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

    // Broad, very soft outer envelope. The centre remains transparent so the
    // foreground lunar silhouette stays perfectly dark.
    const haze = ctx.createRadialGradient(c, c, c * 0.22, c, c, c * 0.68);
    haze.addColorStop(0, 'rgba(255,255,255,0)');
    haze.addColorStop(0.28, 'rgba(255,245,226,0.012)');
    haze.addColorStop(0.53, 'rgba(255,239,216,0.055)');
    haze.addColorStop(0.78, 'rgba(205,220,255,0.018)');
    haze.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = haze;
    ctx.fillRect(0, 0, size, size);

    // The bright inner rim is centred at 0.35 of the canvas radius. With the
    // proxy scale below this lines up with the apparent solar limb; the Moon
    // itself masks the inner half, leaving the corona outside its silhouette.
    const ring = ctx.createRadialGradient(c, c, c * 0.27, c, c, c * 0.43);
    ring.addColorStop(0, 'rgba(255,255,255,0)');
    ring.addColorStop(0.34, 'rgba(255,255,255,0)');
    ring.addColorStop(0.50, 'rgba(255,245,222,0.62)');
    ring.addColorStop(0.60, 'rgba(255,252,239,0.96)');
    ring.addColorStop(0.70, 'rgba(255,240,211,0.66)');
    ring.addColorStop(0.84, 'rgba(235,232,224,0.22)');
    ring.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = ring;
    ctx.fillRect(0, 0, size, size);

    // Deterministic, irregular radial streamers (no per-frame random shimmer).
    // Their maximum reach is 0.65 canvas-radii, calibrated to 1.85 solar radii.
    for (let i = 0; i < 192; i += 1) {
      const angle = (i / 192) * Math.PI * 2;
      const wave = 0.5 + 0.5 * Math.sin(i * 1.731 + Math.cos(i * 0.37));
      const jitter = 0.012 * Math.sin(i * 2.173) + 0.008 * Math.cos(i * 1.317);
      const inner = c * (0.345 + jitter);
      const outer = c * (0.565 + 0.085 * wave);
      const middle = inner + (outer - inner) * (0.48 + 0.12 * Math.sin(i * 0.91));
      const bend = c * (0.008 + 0.026 * (0.5 + 0.5 * Math.sin(i * 1.19)));
      const tangentX = -Math.sin(angle);
      const tangentY = Math.cos(angle);
      const alpha = 0.035 + 0.13 * wave;

      ctx.beginPath();
      ctx.moveTo(c + Math.cos(angle) * inner, c + Math.sin(angle) * inner);
      ctx.quadraticCurveTo(
        c + Math.cos(angle) * middle + tangentX * bend,
        c + Math.sin(angle) * middle + tangentY * bend,
        c + Math.cos(angle) * outer,
        c + Math.sin(angle) * outer,
      );
      ctx.strokeStyle = `rgba(255,246,226,${alpha})`;
      ctx.lineWidth = 0.65 + 1.15 * wave;
      ctx.stroke();
    }

    // A few wider streamers create the long, uneven structures seen around
    // totality without turning the corona into a uniform circular glow.
    for (let i = 0; i < 24; i += 1) {
      const angle = (i / 24) * Math.PI * 2 + 0.035 * Math.sin(i * 2.4);
      const inner = c * (0.355 + 0.012 * Math.sin(i * 1.7));
      const outer = c * (0.61 + 0.04 * (0.5 + 0.5 * Math.cos(i * 1.31)));
      const bend = c * (0.018 + 0.025 * (0.5 + 0.5 * Math.sin(i * 1.83)));
      ctx.beginPath();
      ctx.moveTo(c + Math.cos(angle) * inner, c + Math.sin(angle) * inner);
      ctx.quadraticCurveTo(
        c + Math.cos(angle + 0.035) * ((inner + outer) * 0.55),
        c + Math.sin(angle + 0.035) * ((inner + outer) * 0.55) + bend,
        c + Math.cos(angle) * outer,
        c + Math.sin(angle) * outer,
      );
      ctx.strokeStyle = `rgba(255,249,235,${0.055 + 0.075 * (0.5 + 0.5 * Math.sin(i * 2.07))})`;
      ctx.lineWidth = 1.1 + (i % 3) * 0.65;
      ctx.stroke();
    }

    // Delicate pearly edge around the occulted photosphere.
    const limb = ctx.createRadialGradient(c, c, c * 0.335, c, c, c * 0.385);
    limb.addColorStop(0, 'rgba(255,255,255,0)');
    limb.addColorStop(0.48, 'rgba(255,252,242,0.18)');
    limb.addColorStop(0.68, 'rgba(255,247,226,0.32)');
    limb.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = limb;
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

    // Use the actual camera origin for angular geometry and screen-space placement.
    // This is the same origin used by CelestialDiscRenderer; using the drone observer
    // here introduces parallax when the camera and observer positions differ.
    const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(input.moonEcef, input.cameraPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(cameraToSun);
    const moonDistance = Cartesian3.magnitude(cameraToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(cameraToSun, sunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, moonDistance, cameraToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1),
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

    // cameraToSun/cameraToMoon are the normalized vectors used by the solar-disc
    // renderer too, so the diamond flash and Bailey beads stay locked to the lunar limb.

    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(sunAngularRadius) * sunProxyDistance;
    const moonProxyRadius = Math.tan(moonAngularRadius) * input.visualDistanceM;

    // TOTALITY_SOLAR_CORONA_ENABLED_V1
    // The source Unreal implementation reveals the corona at full totality.
    // Keep it behind the lunar silhouette and in front of the solar proxy.
    const coronaTotalAlpha = isTotality
      ? clamp((coverage - 0.998) / (1.0 - 0.998), 0, 1)
      : 0;
    if (coronaTotalAlpha > 0) {
      this.corona.show = true;
      const coronaDepth = input.visualDistanceM + Math.min(
        SOLAR_PROXY_DEPTH_OFFSET_M * 0.5,
        moonProxyRadius * 0.35,
      );
      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, coronaDepth);
      // Canvas streamers end at 0.65 of its radius. Scale the billboard so
      // that this outer edge reaches 1.85 solar radii, while the bright inner
      // rim at 0.35 of the canvas radius aligns with the solar limb.
      const coronaCanvasRadiusInSolarRadii = CORONA_OUTER_RADIUS_IN_SOLAR_RADII /
        CORONA_STREAMER_OUTER_RADIUS_FRACTION;
      this.corona.width = Math.max(1, 2 * sunProxyRadius * coronaCanvasRadiusInSolarRadii);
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


def locate_target(project_root: Path | None) -> Path:
    candidates: list[Path] = []
    if project_root is not None:
        root = project_root.expanduser().resolve()
        candidates.extend([
            root / "src" / "eclipse-optical-effects.ts",
            root / "frontend" / "src" / "eclipse-optical-effects.ts",
        ])
    script_dir = Path(__file__).resolve().parent
    candidates.extend([
        script_dir / "src" / "eclipse-optical-effects.ts",
        script_dir / "frontend" / "src" / "eclipse-optical-effects.ts",
        Path.cwd() / "src" / "eclipse-optical-effects.ts",
        Path.cwd() / "frontend" / "src" / "eclipse-optical-effects.ts",
    ])
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.is_file():
            return candidate
    searched = "\n".join(f" - {p}" for p in candidates)
    raise FileNotFoundError(
        "Nu gasesc frontend/src/eclipse-optical-effects.ts. "
        "Pune scriptul in frontend/ sau ruleaza-l din frontend/.\nCautat in:\n" + searched
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, default=None,
                        help="optional frontend directory or project root")
    args = parser.parse_args()

    try:
        target = locate_target(args.project_root)
        current = target.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 2

    if "TOTALITY_SOLAR_CORONA_ENABLED_V1" in current:
        if ("const coronaTotalAlpha = isTotality" in current
                and "CORONA_OUTER_RADIUS_IN_SOLAR_RADII = 1.85" in current):
            print("Efectele de totalitate V1 sunt deja instalate. Nu am modificat fisierul.")
            return 0
        print("EROARE: markerul instalarii exista, dar verificarile nu corespund. Oprire fara modificari.", file=sys.stderr)
        return 3

    required_old = [
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;",
        "const coronaTotalAlpha = 0;",
        "this.corona.width = Math.max(1, 2 * moonProxyRadius * 2.6);",
        "DIAMOND_START_COVERAGE = 0.997",
        "BEADS_START_COVERAGE = 0.99925",
    ]
    missing = [marker for marker in required_old if marker not in current]
    if missing:
        print("EROARE: fisierul local nu corespunde versiunii inspectate. Nu am modificat nimic.", file=sys.stderr)
        for marker in missing:
            print(f"  Lipseste: {marker}", file=sys.stderr)
        print("Trimite versiunea locala actuala a eclipse-optical-effects.ts.", file=sys.stderr)
        return 4

    backup = target.with_name(
        target.name + ".backup-totality-optics-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    temp_path: Path | None = None
    try:
        shutil.copy2(target, backup)
        fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
        temp_path = Path(temp_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(UPDATED_SOURCE)
        # Verify the temporary output before replacing the user's file.
        check = temp_path.read_text(encoding="utf-8")
        checks = [
            "TOTALITY_SOLAR_CORONA_ENABLED_V1",
            "const coronaTotalAlpha = isTotality",
            "this.corona.show = true;",
            "CORONA_OUTER_RADIUS_IN_SOLAR_RADII = 1.85",
            "DIAMOND_START_COVERAGE = 0.997",
            "BEADS_START_COVERAGE = 0.99925",
        ]
        if any(item not in check for item in checks) or "const coronaTotalAlpha = 0;" in check:
            raise RuntimeError("Validarea interna a fisierului modificat a esuat.")
        os.replace(temp_path, target)
        temp_path = None
    except Exception as exc:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        if backup.exists():
            shutil.copy2(backup, target)
        print(f"EROARE: {exc}. Fisierul original a fost restaurat din backup.", file=sys.stderr)
        return 5

    print("Efectele optice de totalitate au fost instalate cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Diamond Ring: 99.700% - 99.925% acoperire (pastrat).")
    print("Bailey Beads: 99.925% - 99.999% acoperire, 6 margele cu flicker (pastrate).")
    print("Corona: activata numai la totalitate; streamere pana la 1.85 raze solare.")
    print("Urmatorul pas: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
