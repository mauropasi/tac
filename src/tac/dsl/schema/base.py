"""Base configuration, enums, and model foundation for Tableau as Code (TaC) schemas."""

from __future__ import annotations

import typing
from enum import Enum
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, Type, Union, get_args, get_origin

_MISSING = object()


class _FieldInfo:
    """Metadata container for schema fields when running without pydantic."""

    def __init__(
        self,
        default: Any = _MISSING,
        *,
        default_factory: Optional[Callable[[], Any]] = None,
        alias: Optional[str] = None,
        validation_alias: Optional[Any] = None,
        description: Optional[str] = None,
        **kwargs: Any,
    ):
        self.default = default
        self.default_factory = default_factory
        self.alias = alias
        self.validation_alias = validation_alias
        self.description = description
        self.extra = kwargs

    @property
    def is_required(self) -> bool:
        return self.default is _MISSING and self.default_factory is None

    def get_default(self) -> Any:
        if self.default_factory is not None:
            return self.default_factory()
        return self.default

    def accepted_names(self, attr_name: str) -> List[str]:
        names = [attr_name]
        if self.alias and self.alias not in names:
            names.append(self.alias)
        if self.validation_alias is not None:
            if isinstance(self.validation_alias, str):
                if self.validation_alias not in names:
                    names.append(self.validation_alias)
            elif hasattr(self.validation_alias, "choices"):
                for c in self.validation_alias.choices:
                    if isinstance(c, str) and c not in names:
                        names.append(c)
        return names


def _coerce_value(val: Any, annotation: Any, path: str) -> Any:
    """Recursively validate and coerce a value against a typing annotation."""
    if annotation is Any or annotation is object or annotation is None:
        return val

    origin = get_origin(annotation)
    args = get_args(annotation)

    # Optional / Union
    if origin is Union:
        non_none_args = [a for a in args if a is not type(None)]
        if val is None:
            if type(None) in args:
                return None
            raise ValueError(f"{path}: value cannot be None")
        if len(non_none_args) == 1:
            return _coerce_value(val, non_none_args[0], path)
        last_err = None
        for branch in non_none_args:
            try:
                return _coerce_value(val, branch, path)
            except Exception as err:
                last_err = err
        raise ValueError(f"{path}: value {val!r} did not match any expected schema type ({last_err})")

    # Literal
    if origin is Literal:
        if val not in args:
            raise ValueError(f"{path}: invalid value {val!r}; expected one of {list(args)}")
        return val

    # List
    if origin in (list, List):
        if not isinstance(val, list):
            raise ValueError(f"{path}: expected a list, got {type(val).__name__}")
        elem_type = args[0] if args else Any
        return [_coerce_value(item, elem_type, f"{path}[{i}]") for i, item in enumerate(val)]

    # Dict
    if origin in (dict, Dict):
        if not isinstance(val, dict):
            raise ValueError(f"{path}: expected a mapping/dict, got {type(val).__name__}")
        key_type = args[0] if len(args) > 0 else Any
        val_type = args[1] if len(args) > 1 else Any
        out = {}
        for k, v in val.items():
            ck = _coerce_value(k, key_type, f"{path}.<key {k!r}>")
            cv = _coerce_value(v, val_type, f"{path}.{k}")
            out[ck] = cv
        return out

    # StrictModel subclass
    if isinstance(annotation, type) and issubclass(annotation, StrictModel):
        if isinstance(val, annotation):
            return val
        if not isinstance(val, dict):
            raise ValueError(f"{path}: expected mapping for {annotation.__name__}, got {type(val).__name__}")
        return annotation.model_validate(val)

    # Enum subclass
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        if isinstance(val, annotation):
            return val.value
        if isinstance(val, str):
            for member in annotation:
                if member.value == val or member.value == val.lower():
                    return member.value
        valid_vals = [m.value for m in annotation]
        raise ValueError(f"{path}: invalid value {val!r}; must be one of {valid_vals}")

    # Primitives
    if annotation is bool:
        if isinstance(val, bool):
            return val
        raise ValueError(f"{path}: expected boolean, got {val!r}")
    if annotation is int:
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        raise ValueError(f"{path}: expected integer, got {val!r}")
    if annotation is float:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        raise ValueError(f"{path}: expected number, got {val!r}")
    if annotation is str:
        if isinstance(val, str):
            return val
        raise ValueError(f"{path}: expected string, got {val!r}")

    return val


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

        @classmethod
        def field_names(cls) -> Tuple[str, ...]:
            return tuple(cls.model_fields.keys())

