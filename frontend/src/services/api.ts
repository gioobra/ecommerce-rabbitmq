import { createClient, type Client } from "graphql-ws";
import type { Produto, ItemPedidoInput } from "../types/inventory";
import type { Pedido, PedidoEventData } from "../types/order";
import type { Promocao } from "../types/promocao";

// Único endpoint do MS Principal: Queries/Mutations por HTTP, Subscriptions por WebSocket
const GRAPHQL_HTTP_URL: string =
  import.meta.env.VITE_GRAPHQL_URL ?? "http://localhost:8000/graphql";
const GRAPHQL_WS_URL = GRAPHQL_HTTP_URL.replace(/^http/, "ws");

const PEDIDO_FRAGMENT = `
fragment PedidoCampos on Pedido {
  order_id client_id status valor_total checkout_url nota_fiscal motivo criado_em atualizado_em
  itens { produto_id quantidade }
  itens_confirmados { produto_id nome categoria quantidade preco_unitario subtotal }
  itens_faltantes { produto_id solicitado disponivel motivo }
  historico { status detalhe timestamp }
}`;

interface GraphQLResposta<T> {
  data?: T | null;
  errors?: Array<{ message: string }>;
}

async function gql<T>(query: string, variables: Record<string, unknown> = {}): Promise<T> {
  const response = await fetch(GRAPHQL_HTTP_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, variables }),
  });

  let corpo: GraphQLResposta<T>;
  try {
    corpo = await response.json();
  } catch {
    throw new Error(`Erro na API GraphQL: status ${response.status}`);
  }
  if (corpo.errors?.length) {
    throw new Error(corpo.errors.map((e) => e.message).join("; "));
  }
  if (!corpo.data) {
    throw new Error(`Resposta GraphQL sem dados (status ${response.status})`);
  }
  return corpo.data;
}

// ------------------------------------------------------------------ Queries

export async function buscarProdutos(): Promise<Produto[]> {
  const data = await gql<{ produtos: Produto[] }>(
    `query { produtos { id nome categoria preco quantidade } }`
  );
  return data.produtos;
}

export async function buscarCategorias(): Promise<string[]> {
  const data = await gql<{ categorias: string[] }>(`query { categorias }`);
  return data.categorias;
}

export async function buscarPedidos(clientId: string): Promise<Pedido[]> {
  const data = await gql<{ pedidos: Pedido[] }>(
    `query Pedidos($client_id: String!) { pedidos(client_id: $client_id) { ...PedidoCampos } }
     ${PEDIDO_FRAGMENT}`,
    { client_id: clientId }
  );
  return data.pedidos;
}

export async function buscarInteresses(clientId: string): Promise<string[]> {
  const data = await gql<{ interesses: string[] }>(
    `query Interesses($client_id: String!) { interesses(client_id: $client_id) }`,
    { client_id: clientId }
  );
  return data.interesses;
}

// ---------------------------------------------------------------- Mutations

export async function criarPedido(clientId: string, itens: ItemPedidoInput[]): Promise<Pedido> {
  const data = await gql<{ criar_pedido: Pedido }>(
    `mutation CriarPedido($client_id: String!, $itens: [ItemPedidoInput!]!) {
       criar_pedido(client_id: $client_id, itens: $itens) { ...PedidoCampos }
     }
     ${PEDIDO_FRAGMENT}`,
    { client_id: clientId, itens }
  );
  return data.criar_pedido;
}

export async function cancelarPedido(orderId: string, clientId: string): Promise<Pedido> {
  const data = await gql<{ cancelar_pedido: Pedido }>(
    `mutation CancelarPedido($client_id: String!, $order_id: String!) {
       cancelar_pedido(client_id: $client_id, order_id: $order_id) { ...PedidoCampos }
     }
     ${PEDIDO_FRAGMENT}`,
    { client_id: clientId, order_id: orderId }
  );
  return data.cancelar_pedido;
}

/** Registra interesse nas categorias. Retorna todas as categorias inscritas do cliente. */
export async function registrarInteresse(clientId: string, categorias: string[]): Promise<string[]> {
  const data = await gql<{ registrar_interesse: { categorias: string[] } }>(
    `mutation RegistrarInteresse($client_id: String!, $categorias: [String!]!) {
       registrar_interesse(client_id: $client_id, categorias: $categorias) { categorias }
     }`,
    { client_id: clientId, categorias }
  );
  return data.registrar_interesse.categorias;
}

/** Cancela o interesse nas categorias (ou em todas, se omitidas). Retorna as que sobraram. */
export async function cancelarInteresse(clientId: string, categorias?: string[]): Promise<string[]> {
  const data = await gql<{ cancelar_interesse: { categorias: string[] } }>(
    `mutation CancelarInteresse($client_id: String!, $categorias: [String!]) {
       cancelar_interesse(client_id: $client_id, categorias: $categorias) { categorias }
     }`,
    { client_id: clientId, categorias: categorias ?? null }
  );
  return data.cancelar_interesse.categorias;
}

// ------------------------------------------------------------ Subscriptions

let wsClient: Client | null = null;
const ouvintesConexao = new Set<(conectado: boolean) => void>();

function getWsClient(): Client {
  if (!wsClient) {
    wsClient = createClient({
      url: GRAPHQL_WS_URL,
      retryAttempts: Infinity,
      shouldRetry: () => true,
      keepAlive: 10_000,
    });
    wsClient.on("connected", () => ouvintesConexao.forEach((fn) => fn(true)));
    wsClient.on("closed", () => ouvintesConexao.forEach((fn) => fn(false)));
  }
  return wsClient;
}

/** Avisa quando o WebSocket das subscriptions conecta/desconecta. Retorna a função de remoção. */
export function observarConexao(fn: (conectado: boolean) => void): () => void {
  ouvintesConexao.add(fn);
  return () => ouvintesConexao.delete(fn);
}

function assinar<T>(
  query: string,
  variables: Record<string, unknown>,
  campo: string,
  onDado: (dado: T) => void,
  onErro?: (erro: unknown) => void
): () => void {
  return getWsClient().subscribe<Record<string, T>>(
    { query, variables },
    {
      next: (resultado) => {
        if (resultado.errors?.length) onErro?.(resultado.errors);
        const dado = resultado.data?.[campo];
        if (dado) onDado(dado);
      },
      error: (erro) => onErro?.(erro),
      complete: () => {},
    }
  );
}

/** Subscription de pedidos: cada mudança de estado dos pedidos do cliente. */
export function assinarPedidos(
  clientId: string,
  onEvento: (evento: PedidoEventData) => void,
  onErro?: (erro: unknown) => void
): () => void {
  return assinar<PedidoEventData>(
    `subscription PedidoAtualizado($client_id: String!) {
       pedido_atualizado(client_id: $client_id) {
         order_id status detalhe timestamp
         pedido { ...PedidoCampos }
       }
     }
     ${PEDIDO_FRAGMENT}`,
    { client_id: clientId },
    "pedido_atualizado",
    onEvento,
    onErro
  );
}

/** Subscription de promoções: só chegam as das categorias em que o cliente se inscreveu. */
export function assinarPromocoes(
  clientId: string,
  onPromocao: (promocao: Promocao) => void,
  onErro?: (erro: unknown) => void
): () => void {
  return assinar<Promocao>(
    `subscription PromocaoGerada($client_id: String!) {
       promocao_gerada(client_id: $client_id) { promocao_id categoria produto desconto gerada_em }
     }`,
    { client_id: clientId },
    "promocao_gerada",
    onPromocao,
    onErro
  );
}
