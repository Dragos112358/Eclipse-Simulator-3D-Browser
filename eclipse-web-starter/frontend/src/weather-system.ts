import {
  Cartesian2,
  Cartesian3,
  Cartographic,
  Color,
  Ellipsoid,
  PostProcessStage,
  type Viewer,
} from 'cesium';

export type WeatherSettings = {
  cloudAltitudeKm: number;
  cloudCoverage: number;
  cloudThicknessKm: number;
  fogDensity: number;
  fogBaseHeightKm: number;
  fogHeightFalloff: number;
  fogColor: string;
  enableRain: boolean;
  enableSnow: boolean;
};

export const WEATHER_GROUND_VIEW_MAX_AGL_M = 10_000; // MOBILE_PERFORMANCE_PINCH_WEATHER_V1

export const DEFAULT_WEATHER_SETTINGS: WeatherSettings = {
  cloudAltitudeKm: 6.1,
  cloudCoverage: 0.0, //dureaza mai mult incarcarea cu nori, asa ca ramane default la 0.0
  cloudThicknessKm: 2.4,
  fogDensity: 0.0, //aici am pus default la 0.0, sa nu se vada, dar poate fi activata usor 
  fogBaseHeightKm: 0,
  fogHeightFalloff: 0.35,
  fogColor: '#aebed2',
  enableRain: false,
  enableSnow: false,
};

