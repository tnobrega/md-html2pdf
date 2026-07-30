"""Entrypoint do worker de renderização: consome a fila do Redis."""

from redis import Redis
from rq import Queue, Worker

from app.config import get_settings
from app.jobs import QUEUE_NAME


def main() -> None:
    settings = get_settings()
    redis = Redis.from_url(settings.redis_url)
    worker = Worker([Queue(QUEUE_NAME, connection=redis)], connection=redis)
    worker.work()


if __name__ == "__main__":
    main()
