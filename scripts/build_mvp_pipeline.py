from __future__ import annotations

import csv
import json
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional


BASE_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = BASE_DIR / "data_csv"
RAW_DIR = BASE_DIR / "data" / "raw"
NORMALIZED_DIR = BASE_DIR / "data" / "normalized"
CURATED_DIR = BASE_DIR / "data" / "curated"


SOURCE_FILES = {
    "batch_jobs": SOURCE_DIR / "data.csv",
    "batch_alerts": SOURCE_DIR / "dataalert.csv",
    "batch_history": SOURCE_DIR / "datahis.csv",
    "finance_articles": SOURCE_DIR / "dynamics365_finance_articles.csv",
    "finance_issues": SOURCE_DIR / "dynamics365_finance_issues_detaillees.csv",
}


def ensure_directories() -> None:
    for path in [
        RAW_DIR / "batch_jobs",
        RAW_DIR / "knowledge",
        NORMALIZED_DIR,
        CURATED_DIR,
    ]:
        path.mkdir(parents=True, exist_ok=True)


def copy_raw_sources() -> None:
    mapping = {
        SOURCE_FILES["batch_jobs"]: RAW_DIR / "batch_jobs" / "data.csv",
        SOURCE_FILES["batch_alerts"]: RAW_DIR / "batch_jobs" / "dataalert.csv",
        SOURCE_FILES["batch_history"]: RAW_DIR / "batch_jobs" / "datahis.csv",
        SOURCE_FILES["finance_articles"]: RAW_DIR / "knowledge" / "dynamics365_finance_articles.csv",
        SOURCE_FILES["finance_issues"]: RAW_DIR / "knowledge" / "dynamics365_finance_issues_detaillees.csv",
    }
    for src, dst in mapping.items():
        shutil.copy2(src, dst)


def clean_text(value: Optional[str]) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.upper() == "NULL":
        return ""
    return re.sub(r"\s+", " ", text)


def canonical_job_name(value: Optional[str]) -> str:
    text = clean_text(value)
    if not text:
        return ""
    if text.lower() == "nan":
        return ""
    text = re.sub(r"^@[^:]+:", "", text)
    text = re.sub(r"\.+$", "", text).strip()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_datetime(value: str) -> str:
    value = clean_text(value)
    if not value or value.startswith("1900-01-01"):
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).isoformat(sep=" ")
        except ValueError:
            continue
    return value


def safe_int(value: str) -> Optional[int]:
    value = clean_text(value)
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def batch_status_label(value: str) -> str:
    mapping = {
        "0": "hold",
        "1": "executing_or_waiting",
        "2": "canceling",
        "3": "error",
        "4": "ended",
        "8": "canceled",
    }
    return mapping.get(clean_text(value), "unknown")


def infer_process_from_caption(caption: str) -> str:
    text = clean_text(caption).lower()
    if "invoice" in text or "facture" in text or "vendor" in text:
        return "comptes_fournisseurs"
    if "workflow" in text:
        return "workflow"
    if "approval" in text or "approv" in text or "submit" in text:
        return "workflow"
    if "business event" in text or "dual write" in text or "dataverse" in text:
        return "integration_systeme"
    if "cleanup" in text or "clean up" in text:
        return "maintenance_systeme"
    if "analytics" in text or "telemetry" in text:
        return "monitoring_analytics"
    if "cash flow" in text or "disponibilit" in text:
        return "tresorerie"
    if "ledger" in text or "journal" in text or "subledger" in text:
        return "comptabilite"
    return "batch_processing"


