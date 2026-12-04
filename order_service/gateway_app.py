"""MS Principal / API Gateway: um único endpoint GraphQL (/graphql) + consumer RabbitMQ.

Queries e Mutations via HTTP POST; Subscriptions via WebSocket (protocolo graphql-transport-ws).

Execução (na raiz do projeto):
    python -m uvicorn order_service.gateway_app:app --port 8000
"""

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
BASE_DIR = HERE.parent
sys.path.insert(0, str(BASE_DIR / "shared"))
sys.path.insert(0, str(HERE))

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from strawberry.fastapi import GraphQLRouter
from strawberry.subscriptions import GRAPHQL_TRANSPORT_WS_PROTOCOL, GRAPHQL_WS_PROTOCOL

from utils import ensure_keys
import messaging as m
from gateway_store import OrderStore
from gateway_handlers import make_handler
from gateway_hub import EventHub, order_event, TOPICO_PEDIDO, TOPICO_PROMOCAO
from gateway_interests import InterestStore
from gateway_graphql import schema
from inventory_client import InventoryClient

SERVICE_NAME = "order"
log = logging.getLogger("gateway")


def _no_publish(routing_key: str, payload: dict[str, Any]) -> None:
    return None


def create_app(
    store: OrderStore | None = None,
    publish: Callable[[str, dict[str, Any]], Any] | None = None,
    inventory_url: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    enable_messaging: bool = True,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        m.configure_logging()
        publisher = None
        if enable_messaging:
            private_key = ensure_keys(SERVICE_NAME, BASE_DIR)
            publisher = m.Publisher(SERVICE_NAME, private_key)
            app.state.publish = publisher.publish
            m.start_consumer_thread(
                SERVICE_NAME, BASE_DIR,
                make_handler(app.state.store, publisher.publish, on_promocao=entregar_promocao),
            )
            log.info("API Gateway no ar (GraphQL em /graphql + consumer)")
        yield
        if publisher:
            publisher.close()
        await app.state.inventory.aclose()

    app = FastAPI(title="API Gateway (GraphQL)", lifespan=lifespan)

    origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in origins],
                       allow_methods=["*"], allow_headers=["*"])

    app.state.store = store or OrderStore()
    app.state.publish = publish or _no_publish
    app.state.inventory = InventoryClient(
        inventory_url or os.getenv("INVENTORY_URL", "http://localhost:8001"),
        http_client or httpx.AsyncClient(timeout=3.0),
    )
    app.state.hub = EventHub()
    app.state.interests = InterestStore()

    # Subscription de pedidos: cada mudança de estado vira um evento para o dono do pedido
    app.state.store.add_listener(
        lambda order, change: app.state.hub.publish(order["client_id"], TOPICO_PEDIDO, order_event(order, change))
    )

    def entregar_promocao(promo: dict[str, Any]) -> None:
        """Subscription de promoções: entrega só a quem se inscreveu na categoria."""
        categoria = str(promo.get("categoria") or "")
        clientes = app.state.interests.clients_for(categoria)
        conexoes = sum(app.state.hub.publish(cid, TOPICO_PROMOCAO, promo) for cid in clientes)
        log.info("promoção %s (%s) -> %d cliente(s) inscrito(s), %d conexão(ões) ativa(s)",
                 promo.get("promocao_id"), categoria, len(clientes), conexoes)

    app.state.entregar_promocao = entregar_promocao

    app.include_router(
        GraphQLRouter(schema, subscription_protocols=[GRAPHQL_TRANSPORT_WS_PROTOCOL, GRAPHQL_WS_PROTOCOL]),
        prefix="/graphql",
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
