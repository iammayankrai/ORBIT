from typing import Any, Literal, Optional

from pydantic import BaseModel


class HealthReport(BaseModel):
    score: int
    rows_analyzed: int
    columns_detected: int
    missing_pct: float
    duplicate_pct: float
    anomaly_count: int
    date_span_label: Optional[str] = None
    # The score of the file as uploaded, before automatic cleaning.
    score_before: Optional[int] = None
    dimensions: list[dict[str, Any]] = []
    issues_open: int = 0
    issues_fixed: int = 0


class KPI(BaseModel):
    id: str
    label: str
    value: str
    raw_value: float
    change_pct: Optional[float] = None
    direction: Optional[Literal["up", "down"]] = None
    good_direction: Literal["up", "down"] = "up"
    unit: str


class Insight(BaseModel):
    type: Literal["positive", "negative", "warning", "info"]
    text: str


class SchemaColumn(BaseModel):
    name: str
    role: str


class DatasetSchemaOut(BaseModel):
    date_column: Optional[str] = None
    measures: list[SchemaColumn] = []
    dimensions: list[SchemaColumn] = []


class AnalyzeResponse(BaseModel):
    dataset_name: str
    rows: int
    columns: int
    health: HealthReport
    kpis: list[KPI]
    # Chart shape genuinely varies by type (trend/bar-horizontal/donut each
    # carry a different subset of keys) — kept loose rather than forcing a
    # brittle union onto every chart-generation tweak.
    charts: list[dict[str, Any]]
    insights: list[Insight]
    dataset_schema: DatasetSchemaOut
    # The (possibly sampled) rows in a compact columnar layout - what the
    # interactive dashboard filters and aggregates in the browser.
    dataset: Optional[dict[str, Any]] = None
    # Handle for follow-up requests on an uploaded file (None for demos, or
    # when the server chose not to hold the dataset).
    dataset_id: Optional[str] = None
    # How the file was read: sheet, encoding, header row, row limit, notes.
    ingest: Optional[dict[str, Any]] = None
    # The cleaning log: every step, whether it ran, and what it changed.
    cleaning: Optional[dict[str, Any]] = None
    # {"issues": [...]} - each with severity, status (fixed/open) and examples.
    quality: Optional[dict[str, Any]] = None
    # KPI validation: checks, overall status and exact per-measure values.
    validation: Optional[dict[str, Any]] = None


class LimitsInfo(BaseModel):
    max_upload_mb: int
    max_rows: int
    max_dashboard_rows: int
    formats: list[str]


class SampleInfo(BaseModel):
    id: str
    title: str
    label: str
    blurb: str


class AIMetric(BaseModel):
    label: str
    value: str


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    question: str
    intent: str
    answer: str
    metrics: list[AIMetric] = []
    chart: Optional[dict[str, Any]] = None
    recommendation: Optional[str] = None
    basis: Optional[str] = None
    source: Literal["live", "demo", "cache"] = "demo"
    # Set when the request re-uploaded a file whose dataset id had expired.
    dataset_id: Optional[str] = None
