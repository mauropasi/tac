# External Reference Repositories

This directory contains external, third-party repositories cloned strictly for **architectural and schema reference**.

---

## Guidelines
1. **Reference Only**: Code in this directory is never executed as part of `tableau_unpacker` and is never imported into `src/`.
2. **Git Ignored**: All cloned subdirectories are ignored by `.gitignore` so they are not committed to our repository.
3. **Workspace Access**: Because this folder is inside our workspace (`tableau_unpacker/external/`), the assistant has full read access to inspect source code, schemas, and API definitions without sandbox permission prompts.

---

## Useful Reference Repositories to Clone Here

You can clone any relevant community or official projects into this folder from your terminal:

```bash
# 1. Tableau Public MCP Server (by Will Sutton) - Tableau Public API and download mechanics
git clone https://github.com/wjsutton/tableau-public-mcp.git external/tableau-public-mcp

# 2. Official Tableau Document Schemas - XSD schemas for .twb files
git clone https://github.com/tableau/tableau-document-schemas.git external/tableau-document-schemas

# 3. cwtwb (by Cooper Wenhua) - Programmable Tableau workbook generation
git clone https://github.com/imgwho/cwtwb.git external/cwtwb

# 4. Tableau Document API Python (official)
git clone https://github.com/tableau/document-api-python.git external/document-api-python
```
