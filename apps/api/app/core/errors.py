from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    PydanticInvalidForJsonSchema,
    PydanticSchemaGenerationError,
    TypeAdapter,
)
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

MAX_VALIDATION_DETAILS = 20
MAX_LOCATION_DEPTH = 8
MAX_LOCATION_COMPONENT_LENGTH = 64
MAX_LOCATION_INDEX = 1_000_000
MAX_SCHEMA_PATHS = 256
MAX_VALIDATION_MESSAGE_LENGTH = 160
_INDEX = object()
_LOCATION_ROOTS = frozenset({"body", "query", "path", "header", "cookie"})
_VALIDATION_MESSAGES = {
    "missing": "Field is required.",
    "extra_forbidden": "Unexpected field.",
    "json_invalid": "Malformed JSON body.",
    "json_type": "Expected a JSON value.",
    "model_type": "Expected an object.",
    "model_attributes_type": "Expected an object.",
    "dict_type": "Expected an object.",
    "list_type": "Expected a list.",
    "tuple_type": "Expected a sequence.",
    "set_type": "Expected a collection.",
    "string_type": "Expected a string.",
    "string_unicode": "String encoding is invalid.",
    "string_too_short": "String length is below the permitted minimum.",
    "string_too_long": "String length exceeds the permitted maximum.",
    "string_pattern_mismatch": "String format is invalid.",
    "int_type": "Expected an integer.",
    "int_parsing": "Expected an integer.",
    "int_from_float": "Expected an integer.",
    "int_parsing_size": "Integer exceeds the permitted size.",
    "float_type": "Expected a number.",
    "float_parsing": "Expected a number.",
    "finite_number": "Expected a finite number.",
    "bool_type": "Expected a boolean.",
    "bool_parsing": "Expected a boolean.",
    "greater_than": "Value is below the permitted range.",
    "greater_than_equal": "Value is below the permitted range.",
    "less_than": "Value exceeds the permitted range.",
    "less_than_equal": "Value exceeds the permitted range.",
    "multiple_of": "Value does not meet the required numeric constraint.",
    "too_short": "Collection has fewer items than permitted.",
    "too_long": "Collection has more items than permitted.",
    "uuid_type": "Expected a UUID.",
    "uuid_parsing": "UUID format is invalid.",
    "uuid_version": "UUID version is invalid.",
    "date_type": "Expected a date.",
    "date_parsing": "Date format is invalid.",
    "date_from_datetime_parsing": "Date format is invalid.",
    "datetime_type": "Expected a date and time.",
    "datetime_parsing": "Date and time format is invalid.",
    "datetime_from_date_parsing": "Date and time format is invalid.",
    "literal_error": "Value is not an allowed choice.",
    "enum": "Value is not an allowed choice.",
    "union_tag_invalid": "Object type is invalid.",
    "union_tag_not_found": "Object type is required.",
    "value_error": "Value is invalid.",
    "assertion_error": "Value is invalid.",
    "invalid_value": "Value is invalid.",
}


def _schema_paths(annotation: Any, prefix: tuple, paths: set[tuple]) -> None:
    """Accept property names from the route schema, never submitted dictionary keys."""
    if len(prefix) > MAX_LOCATION_DEPTH or len(paths) >= MAX_SCHEMA_PATHS:
        return
    paths.add(prefix)
    try:
        schema = TypeAdapter(annotation).json_schema(mode="validation")
    except (PydanticInvalidForJsonSchema, PydanticSchemaGenerationError, TypeError):
        return  # Unsupported annotations retain only their safe parent location.
    definitions = schema.get("$defs", {})
    visited: set[tuple] = set()

    def visit(node: dict, location: tuple) -> None:
        if len(location) > MAX_LOCATION_DEPTH or len(paths) >= MAX_SCHEMA_PATHS:
            return
        key = (id(node), location)
        if key in visited:
            return
        visited.add(key)
        paths.add(location)
        reference = node.get("$ref", "")
        if reference.startswith("#/$defs/"):
            # Resolve model references locally; never retrieve schema URLs.
            name = reference.removeprefix("#/$defs/").replace("~1", "/").replace("~0", "~")
            target = definitions.get(name)
            if target is not None:
                visit_children(target, location)
        visit_children(node, location)

    def visit_children(node: dict, location: tuple) -> None:
        for name, child in node.get("properties", {}).items():
            if len(name) <= MAX_LOCATION_COMPONENT_LENGTH:
                visit(child, (*location, name))
        if isinstance(node.get("items"), dict):
            visit(node["items"], (*location, _INDEX))
        for index, child in enumerate(node.get("prefixItems", [])):
            visit(child, (*location, index))
        for keyword in ("anyOf", "oneOf", "allOf"):
            for child in node.get(keyword, []):
                visit(child, location)
        # additionalProperties keys originate in requests and are not safe paths.

    visit(schema, prefix)


