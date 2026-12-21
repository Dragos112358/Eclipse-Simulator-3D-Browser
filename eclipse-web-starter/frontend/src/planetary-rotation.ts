// IAU_WGCCRE_2015_PLANET_ORIENTATION_V1
// Body-fixed orientation from the IAU Working Group on Cartographic Coordinates
// and Rotational Elements (2015): pole right ascension/declination and prime
// meridian W are evaluated at Cesium's simulation JulianDate.
//
// Important: this uses simulation time, not performance.now() and not a second
// multiplier. Cesium clock.currentTime already advances by clock.multiplier, so
// x300 naturally produces 300x the physical axial rotation rate and pause freezes it.

import {
  CallbackProperty,
  Cartesian3,
  Cartographic,
  Ellipsoid,
  JulianDate,
  Matrix3,
  Matrix4,
  Quaternion,
  Transforms,
} from 'cesium';

const DEG = Math.PI / 180;
const RAD = 180 / Math.PI;
const J2000_JD = 2451545.0;
const SECONDS_PER_DAY = 86_400;
const TT_MINUS_TAI_SECONDS = 32.184;

export type PlanetOrientationObserverProvider = () => Cartesian3 | null;

type RotationElements = { alphaDeg: number; deltaDeg: number; wDeg: number };

// The ICRF -> Earth-fixed matrix is identical for all seven planets at a given
// simulation instant. Cache it so Cesium's clock callback does this expensive
// transform once per simulation time, not once per planet.
let cachedIcrfEpoch: JulianDate | undefined;
const cachedIcrfToFixed = new Matrix3();
let cachedIcrfTransformAvailable = false;

function getCachedIcrfToFixed(time: JulianDate): Matrix3 | undefined {
  if (!cachedIcrfEpoch || !JulianDate.equals(time, cachedIcrfEpoch)) {
    if (cachedIcrfEpoch) JulianDate.clone(time, cachedIcrfEpoch);
    else cachedIcrfEpoch = JulianDate.clone(time);
    cachedIcrfTransformAvailable =
      Transforms.computeIcrfToFixedMatrix(time, cachedIcrfToFixed) !== undefined;
  }
  return cachedIcrfTransformAvailable ? cachedIcrfToFixed : undefined;
}

function sinDeg(value: number): number {
  return Math.sin(value * DEG);
}

function cosDeg(value: number): number {
  return Math.cos(value * DEG);
}

function wrapDegrees(value: number): number {
  return ((value % 360) + 360) % 360;
}

/** IAU 2015 Table 1 rotational elements, including the published periodic terms. */
function getIau2015Elements(name: string, d: number, t: number): RotationElements | null {
  switch (name) {
    case 'Mercury': {
      const m1 = 174.7910857 + 4.092335 * d;
      const m2 = 349.5821714 + 8.184670 * d;
      const m3 = 164.3732571 + 12.277005 * d;
      const m4 = 339.1643429 + 16.369340 * d;
      const m5 = 153.9554286 + 20.461675 * d;
      return {
        alphaDeg: 281.0103 - 0.0328 * t,
        deltaDeg: 61.4155 - 0.0049 * t,
        wDeg: 329.5988 + 6.1385108 * d
          + 0.01067257 * sinDeg(m1)
          - 0.00112309 * sinDeg(m2)
          - 0.00011040 * sinDeg(m3)
          - 0.00002539 * sinDeg(m4)
          - 0.00000571 * sinDeg(m5),
      };
    }
    case 'Venus':
      // Negative W rate is the observed retrograde rotation.
      return { alphaDeg: 272.76, deltaDeg: 67.16, wDeg: 160.20 - 1.4813688 * d };
    case 'Mars': {
      const alphaDeg = 317.269202 - 0.10927547 * t
        + 0.000068 * sinDeg(198.991226 + 19139.4819985 * t)
        + 0.000238 * sinDeg(226.292679 + 38280.8511281 * t)
        + 0.000052 * sinDeg(249.663391 + 57420.7251593 * t)
        + 0.000009 * sinDeg(266.183510 + 76560.6367950 * t)
        + 0.419057 * sinDeg(79.398797 + 0.5042615 * t);
      const deltaDeg = 54.432516 - 0.05827105 * t
        + 0.000051 * cosDeg(122.433576 + 19139.9407476 * t)
        + 0.000141 * cosDeg(43.058401 + 38280.8753272 * t)
        + 0.000031 * cosDeg(57.663379 + 57420.7517205 * t)
        + 0.000005 * cosDeg(79.476401 + 76560.6495004 * t)
        + 1.591274 * cosDeg(166.325722 + 0.5042615 * t);
      const wDeg = 176.049863 + 350.891982443297 * d
        + 0.000145 * sinDeg(129.071773 + 19140.0328244 * t)
        + 0.000157 * sinDeg(36.352167 + 38281.0473591 * t)
        + 0.000040 * sinDeg(56.668646 + 57420.9295360 * t)
        + 0.000001 * sinDeg(67.364003 + 76560.2552215 * t)
        + 0.000001 * sinDeg(104.792680 + 95700.4387578 * t)
        + 0.584542 * sinDeg(95.391654 + 0.5042615 * t);
      return { alphaDeg, deltaDeg, wDeg };
    }
    case 'Jupiter': {
      const ja = 99.360714 + 4850.4046 * t;
      const jb = 175.895369 + 1191.9605 * t;
      const jc = 300.323162 + 262.5475 * t;
      const jd = 114.012305 + 6070.2476 * t;
      const je = 49.511251 + 64.3000 * t;
      return {
        alphaDeg: 268.056595 - 0.006499 * t
          + 0.000117 * sinDeg(ja) + 0.000938 * sinDeg(jb)
          + 0.001432 * sinDeg(jc) + 0.000030 * sinDeg(jd)
          + 0.002150 * sinDeg(je),
        deltaDeg: 64.495303 + 0.002413 * t
          + 0.000050 * cosDeg(ja) + 0.000404 * cosDeg(jb)
          + 0.000617 * cosDeg(jc) - 0.000013 * cosDeg(jd)
          + 0.000926 * cosDeg(je),
        // IAU System III: deep-interior / magnetic rotation, not cloud System I/II.
        wDeg: 284.95 + 870.5360000 * d,
      };
    }
    case 'Saturn':
      return {
        alphaDeg: 40.589 - 0.036 * t,
        deltaDeg: 83.537 - 0.004 * t,
        // IAU System III rotation reference.
        wDeg: 38.90 + 810.7939024 * d,
      };
    case 'Uranus':
      return {
        alphaDeg: 257.311,
        deltaDeg: -15.175,
        // Negative W rate is retrograde.
        wDeg: 203.81 - 501.1600928 * d,
      };
    case 'Neptune': {
      const n = 357.85 + 52.316 * t;
      return {
        alphaDeg: 299.36 + 0.70 * sinDeg(n),
        deltaDeg: 43.46 - 0.51 * cosDeg(n),
        // IAU System II, based on optically observed atmospheric features.
        wDeg: 249.978 + 541.1397757 * d - 0.48 * sinDeg(n),
      };
    }
    default:
      return null;
  }
}

