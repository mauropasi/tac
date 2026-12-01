"""Base configuration, enums, and model foundation for Tableau as Code (TaC) schemas."""

from __future__ import annotations

from enum import Enum
from typing import Tuple

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class StrictModel(BaseModel):
    """Base model enforcing strict closed schema validation (zero unknown keys)."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        use_enum_values=True,
        validate_assignment=True,
    )

    @classmethod
    def field_names(cls) -> Tuple[str, ...]:
        return tuple(cls.model_fields.keys())


# ==============================================================================
# Enumerations
# ==============================================================================
class _StrEnum(str, Enum):
    """String enum whose str() always returns the underlying value across Python versions."""

    def __str__(self) -> str:
        return str(self.value)


class DataType(_StrEnum):
    STRING = "string"
    INTEGER = "integer"
    REAL = "real"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    SPATIAL = "spatial"


class Role(_StrEnum):
    DIMENSION = "dimension"
    MEASURE = "measure"


class VisualType(_StrEnum):
    NOMINAL = "nominal"
    ORDINAL = "ordinal"
    QUANTITATIVE = "quantitative"


class Aggregation(_StrEnum):
    SUM = "sum"
    AVG = "avg"
    MIN = "min"
    MAX = "max"
    COUNT = "count"
    COUNTD = "countd"
    MEDIAN = "median"
    ATTR = "attr"
    STDEV = "stdev"
    STDEVP = "stdevp"
    VAR = "var"
    VARP = "varp"
    YEAR = "year"
    NONE = "none"


class FilterBehavior(_StrEnum):
    INCLUDE = "include"
    EXCLUDE = "exclude"


class Cardinality(_StrEnum):
    ONE_TO_ONE = "one_to_one"
    ONE_TO_MANY = "one_to_many"
    MANY_TO_ONE = "many_to_one"
    MANY_TO_MANY = "many_to_many"


class ReferentialIntegrity(_StrEnum):
    ALL = "all"
    SOME = "some"


class GeographicRole(_StrEnum):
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


class ParameterDomainType(_StrEnum):
    ALL = "all"
    ANY = "any"
    RANGE = "range"
    LIST = "list"


class FiscalMonth(_StrEnum):
    JANUARY = "january"
    FEBRUARY = "february"
    MARCH = "march"
    APRIL = "april"
    MAY = "may"
    JUNE = "june"
    JULY = "july"
    AUGUST = "august"
    SEPTEMBER = "september"
    OCTOBER = "october"
    NOVEMBER = "november"
    DECEMBER = "december"


class WeekDay(_StrEnum):
    SUNDAY = "sunday"
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"


class ConnectorType(_StrEnum):
    SNOWFLAKE = "snowflake"
    POSTGRES = "postgres"
    BIGQUERY = "bigquery"
    MYSQL = "mysql"
    HYPER = "hyper"
    EXCEL = "excel-direct"
    CSV = "textscan"
    GOOGLE_DRIVE = "googledrive"
    GOOGLE_SHEETS = "google-sheets"


class AuthenticationMode(_StrEnum):
    AUTH_NONE = "auth-none"
    USERNAME_PASSWORD = "username-password"
    OAUTH = "oauth"
    SQLPROXY = "sqlproxy"
    SSPI = "sspi"
    AZURE_AD = "azure-ad"


class CalculationClass(_StrEnum):
    TABLEAU = "tableau"
    BIN = "bin"
    CATEGORICAL_BIN = "categorical-bin"


class ExtractUnits(_StrEnum):
    RECORDS = "records"
    PERCENT = "percent"


class JoinType(_StrEnum):
    INNER = "inner"
    LEFT = "left"
    RIGHT = "right"
    FULL = "full"


class ComparisonOperator(_StrEnum):
    EQ = "="
    NE = "!="
    LT = "<"
    GT = ">"
    LTE = "<="
    GTE = ">="
