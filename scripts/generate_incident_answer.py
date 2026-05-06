from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

try:
    from search_incidents import FILTER_COLUMNS, search_incidents
except ModuleNotFoundError:
    from scripts.search_incidents import FILTER_COLUMNS, search_incidents


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "llama-3.3-70b-versatile"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generation de reponse a partir des incidents retrouves via Groq."
    )
    parser.add_argument("query", help="Question utilisateur")
    parser.add_argument("--top-k", type=int, default=5, help="Nombre d'incidents a retourner")
    parser.add_argument(
        "--knowledge-top-k",
        type=int,
        default=3,
        help="Nombre d'articles de connaissance associes par incident",
    )
    parser.add_argument("--caption", default="", help="Filtre partiel sur le nom du batch job")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Modele Groq a utiliser")
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.2,
        help="Temperature de generation. Gardee basse pour limiter l'invention.",
    )
    parser.add_argument("--json", action="store_true", help="Retourne les details en JSON")
    for column in FILTER_COLUMNS:
        parser.add_argument(f"--{column}", default="", help=f"Filtre exact sur {column}")
    return parser.parse_args()


def build_incident_context(results: list[dict[str, object]]) -> str:
    lines: list[str] = []
    for idx, result in enumerate(results, start=1):
        fiche = result["fiche_interpretation_incident"]
        similar = fiche["cas_similaires_retrouves"]
        lines.append(f"Incident {idx}")
        lines.append(f"- incident_id: {similar['incident_id']}")
        lines.append(f"- incident_type: {fiche['type_incident']}")
        lines.append(f"- niveau_criticite: {fiche['criticite']}")
        lines.append(f"- processus: {fiche['processus']}")
        lines.append(f"- message_erreur: {fiche['incident_detecte']}")
        lines.append(f"- cause_probable: {fiche['cause_probable']}")
        lines.append(f"- action_recommandee: {fiche['action_recommandee']}")
        lines.append(f"- solution_existante: {fiche['solution_existante']}")
        lines.append(f"- score: {fiche['score_recherche']}")
        lines.append("")
    return "\n".join(lines).strip()


def build_knowledge_context(results: list[dict[str, object]]) -> str:
    lines: list[str] = []
    article_index = 1
    for result in results:
        fiche = result["fiche_interpretation_incident"]
        articles = fiche["articles_de_connaissance_associes"]
        for article in articles:
            lines.append(f"Article {article_index}")
            lines.append(f"- titre: {article['title']}")
            lines.append(f"- categorie: {article['category']}")
            lines.append(f"- symptome: {article['symptome']}")
            lines.append(f"- cause: {article['cause']}")
            lines.append(f"- resolution: {article['resolution']}")
            lines.append("")
            article_index += 1
    if not lines:
        return "Aucun article de connaissance lie n'a ete retrouve."
    return "\n".join(lines).strip()


def build_prompt(user_question: str, results: list[dict[str, object]]) -> str:
    incidents_context = build_incident_context(results)
    knowledge_context = build_knowledge_context(results)
    return f"""You are an incident-analysis assistant.

Use only the context provided below.
Do not invent facts, causes, actions, or solutions.
If information is missing, say explicitly that it is not available in the provided context.
Do not use outside knowledge.
Produce a structured answer with these sections:
1. Short answer
2. Supporting incidents
3. Recommended actions
4. Knowledge articles
5. Missing information

User question:
{user_question}

Retrieved incidents:
{incidents_context}

Linked knowledge articles:
{knowledge_context}
"""


def generate_answer(prompt: str, model: str, temperature: float) -> str:
    load_dotenv(BASE_DIR / ".venv" / ".env")
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "GROQ_API_KEY est manquante. Ajoute-la dans l'environnement, dans .venv/.env ou dans .env."
        )

    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {
                "role": "system",
                "content": "Answer only from the provided incident and knowledge context.",
            },
            {"role": "user", "content": prompt},
        ],
    )
    return response.choices[0].message.content or ""


def main() -> None:
    args = parse_args()
    try:
        results = search_incidents(
            args.query,
            top_k=args.top_k,
            knowledge_top_k=args.knowledge_top_k,
            caption=args.caption,
            statut_normalise=args.statut_normalise,
            incident_type=args.incident_type,
            niveau_criticite=args.niveau_criticite,
            module=args.module,
            processus=args.processus,
            code_erreur=args.code_erreur,
        )
        prompt = build_prompt(args.query, results)
        answer = generate_answer(prompt, args.model, args.temperature)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if args.json:
        print(
            json.dumps(
                {
                    "query": args.query,
                    "model": args.model,
                    "prompt": prompt,
                    "retrieved_results": results,
                    "answer": answer,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(answer)


if __name__ == "__main__":
    main()
