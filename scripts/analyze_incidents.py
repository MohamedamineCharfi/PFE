from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
CURATED_DIR = BASE_DIR / "data" / "curated"
ANALYSIS_DIR = BASE_DIR / "data" / "analysis"
INCIDENTS_PATH = CURATED_DIR / "incidents_enriched.csv"


def top_counts(df: pd.DataFrame, column: str, limit: int = 10) -> list[dict[str, object]]:
    series = df[column].fillna("").astype(str).str.strip()
    series = series[series != ""]
    counts = series.value_counts().head(limit)
    return [{"value": idx, "count": int(value)} for idx, value in counts.items()]


def top_jobs(df: pd.DataFrame, limit: int = 15) -> list[dict[str, object]]:
    jobs = (
        df[
            (df["source_name"] == "batch_jobs")
            & df["message_erreur"].fillna("").astype(str).str.strip().ne("")
            & df["message_erreur"].fillna("").astype(str).str.lower().ne("nan")
        ]
        .groupby("message_erreur", dropna=False)
        .agg(
            incidents=("incident_id", "count"),
            critical_count=("niveau_criticite", lambda s: int((s == "elevee").sum())),
            avg_alert_count=("alert_count", "mean"),
            avg_history_count=("history_count", "mean"),
        )
        .reset_index()
        .sort_values(["incidents", "critical_count"], ascending=[False, False])
        .head(limit)
    )
    rows: list[dict[str, object]] = []
    for _, row in jobs.iterrows():
        rows.append(
            {
                "job_name": row["message_erreur"],
                "incidents": int(row["incidents"]),
                "critical_count": int(row["critical_count"]),
                "avg_alert_count": round(float(row["avg_alert_count"]), 2),
                "avg_history_count": round(float(row["avg_history_count"]), 2),
            }
        )
    return rows


def top_incidents(df: pd.DataFrame, limit: int = 20) -> list[dict[str, object]]:
    work = df.copy()
    work["score"] = (
        work["niveau_criticite"].map({"elevee": 3, "moyenne": 2, "faible": 1}).fillna(0)
        + work["alert_count"].fillna(0).astype(int).clip(upper=5)
        + work["history_count"].fillna(0).astype(int).clip(upper=5)
    )
    cols = [
        "incident_id",
        "incident_type",
        "niveau_criticite",
        "module",
        "processus",
        "message_erreur",
        "cause_probable",
        "action_recommandee",
        "knowledge_title",
        "alert_count",
        "history_count",
        "score",
    ]
    rows = (
        work.sort_values(
            ["score", "niveau_criticite", "alert_count", "history_count"],
            ascending=[False, False, False, False],
        )[cols]
        .head(limit)
        .to_dict(orient="records")
    )
    for row in rows:
        row["alert_count"] = int(row["alert_count"])
        row["history_count"] = int(row["history_count"])
        row["score"] = int(row["score"])
    return rows


def build_summary(df: pd.DataFrame) -> dict[str, object]:
    total = int(len(df))
    critical_count = int((df["niveau_criticite"] == "elevee").sum())
    with_knowledge = int(df["knowledge_match_id"].fillna("").astype(str).str.strip().ne("").sum())

    summary = {
        "dataset": {
            "rows": total,
            "critical_incidents": critical_count,
            "critical_ratio": round((critical_count / total) * 100, 2) if total else 0.0,
            "incidents_with_knowledge_link": with_knowledge,
            "knowledge_link_ratio": round((with_knowledge / total) * 100, 2) if total else 0.0,
        },
        "top_statuts": top_counts(df, "statut_normalise", 10),
        "top_incident_types": top_counts(df, "incident_type", 10),
        "top_criticite": top_counts(df, "niveau_criticite", 10),
        "top_modules": top_counts(df, "module", 10),
        "top_processus": top_counts(df, "processus", 10),
        "top_causes_probables": top_counts(df, "cause_probable", 10),
        "top_actions_recommandees": top_counts(df, "action_recommandee", 10),
        "top_jobs": top_jobs(df, 15),
        "top_incidents": top_incidents(df, 20),
    }
    return summary


def build_markdown(summary: dict[str, object]) -> str:
    lines: list[str] = []
    dataset = summary["dataset"]
    lines.append("# Exploration incidents enrichis")
    lines.append("")
    lines.append("## Vue d'ensemble")
    lines.append(f"- Nombre total d'incidents: {dataset['rows']}")
    lines.append(f"- Nombre d'incidents critiques: {dataset['critical_incidents']}")
    lines.append(f"- Taux d'incidents critiques: {dataset['critical_ratio']}%")
    lines.append(
        f"- Incidents relies a une connaissance: {dataset['incidents_with_knowledge_link']} ({dataset['knowledge_link_ratio']}%)"
    )
    lines.append("")

    sections = [
        ("top_statuts", "Statuts les plus frequents", "statut", "count"),
        ("top_incident_types", "Types d'incidents dominants", "incident_type", "count"),
        ("top_criticite", "Niveaux de criticite", "criticite", "count"),
        ("top_modules", "Modules dominants", "module", "count"),
        ("top_processus", "Processus dominants", "processus", "count"),
        ("top_causes_probables", "Causes probables les plus frequentes", "cause_probable", "count"),
        ("top_actions_recommandees", "Actions recommandees les plus frequentes", "action_recommandee", "count"),
    ]

    for key, title, value_name, count_name in sections:
        lines.append(f"## {title}")
        for item in summary[key]:
            lines.append(f"- {item['value']}: {item['count']}")
        lines.append("")

    lines.append("## Top jobs")
    for item in summary["top_jobs"]:
        lines.append(
            f"- {item['job_name']}: {item['incidents']} incidents, {item['critical_count']} critiques, "
            f"alertes moyennes={item['avg_alert_count']}, historiques moyens={item['avg_history_count']}"
        )
    lines.append("")

    lines.append("## Top incidents")
    for item in summary["top_incidents"]:
        lines.append(
            f"- {item['incident_id']} | {item['incident_type']} | {item['niveau_criticite']} | "
            f"{item['message_erreur']} | score={item['score']}"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(INCIDENTS_PATH, low_memory=False)
    for column in ["alert_count", "history_count"]:
        df[column] = pd.to_numeric(df[column], errors="coerce").fillna(0).astype(int)

    summary = build_summary(df)

    json_path = ANALYSIS_DIR / "incident_analysis_summary.json"
    md_path = ANALYSIS_DIR / "incident_analysis_report.md"
    jobs_csv_path = ANALYSIS_DIR / "top_jobs.csv"
    incidents_csv_path = ANALYSIS_DIR / "top_incidents.csv"

    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(build_markdown(summary), encoding="utf-8")
    pd.DataFrame(summary["top_jobs"]).to_csv(jobs_csv_path, index=False, encoding="utf-8")
    pd.DataFrame(summary["top_incidents"]).to_csv(incidents_csv_path, index=False, encoding="utf-8")

    print("Analyse terminee.")
    print(f"Rapport: {md_path}")
    print(f"Resume JSON: {json_path}")
    print(f"Top jobs CSV: {jobs_csv_path}")
    print(f"Top incidents CSV: {incidents_csv_path}")


if __name__ == "__main__":
    main()