/** Convert an ICRF equatorial RA/Dec unit vector into the observer's ENU frame. */
function equatorialToEnu(
  rightAscensionDeg: number,
  declinationDeg: number,
  localSiderealDeg: number,
  latitudeDeg: number,
  result: Cartesian3,
): Cartesian3 {
  const hourAngle = (localSiderealDeg - rightAscensionDeg) * DEG;
  const dec = declinationDeg * DEG;
  const lat = latitudeDeg * DEG;
  const sinDec = Math.sin(dec);
  const cosDec = Math.cos(dec);
  const sinLat = Math.sin(lat);
  const cosLat = Math.cos(lat);
  const sinHour = Math.sin(hourAngle);
  const cosHour = Math.cos(hourAngle);

  // ENU axes are east, north, up. The formula is the standard equatorial-to-
  // horizontal transform, with hour angle = local sidereal time - right ascension.
  result.x = -cosDec * sinHour;
  result.y = sinDec * cosLat - cosDec * sinLat * cosHour;
  result.z = sinLat * sinDec + cosLat * cosDec * cosHour;
  return Cartesian3.normalize(result, result);
}

/**
 * Return the planet's body-fixed local frame as an ECEF quaternion.
 * Local +Z is the IAU north pole, local +X points along the IAU prime meridian,
 * and local +Y completes a right-handed frame. The containing Cesium Entity's
 * EllipsoidGraphics therefore rotates as real 3D geometry, not as a 2D image.
 */
