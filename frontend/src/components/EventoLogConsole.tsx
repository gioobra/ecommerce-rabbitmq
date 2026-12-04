import type { PedidoEventData } from "../types/order";

interface EventoLogConsoleProps {
  logs: PedidoEventData[];
  onLimparLogs: () => void;
}

export function EventoLogConsole({ logs, onLimparLogs }: EventoLogConsoleProps) {
  return (
    <section className="ws-section">
      <div className="ws-header">
        <h2>EVENT_STREAM // GRAPHQL_SUBSCRIPTION</h2>
        {logs.length > 0 && (
          <button className="btn-limpar-logs" onClick={onLimparLogs}>
            [ FLUSH_LOGS ]
          </button>
        )}
      </div>

      <div className="terminal-ws">
        {logs.length === 0 ? (
          <p className="terminal-vazio">
            &gt; subscription pedido_atualizado ativa. Aguardando eventos...
          </p>
        ) : (
          logs.map((log, index) => (
            <div key={`${log.order_id}-${index}`} className="log-item">
              <div className="log-topo">
                <span className="log-status">[{log.status}]</span>
                <span className="log-id">Pedido #{log.order_id}</span>
              </div>
              <div className="log-detalhe">{log.detalhe}</div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
