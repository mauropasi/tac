"""Base configuration, enums, and model foundation for Tableau as Code (TaC) schemas."""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Union

try:
    from pydantic import (
        BaseModel,
        ConfigDict,
        Field,
        AliasChoices,
        field_validator,
        model_validator,
    )
    HAS_PYDANTIC = True

    class StrictModel(BaseModel):
        """Base model enforcing strict closed schema validation (zero unknown keys)."""

        model_config = ConfigDict(
            extra="forbid",
            populate_by_name=True,
            use_enum_values=True,
            validate_assignment=True,
        )

except ImportError:
    HAS_PYDANTIC = False

    def ConfigDict(**kwargs):
        return kwargs

    class StrictModel:
        """Fallback lightweight model when pydantic is not installed."""

        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

        @classmethod
        def model_validate(cls, obj: Any) -> "StrictModel":
            if isinstance(obj, dict):
                return cls(**obj)
            return obj

        def model_dump(self, **kwargs) -> Dict[str, Any]:
            return {
                k: getattr(self, k)
                for k in dir(self)
                if not k.startswith("_") and not callable(getattr(self, k))
            }

    def Field(default=..., **kwargs):
        return default

    def AliasChoices(*choices):
        return choices[0] if choices else None

    def model_validator(mode="after"):
        def decorator(fn):
            return fn
        return decorator

    def field_validator(*args, **kwargs):
        def decorator(fn):
            return fn
        return decorator


# ==============================================================================
# Enumerations
# ==============================================================================
class DataType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    REAL = "real"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    SPATIAL = "spatial"


class Role(str, Enum):
    DIMENSION = "dimension"
    MEASURE = "measure"


class VisualType(str, Enum):
    NOMINAL = "nominal"
    ORDINAL = "ordinal"
    QUANTITATIVE = "quantitative"


class Aggregation(str, Enum):
    SUM = "sum"
    AVG = "avg"
    MIN = "min"
    MAX = "max"
    COUNT = "count"
    COUNTD = "countd"
    MEDIAN = "median"
    ATTR = "attr"
    NONE = "none"


class FilterBehavior(str, Enum):
    INCLUDE = "include"
    EXCLUDE = "exclude"


class Cardinality(str, Enum):
    ONE_TO_ONE = "one_to_one"
    ONE_TO_MANY = "one_to_many"
    MANY_TO_ONE = "many_to_one"
    MANY_TO_MANY = "many_to_many"


class ReferentialIntegrity(str, Enum):
    ALL = "all"
    SOME = "some"


class GeographicRole(str, Enum):
    COUNTRY = "country"
    STATE = "state"
    CITY = "city"
    ZIP_CODE = "zip_code"
    POSTAL_CODE = "postal_code"
    COUNTY = "county"
    AREA_CODE = "area_code"
    CBSA_MSA = "cbsa_msa"
    CONGRESSIONAL_DISTRICT = "congressional_district"
    AIRPORT = "airport"
    LATITUDE = "latitude"
    LONGITUDE = "longitude"
