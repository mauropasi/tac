#!/usr/bin/env python3
"""Semantic TWB Diff & Fidelity Auditor.

Performs deep structural and semantic comparison between original and reconstructed
Tableau workbooks (.twb) to detect:
1. Dropped functional attributes (e.g., hidden='true', pane-specification-id, pane id).
2. Truncated or collapsed child collections (e.g., encodings, lod, tooltip, reference lines).
3. Missing functional containers (e.g., devicelayouts, layout-options, style).
4. Referential integrity failures (e.g., zone pane-id pointing to non-existent pane).
"""

import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from typing import Dict, Any, List, Tuple


class SemanticTwbDiff:
    def __init__(self, orig_path: str, recon_path: str):
        self.orig_path = orig_path
        self.recon_path = recon_path
        self.orig_tree = ET.parse(orig_path)
        self.recon_tree = ET.parse(recon_path)
        self.orig_root = self.orig_tree.getroot()
        self.recon_root = self.recon_tree.getroot()

    def audit(self) -> Dict[str, Any]:
        results = {
            "dropped_attributes": self._audit_dropped_attributes(),
            "dropped_elements": self._audit_dropped_elements(),
            "referential_integrity": self._audit_referential_integrity(),
        }
        return results

    def _audit_dropped_elements(self) -> List[Dict[str, Any]]:
        orig_counts = Counter(el.tag for el in self.orig_root.iter())
        recon_counts = Counter(el.tag for el in self.recon_root.iter())
        
        # Elements that are intentional noise and allowed to be stripped
        VOLATILE_TAGS = {"thumbnail", "thumbnails", "formatted-text"}

        discrepancies = []
        for tag, orig_c in orig_counts.most_common():
            if tag in VOLATILE_TAGS:
                continue
            recon_c = recon_counts.get(tag, 0)
            if recon_c < orig_c:
                discrepancies.append({
                    "tag": tag,
                    "original": orig_c,
                    "reconstructed": recon_c,
                    "missing": orig_c - recon_c,
                })
        return discrepancies

    def _audit_dropped_attributes(self) -> List[Dict[str, Any]]:
        orig_attrs = Counter(f"{el.tag}@{k}" for el in self.orig_root.iter() for k in el.attrib)
        recon_attrs = Counter(f"{el.tag}@{k}" for el in self.recon_root.iter() for k in el.attrib)

        VOLATILE_ATTRS = {
            "thumbnail@*", "workbook@xml:base"
        }

        discrepancies = []
        for attr, orig_c in orig_attrs.most_common():
            if any(attr.startswith(v.split("@")[0]) for v in VOLATILE_ATTRS if "@*" in v):
                continue
            recon_c = recon_attrs.get(attr, 0)
            if recon_c < orig_c:
                discrepancies.append({
                    "attribute": attr,
                    "original": orig_c,
                    "reconstructed": recon_c,
                    "missing": orig_c - recon_c,
                })
        return discrepancies

    def _audit_referential_integrity(self) -> List[str]:
        issues = []
        # 1. Check zone pane-specification-id matches target worksheet pane id
        ws_panes = defaultdict(set)
        for ws in self.recon_root.findall(".//worksheet"):
            ws_name = ws.get("name")
            for p in ws.findall(".//panes/pane"):
                p_id = p.get("id")
                if p_id is not None:
                    ws_panes[ws_name].add(p_id)

        for dash in self.recon_root.findall(".//dashboard"):
            dash_name = dash.get("name")
            for z in dash.findall(".//zone"):
                target_sheet = z.get("name")
                pane_spec_id = z.get("pane-specification-id")
                if target_sheet and pane_spec_id:
                    if target_sheet in ws_panes and pane_spec_id not in ws_panes[target_sheet]:
                        issues.append(
                            f"Dashboard '{dash_name}' zone references sheet '{target_sheet}' "
                            f"with pane-specification-id='{pane_spec_id}', but sheet only defines panes: {ws_panes[target_sheet]}"
                        )

        # 2. Check dashboard window viewpoints include all embedded worksheets
        dash_sheets = defaultdict(set)
        for dash in self.recon_root.findall(".//dashboard"):
            dash_name = dash.get("name")
            for z in dash.findall(".//zone"):
                s_name = z.get("name")
                if s_name and s_name in ws_panes:
                    dash_sheets[dash_name].add(s_name)

        for w in self.recon_root.findall(".//windows/window[@class=\"dashboard\"]"):
            d_name = w.get("name")
            viewpoints = {vp.get("name") for vp in w.findall(".//viewpoints/viewpoint") if vp.get("name")}
            expected_sheets = dash_sheets.get(d_name, set())
            missing_viewpoints = expected_sheets - viewpoints
            if missing_viewpoints:
                issues.append(
                    f"Dashboard window '{d_name}' missing viewpoints for embedded sheets: {sorted(missing_viewpoints)}"
                )

        return issues


def main():
    if len(sys.argv) < 3:
        print("Usage: semantic_twb_diff.py <original.twb> <reconstructed.twb>")
        sys.exit(1)

    auditor = SemanticTwbDiff(sys.argv[1], sys.argv[2])
    res = auditor.audit()

    print("=" * 80)
    print("SEMANTIC TWB FIDELITY AUDIT REPORT")
    print("=" * 80)

    print("\n🔍 REFERENTIAL INTEGRITY ISSUES:")
    if res["referential_integrity"]:
        for issue in res["referential_integrity"]:
            print(f"  ❌ {issue}")
    else:
        print("  ✅ All cross-references and viewpoints intact!")

    print("\n🔍 SIGNIFICANT DROPPED ATTRIBUTES (Top 15):")
    for d in res["dropped_attributes"][:15]:
        print(f"  ⚠️  {d['attribute']:35} orig: {d['original']:4} | recon: {d['reconstructed']:4} (missing {d['missing']})")

    print("\n🔍 SIGNIFICANT DROPPED ELEMENTS (Top 15):")
    for d in res["dropped_elements"][:15]:
        print(f"  ⚠️  {d['tag']:35} orig: {d['original']:4} | recon: {d['reconstructed']:4} (missing {d['missing']})")


if __name__ == "__main__":
    main()
