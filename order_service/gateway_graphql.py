"""Schema GraphQL do MS Principal (API Gateway), servido em /graphql.

Queries        produtos, categorias, pedidos, pedido, interesses
Mutations      criar_pedido, cancelar_pedido, registrar_interesse, cancelar_interesse
Subscriptions  pedido_atualizado (mudanças de estado do pedido)
               promocao_gerada   (promoções das categorias em que o cliente se inscreveu)
"""

import asyncio
import dataclasses
import logging
import re
from typing import Any, AsyncGenerator, TypeVar

import strawberry
from graphql import GraphQLError
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from events import PEDIDO_CRIADO, PEDIDO_EXCLUIDO, INTERESSE_PROMOCAO, INTERESSE_CANCELADO
from gateway_store import CANCELAVEIS, CANCELADO, APLICADO, DESCONHECIDO
from gateway_hub import TooManyConnections, TOPICO_PEDIDO, TOPICO_PROMOCAO
from inventory_client import InventoryUnavailable

log = logging.getLogger("gateway.graphql")

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_ITENS = 50
MAX_QTD = 100
MAX_CATEGORIAS = 20
MAX_TAM_CATEGORIA = 60


# ------------------------------------------------------------------ tipos

@strawberry.type
class Produto:
    id: int
    nome: str
    categoria: str
    preco: float
    quantidade: int


@strawberry.type
class ItemPedido:
    produto_id: int
    quantidade: int


@strawberry.input
class ItemPedidoInput:
    produto_id: int
    quantidade: int


@strawberry.type
class ItemConfirmado:
    produto_id: int
    nome: str
    categoria: str | None
    quantidade: int
    preco_unitario: float
    subtotal: float


@strawberry.type
class ItemFaltante:
    produto_id: int | None
    solicitado: int | None
    disponivel: int | None
    motivo: str


@strawberry.type
class HistoricoPedido:
    status: str
    detalhe: str
    timestamp: float = strawberry.field(description="Epoch em milissegundos.")


@strawberry.type
class Pedido:
    order_id: str
    client_id: str
    status: str
    itens: list[ItemPedido]
    valor_total: float | None
    itens_confirmados: list[ItemConfirmado] | None
    itens_faltantes: list[ItemFaltante] | None
    checkout_url: str | None
    nota_fiscal: str | None
    motivo: str | None
    criado_em: float
    atualizado_em: float
    historico: list[HistoricoPedido]


@strawberry.type(description="Uma mudança de estado de um pedido.")
class PedidoEvento:
    order_id: str
    status: str
    detalhe: str
    timestamp: float
    pedido: Pedido


@strawberry.type
class Promocao:
    promocao_id: str
    categoria: str
    produto: str
    desconto: int
    gerada_em: str


@strawberry.type
class InteressePromocao:
    client_id: str
    categorias: list[str]


# ------------------------------------------------------- conversão dict -> tipo

T = TypeVar("T")


def _build(cls: type[T], data: dict[str, Any]) -> T:
    return cls(**{f.name: data.get(f.name) for f in dataclasses.fields(cls)})


def _lista(cls: type[T], itens: list[dict[str, Any]] | None) -> list[T] | None:
    return None if itens is None else [_build(cls, i) for i in itens]


def to_pedido(o: dict[str, Any]) -> Pedido:
    return Pedido(
        order_id=o["order_id"], client_id=o["client_id"], status=o["status"],
        itens=[_build(ItemPedido, i) for i in o["itens"]],
        valor_total=o.get("valor_total"),
        itens_confirmados=_lista(ItemConfirmado, o.get("itens_confirmados")),
        itens_faltantes=[
            ItemFaltante(produto_id=f.get("produto_id"), solicitado=f.get("solicitado"),
                         disponivel=f.get("disponivel"), motivo=str(f.get("motivo") or ""))
            for f in o["itens_faltantes"]
        ] if o.get("itens_faltantes") is not None else None,
        checkout_url=o.get("checkout_url"), nota_fiscal=o.get("nota_fiscal"), motivo=o.get("motivo"),
        criado_em=o["criado_em"], atualizado_em=o["atualizado_em"],
        historico=[_build(HistoricoPedido, h) for h in o["historico"]],
    )


def to_pedido_evento(e: dict[str, Any]) -> PedidoEvento:
    return PedidoEvento(order_id=e["order_id"], status=e["status"], detalhe=e["detalhe"],
                        timestamp=e["timestamp"], pedido=to_pedido(e["pedido"]))


# --------------------------------------------------------------- auxiliares

def _state(info: Info):
    # Em HTTP o contexto traz o Request; em WebSocket, o próprio WebSocket. Ambos têm .app
    return info.context["request"].app.state