export function computeIauPlanetOrientationEcef(
  bodyName: string,
  time: JulianDate,
  observerPositionEcef: Cartesian3,
  result?: Quaternion,
): Quaternion | undefined {
  // Cesium JulianDate is stored in TAI. The IAU rotation arguments use TT/TDB;
  // adding TT-TAI avoids converting through JavaScript Date/UTC (which loses
  // sub-millisecond precision and leap-second representation).
  const tt = JulianDate.addSeconds(time, TT_MINUS_TAI_SECONDS, new JulianDate());
  const jd = tt.dayNumber + tt.secondsOfDay / SECONDS_PER_DAY;
  const d = jd - J2000_JD;
  const t = d / 36525.0;
  const elements = getIau2015Elements(bodyName, d, t);
  if (!elements) return undefined;

  // Build the IAU body-fixed basis in the inertial ICRF frame. Q is the node
  // at alpha + 90 degrees on the ICRF equator; W is measured easterly from Q
  // along the planet's equator to the prime meridian.
  const alpha = elements.alphaDeg * DEG;
  const delta = elements.deltaDeg * DEG;
  const poleIcrf = new Cartesian3(
    Math.cos(delta) * Math.cos(alpha),
    Math.cos(delta) * Math.sin(alpha),
    Math.sin(delta),
  );
  const nodeQIcrf = new Cartesian3(-Math.sin(alpha), Math.cos(alpha), 0);
  const poleCrossQ = Cartesian3.cross(poleIcrf, nodeQIcrf, new Cartesian3());
  const w = wrapDegrees(elements.wDeg) * DEG;
  const bodyXIcrf = Cartesian3.normalize(Cartesian3.add(
    Cartesian3.multiplyByScalar(nodeQIcrf, Math.cos(w), new Cartesian3()),
    Cartesian3.multiplyByScalar(poleCrossQ, Math.sin(w), new Cartesian3()),
    new Cartesian3(),
  ), new Cartesian3());
  const bodyYIcrf = Cartesian3.normalize(
    Cartesian3.cross(poleIcrf, bodyXIcrf, new Cartesian3()),
    new Cartesian3(),
  );

  // Prefer Cesium's full ICRF -> ITRF transform when its XYS/EOP data is ready.
  // Its data may be unavailable at unusual deep-history dates, so use the
  // explicit Greenwich/local-sidereal transform as a deterministic fallback.
  const icrfToFixed = getCachedIcrfToFixed(time);
  let bodyXFixed: Cartesian3;
  let bodyYFixed: Cartesian3;
  let poleFixed: Cartesian3;
  if (icrfToFixed) {
    bodyXFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, bodyXIcrf, new Cartesian3()), new Cartesian3(),
    );
    bodyYFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, bodyYIcrf, new Cartesian3()), new Cartesian3(),
    );
    poleFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, poleIcrf, new Cartesian3()), new Cartesian3(),
    );
  } else {
    const cartographic = Cartographic.fromCartesian(observerPositionEcef, Ellipsoid.WGS84);
    if (!cartographic) return undefined;
    // IAU Earth Rotation Angle approximation (UTC used for UT1 here); longitude
    // is added to get local sidereal time. The observer ENU matrix maps the
    // fallback equatorial basis into the simulator's ECEF frame.
    const gmstDeg = 280.46061837 + 360.98564736629 * d
      + 0.000387933 * t * t - (t * t * t) / 38710000.0;
    const localSiderealDeg = gmstDeg + cartographic.longitude * RAD;
    const poleEnu = equatorialToEnu(
      elements.alphaDeg, elements.deltaDeg, localSiderealDeg,
      cartographic.latitude * RAD, new Cartesian3(),
    );
    const nodeQEnu = equatorialToEnu(
      elements.alphaDeg + 90.0, 0.0, localSiderealDeg,
      cartographic.latitude * RAD, new Cartesian3(),
    );
    const poleCrossQEnu = Cartesian3.cross(poleEnu, nodeQEnu, new Cartesian3());
    const bodyXEnu = Cartesian3.normalize(Cartesian3.add(
      Cartesian3.multiplyByScalar(nodeQEnu, Math.cos(w), new Cartesian3()),
      Cartesian3.multiplyByScalar(poleCrossQEnu, Math.sin(w), new Cartesian3()),
      new Cartesian3(),
    ), new Cartesian3());
    const bodyYEnu = Cartesian3.normalize(
      Cartesian3.cross(poleEnu, bodyXEnu, new Cartesian3()), new Cartesian3(),
    );
    const enuToFixed = Transforms.eastNorthUpToFixedFrame(
      observerPositionEcef, Ellipsoid.WGS84, new Matrix4(),
    );
    bodyXFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, bodyXEnu, new Cartesian3()), new Cartesian3(),
    );
    bodyYFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, bodyYEnu, new Cartesian3()), new Cartesian3(),
    );
    poleFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, poleEnu, new Cartesian3()), new Cartesian3(),
    );
  }

  // Cesium Matrix3 constructor arguments are row-major; columns are body X/Y/Z.
  const bodyToFixed = new Matrix3(
    bodyXFixed.x, bodyYFixed.x, poleFixed.x,
    bodyXFixed.y, bodyYFixed.y, poleFixed.y,
    bodyXFixed.z, bodyYFixed.z, poleFixed.z,
  );
  return Quaternion.fromRotationMatrix(bodyToFixed, result);
}

/** A stable Cesium property which follows the simulator's JulianDate clock. */
export function createIauPlanetOrientationProperty(
  bodyName: string,
  getObserverPositionEcef: PlanetOrientationObserverProvider,
): CallbackProperty {
  const lastQuaternion = new Quaternion();
  let hasLastQuaternion = false;

  return new CallbackProperty((time, result) => {
    const observerPosition = getObserverPositionEcef();
    // Cesium 1.140 types CallbackProperty time as JulianDate | undefined.
    // During startup/evaluation there may be no simulation timestamp yet;
    // keep the last valid body orientation until a real clock time is supplied.
    if (time && observerPosition) {
      const orientation = computeIauPlanetOrientationEcef(
        bodyName, time, observerPosition, result as Quaternion | undefined,
      );
      if (orientation) {
        Quaternion.clone(orientation, lastQuaternion);
        hasLastQuaternion = true;
        return orientation;
      }
    }

    return hasLastQuaternion
      ? Quaternion.clone(lastQuaternion, result as Quaternion | undefined)
      : Quaternion.clone(Quaternion.IDENTITY, result as Quaternion | undefined);
  }, false);
}

// PLANET_ROTATION_CALLBACK_OPTIONAL_TIME_GUARD_V7_2
