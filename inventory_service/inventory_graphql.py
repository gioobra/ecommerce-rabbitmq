"""Schema GraphQL do MS Estoque: consultado pelo MS Principal (API Gateway)."""

import strawberry
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info


@strawberry.type(description="Produto do catálogo com a quantidade em estoque.")
class Produto:
    id: int
    nome: str
    categoria: str
    preco: float
    quantidade: int


def _repo(info: Info):
    return info.context["request"].app.state.repo


@strawberry.type
class Query:
    @strawberry.field(description="Produtos com quantidade disponível em estoque.")
    def produtos(self, info: Info) -> list[Produto]:
        return [Produto(**p) for p in _repo(info).list_available()]

    @strawberry.field(description="Categorias de produtos cadastradas.")
    def categorias(self, info: Info) -> list[str]:
        return _repo(info).list_categories()


schema = strawberry.Schema(query=Query, config=StrawberryConfig(auto_camel_case=False))
