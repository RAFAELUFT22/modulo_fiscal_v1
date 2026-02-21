"""
xml_processor.py — NF-e XML Parser (Robust)
Strips XML namespaces before parsing so that tag paths like
'ide/nNF' work regardless of whether the XML uses xmlns or not.
"""
import xml.etree.ElementTree as ET
import re

NS = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}

def _find_text(elem, path):
    """Safely extract text from an XML element path using proper namespaces."""
    if elem is None:
        return ""
    
    # Se o caminho usar namespace "nfe:", vamos deixar passar, 
    # senão, prepend "nfe:" automaticamentee para manter o código menor
    ns_path = "/".join(f"nfe:{p}" if ":" not in p else p for p in path.split("/"))
    
    node = elem.find(ns_path, NS)
    return (node.text or "").strip() if node is not None else ""


def extract_cno(inf_adic):
    """
    Robustly extracts CNO from text.
    Handles cases where text exists between 'CNO' label and the number.
    CNO is exactly 12 digits: XX.XXX.XXXXX/XX
    """
    if not inf_adic:
        return None
    
    # Normalize spaces for easier regex
    text = " ".join(inf_adic.split())
    
    # 1. Look for the "CNO" keyword and then search for a 12-digit pattern nearby
    cno_label = re.search(r"(?i)CNO", text)
    if cno_label:
        # Search in the next 100 characters for a 12-digit pattern
        search_start = cno_label.end()
        search_area = text[search_start:search_start + 100]
        
        # Look for XX.XXX.XXXXX/XX or similar variations
        match = re.search(r"(\d{2}[\.\s]?\d{3}[\.\s]?\d{5}[\.\/\s]?\d{2})", search_area)
        if match:
            digits = re.sub(r"\D", "", match.group(1))
            if len(digits) == 12:
                return digits

    # 2. Fallback: Search for the specific XX.XXX.XXXXX/XX pattern anywhere
    pattern_strict = re.search(r"(\d{2}\.\d{3}\.\d{5}/\d{2})", text)
    if pattern_strict:
        return re.sub(r"\D", "", pattern_strict.group(1))

    # 3. Last attempt: any sequence of digits that looks like a CNO (12 digits)
    # but be careful not to catch CNPJs (14 digits)
    all_digit_sequences = re.findall(r"\d[\d\.\-\/]{10,20}\d", text)
    for seq in all_digit_sequences:
        digits = re.sub(r"\D", "", seq)
        if len(digits) == 12:
            return digits
            
    return None



def extract_obra_name(inf_adic):
    """Tries to extract a human-readable project/obra name from infAdic."""
    if not inf_adic:
        return None
    # Look for "Obra: <name>" or "Referente a Obra <name>"
    match = re.search(
        r'(?:referente\s+a\s+obra|obra|projeto|ref\.?\s*obra)\s*[:\-]?\s*([^.;,\n]+)',
        inf_adic, re.IGNORECASE
    )
    if match:
        name = match.group(1).strip()
        # Clean up trailing CNO references
        name = re.sub(r'\s*CNO.*$', '', name, flags=re.IGNORECASE).strip()
        if len(name) > 3:
            return name
    return None


def fmt_brl(value_str):
    """Formats a numeric string as BRL currency."""
    try:
        v = float(value_str)
        return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, TypeError):
        return value_str or "R$ 0,00"


