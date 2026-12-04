"""MS Estoque: API GraphQL (FastAPI + Strawberry) + consumer de eventos (RabbitMQ) no mesmo processo.

Execução (na raiz do projeto):
    uvicorn inventory_service.inventory_app:app --port 8001
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE_DIR = HERE.parent
sys.path.insert(0, str(BASE_DIR / "shared"))
sys.path.insert(0, str(HERE))

from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter

from utils import ensure_keys
import messaging as m
from inventory_repository import InventoryRepository
from inventory_handlers import make_handler
from inventory_graphql import schema

SERVICE_NAME = "inventory"
log = logging.getLogger("inventory")


def create_app(repo: InventoryRepository | None = None, enable_messaging: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        m.configure_logging()
        if app.state.repo is None:
            app.state.repo = InventoryRepository()
        publisher = None
        if enable_messaging:
            private_key = ensure_keys(SERVICE_NAME, BASE_DIR)
            publisher = m.Publisher(SERVICE_NAME, private_key)
            m.start_consumer_thread(SERVICE_NAME, BASE_DIR, make_handler(app.state.repo, publisher.publish))
            log.info("MS Estoque no ar (GraphQL + consumer)")
        yield
        if publisher:
            publisher.close()

    app = FastAPI(title="MS Estoque", lifespan=lifespan)
    app.state.repo = repo

    # Query GraphQL consumida pelo MS Principal (produtos disponíveis e categorias)
    app.include_router(GraphQLRouter(schema), prefix="/graphql")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()