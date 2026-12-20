import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Popup,
  TileLayer,
} from "react-leaflet";
import {
  Area,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type {
  DashboardData,
  AirflowDagRun,
  AirflowTaskInstance,
  AirflowTaskLog,
  HourlyTraffic,
  PipelineJob,
  PipelineRunMetric,
  PipelineAlert,
  PipelineAnomaly,
  PipelineCatalogEntry,
  PipelineHistoryEntry,
  PipelineSpec,
  PipelineStep,
  Vessel,
  WeatherObservation,
  ZoneSummary,
} from "./types";
import { labels, translations, type Locale } from "./labels";

const REFRESH_INTERVAL_MS = 60_000;
const THEME_STORAGE_KEY = "tanger-med-dashboard-theme";
const ZONE_COLORS: Record<string, string> = {
  AU_PORT: "#37d6a1",
  MOUILLAGE: "#56a8ff",
  APPROCHE: "#ffb84d",
  TRANSIT: "#ff6d79",
};

type Theme = "dark" | "light";
type AuthUser = {
  id: number;
  username: string;
  full_name: string | null;
  email?: string | null;
  role: string;
  is_active?: boolean;
  created_at?: string | null;
  last_login_at?: string | null;
};

type AuthSessionItem = {
  session_id: string;
  created_at: string | null;
  expires_at: string | null;
  last_seen_at: string | null;
  user_agent: string;
  is_current: boolean;
};

type AuthAuditItem = {
  id: number;
  event_time: string | null;
  username: string | null;
  event_type: string;
  client_ip: string | null;
  detail: string | null;
};
const LOCALE_STORAGE_KEY = "tanger-med-locale";

function getInitialLocale(): Locale {
  if (typeof window === "undefined") return "fr";
  const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
  return saved === "en" || saved === "es" || saved === "fr" ? saved : "fr";
}

function getInitialTheme(): Theme {
  return window.localStorage.getItem(THEME_STORAGE_KEY) === "light" ? "light" : "dark";
}

function formatNumber(value: number | null | undefined, digits = 1): string {
  return value == null || !Number.isFinite(value)
    ? "—"
    : value.toLocaleString("fr-FR", {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits,
      });
}

function ShipLoader({
  label,
  size = "md",
}: {
  label?: string;
  size?: "sm" | "md" | "lg";
}) {
  return (
    <div
      className={`ship-loader ship-loader--${size}`}
      role="status"
      aria-live="polite"
      aria-label={label ?? "Loading"}
    >
      <div className="ship-loader__scene" aria-hidden="true">
        <div className="ship-loader__radar-ring" />
        <div className="ship-loader__vessel">
          <svg viewBox="0 0 120 56" fill="none" xmlns="http://www.w3.org/2000/svg">
            {/* Funnel + smoke */}
            <path className="ship-loader__smoke ship-loader__smoke--1" d="M40 16 C36 12, 34 8, 28 7" stroke="#94a3b8" strokeWidth="2.4" strokeLinecap="round" />
            <path className="ship-loader__smoke ship-loader__smoke--2" d="M42 13 C39 9, 37 6, 33 4" stroke="#94a3b8" strokeWidth="2" strokeLinecap="round" />
            <rect x="37" y="16" width="8" height="10" rx="1.5" fill="#475569" />
            <rect x="37" y="19" width="8" height="2.5" fill="#38bdf8" />
            {/* Bridge / superstructure */}
            <path d="M24 34 L24 23 L48 23 L52 29 L52 34 Z" fill="currentColor" opacity="0.92" />
            <rect x="28" y="26" width="4" height="3" rx="0.6" fill="#38bdf8" />
            <rect x="34" y="26" width="4" height="3" rx="0.6" fill="#38bdf8" />
            <rect x="40" y="26" width="4" height="3" rx="0.6" fill="#38bdf8" />
            {/* Containers */}
            <rect x="55" y="27" width="12" height="7" rx="1" fill="#38bdf8" />
            <rect x="69" y="27" width="12" height="7" rx="1" fill="#37d6a1" />
            <rect x="83" y="27" width="11" height="7" rx="1" fill="#ffb84d" />
            <rect x="59" y="20" width="11" height="6.5" rx="1" fill="#ff6d79" />
            <rect x="72" y="20" width="11" height="6.5" rx="1" fill="#56a8ff" />
            {/* Hull */}
            <path d="M12 34 L106 34 L112 36 L102 47 L20 47 L14 39 Z" fill="currentColor" />
            <path d="M18 42 L106 42 L102 47 L20 47 Z" fill="#0ea5e9" opacity="0.85" />
            {/* Mast / radar antenna */}
            <line x1="30" y1="23" x2="30" y2="12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            <line x1="25" y1="15" x2="35" y2="15" stroke="#38bdf8" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </div>
        <div className="ship-loader__waves">
          <svg className="ship-loader__wave ship-loader__wave--back" viewBox="0 0 240 20" preserveAspectRatio="none">
            <path d="M0 10 Q15 2 30 10 T60 10 T90 10 T120 10 T150 10 T180 10 T210 10 T240 10 V20 H0 Z" fill="#0ea5e9" fillOpacity="0.28" />
          </svg>
          <svg className="ship-loader__wave ship-loader__wave--front" viewBox="0 0 240 20" preserveAspectRatio="none">
            <path d="M0 12 Q15 4 30 12 T60 12 T90 12 T120 12 T150 12 T180 12 T210 12 T240 12 V20 H0 Z" fill="#38bdf8" fillOpacity="0.55" />
          </svg>
        </div>
      </div>
      {label && <span className="ship-loader__label">{label}</span>}
    </div>
  );
}

function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : `${date.toLocaleString("fr-FR", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "UTC",
      })} UTC`;
}

function zoneColor(zone: string): string {
  return ZONE_COLORS[zone] ?? "#a9b5c5";
}

function weatherConditionClass(conditions: string | null | undefined) {
  const normalized = conditions?.trim().toUpperCase() ?? "";
  if (normalized.startsWith("DIFFICILE")) return "condition--difficiles";
  if (normalized.startsWith("AGIT") || normalized.startsWith("MOYEN")) return "condition--agitees";
  if (normalized.startsWith("CALM")) return "condition--calmes";
  return "";
}

function formatCompass(deg: number | null | undefined): string {
  if (deg == null || !Number.isFinite(deg)) return "—";
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  const idx = Math.round(((deg % 360) + 360) % 360 / 45) % 8;
  return `${Math.round(deg)}° ${dirs[idx]}`;
}

function WeatherCard({
  weather,
  copy = translations.fr,
}: {
  weather: WeatherObservation | null;
  copy?: (typeof translations)[Locale];
}) {
  if (!weather) {
    return (
      <div className="empty-state">
        <span className="empty-state__icon">◌</span>
        <p>{copy.dashboard.noWeather}</p>
        <span>{copy.dashboard.weatherHint}</span>
      </div>
    );
  }

  const metrics = [
    { label: copy.weather.temperature, value: formatNumber(weather.temperature_c), unit: "°C" },
    {
      label: copy.weather.wind,
      value: `${formatNumber(weather.wind_speed_kmh)} / ${formatNumber(weather.wind_gusts_kmh)}`,
      unit: "km/h",
    },
    { label: copy.weather.windDir, value: formatCompass(weather.wind_dir_deg), unit: "" },
    { label: copy.weather.waveHeight, value: formatNumber(weather.wave_height_m), unit: "m" },
    { label: copy.weather.waveDir, value: formatCompass(weather.wave_dir_deg), unit: "" },
    { label: copy.weather.wavePeriod, value: formatNumber(weather.wave_period_s), unit: "s" },
  ];

  return (
    <>
      <div className="weather-status">
        <span
          className={`weather-status__dot weather-status__dot--${weather.conditions?.toLowerCase() ?? "unknown"}`}
        />
        <span className={weatherConditionClass(weather.conditions)}>
          {weather.conditions ?? "Inconnu"}
        </span>
        <span className="weather-status__time">{formatTime(weather.observed_at)}</span>
      </div>
      <div className="weather-grid">
        {metrics.map((metric) => (
          <div className="weather-metric" key={metric.label}>
            <span className="weather-metric__label">{metric.label}</span>
            <strong>
              {metric.value} <small>{metric.unit}</small>
            </strong>
          </div>
        ))}
      </div>
    </>
  );
}

