"""Ponto de entrada do MS Promoções.

Consome interesse.promocao / interesse.cancelado e publica promocao.gerada no RabbitMQ,
tanto como oferta de boas-vindas quanto em um ciclo periódico.
"""

import logging
import os
import signal
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE_DIR = HERE.parent
sys.path.insert(0, str(BASE_DIR / "shared"))
sys.path.insert(0, str(HERE))

from utils import ensure_keys
import messaging as m
from promotion_repository import PromotionRepository
from promotion_handlers import PromotionEngine, make_handler

SERVICE_NAME = "promotion"
log = logging.getLogger("promotion")


def main() -> None:
    m.configure_logging()
    repo = PromotionRepository()

    private_key = ensure_keys(SERVICE_NAME, BASE_DIR)
    publisher = m.Publisher(SERVICE_NAME, private_key)
    engine = PromotionEngine(repo=repo, publish=publisher.publish)

    m.start_consumer_thread(SERVICE_NAME, BASE_DIR, make_handler(repo, engine=engine))

    stop_event = threading.Event()

    def _signal_handler(sig, frame):
        log.info("Sinal %d recebido. Encerrando MS Promoções...", sig)
        stop_event.set()

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    intervalo = float(os.getenv("PROMOTION_INTERVAL_SECONDS", "20"))
    log.info(
        "MS Promoções ativo. Escutando interesses e publicando 'promocao.gerada' a cada %.1fs.",
        intervalo,
    )

    try:
        while not stop_event.wait(timeout=intervalo):
            if not repo.list_categories_with_subscribers():
                log.debug("Nenhum cliente inscrito ainda. Aguardando inscrições...")
                continue
            try:
                engine.generate_and_publish()
            except Exception as exc:
                log.warning("Falha ao publicar promoção periódica: %s", exc)
    except KeyboardInterrupt:
        log.info("Encerrando MS Promoções (KeyboardInterrupt).")
    finally:
        publisher.close()
        log.info("MS Promoções encerrado com sucesso.")


if __name__ == "__main__":
    main()
