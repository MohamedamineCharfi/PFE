from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

try:
    from incident_context import build_agent_context
    from search_incidents import FILTER_COLUMNS, search_incidents
except ModuleNotFoundError:
    from scripts.incident_context import build_agent_context
    from scripts.search_incidents import FILTER_COLUMNS, search_incidents


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CREW_MODEL = "groq/llama-3.3-70b-versatile"


def load_project_env() -> None:
    load_dotenv(BASE_DIR / ".venv" / ".env")
    load_dotenv(BASE_DIR / ".env")
    crewai_runtime_dir = BASE_DIR / "data" / "runtime" / "crewai"
    crewai_runtime_dir.mkdir(parents=True, exist_ok=True)
    os.environ["LOCALAPPDATA"] = str(crewai_runtime_dir)
    os.environ["APPDATA"] = str(crewai_runtime_dir)
    os.environ["CREWAI_STORAGE_DIR"] = str(crewai_runtime_dir / "storage")
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")


def normalize_crewai_model(model: str) -> str:
    model = model.strip()
    if not model:
        return DEFAULT_CREW_MODEL
    if "/" in model:
        return model
    return f"groq/{model}"


def groq_key_available() -> bool:
    load_project_env()
    return bool(os.getenv("GROQ_API_KEY", "").strip())


def _import_crewai():
    try:
        from crewai import Agent, Crew, LLM, Process, Task
    except ModuleNotFoundError as exc:
        raise ValueError(
            "CrewAI n'est pas installe dans cet environnement. "
            "Lance: python -m pip install -r requirements.txt"
        ) from exc
    return Agent, Task, Crew, Process, LLM


