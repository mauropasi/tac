"""Tableau Decompiler Package.

Provides modular decompilation of Tableau workbooks (.twb) and datasources (.tds / .tdsx).
"""

from .calculation import slugify, calc_slugify
from .workbook import TableauDecompiler, DatasourceDecompiler, elem_to_dict

__all__ = [
    "TableauDecompiler",
    "DatasourceDecompiler",
    "slugify",
    "calc_slugify",
    "elem_to_dict",
]