except ImportError:
    HAS_PYDANTIC = False

    def ConfigDict(**kwargs: Any) -> Dict[str, Any]:
        return kwargs

    class AliasChoices:
        def __init__(self, *choices: str):
            self.choices = list(choices)

    def Field(default: Any = ..., **kwargs: Any) -> Any:
        actual_default = _MISSING if default is Ellipsis else default
        return _FieldInfo(actual_default, **kwargs)

    def model_validator(*, mode: str = "after") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            target = fn.__func__ if isinstance(fn, classmethod) else fn
            setattr(target, "__model_validator_mode__", mode)
            return fn
        return decorator

    def field_validator(*fields: str, mode: str = "after") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            target = fn.__func__ if isinstance(fn, classmethod) else fn
            setattr(target, "__field_validator__", (fields, mode))
            return fn
        return decorator

    class StrictModel:
        """Stdlib strict schema model enforcing closed keys, types, and validators when pydantic is absent."""

        model_config: Dict[str, Any] = {"extra": "forbid"}

        @classmethod
        def _collect_schema(
            cls,
        ) -> Tuple[
            Dict[str, Any],
            Dict[str, _FieldInfo],
            List[Callable[..., Any]],
            List[Callable[..., Any]],
            Dict[str, List[ Tuple[str, Callable[..., Any]] ]],
        ]:
            hints = typing.get_type_hints(cls)
            field_infos: Dict[str, _FieldInfo] = {}
            before_model_vals: List[Callable[..., Any]] = []
            after_model_vals: List[Callable[..., Any]] = []
            field_vals: Dict[str, List[Tuple[str, Callable[..., Any]]]] = {}

            for base in reversed(cls.__mro__):
                if base is object:
                    continue
                for attr, val in base.__dict__.items():
                    raw_fn = val.__func__ if isinstance(val, classmethod) else val
                    if callable(raw_fn):
                        mv_mode = getattr(raw_fn, "__model_validator_mode__", None)
                        if mv_mode == "before":
                            before_model_vals.append(raw_fn)
                        elif mv_mode == "after":
                            after_model_vals.append(raw_fn)
                        fv_info = getattr(raw_fn, "__field_validator__", None)
                        if fv_info is not None:
                            f_names, f_mode = fv_info
                            for fn_name in f_names:
                                field_vals.setdefault(fn_name, []).append((f_mode, raw_fn))

            for f_name in hints:
                if f_name.startswith("_") or f_name == "model_config":
                    continue
                raw_default = getattr(cls, f_name, _MISSING)
                if isinstance(raw_default, _FieldInfo):
                    field_infos[f_name] = raw_default
                else:
                    field_infos[f_name] = _FieldInfo(raw_default)

            return hints, field_infos, before_model_vals, after_model_vals, field_vals

        def __init__(self, **kwargs: Any):
            hints, field_infos, before_mvals, after_mvals, field_vals = self._collect_schema()

            data: Any = dict(kwargs)
            for b_fn in before_mvals:
                data = b_fn(self.__class__, data)
            if not isinstance(data, dict):
                raise ValueError(f"{self.__class__.__name__}: expected dict input")

            alias_to_field: Dict[str, str] = {}
            for f_name, f_info in field_infos.items():
                for acc in f_info.accepted_names(f_name):
                    alias_to_field[acc] = f_name

            extra_policy = self.model_config.get("extra", "forbid")
            unknown_keys = [k for k in data.keys() if k not in alias_to_field]
            if unknown_keys and extra_policy == "forbid":
                raise ValueError(
                    f"{self.__class__.__name__}: unknown field(s) not permitted: {unknown_keys}"
                )

            resolved_inputs: Dict[str, Any] = {}
            for f_name, f_info in field_infos.items():
                found = False
                for candidate in f_info.accepted_names(f_name):
                    if candidate in data:
                        resolved_inputs[f_name] = data[candidate]
                        found = True
                        break
                if not found:
                    if f_info.is_required:
                        raise ValueError(f"{self.__class__.__name__}.{f_name}: Field required")
                    resolved_inputs[f_name] = f_info.get_default()

            for f_name, raw_val in resolved_inputs.items():
                val = raw_val
                for f_mode, fv_fn in field_vals.get(f_name, []):
                    if f_mode == "before":
                        val = fv_fn(self.__class__, val)
                ann = hints.get(f_name, Any)
                val = _coerce_value(val, ann, f"{self.__class__.__name__}.{f_name}")
                for f_mode, fv_fn in field_vals.get(f_name, []):
                    if f_mode == "after":
                        val = fv_fn(self.__class__, val)
                setattr(self, f_name, val)

            if extra_policy == "allow":
                for k in unknown_keys:
                    setattr(self, k, data[k])

            for a_fn in after_mvals:
                a_fn(self)

        @classmethod
        def field_names(cls) -> Tuple[str, ...]:
            return tuple(cls._collect_schema()[1].keys())

        @classmethod
        def model_validate(cls, obj: Any) -> "StrictModel":
            if isinstance(obj, cls):
                return obj
            if isinstance(obj, dict):
                return cls(**obj)
            raise ValueError(f"{cls.__name__}: expected mapping/dict, got {type(obj).__name__}")

        @classmethod
        def _dump_value(cls, val: Any, *, by_alias: bool, exclude_none: bool) -> Any:
            if isinstance(val, StrictModel):
                return val.model_dump(by_alias=by_alias, exclude_none=exclude_none)
            if isinstance(val, list):
                return [cls._dump_value(item, by_alias=by_alias, exclude_none=exclude_none) for item in val]
            if isinstance(val, dict):
                return {k: cls._dump_value(v, by_alias=by_alias, exclude_none=exclude_none) for k, v in val.items()}
            return val

        def model_dump(self, *, by_alias: bool = False, exclude_none: bool = False, **kwargs: Any) -> Dict[str, Any]:
            _, field_infos, _, _, _ = self._collect_schema()
            out: Dict[str, Any] = {}
            for f_name, f_info in field_infos.items():
                val = getattr(self, f_name, None)
                if exclude_none and val is None:
                    continue
                val = self._dump_value(val, by_alias=by_alias, exclude_none=exclude_none)
                key = f_info.alias if (by_alias and f_info.alias) else f_name
                out[key] = val
            return out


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
