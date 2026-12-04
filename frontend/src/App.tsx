import { useState, useEffect, useRef } from "react";
import "./App.css";
import {
  buscarProdutos,
  buscarPedidos,
  criarPedido,
  cancelarPedido,
  assinarPedidos,
  assinarPromocoes,
  observarConexao,
} from "./services/api";
import type { Produto, ItemPedidoInput } from "./types/inventory";
import type { Pedido, PedidoEventData } from "./types/order";
import type { Promocao } from "./types/promocao";
import { ProdutoCard } from "./components/ProdutoCard";
import { PedidoCard } from "./components/PedidoCard";
import { EventoLogConsole } from "./components/EventoLogConsole";
import { PromocoesForm } from "./components/PromocoesForm";
import { PromocoesRecebidas } from "./components/PromocoesRecebidas";

const CLIENT_ID_REGEX = /^[A-Za-z0-9_-]{1,64}$/;

export default function App() {
  const [produtos, setProdutos] = useState<Produto[]>([]);
  const [clientId, setClientId] = useState<string>("cliente-01");
  const [wsConectado, setWsConectado] = useState<boolean>(false);
  const [carrinho, setCarrinho] = useState<ItemPedidoInput[]>([]);
  const [pedidos, setPedidos] = useState<Pedido[]>([]);
  const [logsEventos, setLogsEventos] = useState<PedidoEventData[]>([]);
  const [promocoes, setPromocoes] = useState<Promocao[]>([]);
  const openedPaymentTabsRef = useRef<Set<string>>(new Set());
  const clientIdValido = CLIENT_ID_REGEX.test(clientId);

  // 1. Carrega o catálogo ao abrir a página
  useEffect(() => {
    async function carregarCatalogo() {
      try {
        const dados = await buscarProdutos();
        setProdutos(dados);
      } catch (erro) {
        console.error("Erro ao carregar produtos:", erro);
      }
    }
    carregarCatalogo();
  }, []);

  // 2. Faz upsert de um pedido na lista de estado
  function upsertPedido(pedidoAtualizado: Pedido) {
    setPedidos((pedidosAtuais) => {
      const jaExiste = pedidosAtuais.some(
        (p) => p.order_id === pedidoAtualizado.order_id
      );
      if (jaExiste) {
        return pedidosAtuais.map((p) =>
          p.order_id === pedidoAtualizado.order_id ? pedidoAtualizado : p
        );
      }
      return [pedidoAtualizado, ...pedidosAtuais];
    });
  }

  // 3. Subscriptions GraphQL (WebSocket) do clientId atual
  useEffect(() => {
    if (!clientIdValido) return;

    // Estado inicial dos pedidos; repetido a cada (re)conexão para não perder eventos
    const recarregarPedidos = () =>
      buscarPedidos(clientId).then(setPedidos).catch(console.error);

    const pararConexao = observarConexao((conectado) => {
      setWsConectado(conectado);
      if (conectado) recarregarPedidos();
    });

    const pararPedidos = assinarPedidos(
      clientId,
      (evento) => {
        upsertPedido(evento.pedido);
        setLogsEventos((logsAtuais) => [evento, ...logsAtuais]);
        buscarProdutos().then(setProdutos).catch(console.error);

        // Requisito: ao finalizar pedido, recebe URL do Mock de Pagamento e abre nova aba para simular pagamento
        if (
          evento.pedido.checkout_url &&
          !openedPaymentTabsRef.current.has(evento.order_id)
        ) {
          openedPaymentTabsRef.current.add(evento.order_id);
          window.open(evento.pedido.checkout_url, "_blank");
        }
      },
      (erro) => console.error("Erro na subscription de pedidos:", erro)
    );

    const pararPromocoes = assinarPromocoes(
      clientId,
      (promo) => setPromocoes((atuais) => [promo, ...atuais].slice(0, 50)),
      (erro) => console.error("Erro na subscription de promoções:", erro)
    );

    recarregarPedidos();

    return () => {
      pararPedidos();
      pararPromocoes();
      pararConexao();
      setWsConectado(false);
    };
  }, [clientId, clientIdValido]);

  // 4. Handlers de interação do usuário
  function trocarCliente(novoId: string) {
    setClientId(novoId);
    setPedidos([]);
    setPromocoes([]);
  }

  function alterarQuantidade(produtoId: number, delta: number) {
    setCarrinho((atual) => {
      const existente = atual.find((item) => item.produto_id === produtoId);
      if (existente) {
        const novaQtd = existente.quantidade + delta;
        if (novaQtd <= 0) {
          return atual.filter((item) => item.produto_id !== produtoId);
        }
        return atual.map((item) =>
          item.produto_id === produtoId
            ? { ...item, quantidade: novaQtd }
            : item
        );
      } else if (delta > 0) {
        return [...atual, { produto_id: produtoId, quantidade: delta }];
      }
      return atual;
    });
  }

  async function handleFinalizarPedido() {
    if (carrinho.length === 0) return;
    try {
      const novoPedido = await criarPedido(clientId, carrinho);
      upsertPedido(novoPedido);
      setCarrinho([]);
    } catch (erro) {
      console.error("Erro ao finalizar pedido:", erro);
    }
  }

  async function handleCancelarPedido(orderId: string) {
    try {
      const pedidoCancelado = await cancelarPedido(orderId, clientId);
      upsertPedido(pedidoCancelado);
    } catch (erro) {
      console.error("Erro ao cancelar pedido:", erro);
    }
  }

  const totalItensCarrinho = carrinho.reduce(
    (acc, item) => acc + item.quantidade,
    0
  );

  return (
    <div className="app-container">
      <header className="app-header">
        <div className="header-brand">
          <h1>M3RC4D0 L33T</h1>
          <span className="brand-tag">[CYB3R_ST0R3 // ROOT_ACCESS]</span>
        </div>
        <div className="cliente-bar">
          <label>
            <strong>CLIENT_ID: </strong>
            <input
              className="input-cliente"
              type="text"
              value={clientId}
              onChange={(e) => trocarCliente(e.target.value)}
              placeholder="ex: cliente-01"
            />
          </label>
          <span
            className={`ws-status ${wsConectado ? "online" : "offline"}`}
            title="WebSocket das GraphQL Subscriptions com o API Gateway"
          >
            <span className="ws-dot"></span>
            {wsConectado ? "GQL_WS: CONNECTED" : "GQL_WS: DISCONNECTED"}
          </span>
        </div>
      </header>

      <section className="catalogo-section">
        <div className="catalogo-topo">
          <h2>C4T4L0G0 // HARDWARE_INVENTORY</h2>
          <button
            className="btn-finalizar"
            onClick={handleFinalizarPedido}
            disabled={carrinho.length === 0 || !clientIdValido}
          >
            EXECUTAR CHECKOUT ({totalItensCarrinho} itens)
          </button>
        </div>

        {produtos.length === 0 ? (
          <p className="texto-carregando">Carregando catálogo do estoque...</p>
        ) : (
          <div className="catalogo-grid">
            {produtos.map((p) => {
              const qtdNoCarrinho =
                carrinho.find((i) => i.produto_id === p.id)?.quantidade || 0;
              return (
                <ProdutoCard
                  key={p.id}
                  produto={p}
                  qtdNoCarrinho={qtdNoCarrinho}
                  onAlterarQuantidade={alterarQuantidade}
                />
              );
            })}
          </div>
        )}
      </section>

      <div className="painel-promocoes">
        <PromocoesForm key={clientId} clientId={clientId} clientIdValido={clientIdValido} />
        <PromocoesRecebidas promocoes={promocoes} onLimpar={() => setPromocoes([])} />
      </div>

      <div className="painel-inferior">
        <section className="pedidos-section">
          <h2>HISTÓRICO DE PEDIDOS // PID_TRACKER ({pedidos.length})</h2>
          {pedidos.length === 0 ? (
            <p className="texto-vazio">Nenhum pedido registrado para o operador {clientId}.</p>
          ) : (
            <div className="pedidos-lista">
              {pedidos.map((ped) => (
                <PedidoCard
                  key={ped.order_id}
                  pedido={ped}
                  onCancelar={handleCancelarPedido}
                />
              ))}
            </div>
          )}
        </section>

        <EventoLogConsole logs={logsEventos} onLimparLogs={() => setLogsEventos([])} />
      </div>
    </div>
  );
}