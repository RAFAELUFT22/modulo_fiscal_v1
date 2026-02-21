"""
exporter.py — Enhanced Excel export with multiple sheets and formatting.
"""
import pandas as pd
import io


def export_to_excel(invoices, categories=None, obras=None, approvals=None, **kwargs):
    """
    Exports invoice data to a multi-sheet Excel file.
    Sheet 1: Summary per invoice
    Sheet 2: Detailed items
    Sheet 3: Summary by Obra
    Sheet 4: Summary by Categoria
    """
    if not invoices:
        return None

    categories = categories or {}
    obras = obras or {}
    approvals = approvals or {}
    codigos = kwargs.get("codigos", {})

    # ── Sheet 1: Notas (Parcelas) ──────────────────────────────
    summary_rows = []
    # ── Sheet New: Resumo por Nota (Uma linha por NF) ───────────
    invoice_rows = []

    for d in invoices:
        uid = d.get("uid", d.get("nNF", ""))
        
        cat = categories.get(uid, d.get("categoria", "Outros"))
        obra = obras.get(uid, d.get("obra_sugerida", "Geral"))
        codigo = codigos.get(uid, "")
        
        # Row for Invoice Summary (One row per NF)
        invoice_rows.append({
            "Fornecedor": d.get("fornecedor", ""),
            "NF": d.get("nNF", ""),
            "Série": d.get("serie", ""),
            "Data Emissão NF": d.get("data_emissao", ""),
            "Valor Total NF": d.get("valor_total", 0),
            "CNPJ Fornecedor": d.get("fornecedor_cnpj", ""),
            "Cliente": d.get("cliente", ""),
            "Codigo Contabil": codigo,
            "Categoria": cat,
            "Obra": obra,
            "CNO": d.get("cno_sugerido", ""),
            "Status": approvals.get(uid, "Pendente"),
            "Chave Acesso": d.get("chave", ""),
        })

        parcelas = d.get("parcelas", [])
        if not parcelas:
            parcelas = [{"nDup": "1", "dVenc": d.get("data_emissao"), "vDup": d.get("valor_total")}]
            
        for p in parcelas:
            summary_rows.append({
                "Fornecedor": d.get("fornecedor", ""),
                "Vencimento Parcela": p.get("dVenc", ""),
                "Valor Parcela": float(p.get("vDup") or d.get("valor_total") or 0.0),
                "NF": d.get("nNF", ""),
                "Parcela": p.get("nDup", "1"),
                "Série": d.get("serie", ""),
                "Data Emissão NF": d.get("data_emissao", ""),
                "CNPJ Fornecedor": d.get("fornecedor_cnpj", ""),
                "UF Fornecedor": d.get("fornecedor_uf", ""),
                "Cliente": d.get("cliente", ""),
                "Doc Cliente": d.get("cliente_doc", ""),
                "Natureza Operação": d.get("natureza_op", ""),
                "Valor Produtos": d.get("valor_produtos", 0),
                "Valor Frete": d.get("valor_frete", 0),
                "Valor Desconto": d.get("valor_desconto", 0),
                "Valor Total NF": d.get("valor_total", 0),
                "Codigo Contabil": codigo,
                "Forma Pagamento Base": d.get("pagamento", ""),
                "Categoria": cat,
                "Obra": obra,
                "CNO": d.get("cno_sugerido", ""),
                "Status": approvals.get(uid, "Pendente"),
                "Qtd Itens": d.get("qtd_itens", 0),
                "Info Adicional": (d.get("infAdic", "") or "")[:500],
                "Chave Acesso": d.get("chave", ""),
                "Protocolo": d.get("protocolo", ""),
            })
    df_summary = pd.DataFrame(summary_rows)
    df_invoices = pd.DataFrame(invoice_rows)

    # ── Sheet 2: Itens Detalhados ───────────────────────────────
    detail_rows = []
    for d in invoices:
        uid = d.get("uid", d.get("nNF", ""))
        for item in d.get("itens", []):
            detail_rows.append({
                "NF": d.get("nNF", ""),
                "Parcela": d.get("parcela_numero", "1"),
                "Fornecedor": d.get("fornecedor", ""),
                "Obra": obras.get(uid, d.get("obra_sugerida", "Geral")),
                "Categoria NF": categories.get(uid, d.get("categoria", "Outros")),
                "Código Produto": item.get("codigo", ""),
                "Descrição": item.get("descricao", ""),
                "NCM": item.get("ncm", ""),
                "CFOP": item.get("cfop", ""),
                "Quantidade": item.get("qtd", ""),
                "Unidade": item.get("unidade", ""),
                "Valor Unitário": item.get("valor_unit", ""),
                "Valor Total": item.get("valor_total", ""),
            })
    df_detail = pd.DataFrame(detail_rows) if detail_rows else pd.DataFrame()

    # ── Sheet 3: Resumo por Obra ────────────────────────────────
    if not df_summary.empty:
        df_obra = df_summary.groupby("Obra").agg(
            Quantidade_NFs=("NF", "nunique"),
            Valor_Total=("Valor Parcela", "sum"),
        ).reset_index()
    else:
        df_obra = pd.DataFrame()

    # ── Sheet 4: Resumo por Categoria ───────────────────────────
    if not df_summary.empty:
        df_cat = df_summary.groupby("Categoria").agg(
            Quantidade_NFs=("NF", "nunique"),
            Valor_Total=("Valor Parcela", "sum"),
        ).reset_index()
    else:
        df_cat = pd.DataFrame()

    # ── Write to Excel ──────────────────────────────────────────
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_summary.to_excel(writer, index=False, sheet_name="Notas (Parcelas)")
        df_invoices.to_excel(writer, index=False, sheet_name="Resumo por Nota")
        if not df_detail.empty:
            df_detail.to_excel(writer, index=False, sheet_name="Itens Detalhados")
        if not df_obra.empty:
            df_obra.to_excel(writer, index=False, sheet_name="Resumo por Obra")
        if not df_cat.empty:
            df_cat.to_excel(writer, index=False, sheet_name="Resumo por Categoria")


    return output.getvalue()
