"""Automated Discovery and Candidate Selection Pipeline.

Discovers, verifies download eligibility, and catalogs 25+ high-quality candidate workbooks
from Tableau Public across all test capabilities WITHOUT downloading them.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Dict, Any, List, Optional

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Define discovery queries mapped to test capabilities
CAPABILITY_SEARCH_PLAN = [
    {
        "capability_id": "CAT-02-01",
        "name": "Level of Detail (LODs)",
        "queries": ["LOD Expressions Cohort", "Top 15 LOD", "Level of Detail Expressions"]
    },
    {
        "capability_id": "CAT-02-04",
        "name": "Sets and Groups",
        "queries": ["Set Actions Drill Down", "Top N Customers Set", "Dynamic Sets"]
    },
    {
        "capability_id": "CAT-02-05",
        "name": "Bins and Drilldown Hierarchies",
        "queries": ["Histogram Bins", "Drill Down Hierarchy", "Date Hierarchy"]
    },
    {
        "capability_id": "CAT-02-06",
        "name": "Formatting & Aliases",
        "queries": ["KPI Executive Dashboard", "Financial KPI Card", "Clean Corporate Dashboard"]
    },
    {
        "capability_id": "CAT-03-01",
        "name": "Dual-Axis Charts (Synchronized)",
        "queries": ["Dual Axis Synchronized", "Pareto Chart Dual Axis", "Combo Chart Line Bar"]
    },
    {
        "capability_id": "CAT-03-02",
        "name": "Multiple Marks Cards",
        "queries": ["Dumbbell Chart", "Lollipop Chart", "Multiple Marks Card"]
    },
    {
        "capability_id": "CAT-03-03",
        "name": "Geospatial & Map Layers",
        "queries": ["Map Layers Spatial", "Multiple Map Layers", "Buffer Distance Map"]
    },
    {
        "capability_id": "CAT-03-04",
        "name": "Specialty Marks (Shape, Area, Pie)",
        "queries": ["Donut Chart", "Area Chart Streamgraph", "Waffle Chart"]
    },
    {
        "capability_id": "CAT-03-05",
        "name": "Reference Lines & Bands",
        "queries": ["Bullet Graph Target", "Control Chart Statistical", "Reference Band Distribution"]
    },
    {
        "capability_id": "CAT-03-06",
        "name": "Viz-in-Tooltip",
        "queries": ["Viz in Tooltip", "Tooltip Chart Hover", "Tooltip Drilldown"]
    },
    {
        "capability_id": "CAT-03-07",
        "name": "Complex Filters (Top N, Relative Date)",
        "queries": ["Top N Filter Superstore", "Relative Date Filter", "Cascading Filters"]
    },
    {
        "capability_id": "CAT-04-01",
        "name": "Strict Nested Layout Containers",
        "queries": ["Dashboard Layout Container Template", "Horizontal Vertical Container Guide"]
    },
    {
        "capability_id": "CAT-04-02",
        "name": "Floating Containers & Z-Ordering",
        "queries": ["Floating Modal Popup", "Floating Container Menu", "Floating Information Button"]
    },
    {
        "capability_id": "CAT-04-03",
        "name": "Dynamic Zone Visibility (DZV)",
        "queries": ["Dynamic Zone Visibility DZV", "Sheet Swapping DZV", "Dynamic Zone Visibility Template"]
    },
    {
        "capability_id": "CAT-04-04",
        "name": "Device Designer (Phone / Tablet)",
        "queries": ["Phone Layout Mobile", "Device Designer Mobile", "Mobile Optimized Dashboard"]
    },
    {
        "capability_id": "CAT-04-06",
        "name": "Interactive Dashboard Widgets",
        "queries": ["Collapsible Filter Panel", "Show Hide Container Button", "Dashboard Navigation Button"]
    },
    {
        "capability_id": "CAT-01-01",
        "name": "Local Flatfile (Excel / CSV)",
        "queries": ["Superstore Sales Performance", "Sample Superstore Clean"]
    },
    {
        "capability_id": "CAT-01-04",
        "name": "Modern Logical Noodle Relationships",
        "queries": ["Tableau Relationships Model", "Multiple Logical Tables Relationships"]
    },
    {
        "capability_id": "CAT-01-05",
        "name": "Table Unions",
        "queries": ["Table Union Superstore", "Wildcard Union Appended"]
    },
    {
        "capability_id": "CAT-05-04",
        "name": "Format Change Manifest Flags",
        "queries": ["Tableau 2024 VOTD", "Tableau 2023 VOTD"]
    }
]


def search_tableau_public(query: str, count: int = 10) -> List[Dict[str, Any]]:
    encoded_query = urllib.parse.quote(query)
    url = f"https://public.tableau.com/public/apis/bff/v1/search/query-workbooks?query={encoded_query}&count={count}&start=0&language=en-us"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            results = []
            for item in data.get("results", []):
                wb = item.get("workbook")
                if wb:
                    results.append(wb)
            return results
    except Exception as e:
        print(f"    [WARN] Search failed for '{query}': {e}", file=sys.stderr)
        return []


def check_single_workbook(repo_url: str) -> Optional[Dict[str, Any]]:
    url = f"https://public.tableau.com/profile/api/single_workbook/{repo_url}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data
    except Exception:
        return None


def run_discovery(min_candidates: int = 25) -> List[Dict[str, Any]]:
    seen_repos = set()
    # Also ignore existing download
    seen_repos.add("RacialBiasinFootballCommentary")
    
    candidates = []

    print(f"Beginning discovery across {len(CAPABILITY_SEARCH_PLAN)} capability categories...")
    
    for plan in CAPABILITY_SEARCH_PLAN:
        cap_id = plan["capability_id"]
        cap_name = plan["name"]
        print(f"\nScanning for {cap_id}: {cap_name}...")
        
        found_for_cap = 0
        for q in plan["queries"]:
            if found_for_cap >= 2:
                break
            print(f"  Query: '{q}'...")
            results = search_tableau_public(q, count=8)
            # Sort by favorites descending
            results.sort(key=lambda x: x.get("numberOfFavorites", 0), reverse=True)
            
            for r in results:
                repo_url = r.get("workbookRepoUrl")
                if not repo_url or repo_url in seen_repos:
                    continue
                
                # Check downloadability
                meta = check_single_workbook(repo_url)
                if not meta or not meta.get("allowDataAccess", False):
                    continue
                
                seen_repos.add(repo_url)
                title = r.get("title") or meta.get("title") or repo_url
                author_name = r.get("authorDisplayName") or meta.get("authorName") or r.get("authorProfileName") or "Unknown"
                author_profile = r.get("authorProfileName") or ""
                views = r.get("viewCount", 0)
                favs = r.get("numberOfFavorites", 0)
                desc = (r.get("description") or meta.get("description") or "").strip()
                size = meta.get("size")
                sheet_count = meta.get("sheetCount")
                
                direct_url = f"https://public.tableau.com/app/profile/{author_profile}/viz/{repo_url}" if author_profile else f"https://public.tableau.com/profile/#!/vizhome/{repo_url}"
                
                candidate = {
                    "capability_id": cap_id,
                    "capability_name": cap_name,
                    "title": title,
                    "repo_slug": repo_url,
                    "url": direct_url,
                    "author": author_name,
                    "author_profile": author_profile,
                    "favorites": favs,
                    "views": views,
                    "size_bytes": size,
                    "sheet_count": sheet_count,
                    "description": desc[:250] + ("..." if len(desc) > 250 else ""),
                    "allowDataAccess": True,
                    "query_matched": q
                }
                candidates.append(candidate)
                found_for_cap += 1
                print(f"    ✓ Found Candidate: '{title}' by {author_name} (⭐ {favs}, 👁️ {views})")
                time.sleep(0.3)
                if found_for_cap >= 2:
                    break

    print(f"\n=======================================================")
    print(f"Discovery complete: Found {len(candidates)} verified downloadable candidates!")
    print(f"=======================================================")
    return candidates


if __name__ == "__main__":
    candidates = run_discovery(min_candidates=25)
    
    output_dir = "catalog/tableau_public"
    os.makedirs(output_dir, exist_ok=True)
    json_path = os.path.join(output_dir, "candidate_workbooks.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"candidates": candidates}, f, indent=2)
    print(f"Wrote candidates catalog to: {json_path}")
