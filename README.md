# ecommerce-rabbitmq
Backend de e-commerce baseado em microsserviços e Arquitetura Orientada a Eventos (EDA) utilizando RabbitMQ. Projeto prático de Sistemas Distribuídos.

## Como rodar

```bash
pip install -r requirements.txt
npm --prefix frontend install
./dev.sh            # RabbitMQ (Docker) + todos os microsserviços + frontend
```

## Comunicação entre os serviços

| De → Para | Protocolo |
|---|---|
| Frontend → MS Principal (API Gateway) | GraphQL em `http://localhost:8000/graphql`: Queries e Mutations por HTTP, Subscriptions por WebSocket (`graphql-transport-ws`) |
| MS Principal → MS Estoque | GraphQL em `http://localhost:8001/graphql` (o MS Principal é cliente GraphQL) |
| Entre microsserviços | Eventos assíncronos no RabbitMQ (exchange `eCommerce`), assinados com RSA |
| MS Pagamento ↔ Mock de Pagamento | REST + Webhook |

Abrir `http://localhost:8000/graphql` no navegador mostra o GraphiQL para explorar o schema.

### API GraphQL do MS Principal

| Tipo | Operação | Descrição |
|---|---|---|
| Query | `produtos` | Produtos disponíveis em estoque (consulta o MS Estoque via GraphQL) |
| Query | `categorias` | Categorias de produtos |
| Query | `pedidos(client_id)` / `pedido(client_id, order_id)` | Pedidos do cliente |
| Query | `interesses(client_id)` | Categorias de promoção em que o cliente está inscrito |
| Mutation | `criar_pedido(client_id, itens)` | Cria o pedido e publica `pedido.criado` |
| Mutation | `cancelar_pedido(client_id, order_id)` | Cancela o pedido e publica `pedido.excluido` |
| Mutation | `registrar_interesse(client_id, categorias)` | Publica `interesse.promocao` |
| Mutation | `cancelar_interesse(client_id, categorias?)` | Publica `interesse.cancelado` (sem categorias = todas) |
| Subscription | `pedido_atualizado(client_id)` | Cada mudança de estado do pedido (estoque confirmado, pagamento aprovado/recusado, enviado...) |
| Subscription | `promocao_gerada(client_id)` | Promoções novas, só das categorias em que o cliente se inscreveu |

### Promoções

O MS Promoções consome `interesse.promocao` / `interesse.cancelado` e publica `promocao.gerada`
no RabbitMQ (oferta de boas-vindas ao se inscrever e uma nova a cada `PROMOTION_INTERVAL_SECONDS`).
O MS Principal consome `promocao.gerada` e entrega pela subscription `promocao_gerada` apenas aos
clientes inscritos na categoria.
