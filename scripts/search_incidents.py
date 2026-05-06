from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


BASE_DIR = Path(__file__).resolve().parents[1]
CURATED_DIR = BASE_DIR / "data" / "curated"
INCIDENTS_PATH = CURATED_DIR / "incidents_enriched.csv"


FILTER_COLUMNS = [
    "statut_normalise",
    "incident_type",
    "niveau_criticite",
    "module",
    "processus",
    "code_erreur",
]


QUERY_SYNONYMS = {
    "critical": "elevee urgent severe erreur failed",
    "incidents": "incident anomalie erreur batch",
    "invoice": "invoice vendor facture fournisseurs ap import",
    "vendor": "vendor fournisseur comptes fournisseurs invoice",
    "workflow": "workflow approval approbation submitted submission",
    "retry": "retry relance reprise echec failure failed",
    "automation": "automation automatisation batch traitement",
    "error": "error erreur failed failure alert",
    "failed": "failed failure erreur error batch",
}


@lru_cache(maxsize=1)
def load_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(INCIDENTS_PATH, low_memory=False).fillna("")
    incidents = df[df["source_name"] == "batch_jobs"].copy()
    knowledge = df[df["source_name"].isin(["knowledge_article", "knowledge_issue"])].copy()
    for column in ["alert_count", "history_count"]:
        incidents[column] = pd.to_numeric(incidents[column], errors="coerce").fillna(0).astype(int)
    return incidents, knowledge


def build_search_text(df: pd.DataFrame) -> pd.Series:
    return (
        df["message_erreur"].astype(str)
        + " | "
        + df["description"].astype(str)
        + " | "
        + df["cause_probable"].astype(str)
        + " | "
        + df["action_recommandee"].astype(str)
        + " | "
        + df["solution_existante"].astype(str)
        + " | "
        + df["texte_consolide"].astype(str)
        + " | "
        + df["knowledge_title"].astype(str)
        + " | "
        + df["knowledge_category"].astype(str)
    )


def apply_filters(df: pd.DataFrame, args: argparse.Namespace) -> pd.DataFrame:
    filtered = df.copy()
    for column in FILTER_COLUMNS:
        value = getattr(args, column)
        if value:
            filtered = filtered[filtered[column].astype(str).str.lower() == value.lower()]
    if args.caption:
        filtered = filtered[
            filtered["message_erreur"].astype(str).str.contains(args.caption, case=False, na=False)
        ]
    return filtered


def apply_implicit_filters(df: pd.DataFrame, query: str, args: argparse.Namespace) -> pd.DataFrame:
    filtered = df.copy()
    q = query.lower()
    if "critical" in q and not args.niveau_criticite:
        filtered = filtered[filtered["niveau_criticite"].astype(str).str.lower() == "elevee"]
    if "workflow" in q and not args.processus and not args.module:
        workflow_filtered = filtered[
            (filtered["processus"].astype(str).str.lower() == "workflow")
            | (filtered["module"].astype(str).str.lower() == "workflow")
            | filtered["incident_type"].astype(str).str.contains("workflow", case=False, na=False)
            | filtered["message_erreur"].astype(str).str.contains("workflow|approval|submit", case=False, na=False)
        ]
        if not workflow_filtered.empty:
            filtered = workflow_filtered
    if any(word in q for word in ["invoice", "vendor", "facture"]) and not args.processus and not args.module:
        ap_filtered = filtered[
            (filtered["module"].astype(str).str.lower() == "finance_ap")
            | (filtered["processus"].astype(str).str.lower() == "comptes_fournisseurs")
        ]
        if not ap_filtered.empty:
            filtered = ap_filtered
    return filtered


def expand_query(query: str) -> str:
    terms = query.split()
    expansions = [query]
    for term in terms:
        normalized = term.lower()
        if normalized in QUERY_SYNONYMS:
            expansions.append(QUERY_SYNONYMS[normalized])
    return " ".join(expansions)