const WEATHER_FRAGMENT_SHADER = `
uniform sampler2D colorTexture;
uniform sampler2D depthTexture;
uniform vec2 viewportSize;
uniform float cloudAltitudeKm;
uniform float cloudCoverage;
uniform float cloudThicknessKm;
uniform float fogDensity;
uniform float fogBaseHeightKm;
uniform float fogHeightFalloff;
uniform vec4 fogColor;
uniform float enableRain;
uniform float enableSnow;
uniform float weatherTime;
uniform float earthRadius;
in vec2 v_textureCoordinates;

float hash31(vec3 p) {
    p = fract(p * 0.1031);
    p += dot(p, p.yzx + 33.33);
    return fract((p.x + p.y) * p.z);
}

float noise3(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    float n000 = hash31(i + vec3(0.0, 0.0, 0.0));
    float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
    float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
    float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
    float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
    float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
    float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
    float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
    float x00 = mix(n000, n100, f.x);
    float x10 = mix(n010, n110, f.x);
    float x01 = mix(n001, n101, f.x);
    float x11 = mix(n011, n111, f.x);
    return mix(mix(x00, x10, f.y), mix(x01, x11, f.y), f.z);
}

bool raySphere(vec3 origin, vec3 direction, float radius, out float nearT, out float farT) {
    float b = dot(origin, direction);
    float c = dot(origin, origin) - radius * radius;
    float discriminant = b * b - c;
    if (discriminant < 0.0) {
        nearT = 0.0;
        farT = 0.0;
        return false;
    }
    float root = sqrt(discriminant);
    nearT = -b - root;
    farT = -b + root;
    return farT > 0.0;
}

float cloudField(vec3 worldPosition) {
    vec3 drift = vec3(weatherTime * 0.0032, weatherTime * 0.0007, -weatherTime * 0.0015);
    vec3 p = worldPosition * 0.00015 + drift;
    float broad = noise3(p);
    float detail = noise3(p * 2.65 + vec3(17.2, 8.4, 31.7));
    return clamp(broad * 0.72 + detail * 0.28, 0.0, 1.0);
}

float getSceneDistance(float depth, vec2 uv) {
    if (depth <= 0.0) return 1.0e12;
    vec4 eyePosition = czm_windowToEyeCoordinates(uv * viewportSize, depth);
    vec3 eye = eyePosition.xyz / max(eyePosition.w, 1.0e-7);
    return length(eye);
}

vec3 getWorldRay() {
    vec2 ndc = v_textureCoordinates * 2.0 - 1.0;
    vec4 eyeFar = czm_inverseProjection * vec4(ndc, 1.0, 1.0);
    vec3 eyeDirection = normalize(eyeFar.xyz / max(abs(eyeFar.w), 1.0e-7));
    return normalize(mat3(czm_inverseView) * eyeDirection);
}

vec4 renderVolumetricClouds(vec3 rayDirection, float sceneDistance) {
    if (cloudCoverage <= 0.001 || cloudThicknessKm <= 0.01) return vec4(0.0);

    vec3 rayOrigin = czm_viewerPositionWC;
    float lowerRadius = earthRadius + max(0.15, cloudAltitudeKm - cloudThicknessKm * 0.5) * 1000.0;
    float upperRadius = earthRadius + (cloudAltitudeKm + cloudThicknessKm * 0.5) * 1000.0;
    float outerNear;
    float outerFar;
    if (!raySphere(rayOrigin, rayDirection, upperRadius, outerNear, outerFar)) return vec4(0.0);

    float startT = max(outerNear, 0.0);
    float endT = min(outerFar, sceneDistance);
    float innerNear;
    float innerFar;
    bool hitInner = raySphere(rayOrigin, rayDirection, lowerRadius, innerNear, innerFar);
    if (hitInner) {
        if (length(rayOrigin) < lowerRadius) {
            startT = max(startT, innerFar);
        } else if (innerNear > 0.0) {
            endT = min(endT, innerNear);
        }
    }
    if (endT <= startT + 1.0) return vec4(0.0);

    const int STEPS = 12;
    float stepLength = (endT - startT) / float(STEPS);
    float transmittance = 1.0;
    vec3 cloudRadiance = vec3(0.0);
    float threshold = mix(0.80, 0.36, clamp(cloudCoverage, 0.0, 1.0));
    float layerThickness = max(1.0, upperRadius - lowerRadius);

    for (int i = 0; i < STEPS; i++) {
        float t = startT + (float(i) + 0.5) * stepLength;
        vec3 samplePosition = rayOrigin + rayDirection * t;
        float heightFraction = clamp((length(samplePosition) - lowerRadius) / layerThickness, 0.0, 1.0);
        float verticalProfile = smoothstep(0.0, 0.13, heightFraction) *
            (1.0 - smoothstep(0.78, 1.0, heightFraction));
        float field = cloudField(samplePosition);
        float shape = smoothstep(threshold, min(0.99, threshold + 0.15), field);
        float density = shape * verticalProfile * clamp(cloudCoverage * 1.35, 0.0, 1.0);
        float sampleAlpha = 1.0 - exp(-density * stepLength * 0.00072);
        float topLight = 0.30 + 0.70 * smoothstep(0.12, 0.92, heightFraction);
        vec3 sampleColor = mix(vec3(0.28, 0.35, 0.45), vec3(0.94, 0.96, 1.0), topLight);
        cloudRadiance += transmittance * sampleAlpha * sampleColor;
        transmittance *= (1.0 - sampleAlpha);
        if (transmittance < 0.025) break;
    }

    return vec4(cloudRadiance, 1.0 - transmittance);
}

float rainPattern(vec2 uv) {
    vec2 grid = uv * vec2(170.0, 92.0);
    vec2 cell = floor(grid + vec2(0.0, -weatherTime * 3.8));
    float seed = hash31(vec3(cell, floor(weatherTime * 7.0)));
    float x = fract(grid.x + seed * 0.31);
    float y = fract(grid.y - weatherTime * 3.8 + seed);
    float narrowLine = 1.0 - smoothstep(0.012, 0.045, abs(x - 0.5));
    float segment = step(0.10, y) * (1.0 - step(0.92, y));
    return narrowLine * segment * step(0.70, seed);
}

float snowPattern(vec2 uv) {
    vec2 grid = uv * vec2(92.0, 54.0) + vec2(0.0, -weatherTime * 0.18);
    vec2 cell = floor(grid);
    vec2 local = fract(grid);
    float seed = hash31(vec3(cell, floor(weatherTime * 1.6)));
    vec2 drift = vec2(sin(weatherTime * 0.7 + seed * 6.283) * 0.08, 0.0);
    float radius = mix(0.018, 0.045, hash31(vec3(cell, 19.7)));
    float distanceToFlake = length(local - vec2(0.5) + drift);
    float flake = 1.0 - smoothstep(radius * 0.55, radius, distanceToFlake);
    return flake * step(0.91, seed);
}

void main(void) {
    vec2 uv = v_textureCoordinates;
    vec4 sceneColor = texture(colorTexture, uv);
    float depth = czm_unpackDepth(texture(depthTexture, uv));
    float sceneDistance = getSceneDistance(depth, uv);
    vec3 rayDirection = getWorldRay();
    vec3 result = sceneColor.rgb;

    // Exponential height fog: density decays with height above the selected base.
    if (fogDensity > 0.00001 && depth > 0.0) {
        vec4 eyePosition = czm_windowToEyeCoordinates(uv * viewportSize, depth);
        vec4 worldPosition4 = czm_inverseView * eyePosition;
        vec3 worldPosition = worldPosition4.xyz / max(worldPosition4.w, 1.0e-7);
        float distanceKm = sceneDistance * 0.001;
        float pixelHeightKm = max(0.0, (length(worldPosition) - earthRadius) * 0.001);
        float heightFactor = exp(-max(0.0, pixelHeightKm - fogBaseHeightKm) * fogHeightFalloff);
        float fogAmount = 1.0 - exp(-fogDensity * distanceKm * heightFactor);
        result = mix(result, fogColor.rgb, clamp(fogAmount * fogColor.a, 0.0, 0.96));
    }

    // Ray-marched 3D density inside a spherical cloud layer around the Earth.
    vec4 clouds = renderVolumetricClouds(rayDirection, sceneDistance);
    if (clouds.a > 0.001) {
        result = clouds.rgb + result * (1.0 - clouds.a);
    }

    if (enableRain > 0.5) {
        float rain = rainPattern(uv) * 0.30;
        result = mix(result, vec3(0.78, 0.86, 0.96), rain);
    }
    if (enableSnow > 0.5) {
        float snow = snowPattern(uv) * 0.88;
        result = mix(result, vec3(0.96, 0.985, 1.0), snow);
    }

    out_FragColor = vec4(result, sceneColor.a);
}
`;

