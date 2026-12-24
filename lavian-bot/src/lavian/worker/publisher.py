"""The Celery application through which other processes send tasks to the worker."""

from typing import Final

from celery import Celery  # type: ignore[import-untyped]

from lavian.core.config import Settings
from lavian.worker.celery_app import broker_key_options, check_redis_url

BROKER_TIMEOUT_SECONDS: Final = 2
# One immediate retry, for a pooled connection that the broker has closed in the meantime.
PUBLISH_RETRY_POLICY: Final = {
    "max_retries": 1,
    "interval_start": 0,
    "interval_step": 0,
    "interval_max": 0,
}


def create_publisher(settings: Settings) -> Celery:
    """Create an application that only publishes. It connects on first use.

    Unlike the worker's application, it gives up after a few seconds: with Celery's defaults a
    broker that accepts connections but never answers would block the publishing thread for good.
    An unusable broker URL is reported here, without quoting it.
    """
    app = Celery(
        "lavian-publisher",
        broker=check_redis_url("CELERY_BROKER_URL", settings.celery_broker_url),
        set_as_current=False,
    )
    app.conf.update(
        task_ignore_result=True,
        task_publish_retry_policy=PUBLISH_RETRY_POLICY,
        broker_transport_options={
            **broker_key_options(settings),
            "socket_timeout": BROKER_TIMEOUT_SECONDS,
            "socket_connect_timeout": BROKER_TIMEOUT_SECONDS,
            # Otherwise the transport repeats failed connections on its own as well.
            "max_retries": 0,
        },
    )
    return app
