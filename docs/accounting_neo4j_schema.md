# Accounting Graph Schema for Neo4j

This document defines the final Neo4j data model for the accounting graph you described.
It is split into three focused logical clusters so the relationships remain readable.

## Part 1 — General Ledger Core

```mermaid
erDiagram
    LedgerJournalTrans ||--o{ GeneralJournalEntry : POSTS_TO
    GeneralJournalEntry ||--o{ GeneralJournalAccountEntry : HAS_ACCOUNT_ENTRY
    GeneralJournalAccountEntry }|..|{ MainAccount : MAPS_TO
    MainAccount }|..|{ LedgerChartOfAccounts : BELONGS_TO
    GeneralJournalEntry }|..|{ FiscalCalendarPeriod : PERIOD
    LedgerChartOfAccounts }|..|{ LedgerParameters : GOVERNED_BY
```

Nodes:

- `LedgerJournalTrans`
- `GeneralJournalEntry`
- `GeneralJournalAccountEntry`
- `MainAccount`
- `LedgerChartOfAccounts`
- `FiscalCalendarPeriod`
- `LedgerParameters`

Key relationships:

- `LedgerJournalTrans` posts to one or more `GeneralJournalEntry`
- each `GeneralJournalEntry` contains many `GeneralJournalAccountEntry`
- account entry points to a `MainAccount`
- main account belongs to a `LedgerChartOfAccounts`
- journal entry links to a `FiscalCalendarPeriod`
- chart of accounts is governed by `LedgerParameters`

## Part 2 — Accounts Payable and Receivable Flows

```mermaid
erDiagram
    VendTable ||--o{ PurchTable : ISSUES
    PurchTable ||--o{ VendInvoiceJour : GENERATES
    VendInvoiceJour ||--o{ VendTrans : CONTAINS

    CustTable ||--o{ SalesTable : SELLS_TO
    SalesTable ||--o{ CustInvoiceJour : GENERATES
    CustInvoiceJour ||--o{ CustTrans : CONTAINS

    VendTrans ||--o{ LedgerJournalTrans : POSTS_TO
    CustTrans ||--o{ LedgerJournalTrans : POSTS_TO
```

Nodes:

- `VendTable`
- `PurchTable`
- `VendInvoiceJour`
- `VendTrans`
- `CustTable`
- `SalesTable`
- `CustInvoiceJour`
- `CustTrans`

Key relationships:

- vendors issue purchase orders, which generate vendor invoices
- vendor invoices contain vendor transactions
- customers place sales orders, which generate customer invoices
- customer invoices contain customer transactions
- AP and AR transactions post back into the general ledger via `LedgerJournalTrans`

## Part 3 — Payments, Settlement and Aging

```mermaid
erDiagram
    PaymentJournal ||--o{ Settlement : CONTROLS
    Settlement ||--o{ AgingBucket : ASSIGNED_TO
    VendTrans ||--o{ Settlement : SETTLED_BY
    CustTrans ||--o{ Settlement : SETTLED_BY
    PaymentJournal ||--o{ VendTable : PAYS
    PaymentJournal ||--o{ CustTable : RECEIVES_FROM
```

Nodes:

- `PaymentJournal`
- `Settlement`
- `AgingBucket`

Key relationships:

- payment journals control settlement transactions
- settlements are classified into aging buckets
- vendor and customer transactions are settled through settlement records
- payment journals are linked to vendors and customers as the execution source

## Implementation Notes

- Use `scripts/neo4j_accounting_graph.py` to create node constraints and import accounting CSV data into Neo4j.
- Place CSV files under `data/neo4j/accounting/` with file names matching the node labels, e.g. `ledgerjournaltrans.csv`, `vendtable.csv`, `custinvoicejour.csv`, etc.
- Run `python scripts/neo4j_accounting_graph.py --generate-templates` to create starter CSV templates.
- After populating the templates, run `python scripts/neo4j_accounting_graph.py --build-graph` to ingest the graph.

## Notes on Current Repository Data

The current repository includes batch incident data and knowledge articles, but it does not yet contain the actual GL/AP/AR transaction tables required to populate this accounting graph.
The new loader script is designed to work with accounting source files when you add them.
