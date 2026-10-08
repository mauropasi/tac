"""Batch Downloader for Curated Candidate Workbooks.

Reads catalog/tableau_public/candidate_catalog_top28.json, downloads each workbook,
registers it with SHA256 deduplication, and runs automatic feature inspection.
"""

import json
import os
import sys
import time
from typing import Dict, Any

from download_tableau_public import download_workbook
from manage_tableau_public import load_registry


def batch_download(catalog_file: str = "catalog/tableau_public/candidate_catalog_top28.json"):
    if not os.path.exists(catalog_file):
        print(f"❌ Catalog file not found: {catalog_file}", file=sys.stderr)
        sys.exit(1)

    with open(catalog_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    candidates = data.get("candidates", [])
    print(f"======================================================================")
    print(f"Starting batch download for {len(candidates)} candidate workbooks...")
    print(f"======================================================================")

    registry = load_registry()
    existing_ids = {item["id"] for item in registry.get("downloads", [])}

    success_count = 0
    skipped_count = 0
    failed_count = 0
    results = []

    for idx, c in enumerate(candidates, 1):
        slug = c.get("repo_slug")
        title = c.get("title")
        cap_id = c.get("capability_id")
        
        print(f"\n[{idx}/{len(candidates)}] Processing: '{title}' ({slug}) for target {cap_id}...")
        clean_id = slug.lower().replace("-", "").replace("_", "")
        
        if clean_id in existing_ids:
            print(f"  ⏭️  Already in registry ('{clean_id}'). Skipping download.")
            skipped_count += 1
            results.append({"slug": slug, "status": "SKIPPED", "title": title, "cap": cap_id})
            continue

        try:
            downloaded_path = download_workbook(slug)
            if downloaded_path:
                print(f"  ✓ Successfully downloaded & inspected: {downloaded_path}")
                success_count += 1
                results.append({"slug": slug, "status": "SUCCESS", "title": title, "cap": cap_id, "path": downloaded_path})
            else:
                print(f"  ❌ Download failed or not permitted for '{slug}'.")
                failed_count += 1
                results.append({"slug": slug, "status": "FAILED", "title": title, "cap": cap_id})
        except Exception as e:
            print(f"  ❌ Error downloading '{slug}': {e}", file=sys.stderr)
            failed_count += 1
            results.append({"slug": slug, "status": "ERROR", "error": str(e), "title": title, "cap": cap_id})

        # Polite rate-limiting between downloads
        time.sleep(1.5)

    print("\n" + "=" * 70)
    print(f"BATCH DOWNLOAD SUMMARY: {success_count} succeeded, {skipped_count} skipped, {failed_count} failed")
    print("=" * 70)

    # Save summary report
    summary_path = "catalog/tableau_public/batch_download_results.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({
            "total": len(candidates),
            "succeeded": success_count,
            "skipped": skipped_count,
            "failed": failed_count,
            "results": results
        }, f, indent=2)
    print(f"Results saved to {summary_path}")


if __name__ == "__main__":
    batch_download()
