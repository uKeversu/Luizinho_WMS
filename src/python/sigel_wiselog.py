"""
SIGEL WiseLog
=============

Controle de utilização diária e recompensas de motoboys terceirizados.

Este módulo funciona como Blueprint dentro do mesmo processo Flask do
guarda.py. Não cria outro servidor e não depende de login dos motoboys.

Integração:

    from sigel_wiselog import (
        wiselog_bp,
        configurar_wiselog,
        create_wiselog_tables_if_not_exists,
    )

    configurar_wiselog(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
    )

    app.register_blueprint(wiselog_bp)
    
    create_wiselog_tables_if_not_exists()
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from functools import wraps
from typing import Any, Optional

from flask import Blueprint, jsonify, request


# ============================================================================
# DEPENDÊNCIAS INJETADAS
# ============================================================================

_get_mysql_connection = None
_logger = None
_verificar_autenticacao = None


# ============================================================================
# CONFIGURAÇÃO
# ============================================================================

wiselog_bp = Blueprint(
    "wiselog_bp",
    __name__,
    url_prefix="/api/wiselog",
)


class WiseLogError(Exception):
    """Erro de negócio controlado do WiseLog."""


class WiseLogValidationError(WiseLogError):
    """Erro de validação de entrada."""


class WiseLogPermissionError(WiseLogError):
    """Erro de autorização."""


def configurar_wiselog(
    get_mysql_connection,
    logger,
    verificar_autenticacao,
):
    global _get_mysql_connection
    global _logger
    global _verificar_autenticacao

    _get_mysql_connection = get_mysql_connection
    _logger = logger
    _verificar_autenticacao = verificar_autenticacao


def _log(level: str, message: str, *args):
    try:
        logger = _logger or logging.getLogger("sigel_wiselog")
        method = getattr(logger, level, None)
        if callable(method):
            method(message, *args)
    except Exception:
        pass


def _validar_dependencias():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL WiseLog não foi configurado. "
            "Execute configurar_wiselog(...) antes de utilizar o Blueprint."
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


def _commit(conexao):
    conexao.commit()


def _rollback(conexao):
    try:
        conexao.rollback()
    except Exception:
        pass


def _json_ok(data=None, status=200, **kwargs):
    payload = {"sucesso": True}
    if data is not None:
        payload["dados"] = data
    payload.update(kwargs)
    return jsonify(payload), status


def _json_error(mensagem, status=400, codigo=None, **kwargs):
    payload = {
        "sucesso": False,
        "erro": mensagem,
    }
    if codigo:
        payload["codigo"] = codigo
    payload.update(kwargs)
    return jsonify(payload), status


def _ler_json():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise WiseLogValidationError("O corpo da requisição deve ser um objeto JSON.")
    return body


def _texto(value, campo, obrigatorio=False, limite=None):
    if value is None:
        value = ""
    value = str(value).strip()

    if obrigatorio and not value:
        raise WiseLogValidationError(f"O campo '{campo}' é obrigatório.")

    if limite and len(value) > limite:
        raise WiseLogValidationError(
            f"O campo '{campo}' não pode ultrapassar {limite} caracteres."
        )

    return value or None


def _inteiro(value, campo, obrigatorio=True):
    if value is None and not obrigatorio:
        return None

    try:
        resultado = int(value)
    except (TypeError, ValueError):
        raise WiseLogValidationError(f"O campo '{campo}' deve ser numérico.")

    if resultado <= 0:
        raise WiseLogValidationError(f"O campo '{campo}' deve ser maior que zero.")

    return resultado


def _booleano(value, campo="valor"):
    if isinstance(value, bool):
        return value

    if isinstance(value, int) and value in (0, 1):
        return bool(value)

    if isinstance(value, str):
        valor = value.strip().lower()
        if valor in {"true", "1", "sim", "yes"}:
            return True
        if valor in {"false", "0", "nao", "não", "no"}:
            return False

    raise WiseLogValidationError(f"O campo '{campo}' deve ser booleano.")


def _data(value, campo="data"):
    if isinstance(value, date):
        return value

    if not value:
        raise WiseLogValidationError(f"O campo '{campo}' é obrigatório.")

    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise WiseLogValidationError(
            f"O campo '{campo}' deve estar no formato YYYY-MM-DD."
        )


def _data_iso(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _linha_dict(cursor):
    row = cursor.fetchone()
    if row is None:
        return None

    if isinstance(row, dict):
        return row

    columns = [item[0] for item in cursor.description]
    return dict(zip(columns, row))


def _linhas_dict(cursor):
    rows = cursor.fetchall() or []
    if not rows:
        return []

    if isinstance(rows[0], dict):
        return rows

    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in rows]


def _cursor(conexao):
    """Tenta cursor dict e mantém compatibilidade com conectores simples."""
    try:
        return conexao.cursor(dictionary=True)
    except TypeError:
        return conexao.cursor()


# ============================================================================
# AUTENTICAÇÃO E AUTORIZAÇÃO
# ============================================================================


def _extrair_funcionario_autenticado():
    if _verificar_autenticacao is None:
        raise RuntimeError("Função de autenticação não configurada.")

    resultado = _verificar_autenticacao()

    # Compatibilidade com verificadores que retornam (jsonify, status).
    if isinstance(resultado, tuple):
        return None

    if not isinstance(resultado, dict):
        return None

    return resultado


def _obter_usuario_atual():
    funcionario = _extrair_funcionario_autenticado()
    if not funcionario:
        return None

    codigo = (
        funcionario.get("codigo")
        or funcionario.get("cod_funcionario")
        or funcionario.get("funcionario_codigo")
    )

    return {
        "id": funcionario.get("id"),
        "codigo": codigo,
        "nome": funcionario.get("nome") or funcionario.get("funcionario"),
        "tipo": funcionario.get("tipo", "funcionario"),
        "pode_acessar_painel_gerencial": funcionario.get(
            "pode_acessar_painel_gerencial", 0
        ),
    }


def _usuario_tem_permissao(usuario):
    if not usuario:
        return False

    valor = usuario.get("pode_acessar_painel_gerencial", 0)
    return str(valor).lower() in {"1", "true", "sim", "yes"}


def _exigir_gestor():
    usuario = _obter_usuario_atual()
    if not usuario:
        raise WiseLogPermissionError("Usuário não autenticado.")

    if not _usuario_tem_permissao(usuario):
        raise WiseLogPermissionError(
            "Usuário sem permissão para administrar o WiseLog."
        )

    return usuario


def _rota_gestor(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            usuario = _exigir_gestor()
            return func(*args, usuario=usuario, **kwargs)
        except WiseLogPermissionError as exc:
            return _json_error(str(exc), 403, "FORBIDDEN")
        except WiseLogValidationError as exc:
            return _json_error(str(exc), 400, "VALIDATION_ERROR")
        except Exception:
            _log("exception", "Erro inesperado na rota WiseLog.")
            return _json_error("Erro interno ao processar a solicitação.", 500)

    return wrapper


# ============================================================================
# BANCO DE DADOS
# ============================================================================


def create_wiselog_tables_if_not_exists():
    conexao = None
    cursor = None

    comandos = [
        """
        CREATE TABLE IF NOT EXISTS wiselog_motoboys (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nome VARCHAR(150) NOT NULL,
            apelido VARCHAR(100) NULL,
            ativo TINYINT(1) NOT NULL DEFAULT 1,
            cadastrado_por INT NULL,
            criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_wiselog_motoboys_ativo (ativo),
            INDEX idx_wiselog_motoboys_nome (nome),
            CONSTRAINT fk_wiselog_motoboy_cadastrado_por
                FOREIGN KEY (cadastrado_por)
                REFERENCES funcionarios_guarda(id)
                ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS wiselog_utilizacoes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            motoboy_id INT NOT NULL,
            data_referencia DATE NOT NULL,
            utilizou_wiselog TINYINT(1) NOT NULL DEFAULT 0,
            registrado_por INT NOT NULL,
            registrado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            observacao VARCHAR(500) NULL,
            UNIQUE KEY uq_wiselog_utilizacao_dia
                (motoboy_id, data_referencia),
            INDEX idx_wiselog_utilizacao_data (data_referencia),
            INDEX idx_wiselog_utilizacao_motoboy (motoboy_id),
            CONSTRAINT fk_wiselog_utilizacao_motoboy
                FOREIGN KEY (motoboy_id)
                REFERENCES wiselog_motoboys(id)
                ON DELETE RESTRICT,
            CONSTRAINT fk_wiselog_utilizacao_registrado_por
                FOREIGN KEY (registrado_por)
                REFERENCES funcionarios_guarda(id)
                ON DELETE RESTRICT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS wiselog_recompensas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            motoboy_id INT NOT NULL,
            semana_inicio DATE NOT NULL,
            semana_fim DATE NOT NULL,
            dias_validados TINYINT UNSIGNED NOT NULL DEFAULT 0,
            status ENUM('ELEGIVEL','ENTREGUE','CANCELADA')
                NOT NULL DEFAULT 'ELEGIVEL',
            valor_dinheiro DECIMAL(10,2) NOT NULL DEFAULT 50.00,
            oleo_descricao VARCHAR(150) NULL,
            entregue_por INT NULL,
            entregue_em DATETIME NULL,
            observacao VARCHAR(500) NULL,
            criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_wiselog_recompensa_semana
                (motoboy_id, semana_inicio, semana_fim),
            INDEX idx_wiselog_recompensa_status (status),
            CONSTRAINT fk_wiselog_recompensa_motoboy
                FOREIGN KEY (motoboy_id)
                REFERENCES wiselog_motoboys(id)
                ON DELETE RESTRICT,
            CONSTRAINT fk_wiselog_recompensa_entregue_por
                FOREIGN KEY (entregue_por)
                REFERENCES funcionarios_guarda(id)
                ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS wiselog_historico (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            motoboy_id INT NULL,
            utilizacao_id INT NULL,
            recompensa_id INT NULL,
            funcionario_id INT NOT NULL,
            acao VARCHAR(60) NOT NULL,
            detalhes JSON NULL,
            criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_wiselog_historico_motoboy (motoboy_id),
            INDEX idx_wiselog_historico_data (criado_em),
            CONSTRAINT fk_wiselog_historico_motoboy
                FOREIGN KEY (motoboy_id)
                REFERENCES wiselog_motoboys(id)
                ON DELETE SET NULL,
            CONSTRAINT fk_wiselog_historico_funcionario
                FOREIGN KEY (funcionario_id)
                REFERENCES funcionarios_guarda(id)
                ON DELETE RESTRICT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
    ]

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        for comando in comandos:
            cursor.execute(comando)

        _commit(conexao)
        _log("info", "Tabelas do WiseLog verificadas/criadas com sucesso.")
    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao criar tabelas do WiseLog.")
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================================
# UTILITÁRIOS DE SEMANA E AUDITORIA
# ============================================================================


def _segunda_da_semana(referencia: date) -> date:
    return referencia - timedelta(days=referencia.weekday())


def _sexta_da_semana(referencia: date) -> date:
    return _segunda_da_semana(referencia) + timedelta(days=4)


def _periodo_semana(referencia):
    inicio = _segunda_da_semana(referencia)
    fim = _sexta_da_semana(referencia)
    return inicio, fim


def _dias_uteis(inicio, fim):
    dias = []
    atual = inicio
    while atual <= fim:
        if atual.weekday() < 5:
            dias.append(atual)
        atual += timedelta(days=timedelta(days=1).days)
    return dias


def _registrar_historico(
    cursor,
    funcionario_id,
    acao,
    motoboy_id=None,
    utilizacao_id=None,
    recompensa_id=None,
    detalhes=None,
):
    import json

    detalhes_json = json.dumps(detalhes, ensure_ascii=False, default=str) if detalhes else None

    cursor.execute(
        """
        INSERT INTO wiselog_historico (
            motoboy_id,
            utilizacao_id,
            recompensa_id,
            funcionario_id,
            acao,
            detalhes
        ) VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            motoboy_id,
            utilizacao_id,
            recompensa_id,
            funcionario_id,
            acao,
            detalhes_json,
        ),
    )


def _validar_motoboy_ativo(cursor, motoboy_id):
    cursor.execute(
        """
        SELECT id, nome, apelido, ativo
        FROM wiselog_motoboys
        WHERE id = %s
        LIMIT 1
        """,
        (motoboy_id,),
    )
    motoboy = _linha_dict(cursor)

    if not motoboy:
        raise WiseLogValidationError("Motoboy não encontrado.")

    if not motoboy.get("ativo"):
        raise WiseLogValidationError("O motoboy está inativo.")

    return motoboy


def _contar_dias_validados(cursor, motoboy_id, inicio, fim):
    cursor.execute(
        """
        SELECT COUNT(*) AS total
        FROM wiselog_utilizacoes
        WHERE motoboy_id = %s
          AND data_referencia BETWEEN %s AND %s
          AND utilizou_wiselog = 1
          AND DAYOFWEEK(data_referencia) BETWEEN 2 AND 6
        """,
        (motoboy_id, inicio, fim),
    )
    linha = _linha_dict(cursor) or {}
    return int(linha.get("total") or 0)


# ============================================================================
# MOTObOYS
# ============================================================================


@wiselog_bp.get("/motoboys")
@_rota_gestor
def listar_motoboys(usuario):
    somente_ativos = request.args.get("ativos", "1")
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        where = ""
        parametros = []
        if somente_ativos not in {"0", "false", "False"}:
            where = "WHERE ativo = 1"

        cursor.execute(
            f"""
            SELECT
                id,
                nome,
                apelido,
                ativo,
                cadastrado_por,
                criado_em,
                atualizado_em
            FROM wiselog_motoboys
            {where}
            ORDER BY ativo DESC, nome ASC
            """,
            parametros,
        )

        rows = _linhas_dict(cursor)
        for row in rows:
            row["criado_em"] = _data_iso(row.get("criado_em"))
            row["atualizado_em"] = _data_iso(row.get("atualizado_em"))

        return _json_ok(rows)
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.post("/motoboys")
@_rota_gestor
def cadastrar_motoboy(usuario):
    body = _ler_json()
    nome = _texto(body.get("nome"), "nome", True, 150)
    apelido = _texto(body.get("apelido"), "apelido", False, 100)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            """
            SELECT id
            FROM wiselog_motoboys
            WHERE LOWER(nome) = LOWER(%s)
              AND ativo = 1
            LIMIT 1
            """,
            (nome,),
        )

        if _linha_dict(cursor):
            raise WiseLogValidationError(
                "Já existe um motoboy ativo com esse nome."
            )

        cursor.execute(
            """
            INSERT INTO wiselog_motoboys (
                nome,
                apelido,
                ativo,
                cadastrado_por
            ) VALUES (%s, %s, 1, %s)
            """,
            (nome, apelido, usuario.get("id")),
        )

        motoboy_id = cursor.lastrowid
        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=motoboy_id,
            acao="MOTOBOY_CADASTRADO",
            detalhes={"nome": nome, "apelido": apelido},
        )

        _commit(conexao)
        return _json_ok({"id": motoboy_id}, 201)
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.put("/motoboys/<int:motoboy_id>")
@_rota_gestor
def editar_motoboy(motoboy_id, usuario):
    body = _ler_json()
    nome = _texto(body.get("nome"), "nome", True, 150)
    apelido = _texto(body.get("apelido"), "apelido", False, 100)
    ativo = _booleano(body.get("ativo"), "ativo") if "ativo" in body else None

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            "SELECT id FROM wiselog_motoboys WHERE id = %s LIMIT 1",
            (motoboy_id,),
        )
        if not _linha_dict(cursor):
            raise WiseLogValidationError("Motoboy não encontrado.")

        if ativo is None:
            cursor.execute(
                """
                UPDATE wiselog_motoboys
                SET nome = %s, apelido = %s
                WHERE id = %s
                """,
                (nome, apelido, motoboy_id),
            )
        else:
            cursor.execute(
                """
                UPDATE wiselog_motoboys
                SET nome = %s, apelido = %s, ativo = %s
                WHERE id = %s
                """,
                (nome, apelido, int(ativo), motoboy_id),
            )

        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=motoboy_id,
            acao="MOTOBOY_ATUALIZADO",
            detalhes={"nome": nome, "apelido": apelido, "ativo": ativo},
        )

        _commit(conexao)
        return _json_ok({"id": motoboy_id})
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.patch("/motoboys/<int:motoboy_id>/status")
@_rota_gestor
def alterar_status_motoboy(motoboy_id, usuario):
    body = _ler_json()
    ativo = _booleano(body.get("ativo"), "ativo")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            """
            UPDATE wiselog_motoboys
            SET ativo = %s
            WHERE id = %s
            """,
            (int(ativo), motoboy_id),
        )

        if cursor.rowcount == 0:
            raise WiseLogValidationError("Motoboy não encontrado.")

        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=motoboy_id,
            acao="MOTOBOY_STATUS_ALTERADO",
            detalhes={"ativo": ativo},
        )

        _commit(conexao)
        return _json_ok({"id": motoboy_id, "ativo": ativo})
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================================
# SEMANA E UTILIZAÇÕES
# ============================================================================


@wiselog_bp.get("/semana")
@_rota_gestor
def consultar_semana(usuario):
    referencia = _data(request.args.get("data"), "data") if request.args.get("data") else date.today()
    inicio, fim = _periodo_semana(referencia)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            """
            SELECT
                m.id AS motoboy_id,
                m.nome,
                m.apelido,
                m.ativo,
                u.id AS utilizacao_id,
                u.data_referencia,
                u.utilizou_wiselog,
                u.registrado_por,
                u.registrado_em,
                u.atualizado_em,
                u.observacao
            FROM wiselog_motoboys m
            LEFT JOIN wiselog_utilizacoes u
                ON u.motoboy_id = m.id
               AND u.data_referencia BETWEEN %s AND %s
            WHERE m.ativo = 1
            ORDER BY m.nome ASC, u.data_referencia ASC
            """,
            (inicio, fim),
        )

        rows = _linhas_dict(cursor)
        agrupado = {}

        for row in rows:
            motoboy_id = row["motoboy_id"]
            item = agrupado.setdefault(
                motoboy_id,
                {
                    "motoboy_id": motoboy_id,
                    "nome": row.get("nome"),
                    "apelido": row.get("apelido"),
                    "dias": {},
                    "dias_validados": 0,
                    "elegivel": False,
                },
            )

            data_ref = row.get("data_referencia")
            if data_ref:
                chave = data_ref.isoformat() if hasattr(data_ref, "isoformat") else str(data_ref)
                validado = bool(row.get("utilizou_wiselog"))
                item["dias"][chave] = {
                    "utilizacao_id": row.get("utilizacao_id"),
                    "utilizou_wiselog": validado,
                    "registrado_por": row.get("registrado_por"),
                    "registrado_em": _data_iso(row.get("registrado_em")),
                    "atualizado_em": _data_iso(row.get("atualizado_em")),
                    "observacao": row.get("observacao"),
                }

        for item in agrupado.values():
            item["dias_validados"] = sum(
                1 for dia in item["dias"].values()
                if dia["utilizou_wiselog"]
            )
            item["elegivel"] = item["dias_validados"] >= 5

        return _json_ok({
            "semana_inicio": inicio.isoformat(),
            "semana_fim": fim.isoformat(),
            "motoboys": list(agrupado.values()),
        })
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.put("/utilizacoes")
@_rota_gestor
def salvar_utilizacao(usuario):
    body = _ler_json()
    motoboy_id = _inteiro(body.get("motoboy_id"), "motoboy_id")
    data_referencia = _data(body.get("data_referencia"), "data_referencia")
    utilizou = _booleano(body.get("utilizou_wiselog"), "utilizou_wiselog")
    observacao = _texto(body.get("observacao"), "observacao", False, 500)

    if data_referencia.weekday() >= 5:
        raise WiseLogValidationError(
            "O WiseLog somente pode ser validado de segunda a sexta-feira."
        )

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        _validar_motoboy_ativo(cursor, motoboy_id)

        cursor.execute(
            """
            SELECT id
            FROM wiselog_utilizacoes
            WHERE motoboy_id = %s
              AND data_referencia = %s
            LIMIT 1
            """,
            (motoboy_id, data_referencia),
        )
        existente = _linha_dict(cursor)

        if existente:
            utilizacao_id = existente["id"]
            cursor.execute(
                """
                UPDATE wiselog_utilizacoes
                SET utilizou_wiselog = %s,
                    registrado_por = %s,
                    observacao = %s
                WHERE id = %s
                """,
                (
                    int(utilizou),
                    usuario.get("id"),
                    observacao,
                    utilizacao_id,
                ),
            )
            acao = "UTILIZACAO_ATUALIZADA"
        else:
            cursor.execute(
                """
                INSERT INTO wiselog_utilizacoes (
                    motoboy_id,
                    data_referencia,
                    utilizou_wiselog,
                    registrado_por,
                    observacao
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    motoboy_id,
                    data_referencia,
                    int(utilizou),
                    usuario.get("id"),
                    observacao,
                ),
            )
            utilizacao_id = cursor.lastrowid
            acao = "UTILIZACAO_REGISTRADA"

        inicio, fim = _periodo_semana(data_referencia)
        dias_validados = _contar_dias_validados(
            cursor,
            motoboy_id,
            inicio,
            fim,
        )

        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=motoboy_id,
            utilizacao_id=utilizacao_id,
            acao=acao,
            detalhes={
                "data_referencia": data_referencia.isoformat(),
                "utilizou_wiselog": utilizou,
                "dias_validados": dias_validados,
            },
        )

        _commit(conexao)
        return _json_ok({
            "utilizacao_id": utilizacao_id,
            "motoboy_id": motoboy_id,
            "data_referencia": data_referencia.isoformat(),
            "utilizou_wiselog": utilizou,
            "dias_validados": dias_validados,
            "elegivel": dias_validados >= 5,
        })
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================================
# RECOMPENSAS
# ============================================================================



