from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

try:
    import analyze_incidents
    import build_mvp_pipeline
    from incident_agents import DEFAULT_CREW_MODEL, run_incident_agent_pipeline
    from search_incidents import FILTER_COLUMNS, search_incidents
except ModuleNotFoundError:
    from scripts import analyze_incidents, build_mvp_pipeline
    from scripts.incident_agents import DEFAULT_CREW_MODEL, run_incident_agent_pipeline
    from scripts.search_incidents import FILTER_COLUMNS, search_incidents


BASE_DIR = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = BASE_DIR / "data" / "analysis"
RUN_REPORT_PATH = ANALYSIS_DIR / "full_pipeline_run.json"


def write_run_report(report: dict[str, Any]) -> dict[str, Any]:
    report["finished_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    RUN_REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def timed_step(name: str, fn: Callable[[], Any]) -> tuple[dict[str, Any], Any]:
    started = time.perf_counter()
    try:
        result = fn()
    except Exception as exc:
        elapsed = round(time.perf_counter() - started, 2)
        return (
            {
                "name": name,
                "status": "failed",
                "duration_seconds": elapsed,
                "error": str(exc),
            },
            None,
        )
    elapsed = round(time.perf_counter() - started, 2)
    return (
        {
            "name": name,
            "status": "ok",
            "duration_seconds": elapsed,
        },
        result,
    )


def run_full_pipeline(
    *,
    query: str,
    top_k: int,
    knowledge_top_k: int,
    caption: str,
    filters: dict[str, str],
    skip_build: bool,
    skip_analysis: bool,
    with_llm: bool,
    model: str,
    verbose: bool,
) -> dict[str, Any]:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "query": query,
        "steps": [],
    }

    if not skip_build:
        step, _ = timed_step("build_mvp_pipeline", build_mvp_pipeline.main)
        report["steps"].append(step)
        if step["status"] != "ok":
            return write_run_report(report)

    if not skip_analysis:
        step, _ = timed_step("analyze_incidents", analyze_incidents.main)
        report["steps"].append(step)
        if step["status"] != "ok":
            return write_run_report(report)

    def search_step() -> list[dict[str, Any]]:
        return search_incidents(
            query,
            top_k=top_k,
            knowledge_top_k=knowledge_top_k,
            caption=caption,
            statut_normalise=filters.get("statut_normalise", ""),
            incident_type=filters.get("incident_type", ""),
            niveau_criticite=filters.get("niveau_criticite", ""),
            module=filters.get("module", ""),
            processus=filters.get("processus", ""),
            code_erreur=filters.get("code_erreur", ""),
        )

    step, search_results = timed_step("search_incidents", search_step)
    report["steps"].append(step)
    if step["status"] != "ok":
        return write_run_report(report)
    report["search_result_count"] = len(search_results)
    report["search_results"] = search_results

    def agent_step() -> dict[str, Any]:
        return run_incident_agent_pipeline(
            query,
            top_k=top_k,
            knowledge_top_k=knowledge_top_k,
            caption=caption,
            filters=filters,
            model=model,
            verbose=verbose,
            dry_run=not with_llm,
            preloaded_results=search_results,
        )

    step, agent_result = timed_step("crewai_agents", agent_step)
    report["steps"].append(step)
    if agent_result is not None:
        report["agent_result"] = agent_result

    return write_run_report(report)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Runner complet du pipeline donnees + recherche + CrewAI.")
    parser.add_argument("--query", default="vendor invoice", help="Question ou requete de test")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--knowledge-top-k", type=int, default=2)
    parser.add_argument("--caption", default="")
    parser.add_argument("--skip-build", action="store_true", help="Ne relance pas la construction curated")
    parser.add_argument("--skip-analysis", action="store_true", help="Ne regenere pas data/analysis")
    parser.add_argument("--with-llm", action="store_true", help="Appelle Groq via CrewAI au lieu du dry-run")
    parser.add_argument("--model", default=DEFAULT_CREW_MODEL)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", action="store_true")
    for column in FILTER_COLUMNS:
        parser.add_argument(f"--{column}", default="", help=f"Filtre exact sur {column}")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    filters = {column: getattr(args, column) for column in FILTER_COLUMNS if getattr(args, column)}
    report = run_full_pipeline(
        query=args.query,
        top_k=args.top_k,
        knowledge_top_k=args.knowledge_top_k,
        caption=args.caption,
        filters=filters,
        skip_build=args.skip_build,
        skip_analysis=args.skip_analysis,
        with_llm=args.with_llm,
        model=args.model,
        verbose=args.verbose,
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("Pipeline complet termine." if all(step["status"] == "ok" for step in report["steps"]) else "Pipeline termine avec erreur.")
    for step in report["steps"]:
        print(f"- {step['name']}: {step['status']} ({step['duration_seconds']}s)")
        if step["status"] != "ok":
            print(f"  Erreur: {step.get('error', '')}")
    print(f"Rapport: {RUN_REPORT_PATH}")


if __name__ == "__main__":
    main()
