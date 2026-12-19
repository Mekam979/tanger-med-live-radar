export interface Vessel {
  mmsi: number;
  event_time: string | null;
  lat: number;
  lon: number;
  speed_kmh: number | null;
  distance_port_km: number | null;
  zone_status: string;
}

export interface ZoneSummary {
  zone_status: string;
  positions: number;
  distinct_vessels: number;
}

export interface HourlyTraffic {
  hour: string;
  positions: number;
  distinct_vessels: number;
}

export interface WeatherObservation {
  observed_at: string;
  temperature_c: number | null;
  wind_speed_kmh: number | null;
  wind_gusts_kmh: number | null;
  wind_dir_deg?: number | null;
  wave_height_m: number | null;
  wave_dir_deg?: number | null;
  wave_period_s: number | null;
  conditions: string | null;
}

export interface PipelineStageMetric {
  stage: string;
  output: string;
  records: number;
  latest_at: string | null;
}

export interface PipelineInfo {
  schedule: string;
  contract: string;
  processing: string;
  stages: PipelineStageMetric[];
}

export interface PipelineRunMetric {
  id: number;
  recorded_at: string;
  partition_date: string;
  partition_hour: number;
  rows_read: number;
  valid_rows: number;
  quarantined_rows: number;
  quality_score: number | null;
}

export interface AirflowDagRun {
  dag_run_id: string;
  state: string;
  logical_date?: string | null;
  execution_date?: string | null;
  start_date?: string | null;
  end_date?: string | null;
}

export interface AirflowTaskInstance {
  task_id: string;
  state: string | null;
  start_date?: string | null;
  end_date?: string | null;
  try_number?: number;
  duration?: number | null;
}

export interface AirflowTaskLog {
  dag_id: string;
  dag_run_id: string;
  task_id: string;
  try_number: number;
  content: string;
  truncated: boolean;
}

export interface PipelineJobStep {
  name: string;
  status: "running" | "succeeded" | "failed";
  exit_code: number | null;
  output: string;
}

export interface PipelineJob {
  job_id: string;
  operation: "backfill" | "idempotence";
  date: string;
  hour: number;
  state: "queued" | "running" | "succeeded" | "failed";
  current_step: string | null;
  steps: PipelineJobStep[];
  logs: string;
  result: {
    message?: string;
    first_inserted?: number;
    second_inserted?: number;
    idempotent?: boolean;
  } | null;
  error: string | null;
}

export interface DashboardData {
  updated_at: string;
  vessels: Vessel[];
  zones: ZoneSummary[];
  traffic: HourlyTraffic[];
  weather: WeatherObservation | null;
  weather_history: WeatherObservation[];
  pipeline: PipelineInfo;
}

export interface PipelineParameterSchema {
  label: string;
  type: "integer" | "number" | "string" | "boolean";
  min?: number;
  max?: number;
  default: number | string | boolean | null;
  required?: boolean;
}

export interface PipelineCatalogEntry {
  label: string;
  description: string;
  script: string;
  partitioned: boolean;
  required: boolean;
  required_task_id: string | null;
  params: Record<string, PipelineParameterSchema>;
  cli_params: Record<string, string>;
}

export interface PipelineStep {
  id: string;
  type: string;
  params: Record<string, number | string | boolean>;
  depends_on: string[];
  enabled: boolean;
}

export interface PipelineSpec {
  version: number;
  steps: PipelineStep[];
  saved_at: string | null;
  actor: string;
  summary: string;
  airflow_sync: {
    status: "unknown" | "pending" | "synchronized" | "unavailable";
    last_parsed_time: string | null;
    spec_saved_at: string | null;
    detail?: string;
  };
}

export interface PipelineHistoryEntry {
  version: number;
  saved_at: string | null;
  actor: string;
  summary: string;
}

export interface PipelineAnomaly {
  mmsi: number;
  from_event_id: string;
  to_event_id: string;
  from_event_time: string;
  to_event_time: string;
  distance_km: number;
  duration_seconds: number;
  implied_speed_knots: number;
  partition_date: string;
  partition_hour: number;
}

export interface PipelineAlert {
  partition_date: string;
  partition_hour: number;
  zone_status: string;
  vessel_count: number;
  threshold: number;
  recorded_at: string;
}
