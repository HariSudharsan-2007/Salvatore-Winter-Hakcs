"""CloudWatch metrics in the BandKamra namespace (blueprint 19.3). Never raises: metrics must not break a request."""
import os

from aws_lambda_powertools.metrics import MetricUnit, single_metric


def emit(name: str, value=1, unit: str = "Count", demo: bool = False, **dimensions) -> None:
    try:
        with single_metric(name=name, unit=MetricUnit(unit), value=value,
                           namespace=os.environ.get("POWERTOOLS_METRICS_NAMESPACE", "BandKamra")) as metric:
            metric.add_dimension(name="env", value=os.environ.get("ENV", "dev"))
            metric.add_dimension(name="demo", value=str(bool(demo)).lower())
            for key, val in dimensions.items():
                metric.add_dimension(name=key, value=str(val))
    except Exception:  # noqa: BLE001
        pass
