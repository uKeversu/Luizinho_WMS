
"""
SIGEL Ecommerce Full
====================

Controle de produtos destinados ao Mercado Livre Full.

Registro identificado por empresa + codigo_produto.
Não controla cliente, pedido ou venda individual.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from flask import Blueprint, jsonify, request


# ============================================================
# DEPENDÊNCIAS INJETADAS
# ============================================================

_get_mysql_connection = None
_logger = None
_verificar_autenticacao = None


def configurar_ecommerce_full(
    get_mysql_connection,
    logger,
    verificar_autenticacao=None,
):
    global _get_mysql_connection
    global _logger
    global _verificar_autenticacao

    _get_mysql_connection = get_mysql_connection
    _logger = logger
    _verificar_autenticacao = verificar_autenticacao


def _log(level, message, *args):
    try:
        logger = _logger or logging.getLogger("sigel_ecommerce_full")
        method = getattr(logger, level, None)
        if callable(method):
            method(message, *args)
    except Exception:
        pass


def _validar_dependencias():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL Ecommerce Full não foi configurado. "
            "Execute configurar_ecommerce_full(...) antes de utilizar o Blueprint."
        )


def _obter_conexao():
    _validar_dependencias()
    return _get_mysql_connection()


def _fechar_cursor(cursor):
    try:
        if cursor:
            cursor.close()
    except Exception:
        pass


def _fechar_conexao(conexao):
    try:
        if conexao:
            conexao.close()
    except Exception:
        pass


def _rollback(conexao):
    try:
        conexao.rollback()
    except Exception:
        pass


# ============================================================
# BLUEPRINT
# ============================================================

ecommerce_full_bp = Blueprint(
    "ecommerce_full_bp",
    __name__,
    url_prefix="/api/ecommerce/full",
)


# ============================================================
# AUTENTICAÇÃO
# ============================================================

def _obter_token():
    return request.headers.get("X-Auth-Token")


def _extrair_info_autenticacao(resultado):
    if isinstance(resultado, tuple):
        if not resultado:
            return None
        resultado = resultado[0]

    if isinstance(resultado, dict):
        return resultado

    return None


def _autenticar():
    if _verificar_autenticacao is None:
        return {"autenticado": True}

    token = _obter_token()

    try:
        try:
            resultado = _verificar_autenticacao(token)
        except TypeError:
            resultado = _verificar_autenticacao()

        return _extrair_info_autenticacao(resultado)

    except Exception as exc:
        _log(
            "warning",
            "Falha ao validar autenticação do Ecommerce Full: %s",
            exc,
        )
        return None


def _resposta_nao_autorizado():
    return jsonify({
        "sucesso": False,
        "erro": "Usuário não autenticado.",
    }), 401


# ============================================================
# HELPERS
# ============================================================

def _jsonificar(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    return valor


def _linha_para_dict(cursor, linha):
    if linha is None:
        return None

    if isinstance(linha, dict):
        resultado = dict(linha)
    else:
        nomes = [coluna[0] for coluna in (cursor.description or [])]
        resultado = dict(zip(nomes, linha))

    return {
        chave: _jsonificar(valor)
        for chave, valor in resultado.items()
    }


def _linhas_para_lista(cursor, linhas):
    return [
        _linha_para_dict(cursor, linha)
        for linha in (linhas or [])
    ]


def _ler_json():
    dados = request.get_json(silent=True)
    return dados if isinstance(dados, dict) else None


def _texto(dados, campo, limite=None):
    valor = dados.get(campo)

    if valor is None:
        return None

    valor = str(valor).strip()

    if limite is not None:
        valor = valor[:limite]

    return valor


def _inteiro(dados, campo):
    valor = dados.get(campo)

    if valor is None or valor == "":
        return None

    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _normalizar_empresa(valor):
    if valor is None:
        return None

    empresa = str(valor).strip()

    if not empresa:
        return None

    empresa = empresa.zfill(4)

    if len(empresa) > 4 or not empresa.isdigit():
        return None

    return empresa


def _erro(mensagem, status=400):
    return jsonify({
        "sucesso": False,
        "erro": mensagem,
    }), status


def _sucesso(dados=None, status=200):
    resposta = {"sucesso": True}

    if isinstance(dados, dict):
        resposta.update(dados)

    return jsonify(resposta), status


# ============================================================
# BANCO DE DADOS / MIGRAÇÃO
# ============================================================

def _coluna_existe(cursor, tabela, coluna):
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND COLUMN_NAME = %s
        """,
        (tabela, coluna),
    )

    resultado = cursor.fetchone()

    if isinstance(resultado, dict):
        return int(resultado.get("total", 0)) > 0

    return int(resultado[0]) > 0


