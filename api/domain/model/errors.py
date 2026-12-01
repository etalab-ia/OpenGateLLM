from dataclasses import dataclass


@dataclass
class InconsistentModelVectorSizeError:
    expected_vector_size: int | None
    actual_vector_size: int | None
    router_name: str


@dataclass
class InconsistentModelQosLimitError:
    router_id: int | None = None
    router_name: str | None = None


@dataclass
class ModelNotFoundError:
    name: str


@dataclass
class InconsistentModelMaxContextLengthError:
    expected_max_context_length: int | None
    actual_max_context_length: int | None
    router_name: str


@dataclass
class TooBusyModelError:
    status_code: int
    detail: str


@dataclass
class UnknownModelError:
    status_code: int
    detail: str


@dataclass
class StatusCodeModelError:
    status_code: int
    detail: str


@dataclass
class TextNotTokenizableError:
    pass
