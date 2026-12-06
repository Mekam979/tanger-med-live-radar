import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Popup,
  TileLayer,
} from "react-leaflet";
import type {
  DashboardData,
  AirflowDagRun,
  AirflowTaskInstance,
  AirflowTaskLog,
  HourlyTraffic,
  PipelineJob,
  PipelineInfo,
  PipelineRunMetric,
  Vessel,
  WeatherObservation,
  ZoneSummary,
} from "./types";

const REFRESH_INTERVAL_MS = 60_000;
const THEME_STORAGE_KEY = "tanger-med-dashboard-theme";
const ZONE_COLORS: Record<string, string> = {
  AU_PORT: "#37d6a1",
  MOUILLAGE: "#56a8ff",
  APPROCHE: "#ffb84d",
  TRANSIT: "#ff6d79",
};

type Theme = "dark" | "light";

function getInitialTheme(): Theme {
  return window.localStorage.getItem(THEME_STORAGE_KEY) === "light" ? "light" : "dark";
}

function formatNumber(value: number | null | undefined, digits = 1): string {
  return value == null || !Number.isFinite(value)
    ? "—"
    : value.toLocaleString(undefined, {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits,
      });
}

function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "—"
    : `${date.toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "UTC",
      })} UTC`;
}

function zoneColor(zone: string): string {
  return ZONE_COLORS[zone] ?? "#a9b5c5";
}

function WeatherCard({ weather }: { weather: WeatherObservation | null }) {
  if (!weather) {
    return (
      <div className="empty-state">
        <span className="empty-state__icon">◌</span>
        <p>No weather observation yet</p>
        <span>Run the weather pipeline to populate this panel.</span>
      </div>
    );
  }

  const metrics = [
    { label: "Temperature", value: formatNumber(weather.temperature_c), unit: "°C" },
    {
      label: "Wind / gusts",
      value: `${formatNumber(weather.wind_speed_kmh)} / ${formatNumber(weather.wind_gusts_kmh)}`,
      unit: "km/h",
    },
    { label: "Wave height", value: formatNumber(weather.wave_height_m), unit: "m" },
    { label: "Wave period", value: formatNumber(weather.wave_period_s), unit: "s" },
  ];

  return (
    <>
      <div className="weather-status">
        <span
          className={`weather-status__dot weather-status__dot--${weather.conditions?.toLowerCase() ?? "unknown"}`}
        />
        <span>{weather.conditions ?? "Unknown"}</span>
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
  const totalVessels = zones.reduce((sum, zone) => sum + zone.distinct_vessels, 0);

  if (!zones.length) {
    return <p className="muted-copy">Zone totals will appear after the Gold pipeline runs.</p>;
  }

  return (
    <div className="zone-list">
      {zones.map((zone) => {
        const share = totalVessels
          ? (zone.distinct_vessels / totalVessels) * 100
          : 0;
        return (
          <div className="zone-row" key={zone.zone_status}>
            <div className="zone-row__top">
              <span className="zone-row__name">
                <i style={{ backgroundColor: zoneColor(zone.zone_status) }} />
                {zone.zone_status.replaceAll("_", " ")}
              </span>
              <strong>{zone.distinct_vessels}</strong>
            </div>
            <div className="zone-track">
              <div
                className="zone-track__fill"
                style={{
                  width: `${share}%`,
                  backgroundColor: zoneColor(zone.zone_status),
                }}
              />
            </div>
            <span className="zone-row__detail">
              {zone.positions.toLocaleString()} positions
            </span>
          </div>
        );
      })}
    </div>
  );
}

function TrafficChart({ traffic }: { traffic: HourlyTraffic[] }) {
  if (!traffic.length) {
    return <p className="muted-copy">Hourly traffic will appear after the Gold pipeline runs.</p>;
  }

  const maxPositions = Math.max(...traffic.map((item) => item.positions), 1);
  return (
    <>
      <div className="traffic-chart">
        {traffic.map((item) => (
          <div
            className="traffic-column"
            key={item.hour}
            title={`${formatTime(item.hour)} · ${item.positions} positions · ${item.distinct_vessels} vessels`}
          >
            <div className="traffic-column__bars">
              <span
                className="traffic-column__positions"
                style={{ height: `${Math.max((item.positions / maxPositions) * 100, 4)}%` }}
              />
              <span
                className="traffic-column__vessels"
                style={{ height: `${Math.max((item.distinct_vessels / maxPositions) * 100, 4)}%` }}
              />
            </div>
            <span className="traffic-column__label">
              {new Date(item.hour).toLocaleTimeString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
                timeZone: "UTC",
              })}
            </span>
          </div>
        ))}
      </div>
      <div className="chart-legend">
        <span><i className="chart-legend__positions" /> Positions</span>
        <span><i className="chart-legend__vessels" /> Distinct vessels</span>
      </div>
    </>
  );
}