def _validation_paths(request: Request) -> set[tuple]:
    paths = {(root,) for root in _LOCATION_ROOTS}
    route = request.scope.get("route")
    body_field = getattr(route, "body_field", None)
    if body_field is not None:
        _schema_paths(body_field.field_info.annotation, ("body",), paths)

    seen: set[int] = set()

    def visit(dependant: Any) -> None:
        if dependant is None or id(dependant) in seen:
            return
        seen.add(id(dependant))
        for root in ("query", "path", "header", "cookie"):
            fields = getattr(dependant, f"{root}_params", [])
            for field in fields:
                annotation = field.field_info.annotation
                if (
                    len(fields) == 1
                    and isinstance(annotation, type)
                    and issubclass(annotation, BaseModel)
                ):
                    _schema_paths(annotation, (root,), paths)
                else:
                    alias = getattr(field, "validation_alias", None) or field.alias
                    if isinstance(alias, str) and len(alias) <= MAX_LOCATION_COMPONENT_LENGTH:
                        _schema_paths(annotation, (root, alias), paths)
        for dependency in getattr(dependant, "dependencies", []):
            visit(dependency)

    visit(getattr(route, "dependant", None))
    return paths


def _safe_location(raw: Any, paths: set[tuple], error_type: str) -> list[str | int]:
    if not isinstance(raw, (tuple, list)) or not raw:
        return ["request"]
    if (
        type(raw[0]) is not str
        or len(raw[0]) > MAX_LOCATION_COMPONENT_LENGTH
        or raw[0] not in _LOCATION_ROOTS
    ):
        return ["request"]
    location: list[str | int] = [raw[0]]
    pattern = (raw[0],)
    if error_type == "json_invalid":
        return location  # JSON parser offsets are not schema field paths.
    for component in raw[1:MAX_LOCATION_DEPTH]:
        if type(component) is int and 0 <= component <= MAX_LOCATION_INDEX:
            candidate = (*pattern, _INDEX)
            if candidate not in paths:
                candidate = (*pattern, component)  # Fixed-size tuple position.
        elif type(component) is str and len(component) <= MAX_LOCATION_COMPONENT_LENGTH:
            candidate = (*pattern, component)
        else:
            location.append("[field]")
            break
        if candidate not in paths:
            location.append("[field]")
            break
        location.append(component)
        pattern = candidate
    return location


def sanitized_validation_details(request: Request, errors: Any) -> list[dict[str, Any]]:
    """Return bounded validation metadata without copying input, context or exception text."""
    paths = _validation_paths(request)
    if not isinstance(errors, (list, tuple)) or not errors:
        errors = [{}]
    details = []
    for error in errors[:MAX_VALIDATION_DETAILS]:
        error = error if isinstance(error, dict) else {}
        error_type = error.get("type")
        if (
            type(error_type) is not str
            or len(error_type) > 64
            or error_type not in _VALIDATION_MESSAGES
        ):
            error_type = "invalid_value"
        details.append(
            {
                "loc": _safe_location(error.get("loc"), paths, error_type),
                "type": error_type,
                "msg": _VALIDATION_MESSAGES[error_type][:MAX_VALIDATION_MESSAGE_LENGTH],
            }
        )
    return details


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return JSONResponse(
                status_code=exc.status_code,
                content=error_body(detail["code"], detail.get("message", detail["code"])),
                headers=exc.headers,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body("http_error", str(detail)),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=error_body(
                "validation_error",
                "Request validation failed",
                sanitized_validation_details(request, exc.errors()),
            ),
        )

    @app.exception_handler(OperationalError)
    async def database_connection_error(_: Request, __: OperationalError):
        return JSONResponse(
            status_code=503,
            content=error_body(
                "service_unavailable",
                "Service temporarily unavailable. Please try again shortly.",
            ),
        )
