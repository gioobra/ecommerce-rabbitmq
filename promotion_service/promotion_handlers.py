"""Motor de geração de promoções e handlers dos eventos recebidos pelo MS Promoções.

As promoções geradas são publicadas no RabbitMQ (promocao.gerada). Quem decide para
quais clientes conectados entregá-las é o MS Principal, via GraphQL Subscription.
"""

import logging
import random
import time
import uuid
from typing import Any, Callable

from events import INTERESSE_PROMOCAO, INTERESSE_CANCELADO, PROMOCAO_GERADA
from promotion_repository import PromotionRepository

log = logging.getLogger("promotion_handlers")

Publish = Callable[[str, dict[str, Any]], Any]

DEFAULT_CATALOG: dict[str, list[str]] = {
    "Computadores": ["Notebook Gamer", "Notebook Ultrafino"],
    "Periféricos": ["Mouse Óptico", "Teclado Mecânico", "Headset 7.1", "Webcam Full HD"],
    "Monitores": ["Monitor 24pol IPS", "Monitor Gamer 144Hz"],
}

DESCONTOS_POSSIVEIS = [10, 15, 20, 25, 30, 40, 50]


class PromotionEngine:
    def __init__(
        self,
        repo: PromotionRepository,
        publish: Publish,
        catalogo: dict[str, list[str]] | None = None,
    ) -> None:
        self.repo = repo
        self.publish = publish
        self.catalogo = catalogo or DEFAULT_CATALOG

    def generate_promotion(self, categoria: str | None = None) -> dict[str, Any]:
        """Sorteia uma categoria (priorizando categorias com inscritos), produto e desconto."""
        if not categoria:
            categorias_com_inscritos = self.repo.list_categories_with_subscribers()
            if categorias_com_inscritos and random.random() < 0.8:
                # 80% das vezes sorteia uma categoria que já tem clientes aguardando ofertas
                categoria = random.choice(categorias_com_inscritos)
            else:
                categoria = random.choice(list(self.catalogo.keys()))

        produtos = self.catalogo.get(categoria) or ["Produto Promocional"]
        return {
            "promocao_id": f"PROMO-{uuid.uuid4().hex[:8].upper()}",
            "categoria": categoria,
            "produto": random.choice(produtos),
            "desconto": random.choice(DESCONTOS_POSSIVEIS),
            "gerada_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def generate_and_publish(self, categoria: str | None = None) -> dict[str, Any]:
        """Gera uma promoção e publica promocao.gerada no RabbitMQ."""
        promo = self.generate_promotion(categoria)
        self.publish(PROMOCAO_GERADA, promo)
        log.info(
            "[PROMOÇÃO GERADA] %s: %s com %d%% OFF (categoria %s)",
            promo["promocao_id"], promo["produto"], promo["desconto"], promo["categoria"],
        )
        return promo


def _categorias(valor: Any) -> list[str] | None:
    if not isinstance(valor, list):
        return None
    cats = [str(c).strip() for c in valor if str(c).strip()]
    return cats or None


def make_handler(repo: PromotionRepository, engine: PromotionEngine | None = None):
    """Handler dos eventos interesse.promocao e interesse.cancelado."""

    def handler(event_type: str, payload: dict[str, Any], envelope: dict[str, Any]) -> None:
        client_id = str(payload.get("client_id") or "").strip()
        if not client_id:
            log.warning("Evento %s sem client_id; descartado", event_type)
            return

        if event_type == INTERESSE_PROMOCAO:
            categorias = _categorias(payload.get("categorias"))
            if not categorias:
                log.warning("Evento %s sem categorias válidas (cliente %s)", event_type, client_id)
                return
            salvas = repo.save_interests(client_id, categorias)
            log.info("[INTERESSE REGISTRADO] Cliente '%s' em: %s", client_id, salvas)

            # Oferta de boas-vindas imediata na primeira categoria de interesse
            if engine and salvas:
                try:
                    engine.generate_and_publish(salvas[0])
                except Exception as exc:
                    log.warning("Erro ao publicar oferta de boas-vindas: %s", exc)

        elif event_type == INTERESSE_CANCELADO:
            # categorias ausente/nula = cancelar todas as inscrições do cliente
            categorias = _categorias(payload.get("categorias"))
            removidas = repo.remove_interests(client_id, categorias)
            log.info(
                "[INTERESSE CANCELADO] Cliente '%s': %s (%d removida(s))",
                client_id, categorias or "todas as categorias", removidas,
            )

        else:
            log.debug("Evento ignorado: %s", event_type)

    return handler
