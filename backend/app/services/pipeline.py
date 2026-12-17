"""The upload-to-dashboard pipeline, end to end:

    ingest.load()            read the file, whatever shape it is in
      -> cleaning.run()      repair what is safe to repair, log all of it
      -> das.detect_schema() find the date, the measures, the categories
      -> quality.assess()    list the issues, score the data
      -> das.compute_*()     KPIs, charts, insights, the dashboard payload
      -> kpi_validation      prove the numbers reconcile

`prepare()` is the expensive, cacheable half (a cleaned frame + its schema);
`build_analysis()` turns that into the /analyze response.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.config import settings
from app.services import cleaning, kpi_validation, quality
from app.services import data_analysis_service as das
from app.services.ingest import LoadResult


@dataclass
class Prepared:
    name: str
    df: pd.DataFrame
    schema: das.DatasetSchema
    measure_meta: dict[str, dict[str, str]]
    cleaning: dict[str, Any]
    ingest: dict[str, Any]
    cleaning_key: str


def sample_load_result(sample_id: str) -> LoadResult:
    df = das.load_sample_dataframe(sample_id)
    return LoadResult(
        df=df,
        meta={
            "file_type": "demo",
            "encoding": None,
            "delimiter": None,
            "sheet": None,
            "sheets": [],
            "header_row": 0,
            "truncated": False,
            "rows_read": len(df),
            "rows_in_file": len(df),
            "rows_in_file_exact": True,
            "row_limit": settings.MAX_ROWS,
            "empty_columns_removed": 0,
            "notes": [],
        },
    )


def prepare(raw: LoadResult, name: str, options: dict[str, bool] | None = None, preferred_date: str | None = None) -> Prepared:
    options = cleaning.normalize_options(options)
    df, report = cleaning.run(raw.df, options)
    if df.empty:
        raise das.DatasetError("That file doesn't have any data left to analyse after cleaning.")
    schema = das.detect_schema(df, preferred_date)
    return Prepared(
        name=name,
        df=df,
        schema=schema,
        measure_meta=das.describe_measures(df, schema, report["_unit_hints"]),
        cleaning=report,
        ingest=raw.meta,
        cleaning_key=cleaning.options_key(options),
    )


def build_analysis(p: Prepared) -> dict[str, Any]:
    df, schema = p.df, p.schema
    assessed = quality.assess(df, schema, p.cleaning, p.ingest)
    dataset = das.build_dataset_payload(df, schema, measure_meta=p.measure_meta)
    validation = kpi_validation.validate(df, schema, p.measure_meta, p.cleaning, p.ingest, dashboard_rows=dataset["n"], dashboard_mode=dataset["mode"])

    return {
        "dataset": dataset,
        "dataset_name": p.name,
        "rows": schema.row_count,
        "columns": schema.column_count,
        "health": assessed["health"],
        "kpis": das.compute_kpis(df, schema),
        "charts": das.compute_charts(df, schema),
        "insights": das.compute_insights(df, schema),
        "dataset_schema": {
            "date_column": schema.date_column,
            "measures": [{"name": m.name, "role": m.role} for m in schema.measures],
            "dimensions": [{"name": d.name, "role": d.role} for d in schema.dimensions],
        },
        "ingest": {**p.ingest, "max_upload_mb": settings.MAX_UPLOAD_MB},
        "cleaning": {k: v for k, v in p.cleaning.items() if not k.startswith("_")},
        "quality": {"issues": assessed["issues"]},
        "validation": validation,
    }
