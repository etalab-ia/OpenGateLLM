from collections.abc import Callable

from fastapi import Depends, FastAPI, Security
from prometheus_client import Counter, Histogram
from prometheus_fastapi_instrumentator import Instrumentator, metrics
from prometheus_fastapi_instrumentator.metrics import Info

from api.dependencies import _get_monitoring_authorization
from api.domain.monitoring import MonitoringAuthorization
from api.domain.usage.entities import UsageRecord
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user, request_context
from api.infrastructure.fastapi.endpoints.exceptions import UnauthorizedActionHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName


def _build_metric_name(namespace: str, name: str) -> str:
    return f"{namespace}_{name}" if namespace else name


def _usage_record() -> UsageRecord | None:
    recorder = request_context.get().usage_recorder

    return recorder.record if recorder else None


def inference_requests_total(metric_namespace: str = "") -> Callable[[Info], None]:
    metric_name = _build_metric_name(metric_namespace, "inference_requests_total")
    metric = Counter(
        metric_name,
        "Total number of LLM requests.",
        labelnames=("endpoint", "model", "status_code"),
    )

    def instrumentation(info: Info) -> None:
        try:
            record = _usage_record()
            model = record.router_name if record else None
            endpoint = info.modified_handler
            if model and endpoint:
                metric.labels(endpoint=endpoint, model=model, status_code=info.modified_status).inc()
        except Exception:
            pass

    return instrumentation


def inference_requests_duration_seconds(metric_namespace: str = "") -> Callable[[Info], None]:
    metric_name = _build_metric_name(metric_namespace, "inference_requests_duration_seconds")
    metric = Histogram(
        metric_name,
        "Duration of LLM requests in seconds.",
        labelnames=("endpoint", "model", "status_code"),
        buckets=(
            0.05,
            0.1,
            0.2,
            0.3,
            0.4,
            0.5,
            0.75,
            1,
            1.5,
            2,
            2.5,
            3,
            3.5,
            4,
            4.5,
            5,
            6,
            7,
            8,
            9,
            10,
            15,
            20,
            25,
            30,
            45,
            60,
            75,
            90,
            105,
            120,
            150,
            180,
            210,
            240,
            270,
            300,
        ),
    )

    def instrumentation(info: Info) -> None:
        try:
            record = _usage_record()
            model = record.router_name if record else None
            endpoint = info.modified_handler
            latency = record.latency if record else None
            if model and endpoint and latency is not None:
                metric.labels(
                    endpoint=endpoint,
                    model=model,
                    status_code=info.modified_status,
                ).observe(latency / 1000)
        except Exception:
            pass

    return instrumentation


def inference_ttft_milliseconds(metric_namespace: str = "") -> Callable[[Info], None]:
    metric_name = _build_metric_name(metric_namespace, "inference_ttft_milliseconds")
    metric = Histogram(
        metric_name,
        "Time to first token for streaming LLM responses in milliseconds.",
        labelnames=("endpoint", "model", "status_code"),
        buckets=(
            5,
            10,
            20,
            30,
            50,
            75,
            100,
            150,
            200,
            300,
            500,
            750,
            1000,
            1500,
            2000,
            3000,
            5000,
            7500,
            10000,
            15000,
            20000,
            25000,
            30000,
            45000,
            60000,
            75000,
            90000,
            105000,
            120000,
            135000,
            150000,
            165000,
            180000,
            210000,
            240000,
            270000,
            300000,
        ),
    )

    def instrumentation(info: Info) -> None:
        try:
            record = _usage_record()
            model = record.router_name if record else None
            endpoint = info.modified_handler
            ttft = record.ttft if record else None
            if model and endpoint and ttft is not None:
                metric.labels(endpoint=endpoint, model=model, status_code=info.modified_status).observe(ttft)
        except Exception:
            pass

    return instrumentation


def inference_output_tokens_per_second(metric_namespace: str = "") -> Callable[[Info], None]:
    metric_name = _build_metric_name(metric_namespace, "inference_output_tokens_per_second")
    metric = Histogram(
        metric_name,
        "Output generation speed in tokens per second (completion tokens / request duration, TTFT included).",
        labelnames=("endpoint", "model"),
        buckets=(5, 10, 20, 30, 50, 75, 85, 90, 95, 100, 105, 110, 115, 125, 150, 175, 200, 250, 300, 400, 500, 750, 1000),
    )

    def instrumentation(info: Info) -> None:
        try:
            record = _usage_record()
            model = record.router_name if record else None
            endpoint = info.modified_handler
            usage = record.usage if record else None
            latency = record.latency if record else None
            if model and endpoint and usage and latency and usage.completion_tokens:
                metric.labels(endpoint=endpoint, model=model).observe(usage.completion_tokens / (latency / 1000))
        except Exception:
            pass

    return instrumentation


def inference_tokens_total(metric_namespace: str = "") -> Callable[[Info], None]:
    metric_name = _build_metric_name(metric_namespace, "inference_tokens_total")
    metric = Counter(
        metric_name,
        "Total number of tokens consumed (prompt and completion).",
        labelnames=("endpoint", "model", "type"),
    )

    def instrumentation(info: Info) -> None:
        try:
            record = _usage_record()
            model = record.router_name if record else None
            endpoint = info.modified_handler
            usage = record.usage if record else None
            if model and endpoint and usage is not None:
                if usage.prompt_tokens:
                    metric.labels(endpoint=endpoint, model=model, type="prompt").inc(usage.prompt_tokens)
                if usage.completion_tokens:
                    metric.labels(endpoint=endpoint, model=model, type="completion").inc(usage.completion_tokens)
        except Exception:
            pass

    return instrumentation


async def check_can_read_metrics(
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
    monitoring_authorization: MonitoringAuthorization = Depends(_get_monitoring_authorization),
) -> None:
    # /metrics is served by the instrumentator, not by a use case: the OpenFGA check runs here, after AccessController.
    if not await monitoring_authorization.can_read_metrics(user_id=authenticated_user.id):
        raise UnauthorizedActionHTTPException(authenticated_user.id)


def setup_prometheus(app: FastAPI, metric_namespace: str = "ogl", include_in_schema: bool = True) -> None:
    app.instrumentator = (
        Instrumentator()
        .instrument(app=app)
        .add(
            metrics.default(metric_namespace=metric_namespace),
            inference_output_tokens_per_second(metric_namespace=metric_namespace),
            inference_requests_total(metric_namespace=metric_namespace),
            inference_requests_duration_seconds(metric_namespace=metric_namespace),
            inference_ttft_milliseconds(metric_namespace=metric_namespace),
            inference_tokens_total(metric_namespace=metric_namespace),
        )
        .expose(
            app,
            endpoint=EndpointRoute.METRICS,
            include_in_schema=include_in_schema,
            tags=[RouterName.MONITORING.title()],
            dependencies=[Security(dependency=AccessController()), Depends(dependency=check_can_read_metrics)],
        )
    )
