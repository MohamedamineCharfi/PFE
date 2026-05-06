from __future__ import annotations

from typing import Any


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _get_fiche(result: dict[str, Any]) -> dict[str, Any]:
    return _as_dict(result.get("fiche_interpretation_incident", {}))


def build_incident_context(results: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for idx, result in enumerate(results, start=1):
        fiche = _get_fiche(result)
        similar = _as_dict(fiche.get("cas_similaires_retrouves", {}))
        lines.append(f"Incident {idx}")
        lines.append(f"- incident_id: {similar.get('incident_id', '')}")
        lines.append(f"- source_record_id: {similar.get('source_record_id', '')}")
        lines.append(f"- incident_type: {fiche.get('type_incident', '')}")
        lines.append(f"- niveau_criticite: {fiche.get('criticite', '')}")
        lines.append(f"- module: {fiche.get('module', '')}")
        lines.append(f"- processus: {fiche.get('processus', '')}")
        lines.append(f"- message_erreur: {fiche.get('incident_detecte', '')}")
        lines.append(f"- cause_probable: {fiche.get('cause_probable', '')}")
        lines.append(f"- action_recommandee: {fiche.get('action_recommandee', '')}")
        lines.append(f"- solution_existante: {fiche.get('solution_existante', '')}")
        lines.append(f"- alert_count: {similar.get('alert_count', 0)}")
        lines.append(f"- history_count: {similar.get('history_count', 0)}")
        lines.append(f"- score: {fiche.get('score_recherche', '')}")
        lines.append("")
    return "\n".join(lines).strip()


def build_knowledge_context(results: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    article_index = 1
    seen: set[tuple[str, str]] = set()
    for result in results:
        fiche = _get_fiche(result)
        articles = fiche.get("articles_de_connaissance_associes", [])
        if not isinstance(articles, list):
            continue
        for article in articles:
            item = _as_dict(article)
            key = (
                str(item.get("title", "")).strip().lower(),
                str(item.get("url", "")).strip().lower(),
            )
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"Article {article_index}")
            lines.append(f"- titre: {item.get('title', '')}")
            lines.append(f"- categorie: {item.get('category', '')}")
            lines.append(f"- code_erreur: {item.get('code_erreur', '')}")
            lines.append(f"- symptome: {item.get('symptome', '')}")
            lines.append(f"- cause: {item.get('cause', '')}")
            lines.append(f"- resolution: {item.get('resolution', '')}")
            lines.append(f"- url: {item.get('url', '')}")
            lines.append(f"- score: {item.get('score', '')}")
            lines.append("")
            article_index += 1
    if not lines:
        return "Aucun article de connaissance lie n'a ete retrouve."
    return "\n".join(lines).strip()


def build_prompt(user_question: str, results: list[dict[str, Any]]) -> str:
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


def build_agent_context(user_question: str, results: list[dict[str, Any]]) -> str:
    return f"""Question utilisateur:
{user_question}

Incidents retrouves par le pipeline local:
{build_incident_context(results)}

Articles de connaissance lies:
{build_knowledge_context(results)}
"""
