"""Batch Capability Mapper.

Maps all downloaded authentic Tableau Public workbooks to their target capability folders,
generating adjacent README.md documentation with full provenance and detected features.
"""

from manage_tableau_public import map_download_to_capability

MAPPINGS = [
    {
        "id": "executivekpidashboard",
        "cap": "CAT-01-01",
        "notes": "Authentic Tableau Public workbook connected to local Excel flatfile data source."
    },
    {
        "id": "howtableaurelationshipsjoinswork",
        "cap": "CAT-01-04",
        "notes": "Authentic Tableau Public workbook demonstrating 2020.2+ logical table relationship noodle model."
    },
    {
        "id": "tableunions",
        "cap": "CAT-01-05",
        "notes": "Authentic Tableau Public workbook demonstrating multi-table unions."
    },
    {
        "id": "introductiontolodexpressions_cohortanalysis",
        "cap": "CAT-02-01",
        "notes": "Authentic Tableau Public cohort analysis using FIXED Level of Detail expressions."
    },
    {
        "id": "setactiondrill_downwithactionfilteringworkbook",
        "cap": "CAT-02-04",
        "notes": "Authentic Tableau Public workbook demonstrating dynamic set actions and hierarchical drill-down."
    },
    {
        "id": "dynamichistogrambins",
        "cap": "CAT-02-05",
        "notes": "Authentic Tableau Public workbook demonstrating dynamic numeric histogram bins."
    },
    {
        "id": "executivekpidashboard",
        "cap": "CAT-02-06",
        "notes": "Authentic Tableau Public executive KPI dashboard demonstrating custom currency formatting and field aliases."
    },
    {
        "id": "advancedparetochart",
        "cap": "CAT-03-01",
        "notes": "Authentic Tableau Public workbook demonstrating synchronized dual-axis Pareto combo chart."
    },
    {
        "id": "howtomakedumbbellcharts",
        "cap": "CAT-03-02",
        "notes": "Authentic Tableau Public workbook demonstrating dumbbell chart with multiple distinct marks cards per shelf."
    },
    {
        "id": "tablewithmaplayers",
        "cap": "CAT-03-03",
        "notes": "Authentic Tableau Public workbook by Luke Stanke demonstrating modern Tableau Map Layers."
    },
    {
        "id": "funneldonutchart",
        "cap": "CAT-03-04",
        "notes": "Authentic Tableau Public workbook demonstrating specialized pie and donut mark constructions."
    },
    {
        "id": "targetpracticethemeandvariationsonabulletgraph",
        "cap": "CAT-03-05",
        "notes": "Authentic Tableau Public reference workbook by Jeffrey Shaffer demonstrating bullet graphs with target reference lines and distribution bands."
    },
    {
        "id": "vizintooltipchartzooming",
        "cap": "CAT-03-06",
        "notes": "Authentic Tableau Public workbook by Ken Flerlage demonstrating embedded worksheets inside tooltip XML."
    },
    {
        "id": "topnfiltermethods",
        "cap": "CAT-03-07",
        "notes": "Authentic Tableau Public workbook by Ken Flerlage demonstrating Top N ranking filters and context filters."
    },
    {
        "id": "tableaudashboardlayouttemplates",
        "cap": "CAT-04-01",
        "notes": "Authentic Tableau Public reference workbook by Jeff Plattner demonstrating deeply nested horizontal and vertical layout container hierarchies."
    },
    {
        "id": "howtocreateafloatingbarchart",
        "cap": "CAT-04-02",
        "notes": "Authentic Tableau Public guide by Andy Kriebel demonstrating floating containers, absolute coordinates, and z-ordering."
    },
    {
        "id": "createparameter_driventabsusingdzv",
        "cap": "CAT-04-03",
        "notes": "Authentic Tableau Public #VOTD workbook by Lindsay Betzendahl demonstrating parameter-driven dynamic zone visibility."
    },
    {
        "id": "wow2020week21_automaticphonelayout",
        "cap": "CAT-04-04",
        "notes": "Authentic Tableau Public workbook by Nik Eveleigh demonstrating phone vs default desktop device designer layouts."
    },
    {
        "id": "ccctugcollapsiblefiltermenu",
        "cap": "CAT-04-06",
        "notes": "Authentic Tableau Public workbook by Lisa Trescott demonstrating collapsible filter panels and interactive buttons."
    },
    {
        "id": "tablewithmaplayers",
        "cap": "CAT-05-03",
        "notes": "Authentic Tableau Public workbook containing embedded XML custom preferences and color palettes."
    },
    {
        "id": "createparameter_driventabsusingdzv",
        "cap": "CAT-05-04",
        "notes": "Authentic Tableau Public modern workbook containing document-format-change-manifest feature flags."
    }
]


def run_mappings():
    print(f"Mapping {len(MAPPINGS)} capabilities from authentic Tableau Public downloads...")
    for m in MAPPINGS:
        print(f"\nMapping {m['id']} -> {m['cap']}...")
        map_download_to_capability(m["id"], m["cap"], notes=m["notes"])
    print("\n✓ All mappings completed successfully!")


if __name__ == "__main__":
    run_mappings()
