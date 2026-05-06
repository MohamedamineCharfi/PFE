from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv

try:
    from neo4j import GraphDatabase
except ModuleNotFoundError:  # pragma: no cover
    GraphDatabase = None

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = BASE_DIR / "data" / "neo4j" / "accounting"

NODE_DEFINITIONS = {
    "LedgerJournalTrans": ["trans_id", "journal_batch_id", "description", "entry_date", "company", "amount", "currency", "status"],
    "GeneralJournalEntry": ["journal_entry_id", "journal_batch_id", "journal_name", "description", "period_id", "company", "source", "status"],
    "GeneralJournalAccountEntry": ["account_entry_id", "journal_entry_id", "account_number", "debit_credit", "amount", "currency", "contra_account", "memo"],
    "MainAccount": ["account_number", "name", "account_type", "posting_type", "currency", "is_active"],
    "LedgerChartOfAccounts": ["chart_id", "name", "description", "currency", "fiscal_calendar", "country_region"],
    "FiscalCalendarPeriod": ["period_id", "chart_id", "start_date", "end_date", "fiscal_year", "period_name", "status"],
    "LedgerParameters": ["parameter_id", "chart_id", "name", "value", "description"],
    "VendTable": ["vendor_id", "vendor_name", "vendor_group", "currency", "country", "status"],
    "PurchTable": ["purchase_order_id", "vendor_id", "order_date", "expected_delivery_date", "total_amount", "currency", "status"],
    "VendInvoiceJour": ["invoice_id", "purchase_order_id", "vendor_id", "invoice_date", "due_date", "amount", "currency", "status"],
    "VendTrans": ["vend_trans_id", "invoice_id", "vendor_id", "trans_date", "amount", "currency", "ledger_trans_id", "payment_journal_id", "settlement_id", "description"],
    "CustTable": ["customer_id", "customer_name", "customer_group", "currency", "country", "status"],
    "SalesTable": ["sales_order_id", "customer_id", "order_date", "total_amount", "currency", "status"],
    "CustInvoiceJour": ["invoice_id", "sales_order_id", "customer_id", "invoice_date", "due_date", "amount", "currency", "status"],
    "CustTrans": ["cust_trans_id", "invoice_id", "customer_id", "trans_date", "amount", "currency", "ledger_trans_id", "payment_journal_id", "settlement_id", "description"],
    "PaymentJournal": ["payment_journal_id", "journal_name", "payment_date", "total_amount", "currency", "status"],
    "Settlement": ["settlement_id", "settlement_date", "amount", "currency", "status", "aging_bucket_id"],
    "AgingBucket": ["aging_bucket_id", "name", "lower_bound_days", "upper_bound_days", "description"],
}

LABEL_KEYS = {
    "LedgerJournalTrans": "trans_id",
    "GeneralJournalEntry": "journal_entry_id",
    "GeneralJournalAccountEntry": "account_entry_id",
    "MainAccount": "account_number",
    "LedgerChartOfAccounts": "chart_id",
    "FiscalCalendarPeriod": "period_id",
    "LedgerParameters": "parameter_id",
    "VendTable": "vendor_id",
    "PurchTable": "purchase_order_id",
    "VendInvoiceJour": "invoice_id",
    "VendTrans": "vend_trans_id",
    "CustTable": "customer_id",
    "SalesTable": "sales_order_id",
    "CustInvoiceJour": "invoice_id",
    "CustTrans": "cust_trans_id",
    "PaymentJournal": "payment_journal_id",
    "Settlement": "settlement_id",
    "AgingBucket": "aging_bucket_id",
}

RELATIONSHIP_DEFINITIONS = [
    ("LedgerJournalTrans", "GeneralJournalEntry", "POSTS_TO", "journal_batch_id", "journal_batch_id"),
    ("GeneralJournalEntry", "GeneralJournalAccountEntry", "HAS_ACCOUNT_ENTRY", "journal_entry_id", "journal_entry_id"),
    ("GeneralJournalAccountEntry", "MainAccount", "MAPS_TO", "account_number", "account_number"),
    ("MainAccount", "LedgerChartOfAccounts", "BELONGS_TO", "chart_id", "chart_id"),
    ("GeneralJournalEntry", "FiscalCalendarPeriod", "PERIOD", "period_id", "period_id"),
    ("LedgerChartOfAccounts", "LedgerParameters", "GOVERNED_BY", "chart_id", "chart_id"),
    ("VendTable", "PurchTable", "ISSUES", "vendor_id", "vendor_id"),
    ("PurchTable", "VendInvoiceJour", "GENERATES", "purchase_order_id", "purchase_order_id"),
    ("VendInvoiceJour", "VendTrans", "CONTAINS", "invoice_id", "invoice_id"),
    ("CustTable", "SalesTable", "SELLS_TO", "customer_id", "customer_id"),
    ("SalesTable", "CustInvoiceJour", "GENERATES", "sales_order_id", "sales_order_id"),
    ("CustInvoiceJour", "CustTrans", "CONTAINS", "invoice_id", "invoice_id"),
    ("VendTrans", "LedgerJournalTrans", "POSTS_TO", "ledger_trans_id", "trans_id"),
    ("CustTrans", "LedgerJournalTrans", "POSTS_TO", "ledger_trans_id", "trans_id"),
    ("PaymentJournal", "Settlement", "CONTROLS", "payment_journal_id", "payment_journal_id"),
    ("Settlement", "AgingBucket", "ASSIGNED_TO", "aging_bucket_id", "aging_bucket_id"),
    ("VendTrans", "Settlement", "SETTLED_BY", "settlement_id", "settlement_id"),
    ("CustTrans", "Settlement", "SETTLED_BY", "settlement_id", "settlement_id"),
    ("PaymentJournal", "VendTable", "PAYS", "vendor_id", "vendor_id"),
    ("PaymentJournal", "CustTable", "RECEIVES_FROM", "customer_id", "customer_id"),
]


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


