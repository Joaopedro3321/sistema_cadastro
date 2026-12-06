import base64
import json
import os
import sqlite3
import streamlit as st
import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
conexao = sqlite3.connect("cadastro.db")
cursor = conexao.cursor()

cursor.execute("""
    CREATE TABLE IF NOT EXISTS clientes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        documento TEXT NOT NULL UNIQUE,
        email TEXT
    )
""")
conexao.commit()

#ACOMPANHAMENTO DE PROCESSOS E CRIPTOATIVOS
def preparar_acompanhamento():
    conexao.execute("PRAGMA foreign_keys = ON;")


    conexao.executescript("""
      CREATE TABLE IF NOT EXISTS processos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL
                REFERENCES clientes(id) ON DELETE CASCADE,
            numero TEXT NOT NULL,
            tribunal TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'A acompanhar',
            ultimo_evento TEXT,
            consultado_em TEXT,
            UNIQUE (cliente_id, numero, tribunal)
        );

        CREATE TABLE IF NOT EXISTS eventos_processo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            processo_id INTEGER NOT NULL
                REFERENCES processos(id) ON DELETE CASCADE,
            descricao TEXT NOT NULL,
            data_evento TEXT,
            registrado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS criptoativos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL
                REFERENCES clientes(id) ON DELETE CASCADE,
            simbolo TEXT NOT NULL,
            quantidade TEXT NOT NULL,
            custo_medio TEXT,
            UNIQUE (cliente_id, simbolo)
        );

        CREATE TABLE IF NOT EXISTS cotacoes_cripto (
            simbolo TEXT PRIMARY KEY,
            preco TEXT NOT NULL,
            moeda TEXT NOT NULL,
            provedor TEXT NOT NULL,
            consultado_em TEXT NOT NULL
        );
""")
    conexao.commit()

preparar_acompanhamento()


clientes = conexao.execute(
    "SELECT id,nome FROM clientes ORDER BY NOME"
).fetchall()
if not clientes:
        st.info("Ainda nao há clientes cadastrados. Cadastre um cliente antes de acompanhar processos ou criptoativos.")
