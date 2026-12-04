"""Cliente GraphQL do MS Estoque, usado pelo MS Principal."""

from typing import Any

import httpx

PRODUTOS_QUERY = """
query ProdutosDisponiveis {
  produtos { id nome categoria preco quantidade }
}
"""

CATEGORIAS_QUERY = """
query Categorias {
  categorias
}
"""


class InventoryUnavailable(Exception):
    """MS Estoque fora do ar ou com resposta inválida."""


class InventoryClient:
    def __init__(self, base_url: str, http: httpx.AsyncClient) -> None:
        self.endpoint = base_url.rstrip("/") + "/graphql"
        self.http = http

    async def query(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            resp = await self.http.post(self.endpoint, json={"query": query, "variables": variables or {}})
        except httpx.HTTPError as exc:
            raise InventoryUnavailable("Serviço de estoque indisponível") from exc
        try:
            body = resp.json()
        except ValueError as exc:
            raise InventoryUnavailable("Resposta inválida do serviço de estoque") from exc
        if resp.status_code != 200 or body.get("errors") or not isinstance(body.get("data"), dict):
            raise InventoryUnavailable("Resposta inválida do serviço de estoque")
        return body["data"]

    async def produtos(self) -> list[dict[str, Any]]:
        return (await self.query(PRODUTOS_QUERY))["produtos"]

    async def categorias(self) -> list[str]:
        return (await self.query(CATEGORIAS_QUERY))["categorias"]

    async def aclose(self) -> None:
        await self.http.aclose()