def rank_incidents(df: pd.DataFrame, query: str, top_k: int) -> pd.DataFrame:
    work = df.copy()
    work = work[
        work["message_erreur"].astype(str).str.strip().ne("")
        & work["message_erreur"].astype(str).str.lower().ne("nan")
    ].copy()
    corpus = build_search_text(work).tolist()
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1, lowercase=True)
    matrix = vectorizer.fit_transform(corpus)
    expanded_query = expand_query(query)
    query_vec = vectorizer.transform([expanded_query])
    scores = cosine_similarity(query_vec, matrix).flatten()
    work["search_score"] = scores
    work["criticality_bonus"] = work["niveau_criticite"].map({"elevee": 0.10, "moyenne": 0.05, "faible": 0.0}).fillna(0.0)
    work["signal_bonus"] = (
        work["alert_count"].clip(upper=3) * 0.02
        + work["history_count"].clip(upper=5) * 0.02
    )
    work["ranking_score"] = work["search_score"] + work["criticality_bonus"] + work["signal_bonus"]
    generic_query = all(term.lower() in {"critical", "incidents", "incident", "urgent"} for term in query.split())
    if not generic_query:
        work = work[work["search_score"] > 0].copy()
    work = work.sort_values(["ranking_score", "alert_count", "history_count"], ascending=[False, False, False])
    return work.head(top_k)


def dedupe_knowledge_results(results: list[dict[str, object]], top_k: int) -> list[dict[str, object]]:
    deduped: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for item in results:
        key = (str(item["title"]).strip().lower(), str(item["url"]).strip().lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= top_k:
            break
    return deduped


def retrieve_related_knowledge(knowledge_df: pd.DataFrame, incident_row: pd.Series, top_k: int) -> list[dict[str, object]]:
    if knowledge_df.empty:
        return []
    candidates = knowledge_df.copy()
    module = str(incident_row["module"]).lower()
    process = str(incident_row["processus"]).lower()
    text = (
        f"{incident_row['message_erreur']} | {incident_row['description']} | "
        f"{incident_row['cause_probable']} | {incident_row['action_recommandee']} | {incident_row['texte_consolide']}"
    ).lower()

    if module == "finance_ap" or process == "comptes_fournisseurs" or any(word in text for word in ["invoice", "vendor", "facture"]):
        filtered = candidates[
            candidates["knowledge_category"].astype(str).str.contains("Comptes fournisseurs", case=False, na=False)
            | candidates["message_erreur"].astype(str).str.contains("invoice|vendor|facture", case=False, na=False)
            | candidates["texte_consolide"].astype(str).str.contains("invoice|vendor|facture", case=False, na=False)
        ]
        if not filtered.empty:
            candidates = filtered
    elif module == "finance_reporting":
        filtered = candidates[
            candidates["knowledge_category"].astype(str).str.contains("Analytics|Reporting", case=False, na=False)
            | candidates["texte_consolide"].astype(str).str.contains("analytics|reporting|power bi", case=False, na=False)
        ]
        if not filtered.empty:
            candidates = filtered
    elif module == "finance_gl":
        filtered = candidates[
            candidates["knowledge_category"].astype(str).str.contains("Comptabilité|budget", case=False, na=False)
            | candidates["texte_consolide"].astype(str).str.contains("ledger|budget|journal|comptab", case=False, na=False)
        ]
        if not filtered.empty:
            candidates = filtered

    incident_text = (
        f"{incident_row['message_erreur']} | {incident_row['description']} | "
        f"{incident_row['cause_probable']} | {incident_row['action_recommandee']} | {incident_row['texte_consolide']}"
    )
    corpus = build_search_text(candidates).tolist()
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1, lowercase=True)
    matrix = vectorizer.fit_transform(corpus)
    query_vec = vectorizer.transform([incident_text])
    scores = cosine_similarity(query_vec, matrix).flatten()
    candidates = candidates.copy()
    candidates["knowledge_score"] = scores
    top = candidates.sort_values("knowledge_score", ascending=False).head(top_k)
    results: list[dict[str, object]] = []
    for _, row in top.iterrows():
        results.append(
            {
                "knowledge_id": row["source_record_id"],
                "title": row["message_erreur"],
                "category": row["knowledge_category"],
                "code_erreur": row["code_erreur"],
                "symptome": row["description"],
                "cause": row["cause_probable"],
                "resolution": row["action_recommandee"] or row["solution_existante"],
                "url": row["knowledge_url"],
                "score": round(float(row["knowledge_score"]), 4),
            }
        )
    return dedupe_knowledge_results(results, top_k)


