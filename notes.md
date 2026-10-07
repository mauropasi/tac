# Tableau Unpacker & BI as Code: Project Notes

## Core Themes

### Tableau XML and Git Diff Issues
Tableau’s .twb XML format is inherently noisy for version control due to layout coordinate churn, volatile element IDs, and thumbnail blobs, making pull requests difficult to review.

### Deconstructing into Structured Specs
Breaking workbooks down into modular, human-readable YAML/JSON files (separating data sources, calculations, worksheets, and dashboard layouts) provides clear Git diffs and enables a cleaner source of truth.

### The "Tab-Pack" & Industry Landscape
While community tools and custom Python CLIs exist, there is no universal, out-of-the-box standard for complete two-way workbook round-tripping due to proprietary XML layout logic and fragile undocumented schemas.

### The Role of AI & Official Schemas
Recent releases of official Tableau XML schemas (XSDs), Model Context Protocol (MCP) integrations, and LLM skills make workbook generation and patching practical, but the underlying monolithic .twb storage format remains unchanged.

### Headless & Fully Automated Workflows
Removing manual authoring (clickops) eliminates the round-trip problem. A one-way declarative pipeline (YAML → Validated .twb → Tableau REST API) unlocks automated metric propagation (e.g., from dbt), multi-tenant dashboard sharding, and on-demand agentic generation.

## The Vision
The vision is to be able to unpack a workbook in a way that it is useful to create diffs in github and have the tableau workbook created as artifacts from the yaml files only, just like BI as Code does. The goal should be that it is deterministic enough that the workbook is the same in functionality regardless of the xml.
