# Recherche MVP

## Exploration de la table enrichie

Commande:

```powershell
python scripts\analyze_incidents.py
```

Sorties generees:
- `data/analysis/incident_analysis_summary.json`
- `data/analysis/incident_analysis_report.md`
- `data/analysis/top_jobs.csv`
- `data/analysis/top_incidents.csv`

## Recherche hybride simple

Exemples:

```powershell
python scripts\search_incidents.py "batch failed invoice"
python scripts\search_incidents.py "vendor invoice" --niveau_criticite elevee --top-k 3
python scripts\search_incidents.py "retry failure" --incident_type batch_job_error_alert --json
python scripts\search_incidents.py "automation error" --caption automation --top-k 5
python scripts\search_incidents.py "critical incidents" --niveau_criticite elevee --top-k 5
```

## Generation Groq au-dessus de la recherche

Variables d'environnement:

```powershell
$env:GROQ_API_KEY="your_api_key"
```

Exemples:

```powershell
python scripts\generate_incident_answer.py "Why did the batch job fail?"
python scripts\generate_incident_answer.py "Why is vendor invoice automation blocked?" --top-k 3 --knowledge-top-k 2
python scripts\generate_incident_answer.py "Why is vendor invoice automation blocked?" --niveau_criticite elevee --json
```

Le prompt envoye au modele contient:
- la question utilisateur
- les incidents retrouves avec `incident_id`, `incident_type`, `niveau_criticite`, `processus`, `message_erreur`, `cause_probable`, `action_recommandee`, `solution_existante`, `score`
- les articles de connaissance lies avec `titre`, `categorie`, `symptome`, `cause`, `resolution`
- des instructions strictes pour repondre uniquement a partir du contexte fourni, ne pas inventer, signaler l'information manquante et produire une reponse structuree

## Structure standard de sortie

Chaque resultat renvoie:
- incident detecte
- statut
- criticite
- type incident
- module
- processus
- cause probable
- action recommandee
- solution existante
- texte consolide
- cas similaires retrouves
- articles de connaissance associes

## Pipeline agentique CrewAI + Groq

Le pipeline agentique conserve Groq comme LLM et utilise CrewAI pour orchestrer trois agents:
- `Incident Evidence Curator`
- `Incident Analyst`
- `Support Advisor`

Validation sans appel reseau ni generation LLM:

```powershell
python scripts\incident_agents.py "Why is vendor invoice automation blocked?" --top-k 3 --knowledge-top-k 2 --dry-run
```

Execution reelle avec Groq:

```powershell
$env:GROQ_API_KEY="your_api_key"
python scripts\incident_agents.py "Why is vendor invoice automation blocked?" --top-k 3 --knowledge-top-k 2
```

Sortie JSON complete:

```powershell
python scripts\incident_agents.py "Why is vendor invoice automation blocked?" --top-k 3 --knowledge-top-k 2 --dry-run --json
```

## Runner complet bout-en-bout

Le runner complet enchaine:
1. construction du pipeline curated
2. generation des analyses
3. recherche d'incidents
4. construction CrewAI
5. appel Groq optionnel

Test rapide sans reconstruire les gros fichiers:

```powershell
python scripts\run_full_pipeline.py --skip-build --skip-analysis --query "vendor invoice" --top-k 2 --knowledge-top-k 1
```

Execution complete avec reconstruction:

```powershell
python scripts\run_full_pipeline.py --query "vendor invoice" --top-k 3 --knowledge-top-k 2
```

Execution complete avec appel Groq via CrewAI:

```powershell
python scripts\run_full_pipeline.py --query "vendor invoice" --top-k 3 --knowledge-top-k 2 --with-llm
```

Le rapport de run est ecrit dans:
- `data/analysis/full_pipeline_run.json`