def build_standard_result(incident_row: pd.Series, knowledge_results: list[dict[str, object]]) -> dict[str, object]:
    return {
        "fiche_interpretation_incident": {
            "incident_detecte": incident_row["message_erreur"],
            "statut": incident_row["statut_normalise"],
            "criticite": incident_row["niveau_criticite"],
            "type_incident": incident_row["incident_type"],
            "module": incident_row["module"],
            "processus": incident_row["processus"],
            "cause_probable": incident_row["cause_probable"],
            "action_recommandee": incident_row["action_recommandee"],
            "solution_existante": incident_row["solution_existante"],
            "texte_consolide": incident_row["texte_consolide"],
            "score_recherche": round(float(incident_row["ranking_score"]), 4),
            "cas_similaires_retrouves": {
                "incident_id": incident_row["incident_id"],
                "source_record_id": incident_row["source_record_id"],
                "alert_count": int(incident_row["alert_count"]),
                "history_count": int(incident_row["history_count"]),
            },
            "articles_de_connaissance_associes": knowledge_results,
        }
    }


def search_incidents(
    query: str,
    *,
    top_k: int = 5,
    knowledge_top_k: int = 3,
    caption: str = "",
    statut_normalise: str = "",
    incident_type: str = "",
    niveau_criticite: str = "",
    module: str = "",
    processus: str = "",
    code_erreur: str = "",
) -> list[dict[str, object]]:
    args = argparse.Namespace(
        query=query,
        top_k=top_k,
        knowledge_top_k=knowledge_top_k,
        caption=caption,
        statut_normalise=statut_normalise,
        incident_type=incident_type,
        niveau_criticite=niveau_criticite,
        module=module,
        processus=processus,
        code_erreur=code_erreur,
        json=False,
    )
    incidents, knowledge = load_data()
    filtered = apply_filters(incidents, args)
    filtered = apply_implicit_filters(filtered, args.query, args)
    if filtered.empty:
        raise ValueError("Aucun incident batch ne correspond aux filtres fournis.")

    ranked = rank_incidents(filtered, args.query, args.top_k)
    if ranked.empty:
        raise ValueError("Aucun resultat pertinent pour cette requete.")

    results = []
    for _, row in ranked.iterrows():
        related_knowledge = retrieve_related_knowledge(knowledge, row, args.knowledge_top_k)
        results.append(build_standard_result(row, related_knowledge))
    return results


def print_result(result: dict[str, object]) -> None:
    fiche = result["fiche_interpretation_incident"]
    print("Fiche d'interpretation d'incident")
    print(f"Incident detecte: {fiche['incident_detecte']}")
    print(f"Statut: {fiche['statut']}")
    print(f"Criticite: {fiche['criticite']}")
    print(f"Type incident: {fiche['type_incident']}")
    print(f"Module: {fiche['module']}")
    print(f"Processus: {fiche['processus']}")
    print(f"Cause probable: {fiche['cause_probable']}")
    print(f"Action recommandee: {fiche['action_recommandee']}")
    print(f"Solution existante: {fiche['solution_existante']}")
    print(f"Texte consolide: {fiche['texte_consolide']}")
    print(f"Score recherche: {fiche['score_recherche']}")
    print("Cas similaires retrouves:")
    print(json.dumps(fiche["cas_similaires_retrouves"], ensure_ascii=False, indent=2))
    print("Articles de connaissance associes:")
    print(json.dumps(fiche["articles_de_connaissance_associes"], ensure_ascii=False, indent=2))
    print("")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recherche hybride simple sur les incidents enrichis.")
    parser.add_argument("query", help="Requete textuelle. Exemple: 'batch failed invoice'")
    parser.add_argument("--top-k", type=int, default=5, help="Nombre d'incidents a retourner")
    parser.add_argument("--knowledge-top-k", type=int, default=3, help="Nombre de documents de connaissance associes")
    parser.add_argument("--caption", default="", help="Filtre partiel sur le nom du batch job")
    for column in FILTER_COLUMNS:
        parser.add_argument(f"--{column}", default="", help=f"Filtre exact sur {column}")
    parser.add_argument("--json", action="store_true", help="Sortie JSON")
    return parser.parse_args()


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
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for result in results:
            print_result(result)


if __name__ == "__main__":
    main()
