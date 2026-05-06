# MVP Support Finance Incident Intelligence

## 1. Perimetre exact du MVP

### Objectif du prototype
Construire un prototype capable de consolider des incidents issus des batch jobs Dynamics 365 Finance et des articles de resolution associes afin de:
- identifier rapidement les incidents de support les plus frequents
- proposer une cause probable
- recommander une action corrective simple
- preparer une base exploitable pour recherche, dashboarding et futur RAG

### Perimetre fonctionnel retenu pour le MVP
Le MVP couvre prioritairement:
- erreurs et anomalies liees aux batch jobs Dynamics 365 Finance
- incidents systemes recurrents ou echoues
- cas de support Finance documentes dans les articles CSV fournis
- recommandations basees sur des regles metier simples

Le MVP ne couvre pas encore:
- tickets support reellement historises
- logs applicatifs libres non structures
- incidents workflow detailles provenant d'une source dediee
- classification par LLM ou recherche semantique avancee

### Reponses aux 4 questions de cadrage

#### Quels types d'incidents vais-je traiter dans le MVP ?
- batch job failed
- batch job canceled
- batch job stuck ou en execution anormale
- incidents recurrents system jobs
- incidents fonctionnels Finance connus via base d'articles
- problemes d'import et d'automatisation de factures fournisseur documentes

#### Quelles sources de donnees vais-je utiliser au debut ?
- `data_csv/data.csv` : referentiel principal des batch jobs
- `data_csv/dataalert.csv` : alertes et preferences par batch job
- `data_csv/datahis.csv` : historique d'execution des batch jobs
- `data_csv/dynamics365_finance_articles.csv` : articles de resolution
- `data_csv/dynamics365_finance_issues_detaillees.csv` : problemes detailes et actions associees

#### Quel sera le resultat attendu du systeme ?
- une table unifiee d'incidents
- une version normalisee des sources
- des incidents enrichis avec categorie, criticite, cause probable et action recommandee
- un texte consolide exploitable pour recherche et futur assistant

#### Quels cas de demonstration je veux montrer a la fin ?
- "Pourquoi le batch job a echoue ?"
- "Quels jobs sont les plus frequemment en erreur ou alertes ?"
- "Quel historique existe pour ce batch job ?"
- "Quelle action corrective recommander si le job ne relance pas ?"
- "Quels articles Finance ressemblent a cet incident ?"
- "Quels incidents concernent les factures fournisseurs ?"

## 2. Cas d'usage concrets

1. Pourquoi ma facture fournisseur n'entre pas dans le workflow ?
2. Pourquoi le batch job a echoue ?
3. Pourquoi un job systeme s'execute tres souvent ?
4. Quel job a genere le plus d'alertes utilisateur ?
5. Quelle action corrective recommander pour un batch sans retry ?
6. Quels incidents connus sont documentes pour les comptes fournisseurs ?
7. Quel article de resolution est lie a une erreur Finance donnee ?
8. Quels incidents sont critiques ou a prioriser ?

## 3. Cartographie des sources reelles disponibles

| Source | Format | Disponible ? | Champs utiles | Volume approx. | Qualite |
|---|---|---|---|---:|---|
| `data.csv` | CSV | Oui | `RECID`, `CAPTION`, `COMPANY`, `STATUS`, `STARTDATETIME`, `ENDDATETIME`, `CREATEDBY` | 757328 lignes | moyenne a bonne |
| `dataalert.csv` | CSV | Oui | `BATCHJOBID`, `BATCHJOBERROR`, `BATCHJOBCANCELED`, `BATCHJOBENDED`, `USERID` | 928247 lignes | moyenne |
| `datahis.csv` | CSV | Oui | `BATCHJOBID`, `CAPTION`, `STATUS`, `EXECUTEDBY`, `RETRYCOUNT`, `RETRIESONFAILURE`, `STARTDATETIME`, `ENDDATETIME` | 104038 lignes | bonne |
| `dynamics365_finance_articles.csv` | CSV | Oui | `Categorie`, `Titre de l'article`, `Code erreur`, `Severite`, `Symptomes / contexte`, `Cause / declencheur`, `Resolution / details`, `URL source` | 36 lignes | bonne |
| `dynamics365_finance_issues_detaillees.csv` | CSV | Oui | `Categorie`, `Article parent`, `Probleme / sous-probleme`, `Code erreur`, `Severite`, `Symptomes`, `Cause / declencheur`, `Resolution / action`, `URL source` | 60 lignes | bonne |

### Observations de disponibilite
- les donnees vraiment exploitables aujourd'hui sont surtout les batch jobs et la base de connaissances Finance
- les tickets support, logs libres, erreurs workflow dediees et exports Excel ne sont pas presents dans le repo
- `dataalert.csv` contient plus de batch IDs que `data.csv`, ce qui suggere un historique plus large que le snapshot courant des jobs

### Frequence de mise a jour constatee
- fichiers volumineux modifies le `2026-04-21`
- fichiers de connaissances modifies le `2026-04-13`
- aucune automatisation de refresh n'est encore presente dans le repo

## 4. Modele metier minimal

### Objets minimum
- Incident
- Source
- Processus
- Erreur
- Cause probable
- Action corrective
- Solution connue

### Schema metier minimal de l'incident

| Champ | Description |
|---|---|
| `incident_id` | identifiant unique du prototype |
| `source_name` | source principale de l'incident |
| `source_record_id` | identifiant source |
| `incident_date` | date ou horodatage principal |
| `module` | domaine fonctionnel ou technique |
| `processus` | processus metier ou systeme |
| `incident_type` | type normalise d'incident |
| `message_erreur` | message source ou libelle principal |
| `description` | contexte libre consolide |
| `statut_source` | statut d'origine |
| `statut_normalise` | statut harmonise |
| `cause_probable` | hypothese issue des regles ou de la connaissance |
| `action_recommandee` | action proposee |
| `solution_existante` | resolution documentee si disponible |
| `niveau_criticite` | faible, moyenne, elevee |
| `code_erreur` | code erreur si disponible |
| `texte_consolide` | texte de recherche pour retrieval |

### Relation metier minimale
- un incident peut provenir d'une source technique (`batch_job`, `batch_history`, `batch_alert`) ou documentaire (`knowledge_article`, `knowledge_issue`)
- un incident peut etre relie a zero ou plusieurs alertes
- un incident peut etre rapproche d'une solution connue par regles simples sur categorie, mots-cles ou code erreur

## 5. Livrables attendus dans ce repo

- [docs/mvp_scope.md](/c:/Users/21652/Desktop/pipeline/docs/mvp_scope.md)
- [scripts/build_mvp_pipeline.py](/c:/Users/21652/Desktop/pipeline/scripts/build_mvp_pipeline.py)
- `data/raw/*` : copies de travail des sources
- `data/normalized/*` : tables nettoyees
- `data/curated/incidents_unifies.csv`
- `data/curated/incidents_enriched.csv`

