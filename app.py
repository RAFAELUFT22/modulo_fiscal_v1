"""
app.py — Catraca Fiscal v5
Streamlit dashboard for NF-e XML triage.
Configured with Hikari expense codes and obra centers from balancete.
DeepSeek AI integration for intelligent categorization.
"""
import streamlit as st
import zipfile
import pandas as pd
from xml_processor import parse_nfe
from categorizer import categorize_invoice, suggest_project, HIKARI_DESPESAS_LISTA, HIKARI_OBRAS_LISTA, get_codigo_contabil
from exporter import export_to_excel
from ai_classifier import classify_batch, is_available as ai_available


# ─── Helper ───
def _matches_filters(doc, f_status, f_cat, f_obra, state):
    uid = doc["uid"]
    status = state["approvals"].get(uid, "Pendente")
    cat = state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS")
    obra = state["obras"].get(uid, "CUSTO DA OBRA GERAL")
    if f_status != "Todos" and status != f_status:
        return False
    if f_cat != "Todas" and cat != f_cat:
        return False
    if f_obra != "Todas" and obra != f_obra:
        return False
    return True


# ═══════════════════════════════════════════════════════════════════
# PAGE CONFIG
# ═══════════════════════════════════════════════════════════════════
st.set_page_config(
    page_title="Catraca Fiscal — Triagem NF-e Hikari",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ═══════════════════════════════════════════════════════════════════
# CSS
# ═══════════════════════════════════════════════════════════════════
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="st-"] { font-family: 'Inter', sans-serif; }

