import type { ItemPedidoInput } from "./inventory";

export interface Pedido{
    order_id: string;
    client_id: string;
    itens: ItemPedidoInput[];
    status: string;
    valor_total?: number | null;
    itens_confirmados?: Array<{
        produto_id: number;
        nome: string;
        quantidade: number;
        preco_unitario: number;
        subtotal: number;
    }> | null;
    itens_faltantes?: Array<{
        produto_id?: number;
        solicitado?: number;
        disponivel?: number;
        motivo: string;
    }> | null;
    checkout_url?: string | null;
    nota_fiscal?: string | null;
    motivo?: string | null;
    criado_em?: number;
    atualizado_em?: number;
    historico?: Array<{
        status: string;
        detalhe: string;
        timestamp: number;
    }>;
}

export interface PedidoEventData{
    order_id: string;
    status: string;
    detalhe: string;
    timestamp: number;
    pedido: Pedido;
}