def infer_incident_type(caption: str, status_label: str, alert_error: int, alert_canceled: int) -> str:
    text = clean_text(caption).lower()
    if "workflow" in text:
        if "submit" in text or "approval" in text or "approv" in text:
            return "workflow_submission_issue"
        return "workflow_related_job"
    if "invoice" in text or "vendor" in text or "facture" in text:
        if alert_error or status_label == "error":
            return "vendor_invoice_batch_failure"
        return "vendor_invoice_processing"
    if "retry" in text:
        return "retry_or_resubmission_issue"
    if "business event" in text or "dual write" in text or "dataverse" in text:
        if alert_error or status_label == "error":
            return "integration_batch_failure"
        return "integration_batch_processing"
    if "cleanup" in text or "clean up" in text:
        return "system_maintenance_job"
    if "telemetry" in text or "analytics" in text:
        return "monitoring_analytics_job"
    if alert_error:
        return "batch_job_error_alert"
    if alert_canceled or status_label == "canceled":
        return "batch_job_canceled"
    if status_label == "error":
        return "batch_job_failed"
    return "batch_job_event"


def infer_module(source_name: str, process: str, caption: str, category: str = "") -> str:
    cat = clean_text(category).lower()
    cap = clean_text(caption).lower()
    if "comptes fournisseurs" in cat or "vendor" in cap or "invoice" in cap or "facture" in cap:
        return "finance_ap"
    if "taxe" in cat:
        return "finance_tax"
    if "comptabil" in cat:
        return "finance_gl"
    if "reporting" in cat or "analytics" in cat:
        return "finance_reporting"
    if process == "workflow":
        return "workflow"
    if process == "tresorerie":
        return "finance_cash"
    if process == "comptabilite":
        return "finance_gl"
    return "batch_framework" if source_name.startswith("batch") else "finance_knowledge"


def severity_to_criticality(severity: str, incident_type: str, status_normalized: str) -> str:
    sev = clean_text(severity).lower()
    if sev in {"erreur", "error"}:
        return "elevee"
    if sev in {"avertissement", "warning"}:
        return "moyenne"
    if incident_type in {"batch_job_failed", "batch_job_error_alert"}:
        return "elevee"
    if status_normalized in {"error", "canceled"}:
        return "moyenne"
    return "faible"


def build_text(parts: Iterable[str]) -> str:
    return " | ".join([clean_text(part) for part in parts if clean_text(part)])


@dataclass
class KnowledgeEntry:
    knowledge_id: str
    source_name: str
    category: str
    title: str
    code_erreur: str
    severity: str
    symptoms: str
    cause: str
    resolution: str
    url: str
    search_blob: str