else:
    opcoes =  {
        f"{nome} (ID:{id})": id for id,nome in clientes
    }
    clientes_selecionados = st.selectbox(
        "Cliente",
        list(opcoes),
        key="cliente_selecionado"
    )
    client_id= opcoes[clientes_selecionados]

    with st.form("novo_processo"):
        numero = st.text_input("Número do Processo")
        tribunal = st.text_input("Tribunal")
        status = st.text_input("Status",value="A acompanhar")
        salvar_processo = st.form_submit_button("Salvar Processo")

        if salvar_processo:
            if numero.strip() and tribunal.strip():
                resultado_processo = conexao.execute(
                      """
                INSERT INTO processos (cliente_id, numero, tribunal, status)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (cliente_id, numero, tribunal) DO NOTHING
                """,(client_id,numero.strip(),tribunal.strip(),status.strip())
                )

                conexao.commit()
                if resultado_processo.rowcount == 1:
                    st.success("Processo cadastrado com sucesso!")
                else:
                    st.warning("Processo já cadastrado para este cliente.")
    with st.form("novo_criptoativo"):
        simbolo = st.text_input("Símbolo do Criptoativo")
        quantidade = st.text_input("Quantidade")
        custo_medio = st.text_input("Custo Médio (opcional)")
        salvar_criptoativo = st.form_submit_button("Salvar Criptoativo")

        if salvar_criptoativo:
            if simbolo.strip() and quantidade.strip():
                try:
                    quantidade_decimal = Decimal(
                        quantidade.strip().replace(",", ".")
                    )
                    if not quantidade_decimal.is_finite() or quantidade_decimal <= 0:
                        raise InvalidOperation

                    custo_decimal = None
                    if custo_medio.strip():
                        custo_decimal = Decimal(
                            custo_medio.strip().replace(",", ".")
                        )
                        if not custo_decimal.is_finite() or custo_decimal < 0:
                            raise InvalidOperation
                except InvalidOperation:
                    st.error(
                        "Informe uma quantidade positiva e um custo médio válido."
                    )
                else:
                    conexao.execute(
                        """
                        INSERT INTO criptoativos
                            (cliente_id, simbolo, quantidade, custo_medio)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (cliente_id, simbolo) DO UPDATE SET
                            quantidade = excluded.quantidade,
                            custo_medio = COALESCE(
                                excluded.custo_medio,
                                criptoativos.custo_medio
                            )
                        """,
                        (
                            client_id,
                            simbolo.strip().upper(),
                            str(quantidade_decimal),
                            str(custo_decimal) if custo_decimal is not None else None,
                        ),
                    )
                    conexao.commit()
                    st.success("Posição do criptoativo salva/atualizada.")
            else:
                st.error("Informe o símbolo e a quantidade do criptoativo.")

    st.subheader("Processos deste cliente")
    processos_cliente = conexao.execute(
        """
        SELECT id, numero, tribunal, status, ultimo_evento, consultado_em
        FROM processos
        WHERE cliente_id = ?
        ORDER BY id DESC
        """,
        (client_id,),
    ).fetchall()

    if processos_cliente:
        st.dataframe(
            [
                {
                    "ID": processo[0],
                    "Número": processo[1],
                    "Tribunal": processo[2],
                    "Status": processo[3],
                    "Último evento": processo[4],
                    "Última consulta": processo[5],
                }
                for processo in processos_cliente
            ],
            hide_index=True,
        )
    else:
        st.info("Nenhum processo cadastrado para este cliente.")

    if processos_cliente:
        opcoes_processos = {
            f"{processo[1]} - {processo[2]} (ID {processo[0]})": processo[0]
            for processo in processos_cliente
        }
        with st.form("novo_evento_processo"):
            processo_selecionado = st.selectbox(
                "Processo",
                list(opcoes_processos),
                key="processo_evento",
            )
            descricao_evento = st.text_area("Descrição do evento")
            data_evento = st.text_input("Data do evento (opcional)")
            salvar_evento = st.form_submit_button("Registrar evento")

        if salvar_evento:
            if not descricao_evento.strip():
                st.error("Informe a descrição do evento.")
            else:
                processo_id = opcoes_processos[processo_selecionado]
                conexao.execute(
                    """
                    INSERT INTO eventos_processo
                        (processo_id, descricao, data_evento, registrado_em)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        processo_id,
                        descricao_evento.strip(),
                        data_evento.strip() or None,
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
                conexao.execute(
                    """
                    UPDATE processos
                    SET ultimo_evento = ?
                    WHERE id = ? AND cliente_id = ?
                    """,
                    (descricao_evento.strip(), processo_id, client_id),
                )
                conexao.commit()
                st.success("Evento registrado.")

    eventos_cliente = conexao.execute(
        """
        SELECT p.numero, p.tribunal, e.descricao, e.data_evento, e.registrado_em
        FROM eventos_processo AS e
        JOIN processos AS p ON p.id = e.processo_id
        WHERE p.cliente_id = ?
        ORDER BY e.id DESC
        """,
        (client_id,),
    ).fetchall()
    if eventos_cliente:
        st.subheader("Histórico de eventos")
        st.dataframe(
            [
                {
                    "Processo": evento[0],
                    "Tribunal": evento[1],
                    "Evento": evento[2],
                    "Data do evento": evento[3],
                    "Registrado em": evento[4],
                }
                for evento in eventos_cliente
            ],
            hide_index=True,
        )

    st.subheader("Criptoativos deste cliente")
    ativos_cliente = conexao.execute(
        """
        SELECT a.simbolo, a.quantidade, a.custo_medio,
               q.preco, q.moeda, q.provedor, q.consultado_em
        FROM criptoativos AS a
        LEFT JOIN cotacoes_cripto AS q
            ON UPPER(q.simbolo) = UPPER(a.simbolo)
        WHERE a.cliente_id = ?
        ORDER BY a.simbolo
        """,
        (client_id,),
    ).fetchall()

    if ativos_cliente:
        st.dataframe(
            [
                {
                    "Símbolo": ativo[0],
                    "Quantidade": ativo[1],
                    "Custo médio": ativo[2],
                    "Cotação": ativo[3],
                    "Moeda": ativo[4],
                    "Provedor": ativo[5],
                    "Consultado em": ativo[6],
                }
                for ativo in ativos_cliente
            ],
            hide_index=True,
        )
        st.caption(
            "Cotações só serão exibidas depois de integrar um provedor de preços."
        )
    else:
        st.info("Nenhum criptoativo cadastrado para este cliente.")



def validar_documento(documento):
    documento = re.sub(r"\D", "", documento)

    if len(documento) != 11 and len(documento) != 14:
        return False

    if documento == documento[0] * len(documento):
        return False

    if len(documento) == 11:
        pesos = [10, 9, 8, 7, 6, 5, 4, 3, 2]
        for tamanho, primeiro_peso in [(9, 10), (10, 11)]:
            soma = sum(
                int(digito) * peso
                for digito, peso in zip(
                    documento[:tamanho],
                    range(primeiro_peso, 1, -1),
                )
            )
            resto = (soma * 10) % 11
            digito = 0 if resto == 10 else resto
            if int(documento[tamanho]) != digito:
                return False
        return True

    pesos_primeiro = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma = sum(
        int(digito) * peso
        for digito, peso in zip(documento[:12], pesos_primeiro)
    )
    resto = soma % 11
    primeiro_digito = 0 if resto < 2 else 11 - resto

    if int(documento[12]) != primeiro_digito:
        return False

    pesos_segundo = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma = sum(
        int(digito) * peso
        for digito, peso in zip(documento[:13], pesos_segundo)
    )
    resto = soma % 11
    segundo_digito = 0 if resto < 2 else 11 - resto

    return int(documento[13]) == segundo_digito


def validar_email(email):
    if not email:
        return True
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None


class ErroConsultaAPI(Exception):
    pass


def requisicao_json(requisicao):
    try:
        with urlopen(requisicao, timeout=15) as resposta:
            conteudo = resposta.read()
    except HTTPError as erro:
        if erro.code == 404:
            raise ErroConsultaAPI(
                "A API retornou HTTP 404. Confira o endpoint e a resposta "
                "esperada na documentação do serviço."
            ) from erro
        if erro.code == 401:
            raise ErroConsultaAPI(
                "Autenticação recusada pela API. Confira as credenciais."
            ) from erro
        if erro.code == 403:
            raise ErroConsultaAPI(
                "A API negou o acesso. Confira produto contratado, permissões "
                "e liberação do IP."
            ) from erro
        if erro.code in (400, 422):
            raise ErroConsultaAPI(
                "A API recusou os dados enviados. Confira o documento e os "
                "parâmetros exigidos."
            ) from erro
        if erro.code == 429:
            raise ErroConsultaAPI(
                "Limite de consultas atingido. Aguarde antes de tentar novamente."
            ) from erro
        raise ErroConsultaAPI(
            f"A API retornou um erro HTTP {erro.code}. Tente novamente mais tarde."
        ) from erro
    except (TimeoutError, URLError) as erro:
        raise ErroConsultaAPI(
            "Não foi possível conectar à API. Verifique a conexão e tente novamente."
        ) from erro

    try:
        return json.loads(conteudo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise ErroConsultaAPI(
            "A API respondeu em um formato inesperado."
        ) from erro


def primeiro_valor(dados, *chaves):
    for chave in chaves:
        valor = dados.get(chave)
        if valor not in (None, ""):
            return valor
    return ""


def primeiro_email(dados):
    emails = dados.get("emails", [])
    if isinstance(emails, list):
        for item in emails:
            if isinstance(item, dict) and item.get("email"):
                return item["email"]
    return ""
# DEFINIR UMA FUNCAO PARA CONSULTA A LEMIT E SERPRO

def consultar_lemit(documento):
    token = os.getenv("LEMIT_API_TOKEN", "").strip()
    if not token:
        raise ErroConsultaAPI(
            "Configure a variável de ambiente LEMIT_API_TOKEN para consultar a Lemit."
        )

    tipo = "pessoa" if len(documento) == 11 else "empresa"
    url = f"https://api.lemit.com.br/api/v2/consulta/{tipo}"
    corpo = json.dumps({"documento": documento}).encode("utf-8")
    requisicao = Request(
        url,
        data=corpo,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    resposta = requisicao_json(requisicao)

    if resposta is None:
        return None
    if not isinstance(resposta, dict):
        raise ErroConsultaAPI("A Lemit respondeu em um formato inesperado.")
    if resposta.get("error"):
        raise ErroConsultaAPI(
            "A Lemit não autorizou a consulta. Confirme se o token pertence "
            "a um usuário de API aprovado."
        )

    chave_dados = "pessoa" if tipo == "pessoa" else "empresa"
    dados = resposta.get(chave_dados)
    if not isinstance(dados, dict) or not dados:
        return None

    return {
        "documento": documento,
        "nome": primeiro_valor(dados, "nome", "razao_social"),
        "email": primeiro_email(dados),
        "situacao": primeiro_valor(dados, "situacao_cpf", "situacao"),
    }


def obter_token_serpro():
    consumer_key = os.getenv("SERPRO_CONSUMER_KEY", "").strip()
    consumer_secret = os.getenv("SERPRO_CONSUMER_SECRET", "").strip()
    if not consumer_key or not consumer_secret:
        raise ErroConsultaAPI(
            "Configure SERPRO_CONSUMER_KEY e SERPRO_CONSUMER_SECRET "
            "como variáveis de ambiente."
        )

    credenciais = base64.b64encode(
        f"{consumer_key}:{consumer_secret}".encode("utf-8")
    ).decode("ascii")
    requisicao = Request(
        "https://gateway.apiserpro.serpro.gov.br/token",
        data=urlencode({"grant_type": "client_credentials"}).encode("ascii"),
        headers={
            "Authorization": f"Basic {credenciais}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    resposta = requisicao_json(requisicao)
    if not isinstance(resposta, dict) or not resposta.get("access_token"):
        raise ErroConsultaAPI("O SERPRO não retornou um token de acesso válido.")
    return resposta["access_token"]


def consultar_serpro(documento, nascimento=None):
    cpf = len(documento) == 11
    variavel = (
        "SERPRO_CPF_ENDPOINT_TEMPLATE"
        if cpf
        else "SERPRO_CNPJ_ENDPOINT_TEMPLATE"
    )
    modelo_url = os.getenv(variavel, "").strip()
    if not modelo_url:
        raise ErroConsultaAPI(
            f"Configure {variavel} usando a URL exata da referência Swagger "
            "disponível para o seu contrato SERPRO."
        )
    if cpf and not nascimento:
        raise ErroConsultaAPI(
            "Para consultar CPF no SERPRO, informe a data de nascimento no formato DD/MM/AAAA."
        )

    endpoint = modelo_url.replace("{documento}", quote(documento, safe=""))
    if cpf:
        endpoint = endpoint.replace(
            "{nascimento}",
            quote(nascimento.strftime("%d%m%Y"), safe=""),
        )
    if "{documento}" in endpoint or (cpf and "{nascimento}" in endpoint):
        raise ErroConsultaAPI(
            f"{variavel} precisa conter os marcadores "
            + ("{documento} e {nascimento}." if cpf else "{documento}.")
        )

    token = obter_token_serpro()
    requisicao = Request(
        endpoint,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        method="GET",
    )
    resposta = requisicao_json(requisicao)
    if resposta is None:
        return None
    if not isinstance(resposta, dict):
        raise ErroConsultaAPI("O SERPRO respondeu em um formato inesperado.")

    if cpf:
        situacao = resposta.get("situacao", {})
        if not isinstance(situacao, dict):
            situacao = {}
        return {
            "documento": primeiro_valor(resposta, "ni"),
            "nome": primeiro_valor(resposta, "nome", "nomeSocial"),
            "email": "",
            "situacao": primeiro_valor(situacao, "descricao"),
        }

    situacao = resposta.get("situacaoCadastral", resposta.get("situacao_cadastral", {}))
    if not isinstance(situacao, dict):
        situacao = {}
    return {
        "documento": primeiro_valor(resposta, "ni"),
        "nome": primeiro_valor(resposta, "nomeEmpresarial", "nome_empresarial"),
        "email": primeiro_valor(resposta, "correioEletronico", "correio_eletronico"),
        "situacao": primeiro_valor(situacao, "descricao", "motivo"),
    }


st.title("Cadastro de clientes")

st.subheader("Consultar documento")
with st.form("consulta_documento"):
    provedor = st.selectbox("Provedor da consulta", ["Lemit", "SERPRO"])
    documento_consulta = st.text_input("CPF ou CNPJ para consultar")
    nascimento_texto = st.text_input(
        "Data de nascimento (DD/MM/AAAA; necessária para CPF no SERPRO)"
    )
    consultar = st.form_submit_button("Consultar")

if consultar:
    documento_consulta = re.sub(r"\D", "", documento_consulta)
    if not validar_documento(documento_consulta):
        st.error("CPF ou CNPJ inválido.")
    else:
        nascimento = None
        if provedor == "SERPRO" and len(documento_consulta) == 11:
            try:
                nascimento = datetime.strptime(
                    nascimento_texto.strip(),
                    "%d/%m/%Y",
                ).date()
            except ValueError:
                st.error("Informe uma data de nascimento válida no formato DD/MM/AAAA.")

        if provedor != "SERPRO" or len(documento_consulta) != 11 or nascimento:
            try:
                with st.spinner(f"Consultando {provedor}..."):
                    resultado_consulta = (
                        consultar_lemit(documento_consulta)
                        if provedor == "Lemit"
                        else consultar_serpro(documento_consulta, nascimento)
                    )
            except ErroConsultaAPI as erro:
                st.error(str(erro))
            else:
                if resultado_consulta is None:
                    st.warning("Nenhum resultado encontrado para esse documento.")
                else:
                    st.success(f"Consulta concluída pela {provedor}.")
                    st.write(f"Nome/Razão social: {resultado_consulta['nome'] or 'Não informado'}")
                    st.write(f"Situação: {resultado_consulta['situacao'] or 'Não informada'}")
                    if resultado_consulta["email"]:
                        st.write(f"E-mail: {resultado_consulta['email']}")
                    st.session_state["nome_cadastro"] = resultado_consulta["nome"]
                    st.session_state["documento_cadastro"] = documento_consulta
                    st.session_state["email_cadastro"] = resultado_consulta["email"]

st.subheader("Cadastrar cliente")
with st.form("cadastro_cliente"):
    nome = st.text_input("Nome ou razão social", key="nome_cadastro")
    documento = st.text_input("CPF ou CNPJ", key="documento_cadastro")
    email = st.text_input("E-mail", key="email_cadastro")
    enviar = st.form_submit_button("Cadastrar")

if enviar:
    nome = nome.strip()
    documento = re.sub(r"\D", "", documento)
    email = email.strip()

    if not nome or not documento:
        st.error("Preencha o nome e o documento.")
    elif not validar_documento(documento):
        st.error("CPF ou CNPJ inválido.")
    elif not validar_email(email):
        st.error("E-mail inválido.")
    else:
        resultado_cliente = cursor.execute(
            """
            INSERT INTO clientes (nome, documento, email)
            VALUES (?, ?, ?)
            ON CONFLICT (documento) DO NOTHING
            """,
            (nome, documento, email),
        )
        conexao.commit()
        if resultado_cliente.rowcount == 1:
            st.success("Cliente cadastrado com sucesso!")
        else:
            st.error("Esse CPF ou CNPJ já está cadastrado.")


st.subheader("Clientes cadastrados")

busca = st.text_input("Buscar por nome, documento ou e-mail")

if busca.strip():
    termo = f"%{busca.strip()}%"
    cursor.execute(
        """
        SELECT id, nome, documento, email
        FROM clientes
        WHERE nome LIKE ? OR documento LIKE ? OR COALESCE(email, '') LIKE ?
        ORDER BY nome
        """,
        (termo, termo, termo),
    )
else:
    cursor.execute("""
        SELECT id, nome, documento, email
        FROM clientes
        ORDER BY nome
    """)

clientes = cursor.fetchall()

if clientes:
    clientes_editaveis = st.data_editor(
        clientes,
        column_config={
            0: st.column_config.NumberColumn("ID", disabled=True),
            1: st.column_config.TextColumn("Nome"),
            2: st.column_config.TextColumn("CPF/CNPJ"),
            3: st.column_config.TextColumn("E-mail"),
        },
        hide_index=True,
        width="stretch",
        key="editor_clientes",
    )

    if st.button("Salvar alterações"):
        try:
            alteracoes = []

            for cliente in clientes_editaveis:
                cliente_id = cliente[0]
                nome_cliente = str(cliente[1]).strip()
                documento_cliente = re.sub(r"\D", "", str(cliente[2]))
                email_cliente = (
                    "" if cliente[3] is None else str(cliente[3]).strip()
                )

                if not nome_cliente or not validar_documento(documento_cliente):
                    st.error("Nome ou documento inválido. Nenhuma alteração foi salva.")
                    break

                if not validar_email(email_cliente):
                    st.error("E-mail inválido. Nenhuma alteração foi salva.")
                    break

                alteracoes.append(
                    (
                        nome_cliente,
                        documento_cliente,
                        email_cliente,
                        cliente_id,
                    )
                )
            else:
                cursor.executemany(
                    """
                    UPDATE clientes
                    SET nome = ?, documento = ?, email = ?
                    WHERE id = ?
                    """,
                    alteracoes,
                )
                conexao.commit()
                st.success("Alterações salvas.")
                st.rerun()

        except sqlite3.IntegrityError:
            conexao.rollback()
            st.error("Existe um CPF ou CNPJ duplicado.")

    st.subheader("Excluir cliente")

    cliente_id = st.number_input(
        "ID do cliente",
        min_value=1,
        step=1,
        key="cliente_excluir",
    )
    confirmar = st.checkbox("Confirmar exclusão")

    if st.button("Excluir cliente"):
        if not confirmar:
            st.warning("Marque a confirmação antes de excluir.")
        else:
            cursor.execute(
                "DELETE FROM clientes WHERE id = ?",
                (int(cliente_id),),
            )
            conexao.commit()
            st.success("Cliente excluído.")
            st.rerun()

    buffer = io.StringIO()
    escritor = csv.writer(buffer)
    escritor.writerow(["ID", "Nome", "CPF/CNPJ", "E-mail"])
    escritor.writerows(clientes)

    st.download_button(
        "Baixar clientes em CSV",
        data=buffer.getvalue(),
        file_name="clientes.csv",
        mime="text/csv",
    )

else:
    st.info("Ainda não há clientes cadastrados.")