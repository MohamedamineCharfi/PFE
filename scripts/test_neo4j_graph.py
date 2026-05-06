#!/usr/bin/env python
"""Test Neo4j graph connectivity and query results."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from neo4j import GraphDatabase

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".venv" / ".env")
load_dotenv(BASE_DIR / ".env")

NEO4J_URI = os.getenv("NEO4J_URI", "")
NEO4J_USER = os.getenv("NEO4J_USER", "")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")

print("=" * 70)
print("NEO4J GRAPH VERIFICATION")
print("=" * 70)

if not NEO4J_URI:
    print("\n[ERROR] NEO4J_URI not configured")
    print("        Set NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD in .env")
    sys.exit(1)

print(f"\n[INFO] Connecting to Neo4j at {NEO4J_URI}")

try:
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    
    with driver.session() as session:
        print("[OK] Neo4j connection successful\n")
        
        # Count nodes
        print("[1] NODE COUNTS:")
        queries = {
            "BatchJob": "MATCH (b:BatchJob) RETURN count(b) as cnt",
            "Module": "MATCH (m:Module) RETURN count(m) as cnt",
            "Process": "MATCH (p:Process) RETURN count(p) as cnt",
            "IncidentType": "MATCH (t:IncidentType) RETURN count(t) as cnt",
            "KnowledgeEntry": "MATCH (k:KnowledgeEntry) RETURN count(k) as cnt",
        }
        
        for label, query in queries.items():
            result = session.run(query)
            count = result.single()[0]
            print(f"  {label:20s} : {count:,} nodes")
        
        # Count relationships
        print("\n[2] RELATIONSHIP COUNTS:")
        rel_queries = {
            "BELONGS_TO_MODULE": "MATCH ()-[r:BELONGS_TO_MODULE]->() RETURN count(r) as cnt",
            "PART_OF_PROCESS": "MATCH ()-[r:PART_OF_PROCESS]->() RETURN count(r) as cnt",
            "HAS_INCIDENT_TYPE": "MATCH ()-[r:HAS_INCIDENT_TYPE]->() RETURN count(r) as cnt",
            "RELATED_TO": "MATCH ()-[r:RELATED_TO]->() RETURN count(r) as cnt",
        }
        
        for rel_type, query in rel_queries.items():
            result = session.run(query)
            count = result.single()[0]
            print(f"  {rel_type:20s} : {count:,} relationships")
        
        # Accounting issue analysis
        print("\n[3] ACCOUNTING ISSUE ANALYSIS:")
        accounting = session.run(
            "MATCH (b:BatchJob) WHERE b.accounting_issue = true RETURN count(b) as cnt"
        ).single()[0]
        total = session.run("MATCH (b:BatchJob) RETURN count(b) as cnt").single()[0]
        print(f"  Accounting-related jobs : {accounting:,} / {total:,} ({accounting/total*100:.1f}%)")
        
        # Top modules
        print("\n[4] TOP 5 MODULES BY JOB COUNT:")
        results = session.run(
            "MATCH (b:BatchJob)-[:BELONGS_TO_MODULE]->(m:Module) "
            "RETURN m.name, count(b) as job_count ORDER BY job_count DESC LIMIT 5"
        ).data()
        for i, record in enumerate(results, 1):
            print(f"  {i}. {record['m.name']:30s} : {record['job_count']:,} jobs")
        
        # Top processes
        print("\n[5] TOP 5 PROCESSES BY JOB COUNT:")
        results = session.run(
            "MATCH (b:BatchJob)-[:PART_OF_PROCESS]->(p:Process) "
            "RETURN p.name, count(b) as job_count ORDER BY job_count DESC LIMIT 5"
        ).data()
        for i, record in enumerate(results, 1):
            print(f"  {i}. {record['p.name']:30s} : {record['job_count']:,} jobs")
        
        # Knowledge linkage
        print("\n[6] KNOWLEDGE LINKAGE:")
        linked = session.run(
            "MATCH (b:BatchJob)-[:RELATED_TO]->(k:KnowledgeEntry) "
            "RETURN count(DISTINCT b) as linked_jobs"
        ).single()[0]
        print(f"  Batch jobs with knowledge links : {linked:,} / {total:,} ({linked/total*100:.1f}%)")
        
        # Sample incident
        print("\n[7] SAMPLE BATCH JOB WITH RELATIONSHIPS:")
        result = session.run(
            "MATCH (b:BatchJob) WHERE b.accounting_issue = true "
            "RETURN b.incident_id, b.caption, b.criticality, b.accounting_issue_reason LIMIT 1"
        ).single()
        if result:
            print(f"  Incident ID: {result[0]}")
            print(f"  Caption: {result[1][:60]}")
            print(f"  Criticality: {result[2]}")
            print(f"  Reason: {result[3][:80]}")
        
        print("\n" + "=" * 70)
        print("VERIFICATION COMPLETE - Graph database populated successfully")
        print("=" * 70)
    
    driver.close()

except Exception as e:
    print(f"\n[ERROR] {e}")
    sys.exit(1)