def write_csv(path: Path, rows: Iterable[Dict[str, object]], fieldnames: List[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def normalize_batch_jobs() -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    seen_ids = set()
    with SOURCE_FILES["batch_jobs"].open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            record_id = clean_text(raw.get("RECID"))
            if not record_id or record_id in seen_ids:
                continue
            seen_ids.add(record_id)
            status_label = batch_status_label(raw.get("STATUS", ""))
            caption = canonical_job_name(raw.get("CAPTION"))
            process = infer_process_from_caption(caption)
            row = {
                "record_id": record_id,
                "source_name": "batch_jobs",
                "caption": caption,
                "company": clean_text(raw.get("COMPANY")),
                "datapartition": clean_text(raw.get("DATAPARTITION")),
                "created_by": clean_text(raw.get("CREATEDBY")),
                "executing_by": clean_text(raw.get("EXECUTINGBY")),
                "status_code": clean_text(raw.get("STATUS")),
                "status_normalized": status_label,
                "start_datetime": normalize_datetime(raw.get("STARTDATETIME", "")),
                "end_datetime": normalize_datetime(raw.get("ENDDATETIME", "")),
                "created_datetime": normalize_datetime(raw.get("CREATEDDATETIME", "")),
                "monitoring_category": clean_text(raw.get("MONITORINGCATEGORY")),
                "batch_group": clean_text(raw.get("BATCHGROUP")),
                "critical_flag": clean_text(raw.get("CRITICAL")),
                "processus": process,
                "module": infer_module("batch_jobs", process, caption),
                "description": build_text(
                    [
                        caption,
                        clean_text(raw.get("MONITORINGCATEGORY")),
                        clean_text(raw.get("BATCHGROUP")),
                    ]
                ),
            }
            rows.append(row)
    write_csv(
        NORMALIZED_DIR / "batch_jobs_normalized.csv",
        rows,
        list(rows[0].keys()) if rows else [],
    )
    return rows


def normalize_batch_alerts() -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    with SOURCE_FILES["batch_alerts"].open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            row = {
                "record_id": clean_text(raw.get("RECID")),
                "batch_job_id": clean_text(raw.get("BATCHJOBID")),
                "user_id": clean_text(raw.get("USERID")),
                "alert_on_canceled": safe_int(raw.get("BATCHJOBCANCELED", "")) or 0,
                "alert_on_ended": safe_int(raw.get("BATCHJOBENDED", "")) or 0,
                "alert_on_error": safe_int(raw.get("BATCHJOBERROR", "")) or 0,
                "email_flag": safe_int(raw.get("EMAIL", "")) or 0,
                "popup_flag": safe_int(raw.get("POPUP", "")) or 0,
                "created_by": clean_text(raw.get("CREATEDBY")),
            }
            rows.append(row)
    write_csv(
        NORMALIZED_DIR / "batch_alerts_normalized.csv",
        rows,
        list(rows[0].keys()) if rows else [],
    )
    return rows


def normalize_batch_history() -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    with SOURCE_FILES["batch_history"].open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            caption = canonical_job_name(raw.get("CAPTION"))
            process = infer_process_from_caption(caption)
            row = {
                "record_id": clean_text(raw.get("RECID")),
                "batch_history_id": clean_text(raw.get("BATCHJOBHISTORYID")),
                "batch_job_id": clean_text(raw.get("BATCHJOBID")),
                "batch_id": clean_text(raw.get("BATCHID")),
                "caption": caption,
                "company": clean_text(raw.get("COMPANY")),
                "executed_by": clean_text(raw.get("EXECUTEDBY")),
                "server_id": clean_text(raw.get("SERVERID")),
                "status_code": clean_text(raw.get("STATUS")),
                "status_normalized": batch_status_label(raw.get("STATUS", "")),
                "retry_count": safe_int(raw.get("RETRYCOUNT", "")) or 0,
                "retries_on_failure": safe_int(raw.get("RETRIESONFAILURE", "")) or 0,
                "start_datetime": normalize_datetime(raw.get("STARTDATETIME", "")),
                "end_datetime": normalize_datetime(raw.get("ENDDATETIME", "")),
                "created_datetime": normalize_datetime(raw.get("CREATEDDATETIME", "")),
                "info": clean_text(raw.get("INFO")),
                "parameters": clean_text(raw.get("PARAMETERS")),
                "exception_code": clean_text(raw.get("EXCEPTIONCODE")),
                "processus": process,
                "module": infer_module("batch_history", process, caption),
                "description": build_text([caption, raw.get("INFO"), raw.get("PARAMETERS")]),
            }
            rows.append(row)
    write_csv(
        NORMALIZED_DIR / "batch_history_normalized.csv",
        rows,
        list(rows[0].keys()) if rows else [],
    )
    return rows


def normalize_knowledge() -> List[KnowledgeEntry]:
    entries: List[KnowledgeEntry] = []

    with SOURCE_FILES["finance_articles"].open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            title = clean_text(raw.get("Titre de l’article"))
            category = clean_text(raw.get("Catégorie"))
            code = clean_text(raw.get("Code erreur"))
            symptoms = clean_text(raw.get("Symptômes / contexte"))
            cause = clean_text(raw.get("Cause / déclencheur"))
            resolution = clean_text(raw.get("Résolution / détails"))
            entries.append(
                KnowledgeEntry(
                    knowledge_id=f"article_{clean_text(raw.get('ID'))}",
                    source_name="knowledge_article",
                    category=category,
                    title=title,
                    code_erreur=code,
                    severity=clean_text(raw.get("Sévérité")),
                    symptoms=symptoms,
                    cause=cause,
                    resolution=resolution,
                    url=clean_text(raw.get("URL source")),
                    search_blob=build_text([category, title, code, symptoms, cause, resolution]),
                )
            )

    with SOURCE_FILES["finance_issues"].open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            title = clean_text(raw.get("Problème / sous-problème"))
            category = clean_text(raw.get("Catégorie"))
            code = clean_text(raw.get("Code erreur"))
            symptoms = clean_text(raw.get("Symptômes"))
            cause = clean_text(raw.get("Cause / déclencheur"))
            resolution = clean_text(raw.get("Résolution / action"))
            entries.append(
                KnowledgeEntry(
                    knowledge_id=f"issue_{clean_text(raw.get('ID'))}",
                    source_name="knowledge_issue",
                    category=category,
                    title=title,
                    code_erreur=code,
                    severity=clean_text(raw.get("Sévérité")),
                    symptoms=symptoms,
                    cause=cause,
                    resolution=resolution,
                    url=clean_text(raw.get("URL source")),
                    search_blob=build_text(
                        [
                            category,
                            clean_text(raw.get("Article parent")),
                            title,
                            code,
                            symptoms,
                            cause,
                            resolution,
                        ]
                    ),
                )
            )

    rows = [
        {
            "knowledge_id": entry.knowledge_id,
            "source_name": entry.source_name,
            "category": entry.category,
            "title": entry.title,
            "code_erreur": entry.code_erreur,
            "severity": entry.severity,
            "symptoms": entry.symptoms,
            "cause": entry.cause,
            "resolution": entry.resolution,
            "url": entry.url,
            "search_blob": entry.search_blob,
        }
        for entry in entries
    ]

    write_csv(
        NORMALIZED_DIR / "finance_knowledge_normalized.csv",
        rows,
        list(rows[0].keys()) if rows else [],
    )
    return entries


def build_alert_index(alert_rows: List[Dict[str, object]]) -> Dict[str, Dict[str, int]]:
    index: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in alert_rows:
        batch_id = str(row["batch_job_id"])
        index[batch_id]["alert_count"] += 1
        index[batch_id]["alert_on_error"] += int(row["alert_on_error"])
        index[batch_id]["alert_on_canceled"] += int(row["alert_on_canceled"])
        index[batch_id]["alert_on_ended"] += int(row["alert_on_ended"])
        index[batch_id]["popup_count"] += int(row["popup_flag"])
        index[batch_id]["email_count"] += int(row["email_flag"])
    return index


def build_history_index(history_rows: List[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    index: Dict[str, Dict[str, object]] = {}
    grouped: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    for row in history_rows:
        grouped[str(row["batch_job_id"])].append(row)

    for batch_id, rows in grouped.items():
        status_counts = Counter(row["status_normalized"] for row in rows)
        latest = max(rows, key=lambda row: row["end_datetime"] or row["start_datetime"] or "")
        index[batch_id] = {
            "history_count": len(rows),
            "history_status_counts": json.dumps(status_counts, ensure_ascii=True, sort_keys=True),
            "last_history_status": latest["status_normalized"],
            "last_history_execution": latest["end_datetime"] or latest["start_datetime"],
            "max_retry_count": max(int(row["retry_count"]) for row in rows),
            "max_retries_allowed": max(int(row["retries_on_failure"]) for row in rows),
        }
    return index


def build_knowledge_indexes(knowledge_entries: List[KnowledgeEntry]) -> Dict[str, List[KnowledgeEntry]]:
    indexes: Dict[str, List[KnowledgeEntry]] = {
        "ap": [],
        "workflow": [],
        "analytics": [],
        "tax": [],
        "gl": [],
    }
    for entry in knowledge_entries:
        blob = entry.search_blob.lower()
        category = entry.category.lower()
        if "comptes fournisseurs" in category or any(word in blob for word in ["invoice", "vendor", "facture"]):
            indexes["ap"].append(entry)
        if "workflow" in blob:
            indexes["workflow"].append(entry)
        if "analytics" in blob or "reporting" in blob or "power bi" in blob:
            indexes["analytics"].append(entry)
        if "taxe" in category or "tax" in blob:
            indexes["tax"].append(entry)
        if "comptabil" in category or "ledger" in blob or "budget" in blob:
            indexes["gl"].append(entry)
    return indexes


def match_knowledge(
    text: str,
    process: str,
    module: str,
    knowledge_index: Dict[str, List[KnowledgeEntry]],
) -> Dict[str, str]:
    blob = clean_text(text).lower()
    tokens = set(re.findall(r"[a-zA-Z0-9_]+", blob))

    candidates: List[KnowledgeEntry] = []
    if process == "comptes_fournisseurs" or module == "finance_ap":
        candidates = knowledge_index["ap"]
    elif process == "workflow" or "workflow" in blob:
        candidates = knowledge_index["workflow"]
    elif module == "finance_reporting" or "analytics" in blob or "power bi" in blob:
        candidates = knowledge_index["analytics"]
    elif module == "finance_tax":
        candidates = knowledge_index["tax"]
    elif module == "finance_gl":
        candidates = knowledge_index["gl"]

    if not candidates:
        return {
            "knowledge_match_id": "",
            "knowledge_title": "",
            "knowledge_category": "",
            "solution_existante": "",
            "knowledge_url": "",
        }

    best_score = 0
    best: Optional[KnowledgeEntry] = None
    for entry in candidates:
        score = 0
        entry_blob = entry.search_blob.lower()
        if entry.code_erreur and entry.code_erreur.lower() in blob:
            score += 5
        common_terms = tokens.intersection(set(re.findall(r"[a-zA-Z0-9_]+", entry_blob)))
        score += min(len(common_terms), 4)
        if score > best_score:
            best_score = score
            best = entry

    if not best:
        best = candidates[0]

    return {
        "knowledge_match_id": best.knowledge_id,
        "knowledge_title": best.title,
        "knowledge_category": best.category,
        "solution_existante": best.resolution,
        "knowledge_url": best.url,
    }


def build_unified_incidents(
    batch_rows: List[Dict[str, object]],
    alert_rows: List[Dict[str, object]],
    history_rows: List[Dict[str, object]],
    knowledge_entries: List[KnowledgeEntry],
) -> List[Dict[str, object]]:
    alert_index = build_alert_index(alert_rows)
    history_index = build_history_index(history_rows)
    knowledge_index = build_knowledge_indexes(knowledge_entries)
    knowledge_cache: Dict[str, Dict[str, str]] = {}
    incidents: List[Dict[str, object]] = []

    for row in batch_rows:
        record_id = str(row["record_id"])
        alerts = alert_index.get(record_id, {})
        history = history_index.get(record_id, {})
        alert_error = int(alerts.get("alert_on_error", 0))
        alert_canceled = int(alerts.get("alert_on_canceled", 0))
        incident_type = infer_incident_type(
            str(row["caption"]),
            str(row["status_normalized"]),
            alert_error,
            alert_canceled,
        )
        history_status = str(history.get("last_history_status", ""))
        consolidated_status = history_status or str(row["status_normalized"])
        text = build_text(
            [
                str(row["caption"]),
                str(row["description"]),
                str(history.get("history_status_counts", "")),
                f"alert_on_error={alert_error}",
                f"alert_on_canceled={alert_canceled}",
            ]
        )
        cache_key = f"{row['processus']}||{row['module']}||{row['caption']}"
        knowledge = knowledge_cache.get(cache_key)
        if knowledge is None:
            knowledge = match_knowledge(text, str(row["processus"]), str(row["module"]), knowledge_index)
            knowledge_cache[cache_key] = knowledge
        incidents.append(
            {
                "incident_id": f"INC-BATCH-{record_id}",
                "source_name": "batch_jobs",
                "source_record_id": record_id,
                "incident_date": str(history.get("last_history_execution") or row["end_datetime"] or row["start_datetime"]),
                "module": row["module"],
                "processus": row["processus"],
                "incident_type": incident_type,
                "message_erreur": row["caption"],
                "description": row["description"],
                "statut_source": row["status_code"],
                "statut_normalise": consolidated_status,
                "code_erreur": "",
                "alert_count": int(alerts.get("alert_count", 0)),
                "history_count": int(history.get("history_count", 0)),
                "cause_probable": "",
                "action_recommandee": "",
                "solution_existante": knowledge["solution_existante"],
                "niveau_criticite": severity_to_criticality("", incident_type, consolidated_status),
                "knowledge_match_id": knowledge["knowledge_match_id"],
                "knowledge_title": knowledge["knowledge_title"],
                "knowledge_category": knowledge["knowledge_category"],
                "knowledge_url": knowledge["knowledge_url"],
                "texte_consolide": text,
            }
        )

    for entry in knowledge_entries:
        incidents.append(
            {
                "incident_id": f"INC-KNOW-{entry.knowledge_id}",
                "source_name": entry.source_name,
                "source_record_id": entry.knowledge_id,
                "incident_date": "",
                "module": infer_module(entry.source_name, "", entry.title, entry.category),
                "processus": infer_process_from_caption(entry.title),
                "incident_type": "known_support_case",
                "message_erreur": entry.title,
                "description": entry.symptoms,
                "statut_source": "",
                "statut_normalise": "",
                "code_erreur": entry.code_erreur,
                "alert_count": 0,
                "history_count": 0,
                "cause_probable": entry.cause,
                "action_recommandee": entry.resolution,
                "solution_existante": entry.resolution,
                "niveau_criticite": severity_to_criticality(entry.severity, "known_support_case", ""),
                "knowledge_match_id": entry.knowledge_id,
                "knowledge_title": entry.title,
                "knowledge_category": entry.category,
                "knowledge_url": entry.url,
                "texte_consolide": entry.search_blob,
            }
        )

    fieldnames = list(incidents[0].keys()) if incidents else []
    write_csv(CURATED_DIR / "incidents_unifies.csv", incidents, fieldnames)
    return incidents


def enrich_incident_rules(incident: Dict[str, object]) -> Dict[str, object]:
    text = clean_text(str(incident["texte_consolide"])).lower()
    incident_type = clean_text(str(incident["incident_type"]))
    status = clean_text(str(incident["statut_normalise"]))
    history_count = int(incident.get("history_count", 0) or 0)
    alert_count = int(incident.get("alert_count", 0) or 0)

    cause = clean_text(str(incident.get("cause_probable", "")))
    action = clean_text(str(incident.get("action_recommandee", "")))

    if incident_type == "workflow_submission_issue" or ("workflow" in text and "not submitted" in text):
        cause = cause or "Probleme probable de soumission workflow ou de configuration d'approbation."
        action = action or "Verifier le workflow, l'etat de soumission et la presence des approbateurs."
    elif incident_type == "vendor_invoice_batch_failure":
        cause = cause or "Echec batch sur un flux de facture fournisseur ou d'automatisation AP."
        action = action or "Verifier le job history, les donnees facture et la page des factures non importees."
    elif incident_type == "integration_batch_failure":
        cause = cause or "Echec probable d'un flux d'integration, de synchronisation ou d'evenement metier."
        action = action or "Verifier les connecteurs, les dependances Dataverse/Dual-write et le dernier historique d'execution."
    elif incident_type == "retry_or_resubmission_issue":
        cause = cause or "Probleme probable de relance, de retry ou de reprise de traitement."
        action = action or "Verifier la politique de retry, l'historique des echecs et relancer le job apres correction."
    elif incident_type == "system_maintenance_job":
        cause = cause or "Job de maintenance systeme recurrent necessitant surtout un suivi operationnel."
        action = action or "Verifier la frequence d'execution et confirmer que le comportement est attendu."
    elif incident_type == "monitoring_analytics_job":
        cause = cause or "Job de monitoring, telemetry ou analytique potentiellement sensible aux dependances systeme."
        action = action or "Verifier les dependances de monitoring, l'etat des services et l'historique des executions."
    elif incident_type == "batch_job_error_alert":
        cause = cause or "Le job declenche des alertes d'erreur et signale une execution en echec ou instable."
        action = action or "Verifier l'historique du batch job, les messages associes et les dependances techniques."
    elif incident_type == "batch_job_failed":
        cause = cause or "Le job est marque en erreur dans le referentiel ou l'historique."
        action = action or "Analyser le job history, la derniere execution et les parametres du job."
    elif incident_type == "batch_job_canceled":
        cause = cause or "Le job a ete annule manuellement ou suite a un probleme de traitement."
        action = action or "Verifier qui a annule le job, l'horaire d'execution et relancer si necessaire."
    elif "invoice" in text or "facture" in text or "vendor" in text:
        cause = cause or "Incident probable sur le processus fournisseur ou l'import de facture."
        action = action or "Verifier les donnees fournisseur, le workflow et la file des factures non importees."
    elif history_count > 100 and status in {"ended", "executing_or_waiting"}:
        cause = cause or "Job recurrent systeme ou job planifie a forte frequence."
        action = action or "Verifier si la frequence d'execution est attendue et si le volume de traitements est normal."
    elif alert_count > 0 and not action:
        cause = cause or "Le job possede des alertes configurees, signe d'un suivi operationnel necessaire."
        action = "Verifier les utilisateurs abonnes aux alertes et les conditions de notification."

    criticality = clean_text(str(incident["niveau_criticite"]))
    if incident_type in {"batch_job_failed", "batch_job_error_alert", "vendor_invoice_batch_failure", "integration_batch_failure", "workflow_submission_issue"}:
        criticality = "elevee"
    elif "workflow" in text or alert_count > 0:
        criticality = "moyenne" if criticality == "faible" else criticality

    enriched = dict(incident)
    enriched["cause_probable"] = cause
    enriched["action_recommandee"] = action
    enriched["niveau_criticite"] = criticality
    return enriched


def build_enriched_incidents(incidents: List[Dict[str, object]]) -> List[Dict[str, object]]:
    enriched = [enrich_incident_rules(incident) for incident in incidents]
    write_csv(
        CURATED_DIR / "incidents_enriched.csv",
        enriched,
        list(enriched[0].keys()) if enriched else [],
    )
    return enriched


def build_summary(
    batch_rows: List[Dict[str, object]],
    alert_rows: List[Dict[str, object]],
    history_rows: List[Dict[str, object]],
    knowledge_entries: List[KnowledgeEntry],
    incidents: List[Dict[str, object]],
    enriched: List[Dict[str, object]],
) -> None:
    summary = {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "source_counts": {
            "batch_jobs": len(batch_rows),
            "batch_alerts": len(alert_rows),
            "batch_history": len(history_rows),
            "knowledge_entries": len(knowledge_entries),
        },
        "incident_counts": {
            "unified": len(incidents),
            "enriched": len(enriched),
        },
        "top_incident_types": Counter(item["incident_type"] for item in enriched).most_common(10),
        "top_criticality": Counter(item["niveau_criticite"] for item in enriched).most_common(),
        "top_processus": Counter(item["processus"] for item in enriched).most_common(10),
    }
    with (CURATED_DIR / "pipeline_summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, ensure_ascii=False)


def main() -> None:
    ensure_directories()
    copy_raw_sources()
    batch_rows = normalize_batch_jobs()
    alert_rows = normalize_batch_alerts()
    history_rows = normalize_batch_history()
    knowledge_entries = normalize_knowledge()
    incidents = build_unified_incidents(batch_rows, alert_rows, history_rows, knowledge_entries)
    enriched = build_enriched_incidents(incidents)
    build_summary(batch_rows, alert_rows, history_rows, knowledge_entries, incidents, enriched)
    print("Pipeline MVP terminee.")
    print(f"Incidents unifies: {len(incidents)}")
    print(f"Incidents enrichis: {len(enriched)}")
    print(f"Sorties: {CURATED_DIR}")


if __name__ == "__main__":
    main()