def _erro(mensagem: str, code: str) -> GraphQLError:
    return GraphQLError(mensagem, extensions={"code": code})


def _validar_client_id(client_id: str) -> str:
    if not CLIENT_ID_RE.match(client_id or ""):
        raise _erro("client_id inválido (use 1-64 caracteres: letras, números, _ ou -)", "BAD_USER_INPUT")
    return client_id


def _validar_categorias(categorias: list[str]) -> list[str]:
    limpas = list(dict.fromkeys(c.strip() for c in categorias if c.strip()))
    if not limpas:
        raise _erro("Informe ao menos uma categoria", "BAD_USER_INPUT")
    if len(limpas) > MAX_CATEGORIAS or any(len(c) > MAX_TAM_CATEGORIA for c in limpas):
        raise _erro("Categorias demais ou nome de categoria longo demais", "BAD_USER_INPUT")
    return limpas


async def _publicar(info: Info, routing_key: str, payload: dict[str, Any]) -> None:
    """Publica no RabbitMQ fora do event loop (pika é bloqueante)."""
    await asyncio.to_thread(_state(info).publish, routing_key, payload)


def _pedido_do_cliente(info: Info, client_id: str, order_id: str) -> dict[str, Any]:
    order = _state(info).store.get(order_id)
    if order is None:
        raise _erro("Pedido não encontrado", "NOT_FOUND")
    if order["client_id"] != client_id:
        raise _erro("Pedido pertence a outro cliente", "FORBIDDEN")
    return order


# ------------------------------------------------------------------ queries

@strawberry.type
class Query:
    @strawberry.field(description="Produtos disponíveis em estoque (consultados no MS Estoque via GraphQL).")
    async def produtos(self, info: Info) -> list[Produto]:
        try:
            dados = await _state(info).inventory.produtos()
        except InventoryUnavailable as exc:
            raise _erro(str(exc), "SERVICE_UNAVAILABLE")
        return [_build(Produto, p) for p in dados]

    @strawberry.field(description="Categorias de produtos (para o cadastro de interesse em promoções).")
    async def categorias(self, info: Info) -> list[str]:
        try:
            return await _state(info).inventory.categorias()
        except InventoryUnavailable as exc:
            raise _erro(str(exc), "SERVICE_UNAVAILABLE")

    @strawberry.field(description="Pedidos do cliente, do mais recente para o mais antigo.")
    def pedidos(self, info: Info, client_id: str) -> list[Pedido]:
        _validar_client_id(client_id)
        return [to_pedido(o) for o in _state(info).store.list_by_client(client_id)]

    @strawberry.field
    def pedido(self, info: Info, client_id: str, order_id: str) -> Pedido:
        _validar_client_id(client_id)
        return to_pedido(_pedido_do_cliente(info, client_id, order_id))

    @strawberry.field(description="Categorias de promoção em que o cliente está inscrito.")
    def interesses(self, info: Info, client_id: str) -> list[str]:
        _validar_client_id(client_id)
        return _state(info).interests.get(client_id)


# ---------------------------------------------------------------- mutations