function ZonePanel({ zones }: { zones: ZoneSummary[] }) {
  if (!zones.length) {
    return <p className="muted-copy">{labels.dashboard.noZones}</p>;
  }
  const chartData = zones.map((zone) => ({
    name: zone.zone_status.replaceAll("_", " "),
    value: zone.distinct_vessels,
    color: zoneColor(zone.zone_status),
  }));
  return (
    <div className="recharts-chart recharts-chart--donut">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={chartData}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="50%"
            innerRadius="58%"
            outerRadius="82%"
            paddingAngle={2}
            label={({ name, value }) => `${name}: ${value}`}
          >
            {chartData.map((entry) => (
              <Cell key={entry.name} fill={entry.color} />
            ))}
          </Pie>
          <Tooltip
            formatter={(value) =>
              [`${Number(value ?? 0).toLocaleString("fr-FR")} navires`, "Navires"]}
          />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

function TrafficChart({ traffic }: { traffic: HourlyTraffic[] }) {
  if (!traffic.length) {
    return <p className="muted-copy">{labels.dashboard.noTraffic}</p>;
  }
  const chartData = traffic.map((item) => ({
    heure: new Date(item.hour).toLocaleTimeString("fr-FR", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }),
    positions: item.positions,
    navires: item.distinct_vessels,
  }));
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="heure" tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Area type="monotone" dataKey="positions" name="Positions" fill="#45d6d0" fillOpacity={0.14} stroke="#45d6d0" />
          <Line type="monotone" dataKey="navires" name="Navires distincts" stroke="#ffb84d" strokeWidth={3} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function SpeedHistogram({ vessels }: { vessels: Vessel[] }) {
  const buckets = [
    { name: "0–10", min: 0, max: 10, count: 0 },
    { name: "10–20", min: 10, max: 20, count: 0 },
    { name: "20–30", min: 20, max: 30, count: 0 },
    { name: "30–50", min: 30, max: 50, count: 0 },
    { name: "50+", min: 50, max: Infinity, count: 0 },
  ];
  for (const vessel of vessels) {
    if (vessel.speed_kmh == null || !Number.isFinite(vessel.speed_kmh)) continue;
    const bucket = buckets.find(
      (candidate) =>
        vessel.speed_kmh! >= candidate.min &&
        vessel.speed_kmh! < candidate.max,
    );
    if (bucket) bucket.count += 1;
  }
  if (!vessels.length) {
    return <p className="muted-copy">Aucune vitesse disponible.</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={buckets} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="name" tick={{ fontSize: 12 }} label={{ value: "km/h", position: "insideBottom", offset: -4 }} />
          <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
          <Tooltip formatter={(value) => [`${Number(value ?? 0)} navires`, "Effectif"]} />
          <Bar dataKey="count" name="Navires" fill="#56a8ff" radius={[5, 5, 0, 0]} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function WeatherTrafficChart({
  weatherHistory,
  traffic,
}: {
  weatherHistory: WeatherObservation[];
  traffic: HourlyTraffic[];
}) {
  const trafficByHour = new Map(
    traffic.map((item) => [
      new Date(item.hour).toISOString().slice(0, 13),
      item.distinct_vessels,
    ]),
  );
  const chartData = weatherHistory.map((weather) => ({
    heure: new Date(weather.observed_at).toLocaleTimeString("fr-FR", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }),
    vagues: weather.wave_height_m,
    rafales: weather.wind_gusts_kmh,
    navires: trafficByHour.get(
      new Date(weather.observed_at).toISOString().slice(0, 13),
    ) ?? 0,
  }));
  if (!chartData.length) {
    return <p className="muted-copy">Aucune donnée météo disponible.</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="heure" tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Line type="monotone" dataKey="vagues" name="Vagues (m)" stroke="#45d6d0" strokeWidth={2} dot={false} />
          <Line type="monotone" dataKey="rafales" name="Rafales (km/h)" stroke="#ff6d79" strokeWidth={2} dot={false} />
          <Bar dataKey="navires" name="Navires" fill="#ffb84d" fillOpacity={0.38} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function DistanceHistogram({ vessels }: { vessels: Vessel[] }) {
  const buckets = [
    { name: "0–5", min: 0, max: 5, count: 0 },
    { name: "5–15", min: 5, max: 15, count: 0 },
    { name: "15–30", min: 15, max: 30, count: 0 },
    { name: "30–50", min: 30, max: 50, count: 0 },
    { name: "50+", min: 50, max: Infinity, count: 0 },
  ];
  for (const vessel of vessels) {
    if (vessel.distance_port_km == null || !Number.isFinite(vessel.distance_port_km)) continue;
    const bucket = buckets.find(
      (candidate) =>
        vessel.distance_port_km! >= candidate.min &&
        vessel.distance_port_km! < candidate.max,
    );
    if (bucket) bucket.count += 1;
  }
  if (!vessels.length) {
    return <p className="muted-copy">—</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={buckets} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="name" tick={{ fontSize: 12 }} label={{ value: "km", position: "insideBottom", offset: -4 }} />
          <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
          <Tooltip formatter={(value) => [`${Number(value ?? 0)}`, "Navires"]} />
          <Bar dataKey="count" name="Navires" fill="#45d6d0" radius={[5, 5, 0, 0]} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function SpeedDistanceScatter({ vessels }: { vessels: Vessel[] }) {
  const valid = vessels.filter(
    (v) =>
      v.distance_port_km != null &&
      Number.isFinite(v.distance_port_km) &&
      v.speed_kmh != null &&
      Number.isFinite(v.speed_kmh),
  );
  if (!valid.length) {
    return <p className="muted-copy">—</p>;
  }
  const byZone = Object.entries(ZONE_COLORS).map(([zone, color]) => ({
    zone,
    color,
    points: valid
      .filter((v) => v.zone_status === zone)
      .map((v) => ({
        x: Number(v.distance_port_km!.toFixed(2)),
        y: Number(v.speed_kmh!.toFixed(2)),
        mmsi: v.mmsi,
      })),
  })).filter((g) => g.points.length > 0);

  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis type="number" dataKey="x" name="Distance" unit=" km" tick={{ fontSize: 12 }} />
          <YAxis type="number" dataKey="y" name="Vitesse" unit=" km/h" tick={{ fontSize: 12 }} />
          <ZAxis range={[44, 44]} />
          <Tooltip
            cursor={{ strokeDasharray: "3 3" }}
            formatter={(value, name) => [`${value}`, name]}
          />
          <Legend />
          {byZone.map((group) => (
            <Scatter
              key={group.zone}
              name={group.zone.replaceAll("_", " ")}
              data={group.points}
              fill={group.color}
              fillOpacity={0.85}
            />
          ))}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

function ZoneSpeedChart({ vessels }: { vessels: Vessel[] }) {
  const stats = Object.entries(ZONE_COLORS).map(([zone, color]) => {
    const speeds = vessels
      .filter((v) => v.zone_status === zone && v.speed_kmh != null && Number.isFinite(v.speed_kmh))
      .map((v) => v.speed_kmh!);
    const avg = speeds.length ? speeds.reduce((s, x) => s + x, 0) / speeds.length : 0;
    return {
      zone: zone.replaceAll("_", " "),
      avg: Number(avg.toFixed(1)),
      count: speeds.length,
      color,
    };
  }).filter((row) => row.count > 0);

  if (!stats.length) {
    return <p className="muted-copy">—</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={stats} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="zone" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 12 }} unit=" km/h" />
          <Tooltip formatter={(value) => [`${value} km/h`, "Moyenne"]} />
          <Bar dataKey="avg" name="Vitesse moyenne (km/h)" radius={[5, 5, 0, 0]}>
            {stats.map((entry) => (
              <Cell key={entry.zone} fill={entry.color} />
            ))}
          </Bar>
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function WavesChart({ weatherHistory }: { weatherHistory: WeatherObservation[] }) {
  const chartData = weatherHistory.map((weather) => ({
    heure: new Date(weather.observed_at).toLocaleTimeString("fr-FR", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }),
    hauteur: weather.wave_height_m,
    periode: weather.wave_period_s,
  }));
  if (!chartData.length) {
    return <p className="muted-copy">—</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="heure" tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Bar dataKey="hauteur" name="Hauteur (m)" fill="#45d6d0" fillOpacity={0.75} radius={[4, 4, 0, 0]} />
          <Line type="monotone" dataKey="periode" name="Période (s)" stroke="#ffb84d" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function WindTempChart({ weatherHistory }: { weatherHistory: WeatherObservation[] }) {
  const chartData = weatherHistory.map((weather) => ({
    heure: new Date(weather.observed_at).toLocaleTimeString("fr-FR", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }),
    vent: weather.wind_speed_kmh,
    rafales: weather.wind_gusts_kmh,
    temp: weather.temperature_c,
  }));
  if (!chartData.length) {
    return <p className="muted-copy">—</p>;
  }
  return (
    <div className="recharts-chart">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
          <XAxis dataKey="heure" tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Area type="monotone" dataKey="vent" name="Vent (km/h)" fill="#56a8ff" fillOpacity={0.16} stroke="#56a8ff" strokeWidth={2} />
          <Line type="monotone" dataKey="rafales" name="Rafales (km/h)" stroke="#ff6d79" strokeWidth={2} dot={false} />
          <Line type="monotone" dataKey="temp" name="Temp. (°C)" stroke="#ffb84d" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function AnalyticsSummaryKpis({
  vessels,
  weatherHistory,
  copy,
}: {
  vessels: Vessel[];
  weatherHistory: WeatherObservation[];
  copy: (typeof translations)[Locale];
}) {
  const validSpeeds = vessels.filter((v) => v.speed_kmh != null && Number.isFinite(v.speed_kmh));
  const fastest = validSpeeds.reduce<Vessel | null>(
    (best, cur) => (!best || (cur.speed_kmh ?? 0) > (best.speed_kmh ?? 0) ? cur : best),
    null,
  );
  const validDists = vessels.filter((v) => v.distance_port_km != null && Number.isFinite(v.distance_port_km));
  const avgDist = validDists.length
    ? validDists.reduce((sum, v) => sum + v.distance_port_km!, 0) / validDists.length
    : null;
  const closest = validDists.reduce<Vessel | null>(
    (best, cur) => (!best || (cur.distance_port_km ?? Infinity) < (best.distance_port_km ?? Infinity) ? cur : best),
    null,
  );
  const transitCount = vessels.filter((v) => v.zone_status === "TRANSIT").length;
  const transitPct = vessels.length ? (transitCount / vessels.length) * 100 : null;
  const alertCount = weatherHistory.filter((w) => {
    const c = w.conditions?.toUpperCase() ?? "";
    return c.startsWith("DIFFICILE") || c.startsWith("AGIT");
  }).length;

  return (
    <section className="metrics-grid" aria-label="Analytics summary">
      <article className="metric-card">
        <div className="metric-card__header">
          <span className="metric-card__label">{copy.dashboard.kpiMaxSpeed}</span>
        </div>
        <strong>{formatNumber(fastest?.speed_kmh)} <small>km/h</small></strong>
        <span className="metric-card__note">{fastest ? `MMSI ${fastest.mmsi}` : "—"}</span>
      </article>
      <article className="metric-card">
        <div className="metric-card__header">
          <span className="metric-card__label">{copy.dashboard.kpiAvgDistance}</span>
        </div>
        <strong>{formatNumber(avgDist)} <small>km</small></strong>
        <span className="metric-card__note">
          {closest ? `${copy.dashboard.kpiClosest}: ${formatNumber(closest.distance_port_km)} km` : "—"}
        </span>
      </article>
      <article className="metric-card">
        <div className="metric-card__header">
          <span className="metric-card__label">{copy.dashboard.kpiTransitShare}</span>
        </div>
        <strong>{transitPct == null ? "—" : `${formatNumber(transitPct)}%`}</strong>
        <span className="metric-card__note">{transitCount} / {vessels.length} {copy.dashboard.vesselsUnit}</span>
      </article>
      <article className="metric-card">
        <div className="metric-card__header">
          <span className="metric-card__label">{copy.dashboard.kpiWeatherAlerts}</span>
        </div>
        <strong>{alertCount}</strong>
        <span className="metric-card__note">/ {weatherHistory.length} {copy.dashboard.kpiObservations}</span>
      </article>
    </section>
  );
}

function QualityChart() {
  const [metrics, setMetrics] = useState<PipelineRunMetric[]>([]);
  const [reasons, setReasons] = useState<Array<{ reason: string; count: number }>>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchApiJson<{ initialized: boolean; metrics: PipelineRunMetric[] }>(
        "/api/pipeline/metrics?limit=20",
        controller.signal,
      ),
      fetchApiJson<{ initialized: boolean; reasons: Array<{ reason: string; count: number }> }>(
        "/api/pipeline/quarantine-reasons?limit=12",
        controller.signal,
      ),
    ]).then(([metricResponse, reasonResponse]) => {
      setMetrics(metricResponse.metrics.slice().reverse());
      setReasons(reasonResponse.reasons);
      setError(null);
    }).catch((reason) => {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "Qualité indisponible.");
      }
    });
    return () => controller.abort();
  }, []);

  const chartData = metrics.map((metric) => ({
    partition: `${metric.partition_date} ${String(metric.partition_hour).padStart(2, "0")}h`,
    qualité: metric.quality_score,
  }));
  if (error) {
    return <p className="muted-copy">{error}</p>;
  }
  if (!chartData.length && !reasons.length) {
    return <p className="muted-copy">Aucune donnée de qualité disponible.</p>;
  }
  return (
    <div className="quality-chart-layout">
      <div className="recharts-chart recharts-chart--quality">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 10, right: 8, left: -12, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
            <XAxis dataKey="partition" tick={{ fontSize: 11 }} />
            <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
            <Tooltip />
            <Line type="monotone" dataKey="qualité" name="Qualité / 100" stroke="#37d6a1" strokeWidth={3} dot />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {!!reasons.length && (
        <div className="recharts-chart recharts-chart--quality">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={reasons} layout="vertical" margin={{ top: 8, right: 8, left: 20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.18} />
              <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12 }} />
              <YAxis type="category" dataKey="reason" width={110} tick={{ fontSize: 11 }} />
              <Tooltip formatter={(value) => [`${Number(value ?? 0)} rejets`, "Quantité"]} />
              <Bar dataKey="count" name="Rejets" fill="#ff6d79" radius={[0, 5, 5, 0]} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

function VesselsDirectory({
  vessels,
  copy,
}: {
  vessels: Vessel[];
  copy: (typeof translations)[Locale];
}) {
  const [query, setQuery] = useState("");
  const [zoneFilter, setZoneFilter] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState<"recent" | "speed" | "distance">("recent");

  const zoneCounts = useMemo(
    () =>
      vessels.reduce<Record<string, number>>((acc, vessel) => {
        acc[vessel.zone_status] = (acc[vessel.zone_status] ?? 0) + 1;
        return acc;
      }, {}),
    [vessels],
  );

  const filtered = useMemo(() => {
    const q = query.trim();
    const list = vessels.filter((vessel) => {
      if (zoneFilter && vessel.zone_status !== zoneFilter) return false;
      if (q && !String(vessel.mmsi).includes(q)) return false;
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === "speed") return (b.speed_kmh ?? -1) - (a.speed_kmh ?? -1);
      if (sortBy === "distance") return (a.distance_port_km ?? 1e9) - (b.distance_port_km ?? 1e9);
      return new Date(b.event_time ?? 0).getTime() - new Date(a.event_time ?? 0).getTime();
    });
  }, [query, sortBy, vessels, zoneFilter]);

  return (
    <article className="panel vessels-directory">
      <div className="panel-heading">
        <div>
          <h2>{copy.dashboard.latestDetails}</h2>
          <p className="panel-description">
            {copy.table.showingPrefix} {filtered.length} / {vessels.length} {copy.dashboard.vesselsUnit}
          </p>
        </div>
      </div>

      <div className="vessels-toolbar">
        <input
          type="search"
          className="vessels-search"
          placeholder={copy.table.searchPlaceholder}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="radar-filters" role="group" aria-label={copy.table.zone}>
          <button
            type="button"
            className={`radar-filter${zoneFilter === null ? " is-active" : ""}`}
            onClick={() => setZoneFilter(null)}
          >
            {copy.table.allZones} <span>{vessels.length}</span>
          </button>
          {Object.entries(ZONE_COLORS).map(([zone, color]) => (
            <button
              type="button"
              key={zone}
              className={`radar-filter${zoneFilter === zone ? " is-active" : ""}`}
              disabled={!zoneCounts[zone]}
              onClick={() => setZoneFilter((current) => (current === zone ? null : zone))}
            >
              <i style={{ backgroundColor: color }} />
              {zone.replaceAll("_", " ")}
              <span>{zoneCounts[zone] ?? 0}</span>
            </button>
          ))}
        </div>
        <select
          className="vessels-sort"
          aria-label="Sort vessels"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as "recent" | "speed" | "distance")}
        >
          <option value="recent">{copy.table.sortRecent}</option>
          <option value="speed">{copy.table.sortSpeed}</option>
          <option value="distance">{copy.table.sortDistance}</option>
        </select>
      </div>

      {!filtered.length ? (
        <p className="muted-copy">{copy.table.noMatch}</p>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{copy.table.mmsi}</th>
                <th>{copy.table.zone}</th>
                <th>{copy.table.speed}</th>
                <th>{copy.table.distance}</th>
                <th>{copy.table.coordinates}</th>
                <th>{copy.table.lastPosition}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((vessel) => (
                <tr key={vessel.mmsi}>
                  <td className="table-mmsi">{vessel.mmsi}</td>
                  <td>
                    <span className="zone-badge">
                      <i style={{ backgroundColor: zoneColor(vessel.zone_status) }} />
                      {vessel.zone_status.replaceAll("_", " ")}
                    </span>
                  </td>
                  <td>{formatNumber(vessel.speed_kmh)} km/h</td>
                  <td>{formatNumber(vessel.distance_port_km)} km</td>
                  <td className="table-coords">
                    {formatNumber(vessel.lat, 4)}, {formatNumber(vessel.lon, 4)}
                  </td>
                  <td>{formatTime(vessel.event_time)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}

function VesselTable({ vessels }: { vessels: Vessel[] }) {
  if (!vessels.length) {
    return <p className="muted-copy">{labels.dashboard.noVessels}</p>;
  }

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
        <th>{labels.table.mmsi}</th>
        <th>{labels.table.zone}</th>
        <th>{labels.table.speed}</th>
        <th>{labels.table.distance}</th>
        <th>{labels.table.lastPosition}</th>
          </tr>
        </thead>
        <tbody>
          {vessels.slice(0, 10).map((vessel) => (
            <tr key={vessel.mmsi}>
              <td className="table-mmsi">{vessel.mmsi}</td>
              <td>
                <span className="zone-badge">
                  <i style={{ backgroundColor: zoneColor(vessel.zone_status) }} />
                  {vessel.zone_status.replaceAll("_", " ")}
                </span>
              </td>
              <td>{formatNumber(vessel.speed_kmh)} km/h</td>
              <td>{formatNumber(vessel.distance_port_km)} km</td>
              <td>{formatTime(vessel.event_time)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function VesselMap({
  vessels,
  interactive = false,
}: {
  vessels: Vessel[];
  interactive?: boolean;
}) {
  const center: [number, number] = [35.895, -5.502];
  const [selectedZone, setSelectedZone] = useState<string | null>(null);
  const zoneCounts = vessels.reduce<Record<string, number>>((counts, vessel) => {
    counts[vessel.zone_status] = (counts[vessel.zone_status] ?? 0) + 1;
    return counts;
  }, {});
  const visibleVessels = selectedZone
    ? vessels.filter((vessel) => vessel.zone_status === selectedZone)
    : vessels;

  const openInteractiveMap = () => {
    const url = new URL(window.location.href);
    url.searchParams.set("view", "radar");
    window.open(url.toString(), "_blank", "noopener,noreferrer");
  };

  return (
    <div className="vessel-radar">
      <div className="radar-filters" role="group" aria-label="Filtrer les navires par zone">
        <button
          type="button"
          className={`radar-filter${selectedZone === null ? " is-active" : ""}`}
          aria-pressed={selectedZone === null}
          onClick={() => setSelectedZone(null)}
        >
          Tous <span>{vessels.length}</span>
        </button>
        {Object.entries(ZONE_COLORS).map(([zone, color]) => (
          <button
            type="button"
            key={zone}
            className={`radar-filter${selectedZone === zone ? " is-active" : ""}`}
            aria-pressed={selectedZone === zone}
            disabled={!zoneCounts[zone]}
            onClick={() => setSelectedZone((current) => current === zone ? null : zone)}
          >
            <i style={{ backgroundColor: color }} />
            {zone.replaceAll("_", " ")}
            <span>{zoneCounts[zone] ?? 0}</span>
          </button>
        ))}
        <span className="radar-filter-count">
          {visibleVessels.length} navire{visibleVessels.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className={`map-frame${interactive ? " map-frame--full" : " map-frame--locked"}`}>
        <MapContainer
          center={center}
          zoom={interactive ? 10 : 9}
          scrollWheelZoom={interactive}
          dragging={interactive}
          doubleClickZoom={interactive}
          touchZoom={interactive}
          boxZoom={interactive}
          keyboard={interactive}
          zoomControl={interactive}
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {visibleVessels.map((vessel) => (
            <CircleMarker
              key={vessel.mmsi}
              center={[vessel.lat, vessel.lon]}
              radius={7}
              pathOptions={{
                color: "#07111f",
                weight: 2,
                fillColor: zoneColor(vessel.zone_status),
                fillOpacity: 0.9,
              }}
            >
              <Popup>
                <strong>MMSI {vessel.mmsi}</strong>
                <br />
                {vessel.zone_status.replaceAll("_", " ")}
                <br />
                {formatNumber(vessel.speed_kmh)} km/h
                <br />
                {formatNumber(vessel.distance_port_km)} km du port
                <br />
                {formatTime(vessel.event_time)}
              </Popup>
            </CircleMarker>
          ))}
        </MapContainer>
        {!interactive && (
          <button
            type="button"
            className="map-launch-overlay"
            onClick={openInteractiveMap}
            aria-label="Ouvrir la carte radar interactive dans un nouvel onglet"
          >
            <span className="map-launch-badge">Ouvrir la carte interactive ↗</span>
          </button>
        )}
        <div className="map-legend">
          {Object.entries(ZONE_COLORS).map(([zone, color]) => (
            <span key={zone}>
              <i style={{ backgroundColor: color }} />
              {zone.replaceAll("_", " ")}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

function airflowStateClass(state: string | null | undefined): string {
  return (state ?? "unknown").toLowerCase().replace(/[^a-z0-9_-]/g, "");
}

function wrapPipelineLabel(label: string, maxLength = 21): string[] {
  const words = label.split(/\s+/);
  const lines: string[] = [];
  let line = "";
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (line && candidate.length > maxLength) {
      lines.push(line);
      line = word;
    } else {
      line = candidate;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function pipelineStateLabel(state: string): string {
  const labels: Record<string, string> = {
    success: "Réussi",
    failed: "Échec",
    running: "En cours",
    queued: "En attente",
    not_executed: "Non exécuté",
    unknown: "Inconnu",
  };
  return labels[state] ?? state.replaceAll("_", " ");
}

async function fetchApiJson<T>(
  url: string,
  signal: AbortSignal,
): Promise<T> {
  const response = await fetch(url, { signal });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `API request failed (${response.status}).`);
  }
  return (await response.json()) as T;
}

function PipelineMetricsPanel() {
  const [metrics, setMetrics] = useState<PipelineRunMetric[]>([]);
  const [initialized, setInitialized] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(
      () => setRefreshKey((current) => current + 1),
      30_000,
    );
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void fetchApiJson<{ initialized: boolean; metrics: PipelineRunMetric[] }>(
      "/api/pipeline/metrics?limit=20",
      controller.signal,
    )
      .then((response) => {
        setInitialized(response.initialized);
        setMetrics(response.metrics);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error ? reason.message : "Impossible de charger les métriques du pipeline.",
        );
        setMetrics([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refreshKey]);

  const latest = metrics[0];
  return (
    <article className="panel pipeline-metrics-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">DATA QUALITY · VALIDATION</div>
          <h2>Métriques du pipeline</h2>
        </div>
        <button
          className="refresh-button"
          type="button"
          onClick={() => setRefreshKey((current) => current + 1)}
          disabled={loading}
        >
          <span className={loading ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
          Actualiser
        </button>
      </div>

      {error ? (
        <div className="airflow-message airflow-message--error" role="status">
          <strong>Pipeline metrics unavailable</strong>
          <span>{error}</span>
        </div>
      ) : (
        <>
          {latest ? (
            <div className="pipeline-metrics-kpis">
              <div className="pipeline-metric">
                <span>Qualité</span>
                <strong>
                  {latest.quality_score === null
                    ? "—"
                    : `${latest.quality_score.toFixed(2)}/100`}
                </strong>
              </div>
              <div className="pipeline-metric">
                <span>Lignes lues</span>
                <strong>{latest.rows_read.toLocaleString()}</strong>
              </div>
              <div className="pipeline-metric">
                <span>Valides</span>
                <strong>{latest.valid_rows.toLocaleString()}</strong>
              </div>
              <div className="pipeline-metric">
                <span>Rejetées</span>
                <strong>{latest.quarantined_rows.toLocaleString()}</strong>
              </div>
            </div>
          ) : (
            <div className="pipeline-metrics-empty" role="status">
              {loading
                ? <ShipLoader size="sm" label="Chargement des métriques…" />
                : initialized
                  ? "Aucune exécution enregistrée."
                  : "Les métriques apparaîtront après la première validation."}
            </div>
          )}

          {!!metrics.length && (
            <div className="table-scroll">
              <table className="pipeline-metrics-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Partition UTC</th>
                    <th>Lues</th>
                    <th>Valides</th>
                    <th>Rejetées</th>
                    <th>Qualité</th>
                  </tr>
                </thead>
                <tbody>
                  {metrics.map((metric) => (
                    <tr key={metric.id}>
                      <td>{formatTime(metric.recorded_at)}</td>
                      <td>
                        {metric.partition_date} · {String(metric.partition_hour).padStart(2, "0")}:00
                      </td>
                      <td>{metric.rows_read.toLocaleString()}</td>
                      <td>{metric.valid_rows.toLocaleString()}</td>
                      <td>{metric.quarantined_rows.toLocaleString()}</td>
                      <td>
                        {metric.quality_score === null
                          ? "—"
                          : `${metric.quality_score.toFixed(2)}/100`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      <p className="pipeline-note">
        Qualité = lignes valides ÷ lignes lues × 100.
      </p>
    </article>
  );
}

function AirflowLogsPanel() {
  const [runs, setRuns] = useState<AirflowDagRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [tasks, setTasks] = useState<AirflowTaskInstance[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [taskLog, setTaskLog] = useState<AirflowTaskLog | null>(null);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [tasksError, setTasksError] = useState<string | null>(null);
  const [logError, setLogError] = useState<string | null>(null);
  const [loadingRuns, setLoadingRuns] = useState(true);
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [loadingLog, setLoadingLog] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(
      () => setRefreshKey((current) => current + 1),
      30_000,
    );
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingRuns(true);
    void fetchApiJson<{ runs: AirflowDagRun[] }>(
      "/api/airflow/runs",
      controller.signal,
    )
      .then(({ runs: nextRuns }) => {
        setRuns(nextRuns);
        setRunsError(null);
        setSelectedRunId((current) =>
          current && nextRuns.some((run) => run.dag_run_id === current)
            ? current
            : nextRuns[0]?.dag_run_id ?? "",
        );
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setRunsError(
          reason instanceof Error ? reason.message : "Impossible de charger les exécutions Airflow.",
        );
        setRuns([]);
        setSelectedRunId("");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingRuns(false);
      });
    return () => controller.abort();
  }, [refreshKey]);

  useEffect(() => {
    if (!selectedRunId) {
      setTasks([]);
      setSelectedTaskId("");
      setTasksError(null);
      return;
    }

    const controller = new AbortController();
    setLoadingTasks(true);
    void fetchApiJson<{ tasks: AirflowTaskInstance[] }>(
      `/api/airflow/runs/${encodeURIComponent(selectedRunId)}/tasks`,
      controller.signal,
    )
      .then(({ tasks: nextTasks }) => {
        setTasks(nextTasks);
        setTasksError(null);
        setSelectedTaskId((current) =>
          current && nextTasks.some((task) => task.task_id === current)
            ? current
            : nextTasks[0]?.task_id ?? "",
        );
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setTasks([]);
        setTasksError(
          reason instanceof Error ? reason.message : "Impossible de charger les tâches.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingTasks(false);
      });
    return () => controller.abort();
  }, [selectedRunId, refreshKey]);

  const selectedTask = tasks.find((task) => task.task_id === selectedTaskId);
  const tryNumber = Math.max(selectedTask?.try_number ?? 1, 1);

  useEffect(() => {
    if (!selectedRunId || !selectedTaskId) {
      setTaskLog(null);
      setLogError(null);
      return;
    }

    const controller = new AbortController();
    setLoadingLog(true);
    const query = new URLSearchParams({ try_number: String(tryNumber) });
    void fetchApiJson<AirflowTaskLog>(
      `/api/airflow/runs/${encodeURIComponent(selectedRunId)}/tasks/${encodeURIComponent(selectedTaskId)}/logs?${query}`,
      controller.signal,
    )
      .then((log) => {
        setTaskLog(log);
        setLogError(null);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setTaskLog(null);
        setLogError(
          reason instanceof Error ? reason.message : "Impossible de charger les journaux.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingLog(false);
      });
    return () => controller.abort();
  }, [selectedRunId, selectedTaskId, tryNumber, refreshKey]);

  return (
    <article className="panel airflow-logs-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">ORCHESTRATION · APACHE AIRFLOW</div>
          <h2>Exécutions du DAG et journaux</h2>
        </div>
        <button
          className="refresh-button"
          type="button"
          onClick={() => setRefreshKey((current) => current + 1)}
          disabled={loadingRuns}
        >
          <span className={loadingRuns ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
          Actualiser
        </button>
      </div>

      {runsError ? (
        <div className="airflow-message airflow-message--error" role="status">
          <strong>Airflow API unavailable</strong>
          <span>{runsError}</span>
          <small>Start the Airflow webserver and check AIRFLOW_API_URL and API credentials.</small>
        </div>
      ) : loadingRuns && !runs.length ? (
        <div className="airflow-message"><ShipLoader size="sm" label="Connecting to Airflow…" /></div>
      ) : !runs.length ? (
        <div className="airflow-message">Aucune exécution trouvée pour tanger_med_pipeline.</div>
      ) : (
        <>
          <div className="airflow-runs" aria-label="Exécutions récentes du DAG">
            {runs.map((run) => {
              const runTime = run.logical_date ?? run.execution_date ?? run.start_date;
              return (
                <button
                  type="button"
                  className={`airflow-run${selectedRunId === run.dag_run_id ? " is-selected" : ""}`}
                  key={run.dag_run_id}
                  onClick={() => setSelectedRunId(run.dag_run_id)}
                >
                  <span className={`airflow-state airflow-state--${airflowStateClass(run.state)}`}>
                    <i />
                    {run.state ?? "unknown"}
                  </span>
                  <strong>{run.dag_run_id}</strong>
                  <small>{formatTime(runTime)}</small>
                </button>
              );
            })}
          </div>

          <div className="airflow-task-layout">
            <section className="airflow-task-list" aria-label="Tasks in selected DAG run">
              <div className="airflow-subheading">
                <strong>Tâches</strong>
                <span>{tasks.length}</span>
              </div>
              {tasksError ? (
                <p className="airflow-inline-error">{tasksError}</p>
              ) : loadingTasks && !tasks.length ? (
                <ShipLoader size="sm" label="Chargement des tâches…" />
              ) : !tasks.length ? (
                <p className="muted-copy">Aucune tâche dans cette exécution.</p>
              ) : (
                tasks.map((task) => (
                  <button
                    type="button"
                    className={`airflow-task${selectedTaskId === task.task_id ? " is-selected" : ""}`}
                    key={task.task_id}
                    onClick={() => setSelectedTaskId(task.task_id)}
                  >
                    <span className={`airflow-state airflow-state--${airflowStateClass(task.state)}`}>
                      <i />
                      {task.state ?? "unknown"}
                    </span>
                    <strong>{task.task_id}</strong>
                    <small>Try {task.try_number ?? 1}</small>
                  </button>
                ))
              )}
            </section>

            <section className="airflow-log-view" aria-label="Selected task log">
              <div className="airflow-subheading">
                <strong>{selectedTaskId || "Journal de tâche"}</strong>
                {selectedTask && <span>Essai {tryNumber}</span>}
              </div>
              {logError ? (
                <div className="airflow-log-empty">{logError}</div>
              ) : loadingLog && !taskLog ? (
                <div className="airflow-log-empty"><ShipLoader size="sm" label="Chargement du journal…" /></div>
              ) : taskLog?.content ? (
                <>
                  {taskLog.truncated && (
                    <p className="airflow-log-truncated">Showing the latest 30,000 characters.</p>
                  )}
                  <pre className="airflow-log-content">{taskLog.content}</pre>
                </>
              ) : (
                <div className="airflow-log-empty">
                        {taskLog ? "Aucun journal retourné pour cet essai." : "Sélectionnez une tâche pour voir son journal."}
                </div>
              )}
            </section>
          </div>
        </>
      )}
      <p className="pipeline-note">
        Log access requires Airflow API permissions for DAG runs, task instances, and task logs.
      </p>
    </article>
  );
}

function PipelineStudio() {
  const [catalog, setCatalog] = useState<Record<string, PipelineCatalogEntry>>({});
  const [spec, setSpec] = useState<PipelineSpec | null>(null);
  const [originalSpec, setOriginalSpec] = useState<PipelineSpec | null>(null);
  const [history, setHistory] = useState<PipelineHistoryEntry[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [taskStates, setTaskStates] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [pollKey, setPollKey] = useState(0);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    const requestSignal = signal ?? new AbortController().signal;
    try {
      const [catalogResponse, specResponse, historyResponse] = await Promise.all([
        fetchApiJson<{ steps: Record<string, PipelineCatalogEntry> }>(
          "/api/pipeline/catalog",
          requestSignal,
        ),
        fetchApiJson<PipelineSpec>("/api/pipeline/spec", requestSignal),
        fetchApiJson<{ current_version: number; versions: PipelineHistoryEntry[] }>(
          "/api/pipeline/history",
          requestSignal,
        ),
      ]);
      setCatalog(catalogResponse.steps);
      setSpec(specResponse);
      setOriginalSpec(specResponse);
      setHistory(historyResponse.versions);
      setSelectedId((current) =>
        specResponse.steps.some((step) => step.id === current)
          ? current
          : specResponse.steps[0]?.id ?? "",
      );
      setError(null);
    } catch (reason) {
      if (signal?.aborted) return;
      setError(reason instanceof Error ? reason.message : "Impossible de charger le pipeline.");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, pollKey]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchApiJson<{ runs: AirflowDagRun[] }>(
      "/api/airflow/runs?limit=1",
      controller.signal,
    )
      .then(async ({ runs }) => {
        const latestRun = runs[0];
        if (!latestRun) {
          setTaskStates({});
          return;
        }
        const { tasks } = await fetchApiJson<{ tasks: AirflowTaskInstance[] }>(
          `/api/airflow/runs/${encodeURIComponent(latestRun.dag_run_id)}/tasks`,
          controller.signal,
        );
        setTaskStates(
          Object.fromEntries(tasks.map((task) => [task.task_id, task.state ?? "unknown"])),
        );
      })
      .catch(() => setTaskStates({}));
    return () => controller.abort();
  }, [pollKey]);

  const selectedStep = spec?.steps.find((step) => step.id === selectedId) ?? null;
  const dirty = JSON.stringify(spec?.steps) !== JSON.stringify(originalSpec?.steps);

  useEffect(() => {
    if (dirty || spec?.airflow_sync.status !== "pending") return;
    const timer = window.setInterval(() => setPollKey((current) => current + 1), 5000);
    return () => window.clearInterval(timer);
  }, [dirty, spec?.airflow_sync.status]);

  const updateStep = (stepId: string, updater: (step: PipelineStep) => PipelineStep) => {
    setSpec((current) => current
      ? { ...current, steps: current.steps.map((step) => step.id === stepId ? updater(step) : step) }
      : current);
  };

  const addStep = (type: string) => {
    if (!spec) return;
    const entry = catalog[type];
    if (!entry) return;
    let id = type;
    let suffix = 2;
    while (spec.steps.some((step) => step.id === id)) {
      id = `${type}_${suffix}`;
      suffix += 1;
    }
    const params: Record<string, number | string | boolean> = {};
    for (const [name, schema] of Object.entries(entry.params)) {
      if (schema.default !== null) {
        params[name] = schema.default;
      }
    }
    const nextStep: PipelineStep = {
      id,
      type,
      params,
      depends_on: [],
      enabled: true,
    };
    setSpec({ ...spec, steps: [...spec.steps, nextStep] });
    setSelectedId(id);
  };

  const removeStep = (step: PipelineStep) => {
    if (!spec) return;
    if (catalog[step.type]?.required) return;
    if (!window.confirm(`Supprimer « ${catalog[step.type]?.label ?? step.id} » ?`)) return;
    setSpec({
      ...spec,
      steps: spec.steps
        .filter((candidate) => candidate.id !== step.id)
        .map((candidate) => ({
          ...candidate,
          depends_on: candidate.depends_on.filter((dependency) => dependency !== step.id),
        })),
    });
  };

  const save = async () => {
    if (!spec) return;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const response = await fetch("/api/pipeline/spec", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: spec.version,
          steps: spec.steps,
          actor: "Interface Pipeline",
          summary: "Modification depuis le Studio",
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail?.message ?? body?.detail ?? "Enregistrement impossible.");
      }
      const nextSpec = await response.json() as PipelineSpec;
      setSpec(nextSpec);
      setOriginalSpec(nextSpec);
      setMessage("Synchronisation avec Airflow…");
      setPollKey((current) => current + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Enregistrement impossible.");
    } finally {
      setSaving(false);
    }
  };

  const rollback = async () => {
    if (!spec || !window.confirm("Revenir à la version précédente ?")) return;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const response = await fetch("/api/pipeline/rollback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: spec.version,
          actor: "Interface Pipeline",
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? "Retour impossible.");
      }
      const nextSpec = await response.json() as PipelineSpec;
      setSpec(nextSpec);
      setOriginalSpec(nextSpec);
      setMessage("Version précédente restaurée.");
      setPollKey((current) => current + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Retour impossible.");
    } finally {
      setSaving(false);
    }
  };

  const syncStatus = spec?.airflow_sync.status;

  return (
    <article className="panel pipeline-studio-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">CONFIGURATION DU DAG</div>
          <h2>Studio du pipeline</h2>
        </div>
        <span className="panel-count">Version {spec?.version ?? "—"}</span>
      </div>

      {error && <div className="operation-message operation-message--error" role="alert">{error}</div>}
      {loading && !spec ? (
        <div className="airflow-message"><ShipLoader size="sm" label="Chargement du Studio…" /></div>
      ) : spec && (
        <>
          <div className="pipeline-studio-toolbar">
            <button type="button" className="operation-button" onClick={() => {
              setSpec(originalSpec ? { ...originalSpec, steps: originalSpec.steps.map((step) => ({ ...step, params: { ...step.params }, depends_on: [...step.depends_on] })) } : spec);
              setMessage(null);
            }} disabled={!dirty || saving}>
              Annuler
            </button>
            <button type="button" className="operation-button" onClick={() => void rollback()} disabled={saving || history.length < 2}>
              Revenir à la version précédente
            </button>
            <button type="button" className="operation-button operation-button--primary" onClick={() => void save()} disabled={!dirty || saving}>
              {saving ? "Enregistrement…" : "Enregistrer"}
            </button>
          </div>

          {message && (
            <div className="operation-message operation-message--success" role="status">
              {syncStatus === "pending" || syncStatus === "unknown"
                ? "Synchronisation avec Airflow…"
                : syncStatus === "synchronized"
                  ? "Pipeline mis à jour ✅"
                  : message}
            </div>
          )}

          <div className="pipeline-studio-grid">
            <section className="pipeline-graph" aria-label="Graphe du pipeline">
              <svg
                viewBox={`0 0 760 ${Math.max(300, Math.ceil(spec.steps.length / 3) * 112 + 24)}`}
                role="img"
                aria-label="Dépendances du pipeline"
              >
                <defs>
                  <marker id="pipeline-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,0 L8,4 L0,8 Z" fill="var(--muted)" />
                  </marker>
                </defs>
                {spec.steps.flatMap((step) => step.depends_on.flatMap((dependency) => {
                  const sourceIndex = spec.steps.findIndex((candidate) => candidate.id === dependency);
                  const targetIndex = spec.steps.findIndex((candidate) => candidate.id === step.id);
                  if (sourceIndex < 0 || targetIndex < 0) return [];
                  const sourceX = 130 + (sourceIndex % 3) * 250;
                  const sourceY = 62 + Math.floor(sourceIndex / 3) * 112;
                  const targetX = 130 + (targetIndex % 3) * 250;
                  const targetY = 62 + Math.floor(targetIndex / 3) * 112;
                  const direction = targetX >= sourceX ? 1 : -1;
                  const startX = sourceX + direction * 98;
                  const endX = targetX - direction * 98;
                  const sameRow = Math.floor(sourceIndex / 3) === Math.floor(targetIndex / 3);
                  const startY = sameRow ? sourceY : sourceY + 40;
                  const endY = sameRow
                    ? targetY
                    : targetY + (targetY >= sourceY ? -40 : 40);
                  const path = sameRow
                    ? `M ${startX} ${startY} L ${endX} ${endY}`
                    : `M ${startX} ${startY} C ${startX} ${(startY + endY) / 2}, ${endX} ${(startY + endY) / 2}, ${endX} ${endY}`;
                  return [
                    <path
                      key={`${dependency}-${step.id}`}
                      d={path}
                      markerEnd="url(#pipeline-arrow)"
                    />,
                  ];
                }))}
                {spec.steps.map((step, index) => {
                  const state = taskStates[step.id] ?? "not_executed";
                  const x = 130 + (index % 3) * 250;
                  const y = 62 + Math.floor(index / 3) * 112;
                  const labelLines = wrapPipelineLabel(catalog[step.type]?.label ?? step.type);
                  const firstLabelY = labelLines.length > 1 ? y - 15 : y - 7;
                  return (
                    <g
                      key={step.id}
                      className={`pipeline-node pipeline-node--${airflowStateClass(state)}${selectedId === step.id ? " is-selected" : ""}`}
                      role="button"
                      tabIndex={0}
                      aria-label={`${catalog[step.type]?.label ?? step.type}, ${step.id}, ${pipelineStateLabel(state)}`}
                      onClick={() => setSelectedId(step.id)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") setSelectedId(step.id);
                      }}
                    >
                      <title>{`${step.id} — ${catalog[step.type]?.label ?? step.type}`}</title>
                      <rect x={x - 98} y={y - 40} width="196" height="80" rx="10" />
                      <text x={x} y={firstLabelY} textAnchor="middle">
                        {labelLines.map((line, lineIndex) => (
                          <tspan key={`${step.id}-label-${lineIndex}`} x={x} dy={lineIndex ? 17 : 0}>
                            {line}
                          </tspan>
                        ))}
                      </text>
                      <text className="pipeline-node__state" x={x} y={y + 29} textAnchor="middle">
                        {step.enabled ? pipelineStateLabel(state) : "Inactif"}
                      </text>
                    </g>
                  );
                })}
              </svg>
              <div className="pipeline-graph-legend">
                <span><i className="pipeline-node--success" />Succès</span>
                <span><i className="pipeline-node--failed" />Échec</span>
                <span><i className="pipeline-node--running" />En cours</span>
                <span><i className="pipeline-node--inactive" />Inactif</span>
                <span><i className="pipeline-node--unknown" />Non exécuté</span>
              </div>
            </section>

            <aside className="pipeline-palette" aria-label="Étapes disponibles">
              <strong>Ajouter une étape</strong>
              <div>
                {Object.entries(catalog)
                  .filter(([, entry]) => !entry.required)
                  .map(([type, entry]) => (
                    <button type="button" key={type} onClick={() => addStep(type)}>
                      <span>{entry.label}</span>
                      <b>+</b>
                    </button>
                  ))}
              </div>
            </aside>

            {selectedStep && (
              <section className="pipeline-step-panel" aria-label="Paramètres de l’étape">
                <div className="pipeline-step-panel__heading">
                  <div>
                    <strong>{catalog[selectedStep.type]?.label ?? selectedStep.type}</strong>
                    <small>{selectedStep.id}</small>
                  </div>
                  <button
                    type="button"
                    className="operation-button operation-button--danger"
                    disabled={catalog[selectedStep.type]?.required}
                    title={catalog[selectedStep.type]?.required ? "Étape obligatoire" : "Supprimer"}
                    onClick={() => removeStep(selectedStep)}
                  >
                    {catalog[selectedStep.type]?.required ? "🔒 Obligatoire" : "Supprimer"}
                  </button>
                </div>
                <p className="pipeline-step-description">
                  {catalog[selectedStep.type]?.description ?? "Aucune description disponible pour cette tâche."}
                </p>
                <div className="pipeline-step-form">
                  {Object.entries(catalog[selectedStep.type]?.params ?? {}).map(([name, schema]) => (
                    schema.required || name === "timeout_seconds" || selectedStep.params[name] !== undefined
                      ? (
                        <label key={name}>
                          <span>{schema.label}</span>
                          {schema.type === "boolean" ? (
                            <input
                              type="checkbox"
                              checked={Boolean(selectedStep.params[name])}
                              onChange={(event) => updateStep(selectedStep.id, (step) => ({
                                ...step,
                                params: { ...step.params, [name]: event.target.checked },
                              }))}
                            />
                          ) : (
                            <input
                              type="number"
                              min={schema.min}
                              max={schema.max}
                              step={schema.type === "integer" ? 1 : "any"}
                              value={String(selectedStep.params[name] ?? "")}
                              onChange={(event) => {
                                const raw = event.target.value;
                                const value = raw === "" ? "" : Number(raw);
                                updateStep(selectedStep.id, (step) => ({
                                  ...step,
                                  params: { ...step.params, [name]: value },
                                }));
                              }}
                            />
                          )}
                        </label>
                      )
                      : null
                  ))}
                </div>
              </section>
            )}
          </div>

          <p className="pipeline-note">
            Airflow : <strong>{syncStatus === "synchronized" ? "pipeline mis à jour" : syncStatus === "pending" ? "re-lecture en cours" : syncStatus === "unavailable" ? "indisponible" : "statut inconnu"}</strong>
            {spec.airflow_sync.last_parsed_time && ` · Dernière analyse ${formatTime(spec.airflow_sync.last_parsed_time)}`}
          </p>
        </>
      )}
    </article>
  );
}

function PipelineResultPanels() {
  const [anomalies, setAnomalies] = useState<PipelineAnomaly[]>([]);
  const [alerts, setAlerts] = useState<PipelineAlert[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchApiJson<{ anomalies: PipelineAnomaly[] }>("/api/pipeline/anomalies?limit=20", controller.signal),
      fetchApiJson<{ alerts: PipelineAlert[] }>("/api/pipeline/alerts?limit=20", controller.signal),
    ]).then(([anomalyResponse, alertResponse]) => {
      setAnomalies(anomalyResponse.anomalies);
      setAlerts(alertResponse.alerts);
      setError(null);
    }).catch((reason) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Résultats indisponibles.");
    });
    return () => controller.abort();
  }, []);

  return (
    <section className="pipeline-results-grid" aria-label="Résultats du pipeline">
      {error && <div className="operation-message operation-message--error">{error}</div>}
      <article className="panel">
        <div className="panel-heading">
          <div><div className="eyebrow">POSITION</div><h2>Anomalies détectées</h2></div>
          <span className="panel-count">{anomalies.length}</span>
        </div>
        {anomalies.length ? (
          <div className="pipeline-result-list">
            {anomalies.slice(0, 8).map((anomaly) => (
              <div key={`${anomaly.from_event_id}-${anomaly.to_event_id}`}>
                <strong>{anomaly.mmsi}</strong>
                <span>{anomaly.implied_speed_knots.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} nœuds</span>
                <small>{anomaly.partition_date} · {String(anomaly.partition_hour).padStart(2, "0")}:00 UTC</small>
              </div>
            ))}
          </div>
        ) : <p className="muted-copy">Aucune anomalie disponible.</p>}
      </article>
      <article className="panel">
        <div className="panel-heading">
          <div><div className="eyebrow">ZONES</div><h2>Alertes</h2></div>
          <span className="panel-count">{alerts.length}</span>
        </div>
        {alerts.length ? (
          <div className="pipeline-result-list">
            {alerts.slice(0, 8).map((alert) => (
              <div key={`${alert.partition_date}-${alert.partition_hour}-${alert.zone_status}`}>
                <strong>{alert.zone_status}</strong>
                <span>{alert.vessel_count.toLocaleString("fr-FR")} navires</span>
                <small>Seuil {alert.threshold.toLocaleString("fr-FR")}</small>
              </div>
            ))}
          </div>
        ) : <p className="muted-copy">Aucune alerte disponible.</p>}
      </article>
    </section>
  );
}

function PipelineControls({
  jobId,
  onJobIdChange,
}: {
  jobId: string | null;
  onJobIdChange: (jobId: string | null) => void;
}) {
  const [partitionDate, setPartitionDate] = useState("");
  const [partitionHour, setPartitionHour] = useState("");
  const [job, setJob] = useState<PipelineJob | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return;
    }

    let timeoutId: number | undefined;
    const controller = new AbortController();
    const poll = async () => {
      try {
        const nextJob = await fetchApiJson<PipelineJob>(
          `/api/pipeline/jobs/${encodeURIComponent(jobId)}`,
          controller.signal,
        );
        setJob(nextJob);
        setError(null);
        if (nextJob.state === "queued" || nextJob.state === "running") {
          timeoutId = window.setTimeout(() => void poll(), 1000);
        }
      } catch (reason) {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error ? reason.message : "Impossible de charger l’opération.",
        );
      }
    };

    void poll();
    return () => {
      controller.abort();
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
    };
  }, [jobId]);

  const startOperation = async (operation: "backfill" | "idempotence") => {
    if (!partitionDate || partitionHour === "") {
      setError("Indiquez une date et une heure UTC.");
      return;
    }
    const hour = Number(partitionHour);
    if (!Number.isInteger(hour) || hour < 0 || hour > 23) {
      setError("L’heure UTC doit être comprise entre 0 et 23.");
      return;
    }

    const description = operation === "backfill"
      ? "Lancer cette partition dans la validation, PostgreSQL et l’enrichissement ?"
      : "Charger cette partition deux fois pour vérifier l’idempotence PostgreSQL ?";
    if (!window.confirm(description)) return;

    setLoading(true);
    setError(null);
    setJob(null);
    try {
      const response = await fetch(`/api/pipeline/${operation}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date: partitionDate, hour }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? `Impossible de démarrer l’opération (${response.status}).`);
      }
      const startedJob = (await response.json()) as PipelineJob;
      onJobIdChange(startedJob.job_id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Impossible de démarrer l’opération.");
    } finally {
      setLoading(false);
    }
  };

  const busy = loading || job?.state === "queued" || job?.state === "running";

  return (
    <article className="panel pipeline-controls-panel">
      <div className="panel-heading">
        <div>
          <h2>Contrôles de partition</h2>
        </div>
        <span className="panel-count">Explicit execution</span>
      </div>
      <p className="muted-copy pipeline-controls-intro">
        Choose one existing Bronze partition. Starting a backfill writes to Silver and
        PostgreSQL, recalculates enriched rows, then drops and rebuilds the global Gold tables.
        Manual operations appear in these execution logs, not as Airflow DAG runs.
      </p>
      <div className="pipeline-controls-form">
        <label>
          <span>Date</span>
          <input
            type="date"
            value={partitionDate}
            onChange={(event) => setPartitionDate(event.target.value)}
            disabled={busy}
            required
          />
        </label>
        <label>
          <span>Heure (UTC)</span>
          <input
            type="number"
            min="0"
            max="23"
            step="1"
            inputMode="numeric"
            placeholder="00–23"
            value={partitionHour}
            onChange={(event) => setPartitionHour(event.target.value)}
            disabled={busy}
            required
          />
        </label>
        <div className="pipeline-control-actions">
          <button
            className="operation-button operation-button--primary"
            type="button"
            onClick={() => void startOperation("backfill")}
            disabled={busy}
          >
            {busy && job?.operation === "backfill" ? "Backfill en cours…" : "Lancer le backfill"}
          </button>
          <button
            className="operation-button"
            type="button"
            onClick={() => void startOperation("idempotence")}
            disabled={busy}
          >
            {busy && job?.operation === "idempotence" ? "Vérification…" : "Tester l’idempotence"}
          </button>
        </div>
      </div>
      <p className="pipeline-note">
        Idempotence re-runs only <code>load_silver.py</code> twice; expected inserted rows on
        the second pass: <strong>0</strong>. It requires the partition’s Silver file to exist.
      </p>

      {error && <div className="operation-message operation-message--error" role="alert">{error}</div>}

      {job && (
        <section className="pipeline-job" aria-live="polite">
          <div className="pipeline-job__heading">
            <div>
              <strong>{job.operation === "backfill" ? "Backfill de partition" : "Test d’idempotence"}</strong>
              <span>{job.date} · {String(job.hour).padStart(2, "0")}:00 UTC</span>
            </div>
            <span className={`job-state job-state--${job.state}`}>{job.state}</span>
          </div>
          {job.current_step && <p className="pipeline-job__progress">Étape en cours : {job.current_step}</p>}
          {job.error && <div className="operation-message operation-message--error">{job.error}</div>}
          {job.result?.message && (
            <div className="operation-message operation-message--success">{job.result.message}</div>
          )}
          {job.result?.second_inserted !== undefined && (
            <div
              className={`operation-message ${job.result.idempotent ? "operation-message--success" : "operation-message--error"}`}
            >
              First load: <strong>{job.result.first_inserted}</strong> new rows · Second load:{" "}
              <strong>{job.result.second_inserted}</strong> new rows ·{" "}
              {job.result.idempotent ? "Idempotence vérifiée" : "Idempotence non vérifiée"}
            </div>
          )}
          {!!job.steps.length && (
            <div className="pipeline-job__steps">
              {job.steps.map((step, index) => (
                <div className="pipeline-job-step" key={`${step.name}-${index}`}>
                  <span className={`job-state job-state--${step.status}`}>{step.status}</span>
                  <strong>{step.name}</strong>
                  {step.exit_code !== null && <small>exit {step.exit_code}</small>}
                </div>
              ))}
            </div>
          )}
          <details className="pipeline-job__logs" open>
            <summary>Journal d’exécution</summary>
            <pre>{job.logs || "Waiting for the operation to start…"}</pre>
          </details>
        </section>
      )}
    </article>
  );
}

function AccountPage({
  user,
  copy,
  onUserUpdated,
  onLoggedOutAll,
}: {
  user: AuthUser;
  copy: (typeof translations)[Locale];
  onUserUpdated: (updated: AuthUser) => void;
  onLoggedOutAll: () => void;
}) {
  const [fullName, setFullName] = useState(user.full_name ?? "");
  const [email, setEmail] = useState(user.email ?? "");
  const [profileMsg, setProfileMsg] = useState<string | null>(null);
  const [profileErr, setProfileErr] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwdMsg, setPwdMsg] = useState<string | null>(null);
  const [pwdErr, setPwdErr] = useState<string | null>(null);

  const [sessions, setSessions] = useState<AuthSessionItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuthAuditItem[]>([]);
  const [adminUsers, setAdminUsers] = useState<AuthUser[]>([]);

  const loadAccountData = useCallback(async () => {
    const [sessRes, auditRes] = await Promise.all([
      fetch("/api/auth/sessions", { credentials: "same-origin" }),
      fetch("/api/auth/audit-log?limit=25", { credentials: "same-origin" }),
    ]);
    if (sessRes.ok) {
      const payload = (await sessRes.json()) as { sessions: AuthSessionItem[] };
      setSessions(payload.sessions);
    }
    if (auditRes.ok) {
      const payload = (await auditRes.json()) as { events: AuthAuditItem[] };
      setAuditEvents(payload.events);
    }
    if (user.role === "admin") {
      const usersRes = await fetch("/api/admin/users", { credentials: "same-origin" });
      if (usersRes.ok) {
        const payload = (await usersRes.json()) as { users: AuthUser[] };
        setAdminUsers(payload.users);
      }
    }
  }, [user.role]);

  useEffect(() => {
    void loadAccountData();
  }, [loadAccountData]);

  useEffect(() => {
    setFullName(user.full_name ?? "");
    setEmail(user.email ?? "");
  }, [user.full_name, user.email]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileMsg(null);
    setProfileErr(null);
    const res = await fetch("/api/auth/profile", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ full_name: fullName, email: email || null }),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      setProfileErr(body?.detail ?? "Error");
      return;
    }
    onUserUpdated(body.user as AuthUser);
    setProfileMsg(copy.account.profileSaved);
    void loadAccountData();
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdMsg(null);
    setPwdErr(null);
    if (newPassword !== confirmPassword) {
      setPwdErr(copy.auth.passwordMismatch);
      return;
    }
    const res = await fetch("/api/auth/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      setPwdErr(body?.detail ?? "Error");
      return;
    }
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setPwdMsg(copy.account.passwordUpdated);
    void loadAccountData();
  };

  const handleRevokeSession = async (sessionId: string) => {
    const res = await fetch(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
      credentials: "same-origin",
    });
    if (res.ok) void loadAccountData();
  };

  const handleLogoutAll = async () => {
    await fetch("/api/auth/logout-all", { method: "POST", credentials: "same-origin" }).catch(() => null);
    onLoggedOutAll();
  };

  const handleAdminUpdate = async (targetId: number, patch: { role?: string; is_active?: boolean }) => {
    const res = await fetch(`/api/admin/users/${targetId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(patch),
    });
    if (res.ok) void loadAccountData();
  };

  return (
    <div className="tab-content-stack">
      <div className="account-grid">
        <article className="panel">
          <div className="panel-heading">
            <div>
              <h2>{copy.account.profileTitle}</h2>
              <p className="panel-description">{copy.account.profileDesc}</p>
            </div>
            <span className="panel-count">{user.role}</span>
          </div>
          {profileErr && <div className="error-banner" role="alert"><span>{profileErr}</span></div>}
          {profileMsg && <div className="success-banner" role="status"><span>{profileMsg}</span></div>}
          <form className="auth-form" onSubmit={(e) => void handleSaveProfile(e)}>
            <label className="auth-field">
              <span>{copy.auth.username}</span>
              <input type="text" value={user.username} disabled />
            </label>
            <label className="auth-field">
              <span>{copy.auth.fullName}</span>
              <input type="text" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </label>
            <label className="auth-field">
              <span>{copy.account.email}</span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <button type="submit" className="refresh-button">{copy.account.saveProfile}</button>
          </form>
        </article>

        <article className="panel">
          <div className="panel-heading">
            <div>
              <h2>{copy.account.passwordTitle}</h2>
              <p className="panel-description">{copy.account.passwordDesc}</p>
            </div>
          </div>
          {pwdErr && <div className="error-banner" role="alert"><span>{pwdErr}</span></div>}
          {pwdMsg && <div className="success-banner" role="status"><span>{pwdMsg}</span></div>}
          <form className="auth-form" onSubmit={(e) => void handleChangePassword(e)}>
            <label className="auth-field">
              <span>{copy.account.currentPassword}</span>
              <input type="password" required value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
            </label>
            <label className="auth-field">
              <span>{copy.account.newPassword}</span>
              <input type="password" required minLength={6} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
            </label>
            <label className="auth-field">
              <span>{copy.account.confirmPassword}</span>
              <input type="password" required minLength={6} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
            </label>
            <button type="submit" className="refresh-button">{copy.account.updatePassword}</button>
          </form>
        </article>
      </div>

      <article className="panel">
        <div className="panel-heading">
          <div>
            <h2>{copy.account.sessionsTitle}</h2>
            <p className="panel-description">{copy.account.sessionsDesc}</p>
          </div>
          <button type="button" className="radar-filter" onClick={() => void handleLogoutAll()}>
            {copy.account.logoutAll}
          </button>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>User-Agent</th>
                <th>{copy.account.lastSeen}</th>
                <th>{copy.account.expires}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.session_id}>
                  <td className="table-mmsi">
                    {s.session_id}{" "}
                    {s.is_current && <span className="session-current-badge">{copy.account.currentBadge}</span>}
                  </td>
                  <td className="table-coords">{s.user_agent ? s.user_agent.slice(0, 64) : "—"}</td>
                  <td>{formatTime(s.last_seen_at)}</td>
                  <td>{formatTime(s.expires_at)}</td>
                  <td>
                    {!s.is_current && (
                      <button
                        type="button"
                        className="radar-filter"
                        onClick={() => void handleRevokeSession(s.session_id)}
                      >
                        {copy.account.revoke}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      {user.role === "admin" && (
        <article className="panel">
          <div className="panel-heading">
            <div>
              <h2>{copy.account.adminTitle}</h2>
              <p className="panel-description">{copy.account.adminDesc}</p>
            </div>
            <span className="panel-count">{adminUsers.length}</span>
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>{copy.auth.username}</th>
                  <th>{copy.auth.fullName}</th>
                  <th>{copy.account.email}</th>
                  <th>{copy.account.role}</th>
                  <th>{copy.account.status}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {adminUsers.map((u) => (
                  <tr key={u.id}>
                    <td className="table-mmsi">{u.username}</td>
                    <td>{u.full_name ?? "—"}</td>
                    <td>{u.email ?? "—"}</td>
                    <td>
                      <select
                        className="vessels-sort"
                        value={u.role}
                        disabled={u.id === user.id}
                        onChange={(e) => void handleAdminUpdate(u.id, { role: e.target.value })}
                      >
                        <option value="viewer">viewer</option>
                        <option value="admin">admin</option>
                      </select>
                    </td>
                    <td>{u.is_active ? copy.account.active : copy.account.disabled}</td>
                    <td>
                      {u.id !== user.id && (
                        <button
                          type="button"
                          className="radar-filter"
                          onClick={() => void handleAdminUpdate(u.id, { is_active: !u.is_active })}
                        >
                          {u.is_active ? copy.account.disable : copy.account.enable}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      )}

      <article className="panel">
        <div className="panel-heading">
          <div>
            <h2>{copy.account.auditTitle}</h2>
            <p className="panel-description">{copy.account.auditDesc}</p>
          </div>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{copy.account.date}</th>
                <th>{copy.account.event}</th>
                <th>{copy.account.user}</th>
                <th>{copy.account.ip}</th>
                <th>{copy.account.detail}</th>
              </tr>
            </thead>
            <tbody>
              {auditEvents.map((ev) => (
                <tr key={ev.id}>
                  <td>{formatTime(ev.event_time)}</td>
                  <td className="table-mmsi">{ev.event_type}</td>
                  <td>{ev.username ?? "—"}</td>
                  <td className="table-coords">{ev.client_ip ?? "—"}</td>
                  <td>{ev.detail ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </div>
  );
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [locale, setLocale] = useState<Locale>(getInitialLocale);
  const t = translations[locale];
  const [authChecking, setAuthChecking] = useState(true);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register" | "forgot">("login");
  const [googleClientId, setGoogleClientId] = useState("");
  const googleButtonRef = useRef<HTMLDivElement | null>(null);
  const [loginUsername, setLoginUsername] = useState("");
  const [loginFullName, setLoginFullName] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginConfirm, setLoginConfirm] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [devResetToken, setDevResetToken] = useState<string | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginBusy, setLoginBusy] = useState(false);
  const [activePage, setActivePage] = useState<"dashboard" | "pipeline" | "account">("dashboard");
  const [dashboardTab, setDashboardTab] = useState<"overview" | "vessels" | "analytics">("overview");
  const [pipelineJobId, setPipelineJobId] = useState<string | null>(null);
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch("/api/dashboard");
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? `L’API Tableau de bord a répondu ${response.status}`);
      }
      const dashboard = (await response.json()) as DashboardData;
      setData(dashboard);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Impossible de charger les données.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetch("/api/auth/config", { credentials: "same-origin" })
      .then(async (response) => {
        if (!active || !response.ok) return;
        const payload = (await response.json()) as { google_client_id?: string };
        setGoogleClientId(payload.google_client_id ?? "");
      })
      .catch(() => null);
    fetch("/api/auth/me", { credentials: "same-origin" })
      .then(async (response) => {
        if (!active) return;
        if (response.ok) {
          const payload = (await response.json()) as { user: AuthUser };
          setAuthUser(payload.user);
        } else {
          setAuthUser(null);
        }
      })
      .catch(() => {
        if (active) setAuthUser(null);
      })
      .finally(() => {
        if (active) setAuthChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!authUser) return;
    void refresh();
    const timer = window.setInterval(() => void refresh(), REFRESH_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [authUser, refresh]);

  const handleLogin = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoginBusy(true);
    setLoginError(null);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username: loginUsername, password: loginPassword }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? t.auth.invalidCredentials);
      }
      const payload = (await response.json()) as { user: AuthUser };
      setAuthUser(payload.user);
      setLoginPassword("");
    } catch (reason) {
      setLoginError(reason instanceof Error ? reason.message : t.auth.invalidCredentials);
    } finally {
      setLoginBusy(false);
    }
  };

  const handleRegister = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoginError(null);
    if (loginPassword !== loginConfirm) {
      setLoginError(t.auth.passwordMismatch);
      return;
    }
    setLoginBusy(true);
    try {
      const response = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          username: loginUsername,
          full_name: loginFullName,
          password: loginPassword,
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? t.auth.registerError);
      }
      const payload = (await response.json()) as { user: AuthUser };
      setAuthUser(payload.user);
      setLoginPassword("");
      setLoginConfirm("");
    } catch (reason) {
      setLoginError(reason instanceof Error ? reason.message : t.auth.registerError);
    } finally {
      setLoginBusy(false);
    }
  };

  const handleForgotPassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoginBusy(true);
    setLoginError(null);
    setAuthNotice(null);
    setDevResetToken(null);
    try {
      const response = await fetch("/api/auth/forgot-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: loginUsername }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(body?.detail ?? "Error");
      }
      setAuthNotice(body?.message ?? "");
      if (body?.dev_reset_token) {
        setDevResetToken(body.dev_reset_token);
        setResetToken(body.dev_reset_token);
      }
    } catch (reason) {
      setLoginError(reason instanceof Error ? reason.message : "Error");
    } finally {
      setLoginBusy(false);
    }
  };

  const handleResetPassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoginBusy(true);
    setLoginError(null);
    setAuthNotice(null);
    try {
      const response = await fetch("/api/auth/reset-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: resetToken, new_password: loginPassword }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(body?.detail ?? "Error");
      }
      setAuthMode("login");
      setLoginPassword("");
      setResetToken("");
      setDevResetToken(null);
      setAuthNotice(t.auth.resetSuccess);
    } catch (reason) {
      setLoginError(reason instanceof Error ? reason.message : "Error");
    } finally {
      setLoginBusy(false);
    }
  };

  const handleGoogleCredential = useCallback(
    async (credential: string) => {
      setLoginBusy(true);
      setLoginError(null);
      try {
        const response = await fetch("/api/auth/google", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ credential }),
        });
        const body = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(body?.detail ?? t.auth.invalidCredentials);
        }
        setAuthUser(body.user as AuthUser);
      } catch (reason) {
        setLoginError(reason instanceof Error ? reason.message : t.auth.invalidCredentials);
      } finally {
        setLoginBusy(false);
      }
    },
    [t.auth.invalidCredentials],
  );

  useEffect(() => {
    if (authChecking || authUser || authMode === "forgot" || !googleClientId || !googleButtonRef.current) return;
    const renderButton = () => {
      const gsi = (
        window as unknown as {
          google?: {
            accounts?: {
              id?: {
                initialize: (cfg: { client_id: string; callback: (r: { credential: string }) => void }) => void;
                renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
              };
            };
          };
        }
      ).google?.accounts?.id;
      if (!gsi || !googleButtonRef.current) return false;
      googleButtonRef.current.innerHTML = "";
      gsi.initialize({
        client_id: googleClientId,
        callback: (res) => {
          if (res.credential) void handleGoogleCredential(res.credential);
        },
      });
      gsi.renderButton(googleButtonRef.current, {
        theme: theme === "dark" ? "filled_black" : "outline",
        size: "large",
        width: 380,
        text: "continue_with",
        shape: "rectangular",
        locale,
      });
      return true;
    };
    if (renderButton()) return;
    const timer = window.setInterval(() => {
      if (renderButton()) window.clearInterval(timer);
    }, 250);
    return () => window.clearInterval(timer);
  }, [authChecking, authMode, authUser, googleClientId, handleGoogleCredential, locale, theme]);

  const handleLogout = async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => null);
    setAuthUser(null);
    setData(null);
  };

  const averageSpeed = useMemo(() => {
    const speeds = data?.vessels
      .map((vessel) => vessel.speed_kmh)
      .filter((speed): speed is number => speed != null && Number.isFinite(speed));
    if (!speeds?.length) return null;
    return speeds.reduce((sum, speed) => sum + speed, 0) / speeds.length;
  }, [data]);

  const latestPosition = data?.vessels[0]?.event_time ?? null;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  }, [theme]);

  useEffect(() => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  }, [locale]);

  const isRadarOnly = useMemo(
    () => new URLSearchParams(window.location.search).get("view") === "radar",
    [],
  );

  if (authChecking) {
    return (
      <div className="auth-shell">
        <ShipLoader size="lg" label="Tanger Med Live Radar…" />
      </div>
    );
  }

  if (!authUser) {
    const isRegister = authMode === "register";
    return (
      <div className="auth-split">
        <section className="auth-split__left">
          <div className="auth-split__topbar">
            <img
              className="brand-logo auth-split__logo"
              src={theme === "dark" ? "/tanger-med-logo-dark.png" : "/tanger-med-logo.png"}
              alt="Tanger Med Port Authority"
            />
            <div className="auth-split__controls">
              <button
                className="theme-button"
                type="button"
                aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
                onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
              >
                {theme === "dark" ? (
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <circle cx="12" cy="12" r="4" />
                    <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                  </svg>
                ) : (
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
                  </svg>
                )}
              </button>
              <div className="locale-switcher" role="group" aria-label="Language">
                {(["fr", "en", "es"] as const).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    className={`locale-button${locale === lang ? " is-active" : ""}`}
                    aria-pressed={locale === lang}
                    onClick={() => setLocale(lang)}
                  >
                    {lang.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="auth-card auth-card--split">
            <h1>
              {authMode === "register"
                ? t.auth.registerTitle
                : authMode === "forgot"
                  ? t.auth.forgotTitle
                  : t.auth.title}
            </h1>
            <p className="auth-card__subtitle">
              {authMode === "register"
                ? t.auth.registerSubtitle
                : authMode === "forgot"
                  ? t.auth.forgotSubtitle
                  : t.auth.subtitle}
            </p>
            {loginError && (
              <div className="error-banner" role="alert">
                <span>{loginError}</span>
              </div>
            )}
            {authNotice && (
              <div className="success-banner" role="status">
                <span>{authNotice}</span>
              </div>
            )}
            {authMode === "forgot" ? (
              <>
                <form className="auth-form" onSubmit={(e) => void handleForgotPassword(e)}>
                  <label className="auth-field">
                    <span>{t.auth.username}</span>
                    <input
                      type="text"
                      required
                      value={loginUsername}
                      onChange={(e) => setLoginUsername(e.target.value)}
                    />
                  </label>
                  <button type="submit" className="refresh-button auth-submit" disabled={loginBusy}>
                    {loginBusy ? t.auth.sendingResetToken : t.auth.sendResetToken}
                  </button>
                </form>
                {devResetToken && (
                  <p className="dev-token-note">
                    {t.auth.devTokenLabel} <code>{devResetToken}</code>
                  </p>
                )}
                <form className="auth-form auth-form--spaced" onSubmit={(e) => void handleResetPassword(e)}>
                  <label className="auth-field">
                    <span>{t.auth.resetToken}</span>
                    <input
                      type="text"
                      required
                      value={resetToken}
                      onChange={(e) => setResetToken(e.target.value)}
                    />
                  </label>
                  <label className="auth-field">
                    <span>{t.auth.newPassword}</span>
                    <input
                      type="password"
                      required
                      minLength={6}
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                    />
                  </label>
                  <button type="submit" className="refresh-button auth-submit" disabled={loginBusy}>
                    {loginBusy ? t.auth.resetting : t.auth.resetPasswordBtn}
                  </button>
                </form>
                <div className="auth-switch">
                  <button
                    type="button"
                    className="auth-switch__link"
                    onClick={() => {
                      setAuthMode("login");
                      setLoginError(null);
                      setAuthNotice(null);
                    }}
                  >
                    {t.auth.backToLogin}
                  </button>
                </div>
              </>
            ) : (
              <>
                <form
                  className="auth-form"
                  onSubmit={(e) => void (isRegister ? handleRegister(e) : handleLogin(e))}
                >
                  {isRegister && (
                    <label className="auth-field">
                      <span>{t.auth.fullName}</span>
                      <input
                        type="text"
                        autoComplete="name"
                        required
                        value={loginFullName}
                        onChange={(e) => setLoginFullName(e.target.value)}
                      />
                    </label>
                  )}
                  <label className="auth-field">
                    <span>{t.auth.username}</span>
                    <input
                      type="text"
                      autoComplete="username"
                      required
                      minLength={isRegister ? 3 : 1}
                      value={loginUsername}
                      onChange={(e) => setLoginUsername(e.target.value)}
                    />
                  </label>
                  <label className="auth-field">
                    <span>{t.auth.password}</span>
                    <input
                      type="password"
                      autoComplete={isRegister ? "new-password" : "current-password"}
                      required
                      minLength={isRegister ? 6 : 1}
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                    />
                  </label>
                  {isRegister && (
                    <label className="auth-field">
                      <span>{t.auth.confirmPassword}</span>
                      <input
                        type="password"
                        autoComplete="new-password"
                        required
                        minLength={6}
                        value={loginConfirm}
                        onChange={(e) => setLoginConfirm(e.target.value)}
                      />
                    </label>
                  )}
                  {!isRegister && (
                    <div className="auth-forgot-row">
                      <button
                        type="button"
                        className="auth-switch__link"
                        onClick={() => {
                          setAuthMode("forgot");
                          setLoginError(null);
                          setAuthNotice(null);
                        }}
                      >
                        {t.auth.forgotPassword}
                      </button>
                    </div>
                  )}
                  <button type="submit" className="refresh-button auth-submit" disabled={loginBusy}>
                    {isRegister
                      ? loginBusy
                        ? t.auth.registering
                        : t.auth.register
                      : loginBusy
                        ? t.auth.signingIn
                        : t.auth.signIn}
                  </button>
                </form>
                <div className="auth-divider">
                  <span>{t.auth.orContinueWith}</span>
                </div>
                {googleClientId ? (
                  <div className="google-gsi-wrap" ref={googleButtonRef} />
                ) : (
                  <button
                    type="button"
                    className="google-auth-button"
                    onClick={() => {
                      setAuthNotice(null);
                      setLoginError(t.auth.googleNotConfigured);
                    }}
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="#4285F4"
                        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                      />
                      <path
                        fill="#34A853"
                        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                      />
                      <path
                        fill="#FBBC05"
                        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"
                      />
                      <path
                        fill="#EA4335"
                        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                      />
                    </svg>
                    <span>{t.auth.continueWithGoogle}</span>
                  </button>
                )}
                <div className="auth-switch">
                  <span>{isRegister ? t.auth.haveAccount : t.auth.noAccount}</span>
                  <button
                    type="button"
                    className="auth-switch__link"
                    onClick={() => {
                      setAuthMode(isRegister ? "login" : "register");
                      setLoginError(null);
                      setAuthNotice(null);
                    }}
                  >
                    {isRegister ? t.auth.switchToLogin : t.auth.switchToRegister}
                  </button>
                </div>
              </>
            )}
          </div>
        </section>

        <aside className="auth-split__right" aria-hidden="true">
          <img
            className="auth-split__image"
            src="/tanger-med-header.jpg"
            alt=""
          />
          <div className="auth-split__scrim" />
          <div className="auth-split__copy">
            <span className="auth-split__eyebrow">{t.auth.heroEyebrow}</span>
            <h2>{t.auth.heroTitle}</h2>
            <p>{t.auth.heroDesc}</p>
          </div>
        </aside>
      </div>
    );
  }

  if (isRadarOnly) {
    return (
      <div className="radar-standalone">
        <header className="radar-standalone__header">
          <div className="radar-standalone__title">
            <img
              className="brand-logo"
              src={theme === "dark" ? "/tanger-med-logo-dark.png" : "/tanger-med-logo.png"}
              alt="Tanger Med Port Authority"
            />
            <div>
              <strong>RADAR INTERACTIF</strong>
              <small>{data?.vessels.length ?? 0} navires · {latestPosition ? formatTime(latestPosition) : "—"}</small>
            </div>
          </div>
          <button
            type="button"
            className="refresh-button"
            onClick={() => void refresh()}
            disabled={loading}
          >
            {loading ? "Actualisation..." : "Actualiser"}
          </button>
        </header>
        <VesselMap vessels={data?.vessels ?? []} interactive />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar__header">
          <a className="brand" href="/" aria-label="Tanger Med Radar home">
            <img
              className="brand-logo brand-logo--sidebar"
              src={theme === "dark" ? "/tanger-med-logo-dark.png" : "/tanger-med-logo.png"}
              alt="Tanger Med Port Authority"
            />
          </a>
        </div>
        <div className="sidebar__content">
          <div className="sidebar-group">
            <nav className="sidebar-nav" aria-label="Main navigation">
              <button
                type="button"
                className={`sidebar-nav__item${activePage === "dashboard" && dashboardTab === "overview" ? " is-active" : ""}`}
                aria-current={activePage === "dashboard" && dashboardTab === "overview" ? "page" : undefined}
                onClick={() => {
                  setActivePage("dashboard");
                  setDashboardTab("overview");
                }}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <rect width="7" height="9" x="3" y="3" rx="1" />
                  <rect width="7" height="5" x="14" y="3" rx="1" />
                  <rect width="7" height="9" x="14" y="12" rx="1" />
                  <rect width="7" height="5" x="3" y="16" rx="1" />
                </svg>
                {t.tabs.overview}
              </button>
              <button
                type="button"
                className={`sidebar-nav__item${activePage === "dashboard" && dashboardTab === "vessels" ? " is-active" : ""}`}
                aria-current={activePage === "dashboard" && dashboardTab === "vessels" ? "page" : undefined}
                onClick={() => {
                  setActivePage("dashboard");
                  setDashboardTab("vessels");
                }}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M2 21c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1 .6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1" />
                  <path d="M19.38 20A11.6 11.6 0 0 0 21 14l-9-4-9 4c0 2.9.94 5.34 2.81 7.76" />
                  <path d="M19 13V7a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v6" />
                </svg>
                {t.tabs.vessels}
              </button>
              <button
                type="button"
                className={`sidebar-nav__item${activePage === "dashboard" && dashboardTab === "analytics" ? " is-active" : ""}`}
                aria-current={activePage === "dashboard" && dashboardTab === "analytics" ? "page" : undefined}
                onClick={() => {
                  setActivePage("dashboard");
                  setDashboardTab("analytics");
                }}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M3 3v18h18" />
                  <path d="m19 9-5 5-4-4-3 3" />
                </svg>
                {t.tabs.analytics}
              </button>
              <button
                type="button"
                className={`sidebar-nav__item${activePage === "pipeline" ? " is-active" : ""}`}
                aria-current={activePage === "pipeline" ? "page" : undefined}
                onClick={() => setActivePage("pipeline")}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <rect width="8" height="8" x="3" y="3" rx="2" />
                  <path d="M7 11v4a2 2 0 0 0 2 2h4" />
                  <rect width="8" height="8" x="13" y="13" rx="2" />
                </svg>
                {t.navigation.pipeline}
              </button>
              <button
                type="button"
                className={`sidebar-nav__item${activePage === "account" ? " is-active" : ""}`}
                aria-current={activePage === "account" ? "page" : undefined}
                onClick={() => setActivePage("account")}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="8" r="5" />
                  <path d="M20 21a8 8 0 0 0-16 0" />
                </svg>
                {t.account.nav}
              </button>
            </nav>
          </div>
        </div>
        <div className="sidebar__footer">
          <div className="sidebar-user">
            <div>
              <strong>{authUser.full_name || authUser.username}</strong>
              <small>{authUser.role}</small>
            </div>
            <button
              type="button"
              className="logout-button"
              title={t.auth.signOut}
              aria-label={t.auth.signOut}
              onClick={() => void handleLogout()}
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" x2="9" y1="12" y2="12" />
              </svg>
            </button>
          </div>
          <div className="sidebar-controls">
            <button
              className="theme-button"
              type="button"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              title={theme === "dark" ? t.theme.light : t.theme.dark}
              onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
                </svg>
              )}
            </button>
            <div className="locale-switcher" role="group" aria-label="Language">
              {(["fr", "en", "es"] as const).map((lang) => (
                <button
                  key={lang}
                  type="button"
                  className={`locale-button${locale === lang ? " is-active" : ""}`}
                  aria-pressed={locale === lang}
                  onClick={() => setLocale(lang)}
                >
                  {lang.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
        </div>
      </aside>

      <main className="app-main">
        {(() => {
          const hero =
            activePage === "account"
              ? {
                  image: "/banner-analytics.jpg",
                  title: t.account.title,
                  description: t.account.description,
                  showRefresh: false,
                }
              : activePage === "pipeline"
              ? {
                  image: "/banner-pipeline.jpg",
                  title: t.pipeline.title,
                  description: t.pipeline.description,
                  showRefresh: false,
                }
              : dashboardTab === "vessels"
                ? {
                    image: "/banner-vessels.jpg",
                    title: t.tabs.vessels,
                    description: t.dashboard.latestDetailsDesc,
                    showRefresh: true,
                  }
                : dashboardTab === "analytics"
                  ? {
                      image: "/banner-analytics.jpg",
                      title: t.tabs.analytics,
                      description: t.dashboard.weatherTrafficChartDesc,
                      showRefresh: true,
                    }
                  : {
                      image: "/tanger-med-header.jpg",
                      title: t.dashboard.title,
                      description: t.dashboard.description,
                      showRefresh: true,
                    };
          return (
            <section className="port-hero">
              <img
                className="port-hero__image"
                src={hero.image}
                alt={hero.title}
              />
              <div className="port-hero__scrim" />
              <div className="port-hero__content">
                <div>
                  <h1>{hero.title}</h1>
                  <p>{hero.description}</p>
                </div>
                {hero.showRefresh && (
                  <div className="page-heading__actions">
                    <button className="refresh-button port-hero__refresh" onClick={() => void refresh()} disabled={loading}>
                      <span className={loading ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
                      {t.actions.refresh}
                    </button>
                  </div>
                )}
              </div>
            </section>
          );
        })()}
        <div className="app-content">
          {activePage === "dashboard" ? (
            <>
              {error && (
                <div className="error-banner" role="alert">
                  <strong>Données du tableau de bord indisponibles</strong>
                  <span>{error}</span>
                </div>
              )}

              {loading && !data ? (
                <div className="loading-panel">
                  <ShipLoader size="md" label="Connecting to the radar data service…" />
                </div>
              ) : dashboardTab === "overview" ? (
                <div className="tab-content-stack">
                  <section className="metrics-grid" aria-label="Vessel and weather summary">
                    <article className="metric-card">
                      <div className="metric-card__header">
                        <span className="metric-card__label">{t.dashboard.vessels}</span>
                        <svg className="metric-card__svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M2 21c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1 .6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1" />
                          <path d="M19.38 20A11.6 11.6 0 0 0 21 14l-9-4-9 4c0 2.9.94 5.34 2.81 7.76" />
                          <path d="M19 13V7a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v6" />
                          <path d="M12 10v4" />
                          <path d="M12 2v3" />
                        </svg>
                      </div>
                      <strong>{data?.vessels.length.toLocaleString() ?? "—"}</strong>
                      <span className="metric-card__note">{t.dashboard.vesselsNote}</span>
                    </article>
                    <article className="metric-card">
                      <div className="metric-card__header">
                        <span className="metric-card__label">{t.dashboard.averageSpeed}</span>
                        <svg className="metric-card__svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
                        </svg>
                      </div>
                      <strong>{formatNumber(averageSpeed)} <small>km/h</small></strong>
                      <span className="metric-card__note">{t.dashboard.averageSpeedNote}</span>
                    </article>
                    <article className="metric-card">
                      <div className="metric-card__header">
                        <span className="metric-card__label">{t.dashboard.lastUpdate}</span>
                        <svg className="metric-card__svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <circle cx="12" cy="12" r="10" />
                          <polyline points="12 6 12 12 16 14" />
                        </svg>
                      </div>
                      <strong className="metric-card__time">{formatTime(latestPosition)}</strong>
                      <span className="metric-card__note">{t.dashboard.lastUpdateNote}</span>
                    </article>
                    <article className="metric-card">
                      <div className="metric-card__header">
                        <span className="metric-card__label">{t.dashboard.weather}</span>
                        <svg className="metric-card__svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z" />
                        </svg>
                      </div>
                      <strong className={`metric-card__condition ${weatherConditionClass(data?.weather?.conditions)}`}>
                        {data?.weather?.conditions ?? t.dashboard.noData}
                      </strong>
                      <span className="metric-card__note">
                        {data?.weather ? `${t.dashboard.observedPrefix} ${formatTime(data.weather.observed_at)}` : t.dashboard.weatherFlux}
                      </span>
                    </article>
                  </section>

                  <section className="main-grid">
                    <article className="panel map-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.radar}</h2>
                          <p className="panel-description">{t.dashboard.radarDesc}</p>
                        </div>
                        <span className="panel-count">{data?.vessels.length ?? 0} {t.dashboard.vesselsUnit}</span>
                      </div>
                      {data?.vessels.length ? (
                        <VesselMap vessels={data.vessels} />
                      ) : (
                        <div className="empty-state map-empty">
                          <span className="empty-state__icon">⌖</span>
                          <p>{t.dashboard.noVessels}</p>
                        </div>
                      )}
                    </article>

                    <article className="panel zones-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.zones}</h2>
                          <p className="panel-description">{t.dashboard.zonesDesc}</p>
                        </div>
                      </div>
                      <ZonePanel zones={data?.zones ?? []} />
                      <div className="panel-divider" />
                      <div className="panel-heading panel-heading--compact">
                        <div>
                          <h2>{t.dashboard.weatherTitle}</h2>
                        </div>
                      </div>
                      <WeatherCard weather={data?.weather ?? null} copy={t} />
                    </article>
                  </section>

                  <section className="lower-grid">
                    <article className="panel traffic-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.traffic}</h2>
                          <p className="panel-description">{t.dashboard.trafficDesc}</p>
                        </div>
                        <span className="panel-count">{data?.traffic.length ?? 0} h</span>
                      </div>
                      <TrafficChart traffic={data?.traffic ?? []} />
                    </article>
                    <article className="panel vessel-table-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.latestDetails}</h2>
                          <p className="panel-description">{t.dashboard.latestDetailsDesc}</p>
                        </div>
                        <span className="panel-count">Top 10</span>
                      </div>
                      <VesselTable vessels={data?.vessels ?? []} />
                    </article>
                  </section>
                </div>
              ) : dashboardTab === "vessels" ? (
                <div className="tab-content-stack">
                  <VesselsDirectory vessels={data?.vessels ?? []} copy={t} />
                </div>
              ) : (
                <div className="tab-content-stack">
                  <AnalyticsSummaryKpis
                    vessels={data?.vessels ?? []}
                    weatherHistory={data?.weather_history ?? []}
                    copy={t}
                  />
                  <section className="dashboard-charts-grid" aria-label="Dashboard analytics">
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.speedChart}</h2>
                          <p className="panel-description">{t.dashboard.speedChartDesc}</p>
                        </div>
                      </div>
                      <SpeedHistogram vessels={data?.vessels ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.distanceChart}</h2>
                          <p className="panel-description">{t.dashboard.distanceChartDesc}</p>
                        </div>
                      </div>
                      <DistanceHistogram vessels={data?.vessels ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.scatterChart}</h2>
                          <p className="panel-description">{t.dashboard.scatterChartDesc}</p>
                        </div>
                      </div>
                      <SpeedDistanceScatter vessels={data?.vessels ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.zoneSpeedChart}</h2>
                          <p className="panel-description">{t.dashboard.zoneSpeedChartDesc}</p>
                        </div>
                      </div>
                      <ZoneSpeedChart vessels={data?.vessels ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.weatherTrafficChart}</h2>
                          <p className="panel-description">{t.dashboard.weatherTrafficChartDesc}</p>
                        </div>
                      </div>
                      <WeatherTrafficChart
                        weatherHistory={data?.weather_history ?? []}
                        traffic={data?.traffic ?? []}
                      />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.windTempChart}</h2>
                          <p className="panel-description">{t.dashboard.windTempChartDesc}</p>
                        </div>
                      </div>
                      <WindTempChart weatherHistory={data?.weather_history ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.wavesChart}</h2>
                          <p className="panel-description">{t.dashboard.wavesChartDesc}</p>
                        </div>
                      </div>
                      <WavesChart weatherHistory={data?.weather_history ?? []} />
                    </article>
                    <article className="panel dashboard-chart-panel dashboard-chart-panel--quality">
                      <div className="panel-heading">
                        <div>
                          <h2>{t.dashboard.qualityChart}</h2>
                          <p className="panel-description">{t.dashboard.qualityChartDesc}</p>
                        </div>
                      </div>
                      <QualityChart />
                    </article>
                  </section>
                </div>
              )}
            </>
          ) : activePage === "account" ? (
            <AccountPage
              user={authUser}
              copy={t}
              onUserUpdated={setAuthUser}
              onLoggedOutAll={() => {
                setAuthUser(null);
                setData(null);
                setActivePage("dashboard");
              }}
            />
          ) : (
            <>
              <PipelineStudio />
              <PipelineControls
                jobId={pipelineJobId}
                onJobIdChange={setPipelineJobId}
              />
              <section className="pipeline-monitoring-grid" aria-label="Pipeline monitoring">
                <PipelineMetricsPanel />
                <PipelineResultPanels />
              </section>
              <section className="pipeline-monitoring-grid pipeline-monitoring-grid--logs" aria-label="Logs Airflow">
                <AirflowLogsPanel />
              </section>
            </>
          )}

          <footer className="footer">
            <span>Tanger Med Live Radar</span>
            <span>Data: AIS · Open-Meteo · PostgreSQL</span>
            <span>{data ? `API snapshot ${formatTime(data.updated_at)}` : "Waiting for data"}</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
