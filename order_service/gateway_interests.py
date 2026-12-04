"""Categorias de promoção em que cada cliente se inscreveu.

O MS Principal usa este registro para filtrar a entrega de promocao.gerada pela
Subscription `promocao_gerada`: cada cliente só recebe promoções das suas categorias.
"""

import threading


class InterestStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        # client_id -> {categoria em minúsculas: nome original}
        self._interesses: dict[str, dict[str, str]] = {}

    def get(self, client_id: str) -> list[str]:
        with self._lock:
            return sorted(self._interesses.get(client_id, {}).values())

    def register(self, client_id: str, categorias: list[str]) -> list[str]:
        """Acrescenta categorias ao cliente. Retorna todas as categorias atuais dele."""
        with self._lock:
            atuais = self._interesses.setdefault(client_id, {})
            for cat in categorias:
                atuais[cat.lower()] = cat
            return sorted(atuais.values())

    def cancel(self, client_id: str, categorias: list[str] | None = None) -> list[str]:
        """Remove as categorias informadas (ou todas, se None). Retorna as que sobraram."""
        with self._lock:
            atuais = self._interesses.get(client_id, {})
            if categorias is None:
                atuais.clear()
            else:
                for cat in categorias:
                    atuais.pop(cat.lower(), None)
            if not atuais:
                self._interesses.pop(client_id, None)
            return sorted(atuais.values())

    def replace(self, client_id: str, categorias: list[str]) -> None:
        """Restaura o estado anterior de um cliente (desfaz uma operação cuja publicação falhou)."""
        with self._lock:
            if categorias:
                self._interesses[client_id] = {c.lower(): c for c in categorias}
            else:
                self._interesses.pop(client_id, None)

    def clients_for(self, categoria: str) -> list[str]:
        """Clientes inscritos na categoria (comparação sem diferenciar maiúsculas)."""
        chave = categoria.lower()
        with self._lock:
            return [cid for cid, cats in self._interesses.items() if chave in cats]
