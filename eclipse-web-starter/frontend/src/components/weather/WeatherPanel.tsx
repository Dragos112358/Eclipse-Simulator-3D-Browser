import './weather-panel.css';
import { DEFAULT_WEATHER_SETTINGS, type WeatherSettings } from '../../weather-system';

type RangeFieldProps = {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  digits?: number;
  suffix?: string;
  onChange: (value: number) => void;
};

function RangeField({ id, label, value, min, max, step, digits = 1, suffix = '', onChange }: RangeFieldProps) {
  return (
    <div className="weather-range-field">
      <label htmlFor={id}>{label}</label>
      <div className="weather-range-line">
        <input
          id={id}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(event) => onChange(Number(event.currentTarget.value))}
        />
        <output htmlFor={id}>{value.toFixed(digits)}{suffix}</output>
      </div>
    </div>
  );
}

type WeatherPanelProps = {
  settings: WeatherSettings;
  onChange: (settings: WeatherSettings) => void;
  onReset: () => void;
  onClose: () => void;
};

export function WeatherPanel({ settings, onChange, onReset, onClose }: WeatherPanelProps) {
  const update = <K extends keyof WeatherSettings>(key: K, value: WeatherSettings[K]) => {
    onChange({ ...settings, [key]: value });
  };

  return (
    <div className="weather-panel-layer">
      <section className="weather-panel-window" role="dialog" aria-modal="false" aria-label="Atmospheric conditions">
        <header className="weather-panel-header">
          <div>
            <span className="weather-panel-kicker">ENVIRONMENT · LIVE RENDER SETTINGS</span>
            <h2>ATMOSPHERIC CONDITIONS</h2>
          </div>
          <button type="button" className="weather-panel-close" onClick={onClose} aria-label="Close weather controls">×</button>
        </header>

        <div className="weather-panel-content">
          <div className="weather-panel-section-label">VOLUMETRIC CLOUDS</div>
          <RangeField
            id="weather-cloud-altitude"
            label="Cloud Altitude (km)"
            value={settings.cloudAltitudeKm}
            min={0.5}
            max={20}
            step={0.1}
            onChange={(value) => update('cloudAltitudeKm', value)}
          />
          <RangeField
            id="weather-cloud-coverage"
            label="Cloud Coverage"
            value={settings.cloudCoverage}
            min={0}
            max={1}
            step={0.01}
            digits={2}
            onChange={(value) => update('cloudCoverage', value)}
          />
          <RangeField
            id="weather-cloud-thickness"
            label="Cloud Thickness (km)"
            value={settings.cloudThicknessKm}
            min={0.2}
            max={6}
            step={0.1}
            onChange={(value) => update('cloudThicknessKm', value)}
          />

          <div className="weather-panel-divider" />
          <div className="weather-panel-section-label">EXPONENTIAL HEIGHT FOG</div>
          <RangeField
            id="weather-fog-density"
            label="Fog Density"
            value={settings.fogDensity}
            min={0}
            max={0.8}
            step={0.005}
            digits={3}
            onChange={(value) => update('fogDensity', value)}
          />
          <RangeField
            id="weather-fog-base"
            label="Fog Base Height (km)"
            value={settings.fogBaseHeightKm}
            min={0}
            max={8}
            step={0.1}
            onChange={(value) => update('fogBaseHeightKm', value)}
          />
          <RangeField
            id="weather-fog-falloff"
            label="Fog Height Falloff"
            value={settings.fogHeightFalloff}
            min={0.05}
            max={3}
            step={0.05}
            digits={2}
            onChange={(value) => update('fogHeightFalloff', value)}
          />
          <label className="weather-color-field" htmlFor="weather-fog-color">
            <span>Fog Color</span>
            <input
              id="weather-fog-color"
              type="color"
              value={settings.fogColor}
              onChange={(event) => update('fogColor', event.currentTarget.value)}
            />
          </label>

          <div className="weather-panel-divider" />
          <div className="weather-panel-section-label">PRECIPITATION</div>
          <label className="weather-toggle-row">
            <input
              type="checkbox"
              checked={settings.enableRain}
              onChange={(event) => update('enableRain', event.currentTarget.checked)}
            />
            <span>Enable Rain</span>
          </label>
          <label className="weather-toggle-row">
            <input
              type="checkbox"
              checked={settings.enableSnow}
              onChange={(event) => update('enableSnow', event.currentTarget.checked)}
            />
            <span>Enable Snow</span>
          </label>

          <div className="weather-ground-note">CLOUDS &amp; FOG ARE ACTIVE ONLY IN GROUND / FPV VIEW BELOW 120 m AGL.</div>

          <div className="weather-panel-actions">
            <button type="button" className="weather-reset-button" onClick={onReset}>RESET WEATHER</button>
            <span>Changes are applied to the live Cesium scene.</span>
          </div>
        </div>
      </section>
    </div>
  );
}

export { DEFAULT_WEATHER_SETTINGS };

// WEATHER_GROUND_VIEW_ONLY_V2