function VesselTable({ vessels }: { vessels: Vessel[] }) {
  if (!vessels.length) {
    return <p className="muted-copy">No vessel positions are available.</p>;
  }

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>MMSI</th>
            <th>Zone</th>
            <th>Speed</th>
            <th>Distance to port</th>
            <th>Last position (UTC)</th>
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

function VesselMap({ vessels }: { vessels: Vessel[] }) {
  const center: [number, number] = [35.895, -5.502];

  return (
    <div className="map-frame">
      <MapContainer center={center} zoom={9} scrollWheelZoom>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {vessels.map((vessel) => (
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
              {formatNumber(vessel.distance_port_km)} km from port
              <br />
              {formatTime(vessel.event_time)}
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>
      <div className="map-legend">
        {Object.entries(ZONE_COLORS).map(([zone, color]) => (
          <span key={zone}>
            <i style={{ backgroundColor: color }} />
            {zone.replaceAll("_", " ")}
          </span>
        ))}
      </div>
    </div>
  );
}

function PipelinePanel({ pipeline }: { pipeline: PipelineInfo }) {
  return (
    <article className="panel pipeline-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">DATA PLATFORM</div>
          <h2>Pipeline overview</h2>
        </div>
        <span className="panel-count">{pipeline.schedule}</span>
      </div>
      <div className="pipeline-facts">
        <div className="pipeline-fact">
          <span className="pipeline-fact__icon">◇</span>
          <span>
            <small>Validation</small>
            <strong>{pipeline.contract}</strong>
          </span>
        </div>
        <div className="pipeline-fact">
          <span className="pipeline-fact__icon">↺</span>
          <span>
            <small>Processing</small>
            <strong>{pipeline.processing}</strong>
          </span>
        </div>
      </div>
      <div className="pipeline-stages">
        {pipeline.stages.map((stage) => {
          const hasOutput = stage.records > 0;
          return (
            <div className="pipeline-stage" key={stage.output}>
              <div className="pipeline-stage__top">
                <span className={`pipeline-stage__status${hasOutput ? " is-ready" : ""}`}>
                  <i />
                  {hasOutput ? "Output available" : "No output"}
                </span>
              </div>
              <strong className="pipeline-stage__name">{stage.stage}</strong>
              <span className="pipeline-stage__output">{stage.output}</span>
              <div className="pipeline-stage__count">
                <strong>{stage.records.toLocaleString()}</strong>
                <span>records</span>
              </div>
              <span className="pipeline-stage__time">
                Latest: {formatTime(stage.latest_at)}
              </span>
            </div>
          );
        })}
      </div>
      <p className="pipeline-note">
        Output availability is based on stored database rows; scheduled run status and logs are shown below.
      </p>
    </article>
  );
}

function airflowStateClass(state: string | null | undefined): string {
  return (state ?? "unknown").toLowerCase().replace(/[^a-z0-9_-]/g, "");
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
          reason instanceof Error ? reason.message : "Could not load pipeline metrics.",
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
          <h2>Pipeline run metrics</h2>
        </div>
        <button
          className="refresh-button"
          type="button"
          onClick={() => setRefreshKey((current) => current + 1)}
          disabled={loading}
        >
          <span className={loading ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
          Refresh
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
                <span>Quality score</span>
                <strong>
                  {latest.quality_score === null
                    ? "—"
                    : `${latest.quality_score.toFixed(2)}/100`}
                </strong>
              </div>
              <div className="pipeline-metric">
                <span>Rows read</span>
                <strong>{latest.rows_read.toLocaleString()}</strong>
              </div>
              <div className="pipeline-metric">
                <span>Valid</span>
                <strong>{latest.valid_rows.toLocaleString()}</strong>
              </div>
              <div className="pipeline-metric">
                <span>Quarantined</span>
                <strong>{latest.quarantined_rows.toLocaleString()}</strong>
              </div>
            </div>
          ) : (
            <div className="pipeline-metrics-empty" role="status">
              {loading
                ? "Loading pipeline metrics…"
                : initialized
                  ? "No pipeline runs recorded yet."
                  : "Metrics will appear after the first pipeline validation run."}
            </div>
          )}

          {!!metrics.length && (
            <div className="table-scroll">
              <table className="pipeline-metrics-table">
                <thead>
                  <tr>
                    <th>Recorded</th>
                    <th>Partition UTC</th>
                    <th>Read</th>
                    <th>Valid</th>
                    <th>Quarantine</th>
                    <th>Score</th>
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
        Quality score = valid rows ÷ rows read × 100. Empty partitions have no score.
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
          reason instanceof Error ? reason.message : "Could not load Airflow runs.",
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
          reason instanceof Error ? reason.message : "Could not load task instances.",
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
          reason instanceof Error ? reason.message : "Could not load task logs.",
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
          <h2>DAG runs &amp; task logs</h2>
        </div>
        <button
          className="refresh-button"
          type="button"
          onClick={() => setRefreshKey((current) => current + 1)}
          disabled={loadingRuns}
        >
          <span className={loadingRuns ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
          Refresh
        </button>
      </div>

      {runsError ? (
        <div className="airflow-message airflow-message--error" role="status">
          <strong>Airflow API unavailable</strong>
          <span>{runsError}</span>
          <small>Start the Airflow webserver and check AIRFLOW_API_URL and API credentials.</small>
        </div>
      ) : loadingRuns && !runs.length ? (
        <div className="airflow-message">Connecting to Airflow…</div>
      ) : !runs.length ? (
        <div className="airflow-message">No DAG runs found for tanger_med_pipeline.</div>
      ) : (
        <>
          <div className="airflow-runs" aria-label="Recent DAG runs">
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
                <strong>Task instances</strong>
                <span>{tasks.length}</span>
              </div>
              {tasksError ? (
                <p className="airflow-inline-error">{tasksError}</p>
              ) : loadingTasks && !tasks.length ? (
                <p className="muted-copy">Loading task instances…</p>
              ) : !tasks.length ? (
                <p className="muted-copy">No task instances in this run.</p>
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
                <strong>{selectedTaskId || "Task log"}</strong>
                {selectedTask && <span>Attempt {tryNumber}</span>}
              </div>
              {logError ? (
                <div className="airflow-log-empty">{logError}</div>
              ) : loadingLog && !taskLog ? (
                <div className="airflow-log-empty">Loading task log…</div>
              ) : taskLog?.content ? (
                <>
                  {taskLog.truncated && (
                    <p className="airflow-log-truncated">Showing the latest 30,000 characters.</p>
                  )}
                  <pre className="airflow-log-content">{taskLog.content}</pre>
                </>
              ) : (
                <div className="airflow-log-empty">
                  {taskLog ? "No log content returned for this attempt." : "Select a task to view its log."}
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
          reason instanceof Error ? reason.message : "Could not load pipeline job.",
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
      setError("Enter both a date and a UTC hour before starting.");
      return;
    }
    const hour = Number(partitionHour);
    if (!Number.isInteger(hour) || hour < 0 || hour > 23) {
      setError("UTC hour must be between 0 and 23.");
      return;
    }

    const description = operation === "backfill"
      ? "Run this partition through validation, PostgreSQL, and transform? The final Gold step drops and rebuilds all Gold tables."
      : "Load this partition twice to verify PostgreSQL idempotence?";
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
        throw new Error(body?.detail ?? `Could not start operation (${response.status}).`);
      }
      const startedJob = (await response.json()) as PipelineJob;
      onJobIdChange(startedJob.job_id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start operation.");
    } finally {
      setLoading(false);
    }
  };

  const busy = loading || job?.state === "queued" || job?.state === "running";

  return (
    <article className="panel pipeline-controls-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">MANUAL OPERATIONS · UTC</div>
          <h2>Partition controls</h2>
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
          <span>Hour (UTC)</span>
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
            {busy && job?.operation === "backfill" ? "Backfill running…" : "Run backfill"}
          </button>
          <button
            className="operation-button"
            type="button"
            onClick={() => void startOperation("idempotence")}
            disabled={busy}
          >
            {busy && job?.operation === "idempotence" ? "Checking…" : "Test idempotence"}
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
              <strong>{job.operation === "backfill" ? "Partition backfill" : "Idempotence test"}</strong>
              <span>{job.date} · {String(job.hour).padStart(2, "0")}:00 UTC</span>
            </div>
            <span className={`job-state job-state--${job.state}`}>{job.state}</span>
          </div>
          {job.current_step && <p className="pipeline-job__progress">Current step: {job.current_step}</p>}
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
              {job.result.idempotent ? "Idempotence verified" : "Idempotence check failed"}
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
            <summary>Execution logs</summary>
            <pre>{job.logs || "Waiting for the operation to start…"}</pre>
          </details>
        </section>
      )}
    </article>
  );
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [activePage, setActivePage] = useState<"dashboard" | "pipeline">("dashboard");
  const [pipelineJobId, setPipelineJobId] = useState<string | null>(null);
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [lastRefresh, setLastRefresh] = useState<Date | null>(null);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch("/api/dashboard");
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail ?? `Dashboard API returned ${response.status}`);
      }
      const dashboard = (await response.json()) as DashboardData;
      setData(dashboard);
      setError(null);
      setLastRefresh(new Date());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load dashboard data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), REFRESH_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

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

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="Tanger Med Radar home">
          <span className="brand__mark">TM</span>
          <span>
            <strong>TANGER MED</strong>
            <small>LIVE MARITIME RADAR</small>
          </span>
        </a>
        <nav className="sidebar-nav" aria-label="Main navigation">
          <button
            type="button"
            className={`sidebar-nav__item${activePage === "dashboard" ? " is-active" : ""}`}
            aria-current={activePage === "dashboard" ? "page" : undefined}
            onClick={() => setActivePage("dashboard")}
          >
            <span aria-hidden="true">⌖</span>
            Dashboard
          </button>
          <button
            type="button"
            className={`sidebar-nav__item${activePage === "pipeline" ? " is-active" : ""}`}
            aria-current={activePage === "pipeline" ? "page" : undefined}
            onClick={() => setActivePage("pipeline")}
          >
            <span aria-hidden="true">◇</span>
            Pipeline
          </button>
        </nav>
        <div className="sidebar-status"><i /> Local monitoring</div>
      </aside>

      <main className="app-main">
        <header className="topbar">
          <div className="topbar__context">
            <span className="eyebrow">{activePage === "dashboard" ? "LIVE OPERATIONS" : "DATA PLATFORM"}</span>
            <strong>{activePage === "dashboard" ? "Dashboard" : "Pipeline control"}</strong>
          </div>
          <div className="topbar__right">
            <button
              className="theme-button"
              type="button"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
            >
              <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
              {theme === "dark" ? "Light" : "Dark"}
            </button>
            {activePage === "dashboard" && (
              <button className="refresh-button" onClick={() => void refresh()} disabled={loading}>
                <span className={loading ? "refresh-icon refresh-icon--loading" : "refresh-icon"}>↻</span>
                Refresh
              </button>
            )}
          </div>
        </header>

        {activePage === "dashboard" ? (
          <>
            <section className="page-heading">
              <div>
                <div className="eyebrow">STRAIT OF GIBRALTAR · MOROCCO</div>
                <h1>Port operations overview</h1>
                <p>Vessel activity and marine conditions around Tanger Med.</p>
              </div>
              <div className="data-freshness">
                <span className="data-freshness__dot" />
                <span>Updated {lastRefresh ? lastRefresh.toLocaleTimeString() : "—"}</span>
                <span className="data-freshness__separator">·</span>
                <span>Auto-refresh 60s</span>
              </div>
            </section>

            {error && (
              <div className="error-banner" role="alert">
                <strong>Dashboard data unavailable</strong>
                <span>{error}</span>
              </div>
            )}

            {loading && !data ? (
              <div className="loading-panel">Connecting to the radar data service…</div>
            ) : (
              <>
                <section className="metrics-grid" aria-label="Vessel and weather summary">
                  <article className="metric-card">
                    <span className="metric-card__label">Vessels on radar</span>
                    <strong>{data?.vessels.length.toLocaleString() ?? "—"}</strong>
                    <span className="metric-card__note">Latest known position per vessel</span>
                    <span className="metric-card__icon metric-card__icon--blue">⌖</span>
                  </article>
                  <article className="metric-card">
                    <span className="metric-card__label">Average speed</span>
                    <strong>{formatNumber(averageSpeed)} <small>km/h</small></strong>
                    <span className="metric-card__note">Across vessels on radar</span>
                    <span className="metric-card__icon metric-card__icon--green">↗</span>
                  </article>
                  <article className="metric-card">
                    <span className="metric-card__label">Last AIS update</span>
                    <strong className="metric-card__time">{formatTime(latestPosition)}</strong>
                    <span className="metric-card__note">Latest vessel position timestamp</span>
                    <span className="metric-card__icon metric-card__icon--amber">◷</span>
                  </article>
                  <article className="metric-card">
                    <span className="metric-card__label">Marine conditions</span>
                    <strong className="metric-card__condition">
                      {data?.weather?.conditions ?? "No data"}
                    </strong>
                    <span className="metric-card__note">
                      {data?.weather ? `Observed ${formatTime(data.weather.observed_at)}` : "Weather feed"}
                    </span>
                    <span className="metric-card__icon metric-card__icon--violet">≈</span>
                  </article>
                </section>

                <section className="main-grid">
                  <article className="panel map-panel">
                    <div className="panel-heading">
                      <div>
                        <div className="eyebrow">LIVE POSITIONS</div>
                        <h2>Vessel radar</h2>
                      </div>
                      <span className="panel-count">{data?.vessels.length ?? 0} vessels</span>
                    </div>
                    {data?.vessels.length ? (
                      <VesselMap vessels={data.vessels} />
                    ) : (
                      <div className="empty-state map-empty">
                        <span className="empty-state__icon">⌖</span>
                        <p>No vessel positions available</p>
                        <span>Run the AIS pipeline to populate the radar.</span>
                      </div>
                    )}
                  </article>

                  <article className="panel zones-panel">
                    <div className="panel-heading">
                      <div>
                        <div className="eyebrow">OPERATIONAL DISTRIBUTION</div>
                        <h2>Vessels by zone</h2>
                      </div>
                    </div>
                    <ZonePanel zones={data?.zones ?? []} />
                    <div className="panel-divider" />
                    <div className="panel-heading panel-heading--compact">
                      <div>
                        <div className="eyebrow">LATEST OBSERVATION</div>
                        <h2>Marine conditions</h2>
                      </div>
                    </div>
                    <WeatherCard weather={data?.weather ?? null} />
                  </article>
                </section>

                <section className="lower-grid">
                  <article className="panel traffic-panel">
                    <div className="panel-heading">
                      <div>
                        <div className="eyebrow">HISTORICAL ACTIVITY</div>
                        <h2>Hourly traffic</h2>
                      </div>
                      <span className="panel-count">{data?.traffic.length ?? 0} hours</span>
                    </div>
                    <TrafficChart traffic={data?.traffic ?? []} />
                  </article>
                  <article className="panel vessel-table-panel">
                    <div className="panel-heading">
                      <div>
                        <div className="eyebrow">FLEET SNAPSHOT</div>
                        <h2>Latest vessel details</h2>
                      </div>
                      <span className="panel-count">Top 10</span>
                    </div>
                    <VesselTable vessels={data?.vessels ?? []} />
                  </article>
                </section>
              </>
            )}
          </>
        ) : (
          <>
            <section className="page-heading">
              <div>
                <div className="eyebrow">ORCHESTRATION · APACHE AIRFLOW</div>
                <h1>Pipeline operations</h1>
                <p>Inspect pipeline outputs, run a partition backfill, or verify Silver load idempotence.</p>
              </div>
            </section>
            {data?.pipeline && <PipelinePanel pipeline={data.pipeline} />}
            <PipelineControls
              jobId={pipelineJobId}
              onJobIdChange={setPipelineJobId}
            />
            <section className="pipeline-monitoring-grid" aria-label="Pipeline monitoring">
              <PipelineMetricsPanel />
              <AirflowLogsPanel />
            </section>
          </>
        )}

        <footer className="footer">
          <span>Tanger Med Live Radar</span>
          <span>Data: AIS · Open-Meteo · PostgreSQL</span>
          <span>{data ? `API snapshot ${formatTime(data.updated_at)}` : "Waiting for data"}</span>
        </footer>
      </main>
    </div>
  );
}
