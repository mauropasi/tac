"""Tableau Public Downloader.

Implements the exact download protocol discovered in Will Sutton's tableau-public-mcp:
1. Queries: https://public.tableau.com/profile/api/single_workbook/{workbook_name}
2. Verifies: allowDataAccess == True
3. Downloads: https://public.tableau.com/workbooks/{workbook_name}.twb
4. Automatically checks zip headers and saves to catalog/tableau_public/workbooks/
5. Automatically registers and inspects the file using manage_tableau_public.py
"""

import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error
from typing import Dict, Any, Optional

from manage_tableau_public import register_download, inspect_download


USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def parse_workbook_name(url_or_name: str) -> str:
    """Extract workbook repository name from a Tableau Public URL or slug."""
    url_or_name = url_or_name.strip()
    if "/" not in url_or_name:
        return url_or_name
    
    # URL patterns:
    # https://public.tableau.com/app/profile/username/viz/WorkbookName/ViewName
    # https://public.tableau.com/views/WorkbookName/ViewName
    match = re.search(r"/viz/([^/?#]+)", url_or_name)
    if match:
        return match.group(1)

    match = re.search(r"/views/([^/?#]+)", url_or_name)
    if match:
        return match.group(1)

    match = re.search(r"/workbooks/([^/?#]+)", url_or_name)
    if match:
        name = match.group(1)
        return name[:-4] if name.endswith((".twb", ".twbx")) else name

    # Fallback to last path segment
    parts = [p for p in url_or_name.split("/") if p]
    return parts[-1]


def fetch_workbook_metadata(workbook_name: str) -> Dict[str, Any]:
    api_url = f"https://public.tableau.com/profile/api/single_workbook/{workbook_name}"
    req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            return json.loads(data.decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ValueError(f"Workbook '{workbook_name}' not found on Tableau Public (404).")
        raise


def download_workbook(url_or_name: str, output_dir: str = "catalog/tableau_public/workbooks") -> Optional[str]:
    wb_name = parse_workbook_name(url_or_name)
    print(f"\n[Tableau Public Downloader] Resolving workbook: '{wb_name}'")

    os.makedirs(output_dir, exist_ok=True)

    # Step 1: Check metadata
    print(f"  ➜ Checking permissions via Tableau Public API...")
    try:
        meta = fetch_workbook_metadata(wb_name)
    except Exception as e:
        print(f"❌ Failed to fetch metadata: {e}", file=sys.stderr)
        return None

    title = meta.get("title", wb_name)
    author = meta.get("authorDisplayName") or meta.get("authorName") or "Unknown"
    allow_data = meta.get("allowDataAccess", False)

    print(f"  ✓ Found: \"{title}\" by {author}")
    print(f"  ✓ allowDataAccess: {allow_data}")

    if not allow_data:
        print(f"❌ Cannot download: The author has disabled data access/downloads for this workbook.")
        return None

    # Step 2: Download the workbook file
    download_url = f"https://public.tableau.com/workbooks/{wb_name}.twb"
    print(f"  ➜ Downloading from: {download_url} ...")

    req = urllib.request.Request(download_url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            content = resp.read()
    except Exception as e:
        print(f"❌ Download request failed: {e}", file=sys.stderr)
        return None

    # Step 3: Determine file type (.twbx or .twb) from magic bytes
    is_zip = content.startswith(b"PK\x03\x04")
    ext = ".twbx" if is_zip else ".twb"
    out_filename = f"{wb_name}{ext}"
    out_filepath = os.path.join(output_dir, out_filename)

    with open(out_filepath, "wb") as f:
        f.write(content)

    print(f"  ✓ Downloaded successfully: {out_filepath} ({len(content) / 1024:.1f} KB)")

    # Step 4: Register and inspect
    public_url = f"https://public.tableau.com/app/profile/view/viz/{wb_name}"
    entry = register_download(out_filepath, url=public_url, author=author, notes=f"Downloaded title: {title}")
    inspect_download(entry["id"])

    return out_filepath


def main():
    parser = argparse.ArgumentParser(description="Download workbooks from Tableau Public using the Sutton MCP protocol.")
    parser.add_argument("workbook", help="Workbook name or Tableau Public URL")
    parser.add_argument("--output-dir", default="catalog/tableau_public/workbooks", help="Output directory")

    args = parser.parse_args()
    res = download_workbook(args.workbook, args.output_dir)
    if not res:
        sys.exit(1)


if __name__ == "__main__":
    main()
