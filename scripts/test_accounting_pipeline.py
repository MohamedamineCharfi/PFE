#!/usr/bin/env python
"""Test script for accounting graph pipeline."""
from __future__ import annotations

import sys
from pathlib import Path

try:
    import accounting_graph_pipeline as pipeline
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).parent))
    import accounting_graph_pipeline as pipeline


def test_data_cleaning() -> None:
    print("=" * 60)
    print("TEST 1: Data Cleaning")
    print("=" * 60)
    
    try:
        cleaned = pipeline.build_cleaned_dataset()
        print(f"✓ Cleaned dataset created: {len(cleaned)} rows")
        print(f"  - Accounting issues: {cleaned['accounting_issue'].sum()}")
        print(f"  - Non-accounting: {(~cleaned['accounting_issue']).sum()}")
        print(f"  - Ratio: {cleaned['accounting_issue'].sum() / len(cleaned) * 100:.1f}%")
    except Exception as e:
        print(f"✗ Error cleaning data: {e}")
        raise


def test_train_test_split() -> None:
    print("\n" + "=" * 60)
    print("TEST 2: Train/Test Split")
    print("=" * 60)
    
    try:
        cleaned = pipeline.load_enriched_incidents()
        cleaned["accounting_issue"] = cleaned.apply(pipeline.is_accounting_issue, axis=1)
        train, test = pipeline.split_dataset(cleaned)
        
        print(f"✓ Train dataset: {len(train)} rows")
        print(f"  - Accounting issues: {train['accounting_issue'].sum()}")
        print(f"✓ Test dataset: {len(test)} rows")
        print(f"  - Accounting issues: {test['accounting_issue'].sum()}")
        print(f"  - Split ratio: {len(train) / len(cleaned) * 100:.1f}% / {len(test) / len(cleaned) * 100:.1f}%")
    except Exception as e:
        print(f"✗ Error in train/test split: {e}")
        raise


def test_neo4j_connection() -> None:
    print("\n" + "=" * 60)
    print("TEST 3: Neo4j Connection")
    print("=" * 60)
    
    try:
        config = pipeline.load_neo4j_config()
        if not config["uri"]:
            print("⚠ Neo4j URI not configured. Skipping connection test.")
            return
        
        driver = pipeline.create_neo4j_driver(config)
        with driver.session() as session:
            result = session.run("RETURN 1")
            row = result.single()
            if row:
                print("✓ Neo4j connection successful")
                
                # Check node counts
                batch_count = session.run("MATCH (b:BatchJob) RETURN count(b) as cnt").single()[0]
                module_count = session.run("MATCH (m:Module) RETURN count(m) as cnt").single()[0]
                process_count = session.run("MATCH (p:Process) RETURN count(p) as cnt").single()[0]
                incident_type_count = session.run("MATCH (t:IncidentType) RETURN count(t) as cnt").single()[0]
                knowledge_count = session.run("MATCH (k:KnowledgeEntry) RETURN count(k) as cnt").single()[0]
                
                print(f"  - BatchJob nodes: {batch_count}")
                print(f"  - Module nodes: {module_count}")
                print(f"  - Process nodes: {process_count}")
                print(f"  - IncidentType nodes: {incident_type_count}")
                print(f"  - KnowledgeEntry nodes: {knowledge_count}")
                
                if batch_count > 0:
                    print("✓ Graph contains data")
        driver.close()
    except ValueError as e:
        print(f"⚠ Neo4j not available: {e}")
    except Exception as e:
        print(f"✗ Error connecting to Neo4j: {e}")
        raise


def test_graph_queries() -> None:
    print("\n" + "=" * 60)
    print("TEST 4: Sample Graph Queries")
    print("=" * 60)
    
    try:
        config = pipeline.load_neo4j_config()
        if not config["uri"]:
            print("⚠ Neo4j URI not configured. Skipping query tests.")
            return
        
        driver = pipeline.create_neo4j_driver(config)
        with driver.session() as session:
            # Query 1: Accounting-related batch jobs
            accounting_jobs = session.run(
                "MATCH (b:BatchJob) WHERE b.accounting_issue = true RETURN count(b) as cnt"
            ).single()[0]
            print(f"✓ Accounting-related batch jobs: {accounting_jobs}")
            
            # Query 2: Most common modules
            modules = session.run(
                "MATCH (b:BatchJob)-[:BELONGS_TO_MODULE]->(m:Module) "
                "RETURN m.name, count(b) as job_count ORDER BY job_count DESC LIMIT 5"
            ).data()
            print(f"✓ Top 5 modules by batch jobs:")
            for record in modules:
                print(f"  - {record['m.name']}: {record['job_count']} jobs")
            
            # Query 3: Batch jobs linked to knowledge
            linked = session.run(
                "MATCH (b:BatchJob)-[:RELATED_TO]->(k:KnowledgeEntry) "
                "RETURN count(DISTINCT b) as linked_jobs"
            ).single()[0]
            total = session.run(
                "MATCH (b:BatchJob) RETURN count(b) as cnt"
            ).single()[0]
            print(f"✓ Batch jobs with knowledge links: {linked}/{total} ({linked/total*100:.1f}%)")
            
            # Query 4: Critical incidents
            critical = session.run(
                "MATCH (b:BatchJob) WHERE b.criticality = 'elevee' RETURN count(b) as cnt"
            ).single()[0]
            print(f"✓ Critical incidents: {critical}")
            
        driver.close()
    except ValueError:
        print("⚠ Neo4j not available. Skipping query tests.")
    except Exception as e:
        print(f"✗ Error running graph queries: {e}")
        raise


def main() -> None:
    print("\n" + "=" * 60)
    print("ACCOUNTING GRAPH PIPELINE TEST SUITE")
    print("=" * 60 + "\n")
    
    test_data_cleaning()
    test_train_test_split()
    test_neo4j_connection()
    test_graph_queries()
    
    print("\n" + "=" * 60)
    print("ALL TESTS COMPLETED")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
