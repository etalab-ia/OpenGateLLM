from dataclasses import dataclass

from api.domain.model.errors import (
    InconsistentModelMaxContextLengthError,
    InconsistentModelQosLimitError,
    InconsistentModelVectorSizeError,
    ModelNotFoundError,
)
from api.domain.provider.entities import ProviderEndpoint, ProviderType, ProviderUpdateRejectionField


@dataclass
class InvalidProviderTypeError:
    provider_type: str
    router_type: str


@dataclass
class ProviderNotReachableError:
    model_name: str
    status_code: int
    detail: str


@dataclass
class ProviderInvalidResponseError:
    model_name: str
    detail: str


@dataclass
class ProviderAlreadyExistsError:
    model_name: str
    url: str
    router_id: int


@dataclass
class ProviderNotFoundError:
    id: int


type ProviderUpdateRejectionCause = (
    ProviderNotFoundError
    | InconsistentModelMaxContextLengthError
    | InconsistentModelVectorSizeError
    | InconsistentModelQosLimitError
    | ProviderNotReachableError
    | ModelNotFoundError
    | ProviderInvalidResponseError
    | ProviderAlreadyExistsError
)


@dataclass
class ProviderUpdateRejection:
    provider_id: int
    field: ProviderUpdateRejectionField | None
    cause: ProviderUpdateRejectionCause


@dataclass
class ProvidersUpdateRejectedError:
    rejections: list[ProviderUpdateRejection]


@dataclass
class UserCannotReadProviderError:
    user_id: int


@dataclass
class UserCannotUpdateProviderError:
    user_id: int


@dataclass
class NoAvailableProviderError:
    router_id: int
    retry_after: int = 1


@dataclass
class ProviderAdapterValidationRequestError:
    provider_type: ProviderType
    errors: list[dict]


@dataclass
class ProviderAdapterValidationResponseError:
    provider_type: ProviderType
    errors: list[dict]


@dataclass
class UnsupportedProviderEndpointError:
    endpoint: ProviderEndpoint
    provider_type: ProviderType | None = None
