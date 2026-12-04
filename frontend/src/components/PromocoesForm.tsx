import { useState, useEffect, type FormEvent } from "react";
import {
  buscarCategorias,
  buscarInteresses,
  registrarInteresse,
  cancelarInteresse,
} from "../services/api";

interface PromocoesFormProps {
  clientId: string;
  clientIdValido: boolean;
}

export function PromocoesForm({ clientId, clientIdValido }: PromocoesFormProps) {
  const [categoriasDisponiveis, setCategoriasDisponiveis] = useState<string[]>([]);
  const [categoriasSelecionadas, setCategoriasSelecionadas] = useState<string[]>([]);
  const [inscritas, setInscritas] = useState<string[]>([]);
  const [carregandoCategorias, setCarregandoCategorias] = useState<boolean>(true);
  const [enviando, setEnviando] = useState<boolean>(false);
  const [mensagemSucesso, setMensagemSucesso] = useState<string | null>(null);
  const [mensagemErro, setMensagemErro] = useState<string | null>(null);

  useEffect(() => {
    async function carregar() {
      try {
        setCarregandoCategorias(true);
        setCategoriasDisponiveis(await buscarCategorias());
      } catch (err) {
        console.error("Erro ao carregar categorias:", err);
        setMensagemErro("Não foi possível carregar as categorias de promoção.");
      } finally {
        setCarregandoCategorias(false);
      }
    }
    carregar();
  }, []);

  // Inscrições atuais do cliente (o componente é remontado ao trocar de CLIENT_ID)
  useEffect(() => {
    if (!clientIdValido) return;
    let ativo = true;
    buscarInteresses(clientId)
      .then((cats) => ativo && setInscritas(cats))
      .catch((err) => console.error("Erro ao carregar interesses:", err));
    return () => {
      ativo = false;
    };
  }, [clientId, clientIdValido]);

  const estaInscrita = (cat: string) =>
    inscritas.some((i) => i.toLowerCase() === cat.toLowerCase());

  function toggleCategoria(cat: string) {
    setCategoriasSelecionadas((atuais) =>
      atuais.includes(cat) ? atuais.filter((c) => c !== cat) : [...atuais, cat]
    );
  }

  async function executar(acao: () => Promise<string[]>, sucesso: string) {
    setMensagemSucesso(null);
    setMensagemErro(null);
    try {
      setEnviando(true);
      setInscritas(await acao());
      setMensagemSucesso(sucesso);
    } catch (err) {
      console.error("Erro na inscrição de promoções:", err);
      setMensagemErro(
        `Falha na operação: ${err instanceof Error ? err.message : "tente novamente mais tarde."}`
      );
    } finally {
      setEnviando(false);
    }
  }

  async function handleRegistrar(e: FormEvent) {
    e.preventDefault();
    if (categoriasSelecionadas.length === 0) {
      setMensagemErro("Selecione pelo menos uma categoria de interesse.");
      return;
    }
    const cats = categoriasSelecionadas;
    await executar(
      () => registrarInteresse(clientId, cats),
      `Inscrição registrada em: ${cats.join(", ")}. As promoções chegam no PROMO_FEED.`
    );
    setCategoriasSelecionadas([]);
  }

  function handleCancelar(cat?: string) {
    executar(
      () => cancelarInteresse(clientId, cat ? [cat] : undefined),
      cat ? `Interesse em ${cat} cancelado.` : "Todas as inscrições foram canceladas."
    );
  }

  const bloqueado = enviando || !clientIdValido;

  return (
    <section className="promocoes-section">
      <div className="promocoes-header">
        <h2>SUBSCRIPTION_ENGINE // PROMO_CHANNELS</h2>
        <p className="promocoes-subtitulo">
          Inscreva o operador {clientId || "?"} nos canais de hardware: as promoções novas
          chegam em tempo real pela subscription <code>promocao_gerada</code>.
        </p>
      </div>

      <form onSubmit={handleRegistrar} className="promocoes-form">
        <div className="form-group">
          <label>
            <strong>CHANNELS_OF_INTEREST:</strong>
          </label>
          {carregandoCategorias ? (
            <p className="texto-carregando">Escaneando categorias no estoque...</p>
          ) : categoriasDisponiveis.length === 0 ? (
            <p className="texto-carregando">Nenhum canal de hardware disponível.</p>
          ) : (
            <div className="categorias-checkboxes">
              {categoriasDisponiveis.map((cat) => {
                const inscrita = estaInscrita(cat);
                return (
                  <label key={cat} className={`checkbox-item ${inscrita ? "inscrita" : ""}`}>
                    <input
                      type="checkbox"
                      checked={inscrita || categoriasSelecionadas.includes(cat)}
                      onChange={() => toggleCategoria(cat)}
                      disabled={bloqueado || inscrita}
                    />
                    <span>[ {cat} ]{inscrita && " · INSCRITO"}</span>
                  </label>
                );
              })}
            </div>
          )}
        </div>

        <button
          type="submit"
          className="btn-inscrever-promocao"
          disabled={bloqueado || carregandoCategorias || categoriasSelecionadas.length === 0}
        >
          {enviando ? "PROCESSANDO..." : "[ REGISTRAR INTERESSE ]"}
        </button>

        <div className="form-group">
          <label>
            <strong>ACTIVE_SUBSCRIPTIONS:</strong>
          </label>
          {inscritas.length === 0 ? (
            <p className="texto-vazio">Nenhuma inscrição ativa.</p>
          ) : (
            <div className="interesses-ativos">
              {inscritas.map((cat) => (
                <span key={cat} className="chip-interesse">
                  {cat}
                  <button
                    type="button"
                    className="btn-chip-remover"
                    title={`Cancelar interesse em ${cat}`}
                    onClick={() => handleCancelar(cat)}
                    disabled={bloqueado}
                  >
                    ×
                  </button>
                </span>
              ))}
              <button
                type="button"
                className="btn-cancelar-todas"
                onClick={() => handleCancelar()}
                disabled={bloqueado}
              >
                [ CANCELAR TODAS ]
              </button>
            </div>
          )}
        </div>

        {mensagemSucesso && <div className="msg-promocao sucesso">[SUCCESS] {mensagemSucesso}</div>}
        {mensagemErro && <div className="msg-promocao erro">[ERROR] {mensagemErro}</div>}
      </form>
    </section>
  );
}