export class WeatherSystem {
  private readonly viewer: Viewer;
  private readonly stage: PostProcessStage | null;
  private settings: WeatherSettings = { ...DEFAULT_WEATHER_SETTINGS };
  private groundViewEnabled = false;
  private readonly startTime = performance.now();
  private readonly viewportSize = new Cartesian2(1, 1);
  private readonly scratchCartographic = new Cartographic();
  private readonly scratchSurface = new Cartesian3();
  private fogColor = Color.fromCssColorString(DEFAULT_WEATHER_SETTINGS.fogColor) ?? Color.WHITE.clone();
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    // Cesium 1.140 exposes the rendering context at runtime, but Scene's
    // public TypeScript declaration does not include `context`. Keep this
    // capability check without weakening the type of the rest of the scene.
    const sceneContext = (viewer.scene as unknown as { context?: { depthTexture?: boolean } }).context;
    if (!sceneContext?.depthTexture) {
      console.warn('[Weather] Volumetric clouds and height fog require depth-texture support. Weather controls will remain available but rendering is disabled.');
      this.stage = null;
      return;
    }

    const weatherStage = new PostProcessStage({
      name: 'eclipse-simulator-volumetric-weather-v1',
      fragmentShader: WEATHER_FRAGMENT_SHADER,
      textureScale: 0.5,
      uniforms: {
        viewportSize: () => this.getViewportSize(),
        cloudAltitudeKm: () => this.settings.cloudAltitudeKm,
        cloudCoverage: () => this.settings.cloudCoverage,
        cloudThicknessKm: () => this.settings.cloudThicknessKm,
        fogDensity: () => this.settings.fogDensity,
        fogBaseHeightKm: () => this.settings.fogBaseHeightKm,
        fogHeightFalloff: () => this.settings.fogHeightFalloff,
        fogColor: () => this.fogColor,
        enableRain: () => this.settings.enableRain ? 1.0 : 0.0,
        enableSnow: () => this.settings.enableSnow ? 1.0 : 0.0,
        weatherTime: () => (performance.now() - this.startTime) / 1000,
        earthRadius: () => this.getEarthSurfaceRadius(),
      },
    });
    // Collection.add() is typed as PostProcessStage | PostProcessStageComposite
    // in Cesium; keep our known concrete stage instead of assigning that union.
    viewer.scene.postProcessStages.add(weatherStage);
    this.stage = weatherStage;
    this.applyStageVisibility();
  }

  setViewContext(groundViewEnabled: boolean): void { // WEATHER_GROUND_VIEW_ONLY_V2
    if (this.destroyed || this.viewer.isDestroyed()) return;
    const next = Boolean(groundViewEnabled);
    if (this.groundViewEnabled === next) return;
    this.groundViewEnabled = next;
    this.applyStageVisibility();
    this.viewer.scene.requestRender();
  }

  setSettings(settings: WeatherSettings): void {
    if (this.destroyed) return;
    this.settings = {
      cloudAltitudeKm: Math.min(20, Math.max(0.5, Number(settings.cloudAltitudeKm) || 0.5)),
      cloudCoverage: Math.min(1, Math.max(0, Number(settings.cloudCoverage) || 0)),
      cloudThicknessKm: Math.min(6, Math.max(0.2, Number(settings.cloudThicknessKm) || 0.2)),
      fogDensity: Math.min(0.8, Math.max(0, Number(settings.fogDensity) || 0)),
      fogBaseHeightKm: Math.min(8, Math.max(0, Number(settings.fogBaseHeightKm) || 0)),
      fogHeightFalloff: Math.min(3, Math.max(0.05, Number(settings.fogHeightFalloff) || 0.05)),
      fogColor: settings.fogColor || DEFAULT_WEATHER_SETTINGS.fogColor,
      enableRain: Boolean(settings.enableRain),
      enableSnow: Boolean(settings.enableSnow),
    };
    this.fogColor = Color.fromCssColorString(this.settings.fogColor) ?? Color.WHITE.clone();
    this.applyStageVisibility();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  private getViewportSize(): Cartesian2 {
    this.viewportSize.x = Math.max(1, this.viewer.scene.drawingBufferWidth);
    this.viewportSize.y = Math.max(1, this.viewer.scene.drawingBufferHeight);
    return this.viewportSize;
  }

  private getEarthSurfaceRadius(): number {
    const cameraPosition = this.viewer.camera.positionWC;
    const cartographic = Ellipsoid.WGS84.cartesianToCartographic(cameraPosition, this.scratchCartographic);
    if (!cartographic) return Ellipsoid.WGS84.maximumRadius;
    const surface = Ellipsoid.WGS84.cartographicToCartesian(
      new Cartographic(cartographic.longitude, cartographic.latitude, 0),
      this.scratchSurface,
    );
    return Cartesian3.magnitude(surface);
  }

  private applyStageVisibility(): void {
    if (!this.stage) return;
    const hasWeather = this.settings.cloudCoverage > 0.001 ||
      this.settings.fogDensity > 0.00001 ||
      this.settings.enableRain ||
      this.settings.enableSnow;
    // Clouds, fog and precipitation are entirely suppressed in top/overhead views
    // and whenever the drone is above the ground-level AGL limit.
    const visible = this.groundViewEnabled && hasWeather;
    this.stage.enabled = visible;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (this.stage && !this.viewer.isDestroyed()) {
      this.viewer.scene.postProcessStages.remove(this.stage);
    }
  }
}