def parse_nfe(xml_content):
    """
    Parses a single NF-e XML (bytes or string) ignoring or respecting namespaces.
    Returns a LIST of dictionaries, where each dict represents one PARCELA (dup).
    If no parcelas are found, it returns a list with a single dictionary representing the invoice.
    """
    try:
        if isinstance(xml_content, str):
            xml_bytes = xml_content.encode("utf-8")
        else:
            xml_bytes = xml_content
            
        root = ET.fromstring(xml_bytes)

        # Tratar namespace pra raiz
        # A tag raiz pode ser <nfeProc> ou <NFe> dependendo do XML
        infNFe = root.find('.//nfe:infNFe', NS)
        if infNFe is None:
            # Caso o xml não tenha o namespace definido na URI exata, tentar fallback genérico:
            # mas vamos manter focado na instrução
            return [{"error": "Estrutura invalida de NF-e - tag <infNFe> com namespace nao encontrada."}]

        # ── IDE (Identificacao) ──
        nNF       = _find_text(infNFe, 'ide/nNF')
        serie     = _find_text(infNFe, 'ide/serie')
        dhEmi     = _find_text(infNFe, 'ide/dhEmi')
        natOp     = _find_text(infNFe, 'ide/natOp')
        tpNF      = _find_text(infNFe, 'ide/tpNF')

        # ── EMIT (Emitente / Fornecedor) ──
        emit_xNome  = _find_text(infNFe, 'emit/xNome')
        emit_xFant  = _find_text(infNFe, 'emit/xFant')
        emit_CNPJ   = _find_text(infNFe, 'emit/CNPJ')
        emit_IE     = _find_text(infNFe, 'emit/IE')
        emit_UF     = _find_text(infNFe, 'emit/enderEmit/UF')
        emit_Mun    = _find_text(infNFe, 'emit/enderEmit/xMun')

        # ── DEST (Destinatario / Cliente) ──
        dest_xNome  = _find_text(infNFe, 'dest/xNome')
        dest_CNPJ   = _find_text(infNFe, 'dest/CNPJ')
        dest_CPF    = _find_text(infNFe, 'dest/CPF')
        dest_UF     = _find_text(infNFe, 'dest/enderDest/UF')
        dest_Mun    = _find_text(infNFe, 'dest/enderDest/xMun')

        # ── TOTAL ──
        vNF     = _find_text(infNFe, 'total/ICMSTot/vNF')
        vProd   = _find_text(infNFe, 'total/ICMSTot/vProd')
        vDesc   = _find_text(infNFe, 'total/ICMSTot/vDesc')
        vFrete  = _find_text(infNFe, 'total/ICMSTot/vFrete')
        vICMS   = _find_text(infNFe, 'total/ICMSTot/vICMS')
        
        # Novos campos de impostos (IBS/CBS - Reforma Tributária)
        vIBSCBS = _find_text(infNFe, 'total/ICMSTot/vIBSCBS') or _find_text(infNFe, 'total/IBSCBSTot/vIBSCBS')
        pCBS    = _find_text(infNFe, 'total/ICMSTot/pCBS') or _find_text(infNFe, 'total/IBSCBSTot/pCBS')

        val = 0.0
        try:
            val = float(vNF)
        except (ValueError, TypeError):
            pass

        # ── ITEMS (det/prod) ──
        items = []
        dets = infNFe.findall('nfe:det', NS)
        for det in dets:
            prod = det.find('nfe:prod', NS)
            if prod is None:
                continue
            items.append({
                "codigo":     _find_text(prod, 'cProd'),
                "descricao":  _find_text(prod, 'xProd'),
                "ncm":        _find_text(prod, 'NCM'),
                "cfop":       _find_text(prod, 'CFOP'),
                "qtd":        _find_text(prod, 'qCom'),
                "unidade":    _find_text(prod, 'uCom'),
                "valor_unit": _find_text(prod, 'vUnCom'),
                "valor_total": _find_text(prod, 'vProd'),
            })

        # ── PAGAMENTO ──
        pag_tipo = _find_text(infNFe, 'pag/detPag/tPag')
        pag_valor = _find_text(infNFe, 'pag/detPag/vPag')
        TIPO_PAG = {
            "01": "Dinheiro", "02": "Cheque", "03": "Cartao Credito",
            "04": "Cartao Debito", "05": "Credito Loja", "10": "Vale Alimentacao",
            "11": "Vale Refeicao", "12": "Vale Presente", "13": "Vale Combustivel",
            "15": "Boleto", "16": "Deposito", "17": "PIX", "18": "Transferencia",
            "90": "Sem Pagamento", "99": "Outros",
        }
        pag_descricao = TIPO_PAG.get(pag_tipo, pag_tipo)

        # Date formatting
        data_emissao = dhEmi[:10] if len(dhEmi) >= 10 else dhEmi
        hora_emissao = dhEmi[11:19] if len(dhEmi) >= 19 else ""

        # ── TRANSPORTE ──
        modFrete = _find_text(infNFe, 'transp/modFrete')
        qVol = _find_text(infNFe, 'transp/vol/qVol')
        pesoL = _find_text(infNFe, 'transp/vol/pesoL')
        pesoB = _find_text(infNFe, 'transp/vol/pesoB')

        # ── ENTREGA ──
        entrega_xLgr = _find_text(infNFe, 'entrega/xLgr')
        entrega_nro = _find_text(infNFe, 'entrega/nro')
        entrega_xBairro = _find_text(infNFe, 'entrega/xBairro')
        entrega_xMun = _find_text(infNFe, 'entrega/xMun')
        entrega_UF = _find_text(infNFe, 'entrega/UF')
        
        endereco_entrega = ""
        if entrega_xLgr:
            endereco_entrega = f"{entrega_xLgr}, {entrega_nro} - {entrega_xBairro}, {entrega_xMun}-{entrega_UF}"

        # ── COBRANÇA (Parcelas) ──
        parcelas = []
        cobr = infNFe.find('nfe:cobr', NS)
        if cobr is not None:
            for dup in cobr.findall('nfe:dup', NS):
                parcelas.append({
                    "nDup": _find_text(dup, 'nDup'),
                    "dVenc": _find_text(dup, 'dVenc') or data_emissao,  # fallback to emissao
                    "vDup": float(_find_text(dup, 'vDup') or 0.0),
                })

        # ── INF ADIC ──
        infCpl = _find_text(infNFe, 'infAdic/infCpl')
        infAdFisco = _find_text(infNFe, 'infAdic/infAdFisco')
        
        # obsCont (Observações do Contribuinte) can have multiple entries
        obs_cont_list = []
        obs_nodes = infNFe.findall('nfe:infAdic/nfe:obsCont', NS)
        for obs in obs_nodes:
            x_campo = obs.get('xCampo', '')
            x_texto = _find_text(obs, 'xTexto')
            if x_texto:
                obs_cont_list.append(f"{x_campo}: {x_texto}")
        
        obsCont = " | ".join(obs_cont_list)

        # Search for CNO in all unstructured fields, now including delivery address
        combined_text = f"{infCpl} {infAdFisco} {obsCont} {endereco_entrega}"
        cno = extract_cno(combined_text)
        obra_name = extract_obra_name(combined_text)

        # ── PROTOCOLO ──
        chNFe = _find_text(root, 'protNFe/infProt/chNFe')
        nProt = _find_text(root, 'protNFe/infProt/nProt')

        base_record = {
            "nNF": nNF,
            "serie": serie,
            "chave": chNFe,
            "protocolo": nProt,
            "natureza_op": natOp,
            "tipo": "Saida" if tpNF == "1" else "Entrada",
            "data_emissao": data_emissao,
            "hora_emissao": hora_emissao,
            "fornecedor": emit_xNome,
            "fornecedor_fantasia": emit_xFant,
            "fornecedor_cnpj": emit_CNPJ,
            "fornecedor_ie": emit_IE,
            "fornecedor_uf": emit_UF,
            "fornecedor_cidade": emit_Mun,
            "cliente": dest_xNome,
            "cliente_doc": dest_CNPJ or dest_CPF,
            "cliente_uf": dest_UF,
            "cliente_cidade": dest_Mun,
            "valor_produtos": float(vProd or 0),
            "valor_desconto": float(vDesc or 0),
            "valor_frete": float(vFrete or 0),
            "valor_icms": float(vICMS or 0),
            "valor_total": val,
            "valor_formatted": fmt_brl(vNF),
            "itens": items,
            "qtd_itens": len(items),
            "qtd_parcelas": len(parcelas) if parcelas else 1,
            "pagamento": pag_descricao + " (À vista)" if (not parcelas or len(parcelas) <= 1) and pag_descricao != "Sem Pagamento" else pag_descricao,
            "pagamento_valor": fmt_brl(pag_valor),
            "modalidade_frete": modFrete,
            "volume_qtd": qVol,
            "peso_liquido": pesoL,
            "peso_bruto": pesoB,
            "endereco_entrega": endereco_entrega,
            "imposto_ibscbs": vIBSCBS,
            "imposto_pcbs": pCBS,
            "infAdic": infCpl,
            "infAdFisco": infAdFisco,
            "obsCont": obsCont,
            "cno_sugerido": cno,
            "obra_nome": obra_name,
        }

        # Flatten parcelas
        records = []
        if not parcelas:
            # Caso não tenha parcelas, gerar uma linha vazia
            rec = base_record.copy()
            rec["parcela_numero"] = "1"
            rec["parcela_vencimento"] = data_emissao
            rec["parcela_valor"] = val
            records.append(rec)
        else:
            for p in parcelas:
                rec = base_record.copy()
                rec["parcela_numero"] = p.get("nDup", "1")
                rec["parcela_vencimento"] = p.get("dVenc", data_emissao)
                rec["parcela_valor"] = p.get("vDup", 0.0)
                records.append(rec)

        return records

    except ET.ParseError as e:
        return [{"error": f"XML malformado: {str(e)}"}]
    except Exception as e:
        return [{"error": f"Erro ao processar XML: {str(e)}"}]
