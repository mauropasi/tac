"""Tableau as Code (tac): define Tableau data sources as YAML, validate them, and compile them deterministically.

NOTE: tac is designed as a CLI-first tool. Python modules inside this package
are internal implementation details powering the `tac` CLI. The public,
SemVer-stable contracts are the declarative YAML specification and the CLI interface.
"""

__version__ = "0.1.0a1"

__all__ = ["__version__"]
