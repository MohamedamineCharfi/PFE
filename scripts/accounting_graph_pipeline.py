from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from sklearn.model_selection import train_test_split

try:
    from neo4j import GraphDatabase
except ModuleNotFoundError:  # pragma: no cover
    GraphDatabase = None

try:
    import build_mvp_pipeline
except ModuleNotFoundError:  # pragma: no cover
    from scripts import build_mvp_pipeline

BASE_DIR = Path(__file__).resolve().parents[1]
CURATED_DIR = BASE_DIR / "data" / "curated"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

ACCOUNTING_MODULES = {"finance_ap", "finance_gl"}
ACCOUNTING_KEYWORDS = [
    "invoice",
    "facture",
    "vendor",
    "fournisseur",
    "ledger",
    "comptabil",
    "taxe",
    "tax",
    "accounts payable",
    "accounts receivable",
    "accounting",
    "facturation",
]
ACCOUNTING_INCIDENT_TYPES = {
    "vendor_invoice_batch_failure",
    "integration_batch_failure",
    "workflow_submission_issue",
}


def ensure_directories() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


def load_enriched_incidents() -> pd.DataFrame:
    enriched_path = CURATED_DIR / "incidents_enriched.csv"
    if not enriched_path.exists():
        print("Incidents enrichis introuvables. Execution de build_mvp_pipeline...")
        build_mvp_pipeline.main()
    df = pd.read_csv(CURATED_DIR / "incidents_enriched.csv", low_memory=False)
    df = df.fillna("")
    return df


def normalize_text(value: Any) -> str:
    return str(value).strip().lower()


def row_mentions_accounting(row: pd.Series) -> bool:
    text = " ".join(
        [
            normalize_text(row.get("message_erreur", "")),
            normalize_text(row.get("description", "")),
            normalize_text(row.get("cause_probable", "")),
            normalize_text(row.get("action_recommandee", "")),
            normalize_text(row.get("knowledge_title", "")),
            normalize_text(row.get("knowledge_category", "")),
        ]
    )
    return any(keyword in text for keyword in ACCOUNTING_KEYWORDS)


def is_accounting_issue(row: pd.Series) -> bool:
    module = normalize_text(row.get("module", ""))
    incident_type = normalize_text(row.get("incident_type", ""))
    if module in ACCOUNTING_MODULES:
        return True
    if incident_type in ACCOUNTING_INCIDENT_TYPES:
        return True
    return row_mentions_accounting(row)


def derive_accounting_reason(row: pd.Series) -> str:
    reasons: list[str] = []
    module = normalize_text(row.get("module", ""))
    incident_type = normalize_text(row.get("incident_type", ""))
    if module in ACCOUNTING_MODULES:
        reasons.append(f"Module métier comptable détecté: {row['module']}")
    if incident_type in ACCOUNTING_INCIDENT_TYPES:
        reasons.append(f"Type d'incident lié à la comptabilité: {row['incident_type']}")
    if row_mentions_accounting(row):
        reasons.append("Texte du job ou du contenu de connaissance évoque un enjeu comptable")
    if not reasons:
        reasons.append("Aucune preuve comptable directe trouvée dans les métadonnées du job")
    return "; ".join(reasons)


def build_cleaned_dataset() -> pd.DataFrame:
    df = load_enriched_incidents()
    df["accounting_issue"] = df.apply(is_accounting_issue, axis=1)
    df["accounting_issue_reason"] = df.apply(derive_accounting_reason, axis=1)
    df["problem_text"] = (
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
        + df["knowledge_title"].astype(str)
        + " | "
        + df["knowledge_category"].astype(str)
    )
    keep = [
        "incident_id",
        "source_name",
        "source_record_id",
        "incident_date",
        "module",
        "processus",
        "incident_type",
        "message_erreur",
        "description",
        "statut_normalise",
        "niveau_criticite",
        "alert_count",
        "history_count",
        "cause_probable",
        "action_recommandee",
        "solution_existante",
        "knowledge_match_id",
        "knowledge_title",
        "knowledge_category",
        "knowledge_url",
        "texte_consolide",
        "accounting_issue",
        "accounting_issue_reason",
        "problem_text",
    ]
    cleaned = df.loc[:, [c for c in keep if c in df.columns]].copy()
    cleaned_path = PROCESSED_DIR / "incidents_cleaned.csv"
    cleaned.to_csv(cleaned_path, index=False, encoding="utf-8")
    print(f"Dataset nettoyé écrit dans: {cleaned_path}")
    return cleaned


