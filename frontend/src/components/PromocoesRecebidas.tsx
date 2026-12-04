import type { Promocao } from "../types/promocao";

interface PromocoesRecebidasProps {
  promocoes: Promocao[];
  onLimpar: () => void;
}

export function PromocoesRecebidas({ promocoes, onLimpar }: PromocoesRecebidasProps) {
  return (
    <section className="promo-feed-section">
      <div className="ws-header">
        <h2>PROMO_FEED // LIVE ({promocoes.length})</h2>
        {promocoes.length > 0 && (
          <button className="btn-limpar-logs" onClick={onLimpar}>
            [ FLUSH ]
          </button>
        )}
      </div>

      {promocoes.length === 0 ? (
        <p className="terminal-vazio">
          &gt; Inscreva-se em uma categoria: as promoções dela chegam aqui em tempo real.
        </p>
      ) : (
        <div className="promo-feed">
          {promocoes.map((p) => (
            <div key={p.promocao_id} className="promo-item">
              <div className="promo-desconto">-{p.desconto}%</div>
              <div className="promo-info">
                <strong>{p.produto}</strong>
                <span className="promo-meta">
                  [ {p.categoria} ] · {p.promocao_id} · {p.gerada_em}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