def ensure_data_directory(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)


def create_constraints(session) -> None:
    for label, key in LABEL_KEYS.items():
        session.run(
            f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
        )


def normalize_record(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if v is not None and str(v).strip() != ""}


def load_nodes(session, data_dir: Path) -> None:
    for label, columns in NODE_DEFINITIONS.items():
        file_path = data_dir / f"{label.lower()}.csv"
        if not file_path.exists():
            continue
        df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
        for row in df.to_dict(orient="records"):
            record = normalize_record(row)
            if not record:
                continue
            identity_key = LABEL_KEYS[label]
            identity_value = record.get(identity_key)
            if not identity_value:
                continue
            props = {k: v for k, v in record.items() if k != identity_key}
            session.run(
                f"MERGE (n:{label} {{{identity_key}: $identity}}) SET n += $props",
                {
                    "identity": identity_value,
                    "props": props,
                },
            )


def load_relationships(session, data_dir: Path) -> None:
    for start_label, end_label, rel_type, start_key, end_key in RELATIONSHIP_DEFINITIONS:
        start_path = data_dir / f"{start_label.lower()}.csv"
        if not start_path.exists():
            continue
        df = pd.read_csv(start_path, dtype=str, keep_default_na=False)
        for row in df.to_dict(orient="records"):
            start_value = row.get(start_key)
            end_value = row.get(end_key)
            if not start_value or not end_value:
                continue
            session.run(
                f"MATCH (a:{start_label} {{{start_key}: $start_value}})"
                f" MATCH (b:{end_label} {{{end_key}: $end_value}})"
                f" MERGE (a)-[r:{rel_type}]->(b)",
                {"start_value": start_value, "end_value": end_value},
            )


def clear_graph(session) -> None:
    session.run("MATCH (n) DETACH DELETE n")


def generate_templates(data_dir: Path) -> None:
    ensure_data_directory(data_dir)
    for label, columns in NODE_DEFINITIONS.items():
        file_path = data_dir / f"{label.lower()}.csv"
        if file_path.exists():
            continue
        with file_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
    print(f"Templates générés dans: {data_dir}")
    print("Remplissez ces fichiers CSV avec vos données comptables puis exécutez le script avec --build-graph.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Neo4j Accounting Graph Loader")
    parser.add_argument("--build-graph", action="store_true", help="Importe les données CSV dans Neo4j.")
    parser.add_argument("--clear-graph", action="store_true", help="Supprime tous les nœuds existants avant l'import.")
    parser.add_argument("--schema-only", action="store_true", help="Crée uniquement les contraintes et la structure sans charger de données.")
    parser.add_argument("--generate-templates", action="store_true", help="Génère des fichiers CSV de modèle pour chaque nœud attendu.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Dossier source des CSV d'import.")
    return parser.parse_args()


def main(args: argparse.Namespace) -> None:
    load_dotenv(BASE_DIR / ".venv" / ".env")
    load_dotenv(BASE_DIR / ".env")
    ensure_data_directory(args.data_dir)

    if args.generate_templates and not (args.schema_only or args.build_graph):
        generate_templates(args.data_dir)
        return

    config = load_neo4j_config()
    driver = create_neo4j_driver(config)

    with driver.session() as session:
        if args.clear_graph:
            clear_graph(session)
            print("Graph Neo4j réinitialisé.")

        create_constraints(session)
        print("Contraintes de noeud Neo4j créées.")

        if args.generate_templates:
            generate_templates(args.data_dir)

        if args.schema_only:
            print("Mode schema-only : arrêt après création des contraintes.")
            return

        if args.build_graph:
            load_nodes(session, args.data_dir)
            load_relationships(session, args.data_dir)
            print("Données comptables importées dans Neo4j.")
        else:
            print("Aucune action d'import demandée. Utilisez --build-graph pour charger les données CSV.")

    driver.close()


if __name__ == "__main__":
    main(parse_args())