def split_dataset(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df["accounting_issue"].nunique() > 1:
        stratify = df["accounting_issue"]
    else:
        stratify = None
    train, test = train_test_split(
        df,
        test_size=0.2,
        random_state=42,
        shuffle=True,
        stratify=stratify,
    )
    train_path = PROCESSED_DIR / "incidents_train.csv"
    test_path = PROCESSED_DIR / "incidents_test.csv"
    train.to_csv(train_path, index=False, encoding="utf-8")
    test.to_csv(test_path, index=False, encoding="utf-8")
    print(f"Train/test split écrits dans: {train_path} et {test_path}")
    return train, test


def load_neo4j_config() -> dict[str, str]:
    load_dotenv(BASE_DIR / ".venv" / ".env")
    load_dotenv(BASE_DIR / ".env")
    return {
        "uri": os.getenv("NEO4J_URI", ""),
        "user": os.getenv("NEO4J_USER", ""),
        "password": os.getenv("NEO4J_PASSWORD", ""),
    }


def create_neo4j_driver(config: dict[str, str]):
    if GraphDatabase is None:
        raise ValueError(
            "Package neo4j manquant. Installez-le avec `python -m pip install neo4j` ou `python -m pip install -r requirements.txt`."
        )
    if not config["uri"] or not config["user"] or not config["password"]:
        raise ValueError(
            "Variables NEO4J_URI, NEO4J_USER et NEO4J_PASSWORD requises pour écrire dans Neo4j."
        )
    return GraphDatabase.driver(config["uri"], auth=(config["user"], config["password"]))


def write_graph(df: pd.DataFrame, clear_graph: bool = False) -> None:
    config = load_neo4j_config()
    driver = create_neo4j_driver(config)
    with driver.session() as session:
        if clear_graph:
            session.run("MATCH (n) DETACH DELETE n")
            print("Graph Neo4j réinitialisé.")

        session.run(
            "CREATE CONSTRAINT IF NOT EXISTS FOR (b:BatchJob) REQUIRE b.incident_id IS UNIQUE"
        )
        session.run(
            "CREATE CONSTRAINT IF NOT EXISTS FOR (k:KnowledgeEntry) REQUIRE k.knowledge_id IS UNIQUE"
        )
        session.run(
            "CREATE CONSTRAINT IF NOT EXISTS FOR (m:Module) REQUIRE m.name IS UNIQUE"
        )
        session.run(
            "CREATE CONSTRAINT IF NOT EXISTS FOR (p:Process) REQUIRE p.name IS UNIQUE"
        )
        session.run(
            "CREATE CONSTRAINT IF NOT EXISTS FOR (t:IncidentType) REQUIRE t.name IS UNIQUE"
        )

        batch_rows = df[df["source_name"] == "batch_jobs"].to_dict(orient="records")
        knowledge_rows = df[df["source_name"].str.startswith("knowledge")].to_dict(orient="records")

        for row in knowledge_rows:
            knowledge_id = row.get("knowledge_match_id") or row.get("incident_id")
            session.run(
                "MERGE (k:KnowledgeEntry {knowledge_id:$knowledge_id})"
                " SET k.title=$title, k.category=$category, k.code_erreur=$code_erreur, k.severity=$severity, k.resolution=$resolution, k.url=$url",
                {
                    "knowledge_id": knowledge_id,
                    "title": row.get("message_erreur", ""),
                    "category": row.get("knowledge_category", ""),
                    "code_erreur": row.get("code_erreur", ""),
                    "severity": row.get("niveau_criticite", ""),
                    "resolution": row.get("solution_existante", ""),
                    "url": row.get("knowledge_url", ""),
                },
            )

        for row in batch_rows:
            session.run(
                '''MERGE (b:BatchJob {incident_id:$incident_id})
                   SET b.source_record_id=$source_record_id,
                       b.caption=$caption,
                       b.module=$module,
                       b.processus=$processus,
                       b.incident_type=$incident_type,
                       b.status=$statut_normalise,
                       b.criticality=$niveau_criticite,
                       b.alert_count=$alert_count,
                       b.history_count=$history_count,
                       b.cause_probable=$cause_probable,
                       b.action_recommandee=$action_recommandee,
                       b.solution_existante=$solution_existante,
                       b.accounting_issue=$accounting_issue,
                       b.accounting_issue_reason=$accounting_issue_reason,
                       b.knowledge_title=$knowledge_title,
                       b.knowledge_category=$knowledge_category,
                       b.knowledge_url=$knowledge_url''',
                {
                    "incident_id": row["incident_id"],
                    "source_record_id": row.get("source_record_id", ""),
                    "caption": row.get("message_erreur", ""),
                    "module": row.get("module", ""),
                    "processus": row.get("processus", ""),
                    "incident_type": row.get("incident_type", ""),
                    "statut_normalise": row.get("statut_normalise", ""),
                    "niveau_criticite": row.get("niveau_criticite", ""),
                    "alert_count": int(row.get("alert_count", 0) or 0),
                    "history_count": int(row.get("history_count", 0) or 0),
                    "cause_probable": row.get("cause_probable", ""),
                    "action_recommandee": row.get("action_recommandee", ""),
                    "solution_existante": row.get("solution_existante", ""),
                    "accounting_issue": bool(row.get("accounting_issue", False)),
                    "accounting_issue_reason": row.get("accounting_issue_reason", ""),
                    "knowledge_title": row.get("knowledge_title", ""),
                    "knowledge_category": row.get("knowledge_category", ""),
                    "knowledge_url": row.get("knowledge_url", ""),
                },
            )
            session.run(
                '''MATCH (b:BatchJob {incident_id:$incident_id})
                   MERGE (m:Module {name:$module})
                   MERGE (p:Process {name:$processus})
                   MERGE (t:IncidentType {name:$incident_type})
                   MERGE (b)-[:BELONGS_TO_MODULE]->(m)
                   MERGE (b)-[:PART_OF_PROCESS]->(p)
                   MERGE (b)-[:HAS_INCIDENT_TYPE]->(t)''',
                {
                    "incident_id": row["incident_id"],
                    "module": row.get("module", ""),
                    "processus": row.get("processus", ""),
                    "incident_type": row.get("incident_type", ""),
                },
            )
            knowledge_match_id = row.get("knowledge_match_id", "")
            if knowledge_match_id:
                session.run(
                    "MATCH (b:BatchJob {incident_id:$incident_id})"
                    " MATCH (k:KnowledgeEntry {knowledge_id:$knowledge_match_id})"
                    " MERGE (b)-[:RELATED_TO]->(k)",
                    {"incident_id": row["incident_id"], "knowledge_match_id": knowledge_match_id},
                )

        print("Graph Neo4j mis à jour avec les incidents batch et les relations de connaissance.")


def build_neo4j_import_files(df: pd.DataFrame) -> None:
    import_dir = PROCESSED_DIR / "neo4j_import"
    import_dir.mkdir(exist_ok=True)
    batch_df = df[df["source_name"] == "batch_jobs"].copy()
    knowledge_df = df[df["source_name"].str.startswith("knowledge")].copy()
    batch_df.to_csv(import_dir / "batch_jobs.csv", index=False, encoding="utf-8")
    knowledge_df.to_csv(import_dir / "knowledge_entries.csv", index=False, encoding="utf-8")
    relation_rows = []
    for _, row in batch_df.iterrows():
        if row.get("knowledge_match_id"):
            relation_rows.append(
                {
                    "incident_id": row["incident_id"],
                    "knowledge_id": row["knowledge_match_id"],
                }
            )
    pd.DataFrame(relation_rows).to_csv(import_dir / "batch_knowledge_relations.csv", index=False, encoding="utf-8")
    print(f"Fichiers CSV d'import Neo4j écrits dans: {import_dir}")
    print("Utilisez LOAD CSV dans Neo4j pour importer ces fichiers si le serveur n'est pas accessible.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pipeline de nettoyage, split train/test et génération Neo4j pour les incidents batch comptables.")
    parser.add_argument("--skip-build", action="store_true", help="Ne régénère pas les fichiers curated si ils existent déjà")
    parser.add_argument("--build-graph", action="store_true", help="Écrit les données dans Neo4j si la configuration est disponible")
    parser.add_argument("--clear-graph", action="store_true", help="Supprime tous les nœuds existants dans Neo4j avant l'import")
    parser.add_argument("--export-csv", action="store_true", help="Génère des fichiers CSV d'import Neo4j plutôt que de se connecter au serveur")
    return parser.parse_args()


def main(args: argparse.Namespace) -> None:
    ensure_directories()
    if not (CURATED_DIR / "incidents_enriched.csv").exists() and not args.skip_build:
        build_mvp_pipeline.main()

    cleaned = build_cleaned_dataset()
    split_dataset(cleaned)

    if args.build_graph:
        write_graph(cleaned, clear_graph=args.clear_graph)
    if args.export_csv or not args.build_graph:
        build_neo4j_import_files(cleaned)


if __name__ == "__main__":
    args = parse_args()
    main(args)