@strawberry.type
class Mutation:
    @strawberry.mutation(description="Cria o pedido e publica pedido.criado. O andamento chega pela subscription.")
    async def criar_pedido(self, info: Info, client_id: str, itens: list[ItemPedidoInput]) -> Pedido:
        _validar_client_id(client_id)
        if not 1 <= len(itens) <= MAX_ITENS:
            raise _erro(f"O pedido deve ter de 1 a {MAX_ITENS} itens", "BAD_USER_INPUT")
        if any(i.produto_id < 1 or not 1 <= i.quantidade <= MAX_QTD for i in itens):
            raise _erro(f"Item inválido (produto_id >= 1 e quantidade entre 1 e {MAX_QTD})", "BAD_USER_INPUT")

        state = _state(info)
        lista = [{"produto_id": i.produto_id, "quantidade": i.quantidade} for i in itens]
        order = state.store.create(client_id, lista)
        try:
            await _publicar(info, PEDIDO_CRIADO, {
                "order_id": order["order_id"], "client_id": client_id, "itens": lista,
            })
        except Exception:
            log.exception("falha ao publicar pedido.criado")
            state.store.discard(order["order_id"])
            raise _erro("Mensageria indisponível. Tente novamente.", "SERVICE_UNAVAILABLE")
        return to_pedido(order)

    @strawberry.mutation(description="Cancela o pedido (antes do pagamento aprovado) e publica pedido.excluido.")
    async def cancelar_pedido(self, info: Info, client_id: str, order_id: str) -> Pedido:
        _validar_client_id(client_id)
        _pedido_do_cliente(info, client_id, order_id)
        store = _state(info).store
        resultado, pedido, anterior = store.transition(
            order_id, CANCELADO, CANCELAVEIS, "Pedido cancelado pelo cliente", notify=False,
            motivo="cancelado pelo cliente",
        )
        if resultado == DESCONHECIDO:
            raise _erro("Pedido não encontrado", "NOT_FOUND")
        if resultado != APLICADO:
            raise _erro(f"Pedido não pode ser cancelado no estado {pedido['status']}", "CONFLICT")
        try:
            await _publicar(info, PEDIDO_EXCLUIDO, {"order_id": order_id, "motivo": "cancelado pelo cliente"})
        except Exception:
            log.exception("falha ao publicar pedido.excluido")
            store.rollback(order_id, anterior)
            raise _erro("Mensageria indisponível. O pedido não foi cancelado.", "SERVICE_UNAVAILABLE")
        store.announce(order_id)
        return to_pedido(store.get(order_id))

    @strawberry.mutation(description="Registra interesse em promoções das categorias e publica interesse.promocao.")
    async def registrar_interesse(self, info: Info, client_id: str, categorias: list[str]) -> InteressePromocao:
        _validar_client_id(client_id)
        cats = _validar_categorias(categorias)
        interests = _state(info).interests
        anteriores = interests.get(client_id)
        # Registra antes de publicar: a oferta de boas-vindas pode voltar muito rápido
        atuais = interests.register(client_id, cats)
        try:
            await _publicar(info, INTERESSE_PROMOCAO, {"client_id": client_id, "categorias": cats})
        except Exception:
            log.exception("falha ao publicar interesse.promocao")
            interests.replace(client_id, anteriores)
            raise _erro("Mensageria indisponível. Tente novamente.", "SERVICE_UNAVAILABLE")
        return InteressePromocao(client_id=client_id, categorias=atuais)

    @strawberry.mutation(description="Cancela o interesse nas categorias informadas (ou em todas, se omitidas).")
    async def cancelar_interesse(
        self, info: Info, client_id: str, categorias: list[str] | None = None,
    ) -> InteressePromocao:
        _validar_client_id(client_id)
        cats = None if categorias is None else _validar_categorias(categorias)
        interests = _state(info).interests
        anteriores = interests.get(client_id)
        restantes = interests.cancel(client_id, cats)
        try:
            await _publicar(info, INTERESSE_CANCELADO, {"client_id": client_id, "categorias": cats})
        except Exception:
            log.exception("falha ao publicar interesse.cancelado")
            interests.replace(client_id, anteriores)
            raise _erro("Mensageria indisponível. Tente novamente.", "SERVICE_UNAVAILABLE")
        return InteressePromocao(client_id=client_id, categorias=restantes)


# ------------------------------------------------------------ subscriptions

async def _escutar(info: Info, client_id: str, topico: str) -> AsyncGenerator[dict[str, Any], None]:
    _validar_client_id(client_id)
    hub = _state(info).hub
    try:
        sub = hub.subscribe(client_id, topico)
    except TooManyConnections:
        raise _erro("Conexões demais para este cliente", "TOO_MANY_CONNECTIONS")
    try:
        while True:
            yield await sub.queue.get()
    finally:
        hub.unsubscribe(sub)


@strawberry.type
class Subscription:
    @strawberry.subscription(description=(
        "Cada mudança de estado dos pedidos do cliente: estoque confirmado, pagamento "
        "aprovado/recusado, pedido enviado, cancelado..."
    ))
    async def pedido_atualizado(self, info: Info, client_id: str) -> AsyncGenerator[PedidoEvento, None]:
        async for evento in _escutar(info, client_id, TOPICO_PEDIDO):
            yield to_pedido_evento(evento)

    @strawberry.subscription(description="Promoções novas das categorias em que o cliente se inscreveu.")
    async def promocao_gerada(self, info: Info, client_id: str) -> AsyncGenerator[Promocao, None]:
        async for promo in _escutar(info, client_id, TOPICO_PROMOCAO):
            yield _build(Promocao, promo)


class _Schema(strawberry.Schema):
    def process_errors(self, errors, execution_context=None):
        """Loga só erros inesperados; erros de negócio (com `code`) vão apenas para o cliente."""
        inesperados = [e for e in errors if "code" not in (e.extensions or {})]
        super().process_errors(inesperados, execution_context)


schema = _Schema(
    query=Query, mutation=Mutation, subscription=Subscription,
    config=StrawberryConfig(auto_camel_case=False),
)