def _indice_existe(cursor, tabela, indice):
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND INDEX_NAME = %s
        """,
        (tabela, indice),
    )

    resultado = cursor.fetchone()

    if isinstance(resultado, dict):
        return int(resultado.get("total", 0)) > 0

    return int(resultado[0]) > 0


def create_ecommerce_full_tables_if_not_exists():
    """
    Cria a tabela Full e adapta uma instalação existente.

    Registros antigos permanecem com empresa NULL, pois não é possível
    descobrir sua empresa de origem automaticamente.
    """

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS ecommerce_full_produtos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                empresa VARCHAR(4) NULL,
                codigo_produto VARCHAR(100) NOT NULL,
                descricao VARCHAR(500) NULL,
                quantidade_full INT NOT NULL DEFAULT 0,
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_ecommerce_full_empresa_codigo (
                    empresa,
                    codigo_produto
                )
            ) ENGINE=InnoDB
            """
        )

        # Compatibilidade com tabela Full criada anteriormente
        if not _coluna_existe(
            cursor,
            "ecommerce_full_produtos",
            "empresa",
        ):
            cursor.execute(
                """
                ALTER TABLE ecommerce_full_produtos
                ADD COLUMN empresa VARCHAR(4) NULL
                AFTER id
                """
            )

        # Remove o índice antigo, que impedia o mesmo código
        # de existir em empresas diferentes.
        if _indice_existe(
            cursor,
            "ecommerce_full_produtos",
            "uq_ecommerce_full_codigo",
        ):
            cursor.execute(
                """
                ALTER TABLE ecommerce_full_produtos
                DROP INDEX uq_ecommerce_full_codigo
                """
            )

        # Remove o antigo índice da venda ML, caso exista.
        if _indice_existe(
            cursor,
            "ecommerce_full_produtos",
            "idx_ecommerce_full_venda_ml",
        ):
            cursor.execute(
                """
                ALTER TABLE ecommerce_full_produtos
                DROP INDEX idx_ecommerce_full_venda_ml
                """
            )

        # Remove o campo obsoleto Venda ML.
        if _coluna_existe(
            cursor,
            "ecommerce_full_produtos",
            "venda_mercado_livre",
        ):
            cursor.execute(
                """
                ALTER TABLE ecommerce_full_produtos
                DROP COLUMN venda_mercado_livre
                """
            )

        # Garante o índice composto.
        if not _indice_existe(
            cursor,
            "ecommerce_full_produtos",
            "uq_ecommerce_full_empresa_codigo",
        ):
            cursor.execute(
                """
                ALTER TABLE ecommerce_full_produtos
                ADD UNIQUE KEY uq_ecommerce_full_empresa_codigo (
                    empresa,
                    codigo_produto
                )
                """
            )

        conexao.commit()

        _log(
            "info",
            "Tabela do SIGEL Ecommerce Full verificada/migrada.",
        )

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao criar/migrar tabela do SIGEL Ecommerce Full.",
        )
        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: CONSULTA
# ============================================================

@ecommerce_full_bp.get("/health")
def ecommerce_full_health():
    return _sucesso({
        "modulo": "SIGEL Ecommerce Full",
        "status": "ativo",
    })


@ecommerce_full_bp.get("")
def listar_produtos_full():
    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                id,
                empresa,
                codigo_produto,
                descricao,
                quantidade_full,
                criado_em,
                atualizado_em
            FROM ecommerce_full_produtos
            ORDER BY empresa ASC, codigo_produto ASC
            """
        )

        produtos = _linhas_para_lista(cursor, cursor.fetchall())

        return _sucesso({
            "produtos": produtos,
            "total": len(produtos),
        })

    except Exception:
        _log("exception", "Erro ao listar produtos do Full.")
        return _erro("Erro interno ao listar produtos Full.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: ADICIONAR / ATUALIZAR
# ============================================================

@ecommerce_full_bp.post("/produtos")
def adicionar_produto_full():
    """
    JSON esperado:

    {
        "empresa": "0003",
        "codigo_produto": "ABC123",
        "descricao": "Produto exemplo",
        "quantidade": 2
    }

    Acumula quantidade por empresa + código.
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    empresa = _normalizar_empresa(
        _texto(dados, "empresa", 4)
    )

    codigo = _texto(dados, "codigo_produto", 100)
    descricao = _texto(dados, "descricao", 500) or None
    quantidade = _inteiro(dados, "quantidade")

    if not empresa:
        return _erro("empresa é obrigatória e deve ser válida.")

    if not codigo:
        return _erro("codigo_produto é obrigatório.")

    if quantidade is None or quantidade <= 0:
        return _erro("quantidade deve ser um inteiro maior que zero.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        cursor.execute(
            """
            INSERT INTO ecommerce_full_produtos (
                empresa,
                codigo_produto,
                descricao,
                quantidade_full
            )
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                descricao = COALESCE(VALUES(descricao), descricao),
                quantidade_full = quantidade_full + VALUES(quantidade_full)
            """,
            (
                empresa,
                codigo,
                descricao,
                quantidade,
            ),
        )

        cursor.execute(
            """
            SELECT
                id,
                empresa,
                codigo_produto,
                descricao,
                quantidade_full,
                criado_em,
                atualizado_em
            FROM ecommerce_full_produtos
            WHERE empresa = %s
              AND codigo_produto = %s
            LIMIT 1
            """,
            (empresa, codigo),
        )

        produto = _linha_para_dict(cursor, cursor.fetchone())

        conexao.commit()

        return _sucesso({
            "mensagem": "Produto adicionado ao controle Full.",
            "produto": produto,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao adicionar produto %s da empresa %s ao Full.",
            codigo,
            empresa,
        )
        return _erro(
            "Erro interno ao adicionar produto ao Full.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: REMOVER
# ============================================================

@ecommerce_full_bp.delete("/produtos/<string:codigo_produto>")
def remover_produto_full(codigo_produto):
    """
    Remove o produto Full da empresa informada.

    Query string obrigatória:
        ?empresa=0003
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    codigo = str(codigo_produto).strip()
    empresa = _normalizar_empresa(request.args.get("empresa"))

    if not codigo:
        return _erro("codigo_produto é obrigatório.")

    if not empresa:
        return _erro("empresa é obrigatória.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor()

        cursor.execute(
            """
            DELETE FROM ecommerce_full_produtos
            WHERE empresa = %s
              AND codigo_produto = %s
            """,
            (empresa, codigo),
        )

        removidos = cursor.rowcount
        conexao.commit()

        if not removidos:
            return _erro("Produto não encontrado no Full para essa empresa.", 404)

        return _sucesso({
            "mensagem": "Produto removido do Full.",
        })

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao remover produto %s da empresa %s do Full.",
            codigo,
            empresa,
        )
        return _erro("Erro interno ao remover produto do Full.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)