.cno-tag {
    background: linear-gradient(135deg, #e8f5e9, #c8e6c9);
    border-left: 4px solid #2e7d32; padding: 10px 14px;
    border-radius: 6px; margin: 8px 0; font-size: 13px; font-weight: 500;
}
.alert-missing {
    background: #fff3cd; border-left: 4px solid #ffc107;
    padding: 10px 14px; border-radius: 6px; margin: 8px 0; font-size: 13px;
}
.ai-tag {
    background: linear-gradient(135deg, #e3f2fd, #bbdefb);
    border-left: 4px solid #1565c0; padding: 10px 14px;
    border-radius: 6px; margin: 8px 0; font-size: 13px;
}
.badge { display: inline-block; padding: 4px 12px; border-radius: 12px;
         font-size: 12px; font-weight: 600; letter-spacing: 0.3px; }
.badge-pending  { background: #FFF3CD; color: #856404; }
.badge-approved { background: #D4EDDA; color: #155724; }
.badge-rejected { background: #F8D7DA; color: #721C24; }
.obras-gerais-tag {
    background: #f8d7da; border-left: 4px solid #dc3545;
    padding: 10px 14px; border-radius: 6px; margin: 8px 0; font-size: 13px;
    font-weight: 500;
}
.codigo-tag {
    background: linear-gradient(135deg, #ede7f6, #d1c4e9);
    border-left: 4px solid #5e35b1; padding: 10px 14px;
    border-radius: 6px; margin: 8px 0; font-size: 14px; font-weight: 600;
    font-family: 'Courier New', monospace; letter-spacing: 0.5px;
}
.codigo-tag .code-value {
    background: #5e35b1; color: white; padding: 2px 10px;
    border-radius: 4px; font-size: 15px;
}
</style>
""", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════
# SESSION STATE
# ═══════════════════════════════════════════════════════════════════
for key, default in [
    ("processed_data", []),
    ("approvals", {}),
    ("categories", {}),
    ("obras", {}),
    ("codigos", {}),
    ("ai_reasons", {}),
    ("deepseek_key", ""),
    ("ai_classified", False),
]:
    if key not in st.session_state:
        st.session_state[key] = default

# Hikari categories + custom option
CATEGORY_OPTIONS = HIKARI_DESPESAS_LISTA + ["OUTRA (digitar)"]
# Hikari obras from balancete + custom option
OBRA_OPTIONS = HIKARI_OBRAS_LISTA + ["OUTRA (digitar)"]


# ═══════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("## Catraca Fiscal")
    st.caption("Triagem NF-e — Hikari Engenharia")
    st.divider()

    page = st.radio("Navegacao", ["Triagem", "Exportacao"], label_visibility="collapsed")

    st.divider()

    # ── Upload ──
    st.markdown("#### Upload de XMLs")
    uploaded_file = st.file_uploader("Arquivo ZIP", type="zip", label_visibility="collapsed")

    if uploaded_file:
        with zipfile.ZipFile(uploaded_file, "r") as z:
            xml_files = [f for f in z.namelist() if f.lower().endswith(".xml")]
            st.info(f"{len(xml_files)} arquivos XML encontrados")

            if st.button("Processar Lote", use_container_width=True, type="primary"):
                st.session_state["processed_data"] = []
                st.session_state["approvals"] = {}
                st.session_state["categories"] = {}
                st.session_state["obras"] = {}
                st.session_state["codigos"] = {}
                st.session_state["ai_reasons"] = {}
                st.session_state["ai_classified"] = False

                progress = st.progress(0, text="Processando...")
                errors = []

                for i, xml_file in enumerate(xml_files):
                    with z.open(xml_file) as f:
                        data_rows = parse_nfe(f.read())

                    if data_rows and "error" in data_rows[0]:
                        errors.append(f"{xml_file}: {data_rows[0]['error']}")
                        continue
                    elif not data_rows:
                        continue

                    # Group back into a single dictionary for the Triagem UI card
                    base_data = data_rows[0].copy()
                    
                    parcelas = []
                    for row in data_rows:
                        parcelas.append({
                            "nDup": row.get("parcela_numero", "1"),
                            "dVenc": row.get("parcela_vencimento", base_data.get("data_emissao")),
                            "vDup": row.get("parcela_valor", base_data.get("valor_total"))
                        })
                    base_data["parcelas"] = parcelas

                    items_text = [item["descricao"] for item in base_data.get("itens", [])]
                    cat, cat_reason = categorize_invoice(
                        items_text, base_data.get("infAdic"), base_data.get("cno_sugerido")
                    )
                    proj, proj_reason = suggest_project(
                        base_data.get("infAdic"), base_data.get("cno_sugerido")
                    )

                    base_data["categoria"] = cat
                    base_data["obra_sugerida"] = proj
                    base_data["filename"] = xml_file

                    base_data["uid"] = f"{base_data['nNF']}_{i}"
                    
                    st.session_state["processed_data"].append(base_data)
                    st.session_state["approvals"][base_data["uid"]] = "Pendente"
                    st.session_state["categories"][base_data["uid"]] = cat
                    st.session_state["obras"][base_data["uid"]] = proj
                    st.session_state["codigos"][base_data["uid"]] = get_codigo_contabil(cat, proj)
                    st.session_state["ai_reasons"][base_data["uid"]] = cat_reason

                    progress.progress(
                        (i + 1) / len(xml_files),
                        text=f"Processando {i+1}/{len(xml_files)}...",
                    )

                progress.empty()
                st.success(f"{len(st.session_state['processed_data'])} notas processadas!")
                if errors:
                    for err in errors:
                        st.warning(err)
                st.rerun()

    # ── Gemini AI ──
    st.divider()
    st.markdown("#### Classificacao com IA")
    if ai_available():
        api_key = st.text_input(
            "Chave API Google Gemini",
            type="password",
            value=st.session_state.get("gemini_key", ""),
            help="Insira sua chave da API Google Gemini",
        )
        if api_key:
            st.session_state["gemini_key"] = api_key
            
        if st.session_state["processed_data"] and api_key:
            if st.button("Classificar com Google Gemini AI", use_container_width=True, type="primary"):
                with st.spinner("Enviando para Gemini AI..."):
                    result = classify_batch(
                        st.session_state["processed_data"], api_key
                    )
                if result and "_error" not in result:
                    for doc in st.session_state["processed_data"]:
                        uid = doc["uid"]
                        nf = doc["nNF"]
                        if nf in result:
                            r = result[nf]
                            cat = r.get("categoria", "DESPESAS COM MATERIAL DIVERSOS")
                            st.session_state["categories"][uid] = cat
                            obra = r.get("obra_sugerida", "CUSTO DA OBRA GERAL")
                            st.session_state["obras"][uid] = obra
                            st.session_state["codigos"][uid] = get_codigo_contabil(cat, obra)
                            reason = r.get("motivo_categoria", "")
                            if reason:
                                st.session_state["ai_reasons"][uid] = f"IA: {reason}"
                    st.session_state["ai_classified"] = True
                    st.success("Classificacao com IA concluida!")
                    st.rerun()
                elif result and "_error" in result:
                    st.error(f"Erro da API: {result['_error']}")
                else:
                    st.error("Falha na classificacao. Verifique a chave API.")
        elif st.session_state["processed_data"] and not api_key:
            st.caption("Insira a chave API para ativar a IA")
    else:
        st.warning("Instale: pip install google-generativeai")
        st.code("pip install google-generativeai", language="bash")

    # ── Progress ──
    if st.session_state["processed_data"]:
        st.divider()
        st.markdown("#### Progresso")
        total = len(st.session_state["processed_data"])
        approved = list(st.session_state["approvals"].values()).count("Aprovado")
        rejected = list(st.session_state["approvals"].values()).count("Rejeitado")
        pending = total - approved - rejected

        pct = (approved + rejected) / total if total > 0 else 0
        st.progress(pct, text=f"{approved + rejected}/{total} triados ({pct:.0%})")

        c1, c2, c3 = st.columns(3)
        c1.metric("Aprovados", approved)
        c2.metric("Rejeitados", rejected)
        c3.metric("Pendentes", pending)

        st.divider()
        st.markdown("#### Por Obra")
        obras_dict = {}
        for d in st.session_state["processed_data"]:
            obra = st.session_state["obras"].get(d["uid"], "CUSTO DA OBRA GERAL")
            if obra not in obras_dict:
                obras_dict[obra] = {"count": 0, "total": 0.0}
            obras_dict[obra]["count"] += 1
            obras_dict[obra]["total"] += d.get("valor_total", 0)

        for obra, info in obras_dict.items():
            fmt_val = (
                f"R$ {info['total']:,.2f}"
                .replace(",", "X").replace(".", ",").replace("X", ".")
            )
            st.caption(f"**{obra}** — {info['count']} NFs — {fmt_val}")


# ═══════════════════════════════════════════════════════════════════
# PAGE 1: TRIAGEM
# ═══════════════════════════════════════════════════════════════════
if page == "Triagem":
    st.markdown("# Triagem de Notas Fiscais")
    st.caption("Revise, classifique com os codigos Hikari, e aprove ou rejeite cada nota.")

    if not st.session_state["processed_data"]:
        st.info("Faca o upload de um arquivo ZIP com XMLs na barra lateral.")
        st.stop()

    if st.session_state.get("ai_classified"):
        st.markdown(
            '<div class="ai-tag"><strong>Classificacao com IA ativa</strong> '
            '— categorias e obras sugeridas pelo DeepSeek. Revise e ajuste.</div>',
            unsafe_allow_html=True,
        )

    # ── Filters ──
    f1, f2, f3 = st.columns(3)
    with f1:
        filter_status = st.selectbox(
            "Filtrar Status", ["Todos", "Pendente", "Aprovado", "Rejeitado"]
        )
    with f2:
        all_cats = sorted(set(st.session_state["categories"].values()))
        filter_cat = st.selectbox("Filtrar Categoria", ["Todas"] + all_cats)
    with f3:
        all_obras = sorted(set(st.session_state["obras"].values()))
        filter_obra = st.selectbox("Filtrar Obra", ["Todas"] + all_obras)

    # ── Bulk actions ──
    b1, b2, b3 = st.columns([1, 1, 4])
    if b1.button("Aprovar Todos Visiveis", use_container_width=True):
        for d in st.session_state["processed_data"]:
            if _matches_filters(d, filter_status, filter_cat, filter_obra, st.session_state):
                st.session_state["approvals"][d["uid"]] = "Aprovado"
        st.rerun()
    if b2.button("Rejeitar Todos Visiveis", use_container_width=True):
        for d in st.session_state["processed_data"]:
            if _matches_filters(d, filter_status, filter_cat, filter_obra, st.session_state):
                st.session_state["approvals"][d["uid"]] = "Rejeitado"
        st.rerun()

    st.divider()

    # ── Pagination ──
    visible_docs = [
        d for d in st.session_state["processed_data"]
        if _matches_filters(d, filter_status, filter_cat, filter_obra, st.session_state)
    ]
    
    items_per_page = 10
    total_pages = (len(visible_docs) - 1) // items_per_page + 1 if visible_docs else 1
    
    if total_pages > 1:
        pag_col1, pag_col2 = st.columns([1, 4])
        with pag_col1:
            page_num = st.number_input("Pagina", min_value=1, max_value=total_pages, step=1, value=1)
        with pag_col2:
            st.write(f"Exibindo {len(visible_docs)} notas no total ({total_pages} paginas)")
    else:
        page_num = 1
        st.write(f"Exibindo {len(visible_docs)} notas")

    start_idx = (page_num - 1) * items_per_page
    end_idx = start_idx + items_per_page
    
    st.divider()

    # ── Invoice Cards ──
    for idx, doc in enumerate(visible_docs[start_idx:end_idx]):
        uid = doc["uid"]
        status = st.session_state["approvals"].get(uid, "Pendente")
        cat = st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS")
        obra = st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL")
        ai_reason = st.session_state["ai_reasons"].get(uid, "")

        badge_cls = {
            "Pendente": "badge-pending",
            "Aprovado": "badge-approved",
            "Rejeitado": "badge-rejected",
        }
        badge_html = (
            f'<span class="badge {badge_cls.get(status, "badge-pending")}">'
            f'{status}</span>'
        )

        with st.container(border=True):
            # ── Header ──
            h1, h2, h3 = st.columns([5, 2, 1])
            with h1:
                st.markdown(f"**NF {doc['nNF']}** — {doc['fornecedor']}")
                st.caption(
                    f"CNPJ: {doc.get('fornecedor_cnpj', 'N/A')} | "
                    f"{doc.get('fornecedor_cidade', '')}/{doc.get('fornecedor_uf', '')} | "
                    f"{doc.get('natureza_op', '')}"
                )
            with h2:
                fmt_val_total = f"R$ {doc.get('valor_total', 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                st.metric("Valor Total", fmt_val_total)
            with h3:
                st.markdown(badge_html, unsafe_allow_html=True)

            # ── Details + Category ──
            d1, d2 = st.columns(2)
            with d1:
                st.markdown(
                    f"**Emissao:** {doc['data_emissao']} | "
                    f"**Pagamento Base:** {doc.get('pagamento', 'N/A')} | "
                    f"**Itens NF:** {doc.get('qtd_itens', 0)} | "
                    f"**Parcelas:** {doc.get('qtd_parcelas', 1)}"
                )
                st.markdown(f"**Cliente:** {doc['cliente']}")
            with d2:
                # Category selector: dropdown + optional custom text
                # Build options with current value included if it's custom
                opts = list(CATEGORY_OPTIONS)
                if cat not in opts and cat != "OUTRA (digitar)":
                    opts.insert(0, cat)
                cat_idx = opts.index(cat) if cat in opts else len(opts) - 1

                selected_cat = st.selectbox(
                    "Categoria de Despesa",
                    opts,
                    index=cat_idx,
                    key=f"cat_{uid}",
                    help=ai_reason if ai_reason else None,
                )

                if selected_cat == "OUTRA (digitar)":
                    custom_cat = st.text_input(
                        "Digite a categoria",
                        value="" if cat == "OUTRA (digitar)" else cat,
                        key=f"custom_cat_{uid}",
                    )
                    if custom_cat:
                        st.session_state["categories"][uid] = custom_cat.upper()
                elif selected_cat != cat:
                    st.session_state["categories"][uid] = selected_cat
                    # Recalculate code when category changes
                    st.session_state["codigos"][uid] = get_codigo_contabil(
                        st.session_state["categories"][uid],
                        st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL"),
                    )

            # ── Obra / Centro de Custo ──
            # Obra selector: dropdown with Hikari obra centers + custom
            obra_opts = list(OBRA_OPTIONS)
            if obra not in obra_opts and obra != "OUTRA (digitar)":
                obra_opts.insert(0, obra)
            obra_idx = obra_opts.index(obra) if obra in obra_opts else len(obra_opts) - 1

            selected_obra = st.selectbox(
                "Obra / Centro de Custo",
                obra_opts,
                index=obra_idx,
                key=f"obra_{uid}",
            )

            if selected_obra == "OUTRA (digitar)":
                custom_obra = st.text_input(
                    "Digite o nome da obra",
                    value="" if obra == "OUTRA (digitar)" else obra,
                    key=f"custom_obra_{uid}",
                )
                if custom_obra:
                    st.session_state["obras"][uid] = custom_obra.upper()
                    st.session_state["codigos"][uid] = get_codigo_contabil(
                        st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS"),
                        custom_obra.upper(),
                    )
            elif selected_obra != obra:
                st.session_state["obras"][uid] = selected_obra
                st.session_state["codigos"][uid] = get_codigo_contabil(
                    st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS"),
                    selected_obra,
                )

            # ── Account Code (Código Contábil) ──
            codigo = st.session_state["codigos"].get(uid, "")
            if not codigo:
                codigo = get_codigo_contabil(
                    st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS"),
                    st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL"),
                )
                st.session_state["codigos"][uid] = codigo

            st.markdown(
                f'<div class="codigo-tag">Codigo Contabil: '
                f'<span class="code-value">{codigo}</span></div>',
                unsafe_allow_html=True,
            )

            # ── CNO / Info tags ──
            if doc.get("cno_sugerido"):
                obra_nome = doc.get("obra_nome") or "Sem nome identificado"
                st.markdown(
                    f'<div class="cno-tag"><strong>CNO Identificado:</strong> '
                    f'{doc["cno_sugerido"]} — {obra_nome}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div class="obras-gerais-tag">'
                    '<strong>SEM CNO</strong> — Classificada como CUSTO DA OBRA GERAL. '
                    'Selecione uma obra especifica no dropdown acima se aplicavel.'
                    '</div>',
                    unsafe_allow_html=True,
                )

            # ── Info Adicional ──
            if doc.get("infAdic"):
                with st.expander("Informacoes Adicionais", expanded=False):
                    st.text(doc["infAdic"])
            
            # ── Parcelas ──
            parcelas = doc.get("parcelas", [])
            if not parcelas:
                parcelas = [{"nDup": "1", "dVenc": doc.get("data_emissao"), "vDup": doc.get("valor_total")}]
            with st.expander(f"Parcelas ({len(parcelas)})", expanded=True):
                parcela_rows = []
                for p in parcelas:
                    parcela_rows.append({
                        "Parcela": p.get("nDup", "1"),
                        "Vencimento": p.get("dVenc", doc.get("data_emissao")),
                        "Valor (R$)": f"R$ {float(p.get('vDup') or doc.get('valor_total') or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                    })
                st.dataframe(pd.DataFrame(parcela_rows), use_container_width=True, hide_index=True)

            # ── Items Table ──
            with st.expander(
                f"Itens da Nota ({doc.get('qtd_itens', 0)} produtos)", expanded=True
            ):
                if doc["itens"]:
                    df_items = pd.DataFrame(doc["itens"])
                    cols = [
                        c for c in [
                            "codigo", "descricao", "ncm", "cfop",
                            "qtd", "unidade", "valor_unit", "valor_total",
                        ]
                        if c in df_items.columns
                    ]
                    names = {
                        "codigo": "Codigo",
                        "descricao": "Descricao",
                        "ncm": "NCM",
                        "cfop": "CFOP",
                        "qtd": "Qtd",
                        "unidade": "Un",
                        "valor_unit": "Vl. Unitario",
                        "valor_total": "Vl. Total",
                    }
                    st.dataframe(
                        df_items[cols].rename(columns=names),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.warning("Nenhum item encontrado nesta nota.")

            # ── Action Buttons ──
            a1, a2, a3, a4 = st.columns([1, 1, 1, 3])
            if a1.button("Aprovar", key=f"apv_{uid}", type="primary", use_container_width=True):
                st.session_state["approvals"][uid] = "Aprovado"
                st.rerun()
            if a2.button("Rejeitar", key=f"rej_{uid}", use_container_width=True):
                st.session_state["approvals"][uid] = "Rejeitado"
                st.rerun()
            if a3.button("Pendente", key=f"pnd_{uid}", use_container_width=True):
                st.session_state["approvals"][uid] = "Pendente"
                st.rerun()


# ═══════════════════════════════════════════════════════════════════
# PAGE 2: EXPORTACAO
# ═══════════════════════════════════════════════════════════════════
elif page == "Exportacao":
    st.markdown("# Exportacao de Dados")
    st.caption("Visualize e exporte os dados triados para Excel ou CSV.")

    if not st.session_state["processed_data"]:
        st.info("Nenhum dado processado. Va para a aba Triagem primeiro.")
        st.stop()

    export_scope = st.radio(
        "Escopo",
        ["Somente Aprovados", "Todos Processados", "Aprovados + Pendentes"],
        horizontal=True,
    )

    all_data = st.session_state["processed_data"]
    if export_scope == "Somente Aprovados":
        export_list = [
            d for d in all_data
            if st.session_state["approvals"].get(d["uid"]) == "Aprovado"
        ]
    elif export_scope == "Aprovados + Pendentes":
        export_list = [
            d for d in all_data
            if st.session_state["approvals"].get(d["uid"]) in ("Aprovado", "Pendente")
        ]
    else:
        export_list = list(all_data)

    if not export_list:
        st.warning("Nenhuma nota no escopo selecionado.")
        st.stop()

    # Metrics
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    total_val = sum(d.get("valor_total", 0) for d in export_list)
    fmt_total = (
        f"R$ {total_val:,.2f}"
        .replace(",", "X").replace(".", ",").replace("X", ".")
    )
    m1.metric("Notas", len(export_list))
    m2.metric("Valor", fmt_total)
    m3.metric(
        "Obras",
        len(set(
            st.session_state["obras"].get(d["uid"], "CUSTO DA OBRA GERAL")
            for d in export_list
        )),
    )
    m4.metric("Itens", sum(d.get("qtd_itens", 0) for d in export_list))
    
    with_cno = sum(1 for d in export_list if d.get("cno_sugerido"))
    without_cno = len(export_list) - with_cno
    m5.metric("Com CNO", with_cno)
    m6.metric("Sem CNO", without_cno)

    st.divider()

    rows = []
    for d in export_list:
        uid = d["uid"]
        cat = st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS")
        obra = st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL")
        codigo = st.session_state.get("codigos", {}).get(uid, "")
        if not codigo:
            codigo = get_codigo_contabil(cat, obra)
            
        parcelas = d.get("parcelas", [])
        if not parcelas:
            parcelas = [{"nDup": "1", "dVenc": d.get("data_emissao"), "vDup": d.get("valor_total")}]
            
        for p in parcelas:
            rows.append({
                "Fornecedor": d["fornecedor"],
                "Vencimento Parcela": p.get("dVenc", ""),
                "Valor Parcela": float(p.get("vDup") or d.get("valor_total") or 0.0),
                "NF": d["nNF"],
                "Parcela": p.get("nDup", "1"),
                "Data Emissão NF": d["data_emissao"],
                "CNPJ Fornecedor": d.get("fornecedor_cnpj", ""),
                "Cliente": d["cliente"],
                "Valor Total NF": d["valor_total"],
                "Codigo Contabil": codigo,
                "Categoria": cat,
                "Obra": obra,
                "CNO": d.get("cno_sugerido", ""),
                "Pagamento": d.get("pagamento", ""),
                "Qtd Itens": d.get("qtd_itens", 0),
                "Status": st.session_state["approvals"].get(uid, "Pendente"),
                "Info Adicional": (d.get("infAdic", "") or "")[:200],
            })
    df_export = pd.DataFrame(rows)

    tab1, tab2, tab3, tab4 = st.tabs(["Tabela Geral (Parcelas)", "Por Obra", "Por Categoria", "Resumo por Nota"])

    with tab1:
        st.dataframe(df_export, use_container_width=True, hide_index=True, height=400)

    with tab2:
        df_obra = (
            df_export.groupby("Obra")
            .agg(Notas=("NF", "nunique"), Valor=("Valor Parcela", "sum"))
            .reset_index()
        )
        df_obra["Valor Fmt"] = df_obra["Valor"].apply(
            lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        )
        st.dataframe(
            df_obra[["Obra", "Notas", "Valor Fmt"]],
            use_container_width=True,
            hide_index=True,
        )
        st.bar_chart(df_obra.set_index("Obra")["Valor"])

    with tab3:
        df_cat = (
            df_export.groupby("Categoria")
            .agg(Notas=("NF", "nunique"), Valor=("Valor Parcela", "sum"))
            .reset_index()
        )
        df_cat["Valor Fmt"] = df_cat["Valor"].apply(
            lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        )
        st.dataframe(
            df_cat[["Categoria", "Notas", "Valor Fmt"]],
            use_container_width=True,
            hide_index=True,
        )
        st.bar_chart(df_cat.set_index("Categoria")["Valor"])

    with tab4:
        # One row per NF
        note_rows = []
        for d in export_list:
            uid = d["uid"]
            cat = st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS")
            obra = st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL")
            codigo = st.session_state.get("codigos", {}).get(uid, "")
            
            note_rows.append({
                "Fornecedor": d["fornecedor"],
                "NF": d["nNF"],
                "Valor Total": d["valor_total"],
                "Data Emissão": d["data_emissao"],
                "Obra": obra,
                "Categoria": cat,
                "Codigo Contabil": codigo,
                "CNO": d.get("cno_sugerido", ""),
                "Pagamento": d.get("pagamento", ""),
                "Qtd Itens": d.get("qtd_itens", 0),
                "Status": st.session_state["approvals"].get(uid, "Pendente"),
            })
        df_by_note = pd.DataFrame(note_rows)
        st.dataframe(df_by_note, use_container_width=True, hide_index=True, height=400)


    st.divider()

    dc1, dc2, dc3 = st.columns(3)

    excel_data = export_to_excel(
        export_list,
        st.session_state["categories"],
        st.session_state["obras"],
        st.session_state["approvals"],
        codigos=st.session_state["codigos"],
    )
    if excel_data:
        dc1.download_button(
            "Baixar Excel (.xlsx)",
            data=excel_data,
            file_name="hikari_notas_triadas.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            type="primary",
        )

    csv_data = df_export.to_csv(index=False).encode("utf-8-sig")
    dc2.download_button(
        "Baixar CSV",
        data=csv_data,
        file_name="hikari_notas_triadas.csv",
        mime="text/csv",
        use_container_width=True,
    )

    detail_rows = []
    for d in export_list:
        uid = d["uid"]
        cat = st.session_state["categories"].get(uid, "DESPESAS COM MATERIAL DIVERSOS")
        obra = st.session_state["obras"].get(uid, "CUSTO DA OBRA GERAL")
        codigo = st.session_state.get("codigos", {}).get(uid, "")
        if not codigo:
            codigo = get_codigo_contabil(cat, obra)
        for item in d.get("itens", []):
            detail_rows.append({
                "NF": d["nNF"],
                "Fornecedor": d["fornecedor"],
                "Codigo Contabil": codigo,
                "Obra": obra,
                "Categoria": cat,
                **item,
            })
    if detail_rows:
        df_detail = pd.DataFrame(detail_rows)
        csv_detail = df_detail.to_csv(index=False).encode("utf-8-sig")
        dc3.download_button(
            "Baixar Itens Detalhados (CSV)",
            data=csv_detail,
            file_name="hikari_itens_detalhados.csv",
            mime="text/csv",
            use_container_width=True,
        )
