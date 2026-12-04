"""Hub de eventos em memória que alimenta as GraphQL Subscriptions.

O consumer do RabbitMQ roda em outra thread; o hub entrega cada evento na fila
asyncio de cada subscription aberta, de forma segura entre threads.
"""

import asyncio
import logging
import threading
from typing import Any

log = logging.getLogger("gateway.hub")

MAX_PER_CLIENT = 20   # cada aba abre 2 subscriptions (pedidos + promoções)
QUEUE_SIZE = 100

TOPICO_PEDIDO = "pedido"
TOPICO_PROMOCAO = "promocao"


class TooManyConnections(Exception):
    pass


def order_event(order: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Notificação enviada ao cliente: a mudança e o pedido completo (o front só faz upsert)."""
    return {
        "order_id": order["order_id"],
        "status": change["status"],
        "detalhe": change["detalhe"],
        "timestamp": change["timestamp"],
        "pedido": order,
    }


class Subscription:
    def __init__(self, client_id: str, topic: str, loop: asyncio.AbstractEventLoop,
                 maxsize: int = QUEUE_SIZE) -> None:
        self.client_id = client_id
        self.topic = topic
        self.loop = loop
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)


def _put_dropping_oldest(queue: asyncio.Queue, item: Any) -> None:
    """Executa no event loop. Cliente lento perde os eventos mais antigos
    (o estado atual dos pedidos é recuperável pela Query `pedidos`)."""
    while True:
        try:
            queue.put_nowait(item)
            return
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass


class EventHub:
    def __init__(self, max_per_client: int = MAX_PER_CLIENT) -> None:
        self._lock = threading.Lock()
        self._subs: dict[str, set[Subscription]] = {}
        self._max = max_per_client

    def count(self, client_id: str | None = None) -> int:
        with self._lock:
            if client_id is not None:
                return len(self._subs.get(client_id, ()))
            return sum(len(s) for s in self._subs.values())

    def subscribe(self, client_id: str, topic: str,
                  loop: asyncio.AbstractEventLoop | None = None) -> Subscription:
        """Deve ser chamado dentro do event loop (ou receber o loop)."""
        loop = loop or asyncio.get_running_loop()
        with self._lock:
            subs = self._subs.setdefault(client_id, set())
            if len(subs) >= self._max:
                raise TooManyConnections(client_id)
            sub = Subscription(client_id, topic, loop)
            subs.add(sub)
            return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            subs = self._subs.get(sub.client_id)
            if subs:
                subs.discard(sub)
                if not subs:
                    del self._subs[sub.client_id]

    def publish(self, client_id: str, topic: str, data: Any) -> int:
        """Seguro para chamar de qualquer thread. Retorna quantas subscriptions receberam."""
        with self._lock:
            targets = [s for s in self._subs.get(client_id, ()) if s.topic == topic]
        entregues = 0
        for sub in targets:
            try:
                sub.loop.call_soon_threadsafe(_put_dropping_oldest, sub.queue, data)
                entregues += 1
            except RuntimeError:  # loop já fechado
                self.unsubscribe(sub)
        return entregues
