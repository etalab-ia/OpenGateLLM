from collections.abc import Container

import httpx


def creation_errors(exception: Exception, response: httpx.Response | None, fields: Container[str]) -> tuple[dict[str, str], list[str]]:
    """Errors of a refused creation: under its field when the API names one of `fields` (422), else about the whole entity."""
    if not isinstance(exception, httpx.HTTPStatusError) or response is None:
        return {}, [f"{type(exception).__name__}: {exception}"]
    detail = response.json().get("detail", response.text)
    if not isinstance(detail, list):
        return {}, [str(detail)]
    field_errors, errors = {}, []
    for error in detail:
        field = error["loc"][-1] if isinstance(error, dict) and error.get("loc") else None
        if field in fields:
            field_errors[field] = error["msg"]
        else:
            errors.append(error["msg"] if isinstance(error, dict) else str(error))
    return field_errors, errors