def retrieve_incidents(
    query: str,
    *,
    top_k: int = 5,
    knowledge_top_k: int = 3,
    caption: str = "",
    filters: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    filters = filters or {}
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


def build_incident_crew(
    *,
    question: str,
    evidence_context: str,
    model: str,
    temperature: float,
    max_tokens: int,
    verbose: bool,
):
    Agent, Task, Crew, Process, LLM = _import_crewai()
    llm = LLM(
        model=normalize_crewai_model(model),
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=120,
    )

    curator = Agent(
        role="Incident Evidence Curator",
        goal="Selectionner les preuves locales les plus utiles pour diagnostiquer l'incident.",
        backstory="Specialiste de la recherche dans les incidents Dynamics 365 Finance deja enrichis.",
        llm=llm,
        verbose=verbose,
        allow_delegation=False,
        max_iter=4,
    )
    analyst = Agent(
        role="Incident Analyst",
        goal="Identifier la cause probable, la priorite et les signaux de support a partir des preuves.",
        backstory="Analyste support Finance experimente sur batch jobs, factures fournisseur et workflow.",
        llm=llm,
        verbose=verbose,
        allow_delegation=False,
        max_iter=4,
    )
    advisor = Agent(
        role="Support Advisor",
        goal="Rediger une reponse support claire, actionnable et strictement basee sur les preuves citees.",
        backstory="Conseiller support rigoureux qui cite uniquement les incidents et articles presents dans le contexte.",
        llm=llm,
        verbose=verbose,
        allow_delegation=False,
        max_iter=4,
    )

    evidence_task = Task(
        description=f"""Question utilisateur:
{question}

Contexte extrait par le pipeline local:
{evidence_context}

Selectionne les preuves les plus importantes. N'utilise aucune connaissance externe.
Garde les identifiants incident_id, source_record_id, incident_type, criticite, processus et score quand ils existent.
Pour les articles, garde exactement le titre, la categorie et l'URL fournis.""",
        expected_output=(
            "Une synthese courte des preuves les plus pertinentes avec les identifiants d'incidents "
            "et les titres/URLs exacts des articles disponibles."
        ),
        agent=curator,
    )
    analysis_task = Task(
        description="""A partir des preuves selectionnees, etablis le diagnostic support.
Tu dois distinguer ce qui est prouve, probable et manquant.
N'invente pas de cause, d'action, de code erreur ou de solution.""",
        expected_output=(
            "Diagnostic structure: incident principal, cause probable, criticite, "
            "actions recommandees et informations manquantes."
        ),
        agent=analyst,
        context=[evidence_task],
    )
    answer_task = Task(
        description="""Redige la reponse finale en francais.
Structure obligatoire:
1. Diagnostic court
2. Preuves utilisees
3. Actions recommandees
4. Articles de connaissance
5. Informations manquantes

Contraintes strictes:
- Cite les incident_id disponibles dans les preuves.
- Dans "Articles de connaissance", liste uniquement les titres et URLs exacts fournis par les preuves.
- Si aucun article exact n'est fourni, ecris "Aucun article exact fourni".
- Ne mentionne pas de guide, procedure, bonne pratique ou source externe absente du contexte.
- La reponse doit rester strictement limitee au contexte fourni.""",
        expected_output="Reponse support finale prete a etre donnee a un utilisateur metier ou support.",
        agent=advisor,
        context=[evidence_task, analysis_task],
    )

    return Crew(
        agents=[curator, analyst, advisor],
        tasks=[evidence_task, analysis_task, answer_task],
        process=Process.sequential,
        verbose=verbose,
    )


def run_incident_agent_pipeline(
    query: str,
    *,
    top_k: int = 5,
    knowledge_top_k: int = 3,
    caption: str = "",
    filters: dict[str, str] | None = None,
    model: str = DEFAULT_CREW_MODEL,
    temperature: float = 0.2,
    max_tokens: int = 1400,
    verbose: bool = False,
    dry_run: bool = False,
    preloaded_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    load_project_env()
    results = preloaded_results
    if results is None:
        results = retrieve_incidents(
            query,
            top_k=top_k,
            knowledge_top_k=knowledge_top_k,
            caption=caption,
            filters=filters,
        )

    evidence_context = build_agent_context(query, results)
    crew = build_incident_crew(
        question=query,
        evidence_context=evidence_context,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        verbose=verbose,
    )

    if dry_run:
        return {
            "query": query,
            "model": normalize_crewai_model(model),
            "dry_run": True,
            "crew_ready": True,
            "agents": [agent.role for agent in crew.agents],
            "tasks": len(crew.tasks),
            "retrieved_results": results,
            "evidence_context": evidence_context,
            "answer": "",
        }

    if not os.getenv("GROQ_API_KEY", "").strip():
        raise ValueError(
            "GROQ_API_KEY est manquante. Ajoute-la dans .venv/.env, .env ou l'environnement."
        )

    output = crew.kickoff()
    return {
        "query": query,
        "model": normalize_crewai_model(model),
        "dry_run": False,
        "crew_ready": True,
        "agents": [agent.role for agent in crew.agents],
        "tasks": len(crew.tasks),
        "retrieved_results": results,
        "evidence_context": evidence_context,
        "answer": str(output),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pipeline agentique CrewAI pour incidents Finance.")
    parser.add_argument("query", help="Question utilisateur")
    parser.add_argument("--top-k", type=int, default=5, help="Nombre d'incidents a retourner")
    parser.add_argument("--knowledge-top-k", type=int, default=3, help="Nombre d'articles lies par incident")
    parser.add_argument("--caption", default="", help="Filtre partiel sur le nom du batch job")
    parser.add_argument("--model", default=DEFAULT_CREW_MODEL, help="Modele CrewAI/Groq")
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--max-tokens", type=int, default=1400)
    parser.add_argument("--dry-run", action="store_true", help="Construit le crew sans appeler Groq")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", action="store_true", help="Sortie JSON complete")
    for column in FILTER_COLUMNS:
        parser.add_argument(f"--{column}", default="", help=f"Filtre exact sur {column}")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    filters = {column: getattr(args, column) for column in FILTER_COLUMNS if getattr(args, column)}
    try:
        result = run_incident_agent_pipeline(
            args.query,
            top_k=args.top_k,
            knowledge_top_k=args.knowledge_top_k,
            caption=args.caption,
            filters=filters,
            model=args.model,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            verbose=args.verbose,
            dry_run=args.dry_run,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.dry_run:
        print("CrewAI dry-run OK.")
        print(f"Agents: {', '.join(result['agents'])}")
        print(f"Incidents retrouves: {len(result['retrieved_results'])}")
    else:
        print(result["answer"])


if __name__ == "__main__":
    main()