@wiselog_bp.get("/recompensas")
@_rota_gestor
def listar_recompensas(usuario):
    inicio_param = request.args.get("semana_inicio")
    status_param = request.args.get("status")

    referencia = (
        _data(inicio_param, "semana_inicio")
        if inicio_param
        else date.today()
    )

    inicio, fim = _periodo_semana(referencia)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        filtros = [
            "r.semana_inicio = %s",
            "r.semana_fim = %s",
        ]

        parametros = [inicio, fim]

        # Filtro opcional por status
        if status_param:
            status = status_param.strip().upper()

            status_permitidos = {
                "ELEGIVEL",
                "PENDENTE",
                "PENDING",
                "GERADA",
                "GENERATED",
                "ENTREGUE",
                "DELIVERED",
                "CANCELADA",
                "CANCELLED",
            }

            if status not in status_permitidos:
                return _json_ok({
                    "semana_inicio": inicio.isoformat(),
                    "semana_fim": fim.isoformat(),
                    "recompensas": [],
                })

            filtros.append("UPPER(r.status) = %s")
            parametros.append(status)

        where_clause = " AND ".join(filtros)

        cursor.execute(
            f"""
            SELECT
                r.id,
                r.motoboy_id,
                m.nome,
                m.apelido,
                r.semana_inicio,
                r.semana_fim,
                r.dias_validados,
                r.status,
                r.valor_dinheiro,
                r.oleo_descricao,
                r.entregue_por,
                r.entregue_em,
                r.observacao,
                r.criado_em,
                r.atualizado_em
            FROM wiselog_recompensas r
            INNER JOIN wiselog_motoboys m
                ON m.id = r.motoboy_id
            WHERE {where_clause}
            ORDER BY m.nome ASC
            """,
            tuple(parametros),
        )

        rows = _linhas_dict(cursor)

        for row in rows:
            for campo in (
                "semana_inicio",
                "semana_fim",
                "entregue_em",
                "criado_em",
                "atualizado_em",
            ):
                row[campo] = _data_iso(row.get(campo))

        return _json_ok({
            "semana_inicio": inicio.isoformat(),
            "semana_fim": fim.isoformat(),
            "recompensas": rows,
        })

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.post("/recompensas/gerar")
@_rota_gestor
def gerar_recompensa(usuario):
    body = _ler_json()
    motoboy_id = _inteiro(body.get("motoboy_id"), "motoboy_id")
    referencia = _data(body.get("data_referencia"), "data_referencia") if body.get("data_referencia") else date.today()
    inicio, fim = _periodo_semana(referencia)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        _validar_motoboy_ativo(cursor, motoboy_id)
        dias_validados = _contar_dias_validados(cursor, motoboy_id, inicio, fim)

        if dias_validados < 5:
            raise WiseLogValidationError(
                f"O motoboy possui apenas {dias_validados}/5 dias validados."
            )

        cursor.execute(
            """
            SELECT id, status
            FROM wiselog_recompensas
            WHERE motoboy_id = %s
              AND semana_inicio = %s
              AND semana_fim = %s
            LIMIT 1
            """,
            (motoboy_id, inicio, fim),
        )
        existente = _linha_dict(cursor)

        if existente:
            return _json_ok({
                "id": existente["id"],
                "status": existente["status"],
                "ja_existia": True,
            })

        cursor.execute(
            """
            INSERT INTO wiselog_recompensas (
                motoboy_id,
                semana_inicio,
                semana_fim,
                dias_validados,
                status,
                valor_dinheiro
            ) VALUES (%s, %s, %s, %s, 'ELEGIVEL', 50.00)
            """,
            (motoboy_id, inicio, fim, dias_validados),
        )

        recompensa_id = cursor.lastrowid
        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=motoboy_id,
            recompensa_id=recompensa_id,
            acao="RECOMPENSA_GERADA",
            detalhes={
                "semana_inicio": inicio.isoformat(),
                "semana_fim": fim.isoformat(),
                "dias_validados": dias_validados,
            },
        )

        _commit(conexao)
        return _json_ok({
            "id": recompensa_id,
            "status": "ELEGIVEL",
            "dias_validados": dias_validados,
        }, 201)
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.patch("/recompensas/<int:recompensa_id>/entregar")
@_rota_gestor
def entregar_recompensa(recompensa_id, usuario):
    body = _ler_json()
    oleo_descricao = _texto(body.get("oleo_descricao"), "oleo_descricao", True, 150)
    observacao = _texto(body.get("observacao"), "observacao", False, 500)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            """
            SELECT id, motoboy_id, status
            FROM wiselog_recompensas
            WHERE id = %s
            LIMIT 1
            """,
            (recompensa_id,),
        )
        recompensa = _linha_dict(cursor)

        if not recompensa:
            raise WiseLogValidationError("Recompensa não encontrada.")

        if recompensa["status"] == "ENTREGUE":
            raise WiseLogValidationError("Essa recompensa já foi entregue.")

        if recompensa["status"] == "CANCELADA":
            raise WiseLogValidationError("Essa recompensa está cancelada.")

        cursor.execute(
            """
            UPDATE wiselog_recompensas
            SET status = 'ENTREGUE',
                oleo_descricao = %s,
                entregue_por = %s,
                entregue_em = NOW(),
                observacao = %s
            WHERE id = %s
              AND status = 'ELEGIVEL'
            """,
            (
                oleo_descricao,
                usuario.get("id"),
                observacao,
                recompensa_id,
            ),
        )

        if cursor.rowcount == 0:
            raise WiseLogValidationError(
                "A recompensa não pôde ser entregue. Verifique o status atual."
            )

        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=recompensa["motoboy_id"],
            recompensa_id=recompensa_id,
            acao="RECOMPENSA_ENTREGUE",
            detalhes={"oleo_descricao": oleo_descricao},
        )

        _commit(conexao)
        return _json_ok({
            "id": recompensa_id,
            "status": "ENTREGUE",
            "oleo_descricao": oleo_descricao,
        })
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@wiselog_bp.patch("/recompensas/<int:recompensa_id>/cancelar")
@_rota_gestor
def cancelar_recompensa(recompensa_id, usuario):
    body = _ler_json()
    observacao = _texto(body.get("observacao"), "observacao", True, 500)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)

        cursor.execute(
            """
            SELECT id, motoboy_id, status
            FROM wiselog_recompensas
            WHERE id = %s
            LIMIT 1
            """,
            (recompensa_id,),
        )
        recompensa = _linha_dict(cursor)

        if not recompensa:
            raise WiseLogValidationError("Recompensa não encontrada.")

        if recompensa["status"] == "ENTREGUE":
            raise WiseLogValidationError(
                "Uma recompensa entregue não pode ser cancelada por esta rota."
            )

        cursor.execute(
            """
            UPDATE wiselog_recompensas
            SET status = 'CANCELADA',
                observacao = %s
            WHERE id = %s
              AND status = 'ELEGIVEL'
            """,
            (observacao, recompensa_id),
        )

        if cursor.rowcount == 0:
            raise WiseLogValidationError("A recompensa não está elegível.")

        _registrar_historico(
            cursor,
            funcionario_id=usuario.get("id"),
            motoboy_id=recompensa["motoboy_id"],
            recompensa_id=recompensa_id,
            acao="RECOMPENSA_CANCELADA",
            detalhes={"observacao": observacao},
        )

        _commit(conexao)
        return _json_ok({
            "id": recompensa_id,
            "status": "CANCELADA",
        })
    except Exception:
        _rollback(conexao)
        raise
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================================
# RELATÓRIO E HISTÓRICO
# ============================================================================


@wiselog_bp.get("/historico")
@_rota_gestor
def listar_historico(usuario):
    limite = request.args.get("limite", "100")
    try:
        limite = max(1, min(int(limite), 500))
    except ValueError:
        raise WiseLogValidationError("O limite deve ser numérico.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = _cursor(conexao)
        cursor.execute(
            """
            SELECT
                h.id,
                h.motoboy_id,
                m.nome AS motoboy_nome,
                h.utilizacao_id,
                h.recompensa_id,
                h.funcionario_id,
                h.acao,
                h.detalhes,
                h.criado_em
            FROM wiselog_historico h
            LEFT JOIN wiselog_motoboys m ON m.id = h.motoboy_id
            ORDER BY h.id DESC
            LIMIT %s
            """,
            (limite,),
        )

        rows = _linhas_dict(cursor)
        for row in rows:
            row["criado_em"] = _data_iso(row.get("criado_em"))

        return _json_ok(rows)
    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)
