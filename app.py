# Este app requer Streamlit instalado para funcionar.
# Instale com: pip install streamlit

try:
    import streamlit as st
except ModuleNotFoundError:
    raise ImportError("O módulo 'streamlit' não está instalado. Instale com: pip install streamlit")

import requests
import xml.etree.ElementTree as ET
import bcrypt
import json
import os
from typing import Dict
import pandas as pd
from datetime import datetime

# --- Configurações iniciais ---
st.set_page_config(page_title="Portal Fiscal IA", layout="wide")

# --- Simula um banco de dados de usuários ---
USERS_DB_PATH = "users_db.json"

def load_users_db():
    if os.path.exists(USERS_DB_PATH):
        with open(USERS_DB_PATH, "r") as f:
            return json.load(f)
    return {}

def save_users_db(users):
    with open(USERS_DB_PATH, "w") as f:
        json.dump(users, f)

users_db = load_users_db()

# --- Funções auxiliares ---
def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

def check_password(password, hashed):
    return bcrypt.checkpw(password.encode(), hashed.encode())

def get_regime_tributario(cnpj):
    url = f"https://www.receitaws.com.br/v1/cnpj/{cnpj}"
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0"
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            return data.get("opcao_pelo_simples"), data.get("tipo")
        else:
            st.warning(f"Erro ao consultar CNPJ. Código: {response.status_code}")
            return None, None
    except requests.RequestException as e:
        st.error(f"Erro de conexão ao consultar CNPJ: {e}")
        return None, None

def parse_nfe_xml(file):
    tree = ET.parse(file)
    root = tree.getroot()
    ns = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}
    try:
        chave = root.find(".//nfe:infNFe", ns).attrib.get('Id', '').replace('NFe', '')
        emitente = root.find(".//nfe:xNome", ns).text
        cnpj_emitente = root.find(".//nfe:CNPJ", ns).text
        valor_total = float(root.find(".//nfe:vNF", ns).text)
        imposto_icms_elem = root.find(".//nfe:vICMS", ns)
        imposto_icms = float(imposto_icms_elem.text) if imposto_icms_elem is not None else 0.0
        data_emissao_elem = root.find(".//nfe:dhEmi", ns)
        if data_emissao_elem is None:
            data_emissao_elem = root.find(".//nfe:dEmi", ns)
        data_emissao = data_emissao_elem.text if data_emissao_elem is not None else ""

        return {
            "chave": chave,
            "emitente": emitente,
            "cnpj_emitente": cnpj_emitente,
            "data_emissao": data_emissao,
            "valor_total": valor_total,
            "icms": imposto_icms
        }
    except Exception as e:
        raise ValueError(f"Erro ao extrair dados da NFe: {e}")

# --- Interface Streamlit ---
st.title("Portal Fiscal com IA")

menu = ["Login", "Registrar"]
choice = st.sidebar.selectbox("Menu", menu)

if choice == "Registrar":
    st.subheader("Registro de Empresa")
    cnpj = st.text_input("CNPJ")
    password = st.text_input("Senha", type="password")
    if st.button("Registrar"):
        if cnpj in users_db:
            st.warning("CNPJ já registrado.")
        else:
            users_db[cnpj] = {
                "password": hash_password(password),
                "regime": None,
                "tipo": None,
                "notas": []
            }
            save_users_db(users_db)
            st.success("Registrado com sucesso.")

elif choice == "Login":
    st.subheader("Login da Empresa")
    cnpj = st.text_input("CNPJ")
    password = st.text_input("Senha", type="password")
    if st.button("Entrar"):
        user = users_db.get(cnpj)
        if user and check_password(password, user["password"]):
            st.session_state["user"] = cnpj
            st.success("Login bem-sucedido.")
        else:
            st.error("Credenciais inválidas.")

# --- App principal ---
if "user" in st.session_state:
    cnpj = st.session_state["user"]
    user = users_db[cnpj]
    st.sidebar.success(f"Logado como {cnpj}")

    if user["regime"] is None:
        st.info("Buscando dados fiscais da empresa...")
        regime, tipo = get_regime_tributario(cnpj)
        if regime is not None:
            user["regime"] = "Simples Nacional" if regime else "Outro"
            user["tipo"] = tipo
            save_users_db(users_db)
            st.success(f"Regime tributário: {user['regime']}")
        else:
            st.warning("Não foi possível obter dados do CNPJ.")

    st.write(f"**Regime Tributário:** {user['regime']}")
    st.write("### Upload de Notas Fiscais")
    uploaded_files = st.file_uploader("Envie arquivos XML da NFe", accept_multiple_files=True, type="xml")

    if uploaded_files:
        for file in uploaded_files:
            try:
                dados = parse_nfe_xml(file)
                user["notas"].append(dados)
                st.success(f"Nota processada. Emitente: {dados['emitente']} | Valor total: R${dados['valor_total']} | ICMS: R${dados['icms']}")
            except Exception as e:
                st.error(f"Erro ao processar nota: {e}")
        save_users_db(users_db)

    # --- Tabela interativa e filtros ---
    if user["notas"]:
        st.write("### Notas Fiscais Processadas")
        df = pd.DataFrame(user["notas"])

        # Conversão de datas
        df["data_emissao"] = pd.to_datetime(df["data_emissao"], errors='coerce')

        # Filtros
        with st.expander("🔎 Filtros"):
            data_inicio = st.date_input("Data início", value=df["data_emissao"].min().date() if not df["data_emissao"].isna().all() else None)
            data_fim = st.date_input("Data fim", value=df["data_emissao"].max().date() if not df["data_emissao"].isna().all() else None)
            cnpjs = st.multiselect("Filtrar por CNPJ emitente", options=df["cnpj_emitente"].unique())

            filtro = df.copy()
            if data_inicio and data_fim:
                filtro = filtro[(filtro["data_emissao"].dt.date >= data_inicio) & (filtro["data_emissao"].dt.date <= data_fim)]
            if cnpjs:
                filtro = filtro[filtro["cnpj_emitente"].isin(cnpjs)]

        st.dataframe(filtro)

        # Totais agregados
        total_nfs = len(filtro)
        total_valor = filtro["valor_total"].sum()
        total_icms = filtro["icms"].sum()

        st.metric("Notas processadas", total_nfs)
        st.metric("Valor total", f"R${total_valor:,.2f}")
        st.metric("ICMS total", f"R${total_icms:,.2f}")

    st.write("### IA Fiscal - Perguntas")
    pergunta = st.text_input("Pergunte algo sobre suas notas ou regime fiscal")
    if pergunta:
        resposta = f"[IA Fictícia] Você está no regime {user['regime']}. Foram processadas {len(user['notas'])} notas fiscais. Em breve, a IA responderá com mais precisão."
        st.info(resposta)

    if st.button("Sair"):
        del st.session_state["user"]
        st.rerun()
