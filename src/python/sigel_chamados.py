
"""
SIGEL Desk
==============

Módulo independente de abertura e acompanhamento de chamados.

Integração no guarda.py:

    from sigel_chamados import (
        chamados_bp,
        configurar_chamados,
        create_chamados_tables_if_not_exists,
    )

    configurar_chamados(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
        criar_notificacao_func=criar_notificacao,
    )

    app.register_blueprint(chamados_bp)

Inicialização:

    create_chamados_tables_if_not_exists()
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
_criar_notificacao_func = None


def configurar_chamados(
    get_mysql_connection,
    logger,
    verificar_autenticacao,
    criar_notificacao_func,
):
    global _get_mysql_connection
    global _logger
    global _verificar_autenticacao
    global _criar_notificacao_func

    _get_mysql_connection = get_mysql_connection
    _logger = logger
    _verificar_autenticacao = verificar_autenticacao
    _criar_notificacao_func = criar_notificacao_func


def _log(level, message, *args):
    try:
        logger = _logger or logging.getLogger("sigel_chamados")
        method = getattr(logger, level, None)

        if callable(method):
            method(message, *args)

    except Exception:
        pass


def _obter_conexao():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL Chamados não foi configurado."
        )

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
        if conexao:
            conexao.rollback()
    except Exception:
        pass


# ============================================================
# CONFIGURAÇÕES
# ============================================================

chamados_bp = Blueprint(
    "chamados_bp",
    __name__,
    url_prefix="/api/chamados",
)


SETORES_VALIDOS = (
    "TI",
    "FINANCEIRO",
    "ESTOQUE",
    "COMPRAS",
    "GERENCIA",
    "DESPACHO",
    "DEVOLUÇÃO/GARANTIA",
    "PRAIAS",
)


PRIORIDADES_VALIDAS = (
    "BAIXA",
    "MEDIA",
    "ALTA",
    "URGENTE",
)


STATUS_VALIDOS = (
    "ABERTO",
    "EM_ATENDIMENTO",
    "AGUARDANDO_RETORNO",
    "RESOLVIDO",
)


# ============================================================
# AUTENTICAÇÃO
# ============================================================

def _autenticar():
    if _verificar_autenticacao is None:
        return None

    try:
        try:
            resultado = _verificar_autenticacao(
                request.headers.get("X-Auth-Token")
            )
        except TypeError:
            resultado = _verificar_autenticacao()

        if isinstance(resultado, tuple):
            resultado = resultado[0] if resultado else None

        return resultado if isinstance(resultado, dict) else None

    except Exception as exc:
        _log(
            "warning",
            "Erro na autenticação do SIGEL Chamados: %s",
            exc,
        )
        return None


def _obter_codigo(info):
    if not isinstance(info, dict):
        return None

    for campo in (
        "codigo",
        "cod_funcionario",
        "funcionario_codigo",
    ):
        valor = info.get(campo)

        if valor is not None and str(valor).strip():
            return str(valor).strip()

    return None


def _obter_usuario_atual(cursor, info):
    codigo = _obter_codigo(info)

    if not codigo:
        return None

    cursor.execute(
        """
        SELECT
            id,
            codigo,
            nome,
            ativo,
            setor,
            superior
        FROM funcionarios_guarda
        WHERE CAST(codigo AS CHAR) = %s
        LIMIT 1
        """,
        (codigo,),
    )

    return cursor.fetchone()


def _usuario_valido(usuario):
    return (
        usuario
        and isinstance(usuario, dict)
        and int(usuario.get("ativo") or 0) == 1
    )


# ============================================================
# HELPERS
# ============================================================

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


def _ler_json():
    dados = request.get_json(silent=True)

    return dados if isinstance(dados, dict) else None


def _texto(dados, campo, limite=None):
    valor = dados.get(campo)

    if valor is None:
        return None

    valor = str(valor).strip()

    if limite:
        valor = valor[:limite]

    return valor


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _normalizar_setor(valor):
    if valor is None:
        return None

    setor = str(valor).strip().upper()

    if setor not in SETORES_VALIDOS:
        return None

    return setor


def _normalizar_prioridade(valor):
    if valor is None:
        return "MEDIA"

    prioridade = str(valor).strip().upper()

    if prioridade not in PRIORIDADES_VALIDAS:
        return None

    return prioridade


def _normalizar_status(valor):
    if valor is None:
        return None

    status = str(valor).strip().upper()

    if status not in STATUS_VALIDOS:
        return None

    return status


def _jsonificar(valor):
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()

    return valor


def _linha_dict(cursor, linha):
    if linha is None:
        return None

    if isinstance(linha, dict):
        dados = dict(linha)
    else:
        nomes = [
            coluna[0]
            for coluna in (cursor.description or [])
        ]
        dados = dict(zip(nomes, linha))

    return {
        chave: _jsonificar(valor)
        for chave, valor in dados.items()
    }


def _linhas_lista(cursor, linhas):
    return [
        _linha_dict(cursor, linha)
        for linha in (linhas or [])
    ]


def _registrar_historico(
    cursor,
    chamado_id,
    funcionario_id,
    acao,
    detalhes=None,
):
    cursor.execute(
        """
        INSERT INTO sigel_chamados_historico (
            chamado_id,
            funcionario_id,
            acao,
            detalhes
        )
        VALUES (%s, %s, %s, %s)
        """,
        (
            chamado_id,
            funcionario_id,
            acao,
            detalhes,
        ),
    )


def _criar_notificacao(
    cursor,
    funcionario_id,
    tipo,
    titulo,
    mensagem,
):
    if _criar_notificacao_func is None:
        raise RuntimeError(
            "Função de notificações não configurada."
        )

    _criar_notificacao_func(
        cursor=cursor,
        usuario_id=funcionario_id,
        tipo=tipo,
        titulo=titulo,
        mensagem=mensagem,
        nfe_id=None,
    )


# ============================================================
# BANCO DE DADOS
# ============================================================

def create_chamados_tables_if_not_exists():
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_chamados (
                id INT AUTO_INCREMENT PRIMARY KEY,

                solicitante_id INT NOT NULL,
                setor_destino VARCHAR(25) NOT NULL,
                atendente_id INT NULL,

                titulo VARCHAR(255) NOT NULL,
                descricao TEXT NOT NULL,

                prioridade ENUM(
                    'BAIXA',
                    'MEDIA',
                    'ALTA',
                    'URGENTE'
                ) NOT NULL DEFAULT 'MEDIA',

                status ENUM(
                    'ABERTO',
                    'EM_ATENDIMENTO',
                    'AGUARDANDO_RETORNO',
                    'RESOLVIDO'
                ) NOT NULL DEFAULT 'ABERTO',

                cancelado TINYINT(1) NOT NULL DEFAULT 0,
                cancelado_em DATETIME NULL,
                cancelado_por INT NULL,
                motivo_cancelamento TEXT NULL,

                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                atualizado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,

                resolvido_em DATETIME NULL,

                INDEX idx_chamados_solicitante (
                    solicitante_id
                ),

                INDEX idx_chamados_setor (
                    setor_destino
                ),

                INDEX idx_chamados_atendente (
                    atendente_id
                ),

                INDEX idx_chamados_status (
                    status
                ),

                INDEX idx_chamados_prioridade (
                    prioridade
                ),

                CONSTRAINT fk_chamado_solicitante
                    FOREIGN KEY (solicitante_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT,

                CONSTRAINT fk_chamado_atendente
                    FOREIGN KEY (atendente_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE SET NULL,

                CONSTRAINT fk_chamado_cancelador
                    FOREIGN KEY (cancelado_por)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE SET NULL
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_chamados_comentarios (
                id INT AUTO_INCREMENT PRIMARY KEY,

                chamado_id INT NOT NULL,
                funcionario_id INT NOT NULL,
                comentario TEXT NOT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_chamado_comentario (
                    chamado_id
                ),

                CONSTRAINT fk_chamado_comentario
                    FOREIGN KEY (chamado_id)
                    REFERENCES sigel_chamados(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chamado_comentario_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_chamados_historico (
                id INT AUTO_INCREMENT PRIMARY KEY,

                chamado_id INT NOT NULL,
                funcionario_id INT NOT NULL,

                acao VARCHAR(100) NOT NULL,
                detalhes TEXT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_chamado_historico (
                    chamado_id
                ),

                CONSTRAINT fk_chamado_historico
                    FOREIGN KEY (chamado_id)
                    REFERENCES sigel_chamados(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chamado_historico_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            """
        )

        # Estrutura reservada para anexos futuros.
        # Nenhuma rota de upload é habilitada nesta versão.

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_chamados_anexos (
                id INT AUTO_INCREMENT PRIMARY KEY,

                chamado_id INT NOT NULL,
                funcionario_id INT NOT NULL,

                nome_arquivo VARCHAR(255) NOT NULL,
                caminho_arquivo VARCHAR(500) NOT NULL,
                tipo_arquivo VARCHAR(100) NULL,
                tamanho_bytes BIGINT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_chamado_anexo (
                    chamado_id
                ),

                CONSTRAINT fk_chamado_anexo
                    FOREIGN KEY (chamado_id)
                    REFERENCES sigel_chamados(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chamado_anexo_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            """
        )

        # Vínculo entre chamado e tarefa criada no Kanban.
        # Cada funcionário pode criar apenas uma tarefa
        # por chamado no próprio quadro.

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_chamados_kanban (
                id INT AUTO_INCREMENT PRIMARY KEY,

                chamado_id INT NOT NULL,
                funcionario_id INT NOT NULL,
                tarefa_id INT NOT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_chamado_funcionario (
                    chamado_id,
                    funcionario_id
                ),

                UNIQUE KEY uq_chamado_tarefa (
                    tarefa_id
                ),

                CONSTRAINT fk_chamado_kanban_chamado
                    FOREIGN KEY (chamado_id)
                    REFERENCES sigel_chamados(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chamado_kanban_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT,

                CONSTRAINT fk_chamado_kanban_tarefa
                    FOREIGN KEY (tarefa_id)
                    REFERENCES kanban_tarefas(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB
            """
        )

        conexao.commit()

        _log(
            "info",
            "Tabelas do SIGEL Chamados verificadas/criadas.",
        )

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao criar tabelas do SIGEL Chamados.",
        )
        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ACESSO E PERMISSÕES
# ============================================================

def _buscar_chamado(cursor, chamado_id):
    cursor.execute(
        """
        SELECT
            c.*,

            solicitante.nome AS solicitante_nome,
            solicitante.codigo AS solicitante_codigo,
            solicitante.setor AS solicitante_setor,

            atendente.nome AS atendente_nome,
            atendente.codigo AS atendente_codigo

        FROM sigel_chamados c

        INNER JOIN funcionarios_guarda solicitante
            ON solicitante.id = c.solicitante_id

        LEFT JOIN funcionarios_guarda atendente
            ON atendente.id = c.atendente_id

        WHERE c.id = %s
        LIMIT 1
        """,
        (chamado_id,),
    )

    return cursor.fetchone()


def _eh_administrador_chamados(usuario):
    if not usuario:
        return False

    setor = _normalizar_setor(usuario.get("setor"))
    return setor in ("TI", "GERENCIA")


def _eh_superior(usuario):
    return bool(usuario and int(usuario.get("superior") or 0) == 1)


def _pode_gerenciar_setor(usuario, setor):
    """Somente superiores gerenciam; TI/GERÊNCIA mantêm alcance global."""
    if not _eh_superior(usuario):
        return False

    setor_usuario = _normalizar_setor(usuario.get("setor"))
    setor_alvo = _normalizar_setor(setor)

    return (
        setor_usuario in ("TI", "GERENCIA")
        or setor_usuario == setor_alvo
    )


def _pode_gerenciar_chamado(chamado, usuario):
    return bool(
        chamado
        and _pode_gerenciar_setor(
            usuario,
            chamado.get("setor_destino"),
        )
    )


def _pode_visualizar(chamado, usuario):
    if not chamado or not usuario:
        return False

    # TI e GERÊNCIA possuem acesso global.
    if _eh_administrador_chamados(usuario):
        return True

    if int(chamado["solicitante_id"]) == int(usuario["id"]):
        return True

    if (
        chamado.get("atendente_id") is not None
        and int(chamado["atendente_id"]) == int(usuario["id"])
    ):
        return True

    setor_usuario = _normalizar_setor(usuario.get("setor"))
    setor_chamado = _normalizar_setor(
        chamado.get("setor_destino")
    )

    return (
        setor_usuario is not None
        and setor_usuario == setor_chamado
    )


def _usuario_do_setor(chamado, usuario):
    if _eh_administrador_chamados(usuario):
        return True

    return (
        _normalizar_setor(usuario.get("setor"))
        == _normalizar_setor(chamado.get("setor_destino"))
    )


def _buscar_chamado_autorizado(
    cursor,
    chamado_id,
    usuario,
):
    chamado = _buscar_chamado(cursor, chamado_id)

    if not chamado:
        return None

    if not _pode_visualizar(chamado, usuario):
        return None

    return chamado


# ============================================================
# NOTIFICAÇÕES
# ============================================================

def _notificar_setor(
    cursor,
    chamado_id,
    setor,
    solicitante_nome,
    titulo_chamado,
):
    """
    Notifica todos os funcionários ativos do setor destinatário.
    """

    cursor.execute(
        """
        SELECT id
        FROM funcionarios_guarda
        WHERE ativo = 1
          AND UPPER(TRIM(setor)) = %s
        """,
        (setor,),
    )

    funcionarios = cursor.fetchall() or []

    mensagem = (
        f"{solicitante_nome} abriu o chamado "
        f"#{chamado_id}: {titulo_chamado}. "
        f"Acesse o SIGEL Desk para atender."
    )

    for funcionario in funcionarios:
        funcionario_id = (
            funcionario["id"]
            if isinstance(funcionario, dict)
            else funcionario[0]
        )

        _criar_notificacao(
            cursor=cursor,
            funcionario_id=funcionario_id,
            tipo="NOVO_CHAMADO",
            titulo="Novo chamado recebido",
            mensagem=mensagem,
        )


# ============================================================
# ROTAS: INFORMAÇÕES
# ============================================================

@chamados_bp.get("/perfil")
def obter_perfil_chamados():
    """Retorna setor e hierarquia consultados diretamente no banco."""
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)
        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        return _sucesso({
            "perfil": {
                "id": atual["id"],
                "codigo": atual["codigo"],
                "nome": atual["nome"],
                "setor": atual.get("setor"),
                "superior": int(atual.get("superior") or 0),
                "eh_superior": _eh_superior(atual),
                "administrador_chamados": _eh_administrador_chamados(atual),
            },
        })

    except Exception:
        _log("exception", "Erro ao obter perfil do SIGEL Chamados.")
        return _erro("Erro interno ao obter perfil.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@chamados_bp.get("/setores")
def listar_setores():
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    return _sucesso({
        "setores": list(SETORES_VALIDOS),
    })


@chamados_bp.get("/funcionarios")
def listar_funcionarios_setor():
    """
    Lista funcionários ativos de um setor.
    """

    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    setor = _normalizar_setor(
        request.args.get("setor")
    )

    if not setor:
        return _erro("Setor inválido.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        if not _pode_gerenciar_setor(atual, setor):
            return _erro(
                "Somente superiores do setor podem consultar funcionários para atribuição.",
                403,
            )

        cursor.execute(
            """
            SELECT id, codigo, nome, setor
            FROM funcionarios_guarda
            WHERE ativo = 1
              AND UPPER(TRIM(setor)) = %s
            ORDER BY nome ASC
            """,
            (setor,),
        )

        return _sucesso({
            "funcionarios": _linhas_lista(
                cursor,
                cursor.fetchall(),
            ),
        })

    except Exception:
        _log("exception", "Erro ao listar funcionários do setor.")
        return _erro("Erro interno ao listar funcionários.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: INDICADORES
# ============================================================

@chamados_bp.get("/indicadores")
def obter_indicadores():
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        administrador = _eh_administrador_chamados(atual)

        sql = """
            SELECT
                COUNT(*) AS total,

                SUM(status = 'ABERTO') AS abertos,

                SUM(status = 'EM_ATENDIMENTO')
                    AS em_atendimento,

                SUM(status = 'AGUARDANDO_RETORNO')
                    AS aguardando_retorno,

                SUM(status = 'RESOLVIDO') AS resolvidos,

                SUM(
                    prioridade = 'URGENTE'
                    AND cancelado = 0
                    AND status <> 'RESOLVIDO'
                ) AS urgentes

            FROM sigel_chamados

            WHERE cancelado = 0
        """

        valores = []

        if not administrador:
            setor = _normalizar_setor(atual.get("setor"))

            sql += """
                AND (
                    solicitante_id = %s
                    OR setor_destino = %s
                    OR atendente_id = %s
                )
            """

            valores = [
                atual["id"],
                setor or "",
                atual["id"],
            ]

        cursor.execute(sql, tuple(valores))

        indicadores = cursor.fetchone() or {}

        return _sucesso({
            "indicadores": indicadores,
        })

    except Exception:
        _log("exception", "Erro ao obter indicadores dos chamados.")
        return _erro("Erro interno ao obter indicadores.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ROTAS: LISTAGEM DE CHAMADOS
@chamados_bp.get("")
def listar_chamados():
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        administrador = _eh_administrador_chamados(atual)

        sql = """
            SELECT
                c.*,
                s.nome AS solicitante_nome,
                a.nome AS atendente_nome

            FROM sigel_chamados c

            INNER JOIN funcionarios_guarda s
                ON s.id = c.solicitante_id

            LEFT JOIN funcionarios_guarda a
                ON a.id = c.atendente_id
        """

        if administrador:
            # TI e GERÊNCIA visualizam todos os setores.
            sql += " WHERE 1 = 1 "
            valores = []

        else:
            # Funcionários comuns mantêm as permissões atuais.
            setor_usuario = _normalizar_setor(atual.get("setor"))

            sql += """
                WHERE (
                    c.solicitante_id = %s
                    OR c.setor_destino = %s
                    OR c.atendente_id = %s
                )
            """

            valores = [
                atual["id"],
                setor_usuario or "",
                atual["id"],
            ]

        incluir_cancelados = (
            request.args.get("incluir_cancelados") == "1"
        )

        if not incluir_cancelados:
            sql += " AND c.cancelado = 0 "

        status = request.args.get("status")

        if status:
            status = _normalizar_status(status)

            if not status:
                return _erro("Status inválido.")

            sql += " AND c.status = %s "
            valores.append(status)

        prioridade = request.args.get("prioridade")

        if prioridade:
            prioridade = _normalizar_prioridade(prioridade)

            if not prioridade:
                return _erro("Prioridade inválida.")

            sql += " AND c.prioridade = %s "
            valores.append(prioridade)

        setor = request.args.get("setor")

        if setor:
            setor = _normalizar_setor(setor)

            if not setor:
                return _erro("Setor inválido.")

            sql += " AND c.setor_destino = %s "
            valores.append(setor)

        busca = request.args.get("busca", "").strip()

        if busca:
            sql += """
                AND (
                    c.titulo LIKE %s
                    OR c.descricao LIKE %s
                    OR CAST(c.id AS CHAR) LIKE %s
                    OR s.nome LIKE %s
                )
            """

            termo = f"%{busca[:100]}%"

            valores.extend([
                termo,
                termo,
                termo,
                termo,
            ])

        sql += """
            ORDER BY
                c.cancelado ASC,
                FIELD(
                    c.prioridade,
                    'URGENTE',
                    'ALTA',
                    'MEDIA',
                    'BAIXA'
                ),
                c.criado_em DESC
        """

        cursor.execute(sql, tuple(valores))

        chamados = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        return _sucesso({
            "chamados": chamados,
        })

    except Exception:
        _log("exception", "Erro ao listar chamados.")
        return _erro("Erro interno ao listar chamados.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: CRIAR CHAMADO
# ============================================================

@chamados_bp.post("")
def criar_chamado():
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    titulo = _texto(dados, "titulo", 255)
    descricao = _texto(dados, "descricao", 10000)

    setor = _normalizar_setor(
        _texto(dados, "setor_destino", 25)
    )

    prioridade = _normalizar_prioridade(
        _texto(dados, "prioridade", 20)
    )

    if not titulo:
        return _erro("O título é obrigatório.")

    if not descricao:
        return _erro("A descrição é obrigatória.")

    if not setor:
        return _erro("Setor destinatário inválido.")

    if not prioridade:
        return _erro("Prioridade inválida.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        atendente_id = _inteiro(dados.get("atendente_id"))

        if atendente_id is not None:
            if not _pode_gerenciar_setor(atual, setor):
                return _erro(
                    "Somente um superior do setor pode direcionar o chamado a um colaborador.",
                    403,
                )

            cursor.execute(
                """
                SELECT id, nome, setor
                FROM funcionarios_guarda
                WHERE id = %s AND ativo = 1
                  AND UPPER(TRIM(setor)) = %s
                LIMIT 1
                """,
                (atendente_id, setor),
            )
            destinatario = cursor.fetchone()

            if not destinatario:
                return _erro(
                    "O colaborador selecionado não pertence ao setor destinatário ou está inativo.",
                    400,
                )

        status_inicial = "EM_ATENDIMENTO" if atendente_id is not None else "ABERTO"

        cursor.execute(
            """
            INSERT INTO sigel_chamados (
                solicitante_id,
                setor_destino,
                atendente_id,
                titulo,
                descricao,
                prioridade,
                status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                atual["id"],
                setor,
                atendente_id,
                titulo,
                descricao,
                prioridade,
                status_inicial,
            ),
        )

        chamado_id = cursor.lastrowid

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "CHAMADO_CRIADO",
            f"Chamado aberto para o setor {setor}.",
        )

        if atendente_id is not None:
            _registrar_historico(
                cursor,
                chamado_id,
                atual["id"],
                "CHAMADO_ATRIBUIDO",
                f"Atribuído por {atual['nome']} para {destinatario['nome']}.",
            )

            _criar_notificacao(
                cursor=cursor,
                funcionario_id=atendente_id,
                tipo="CHAMADO_ATRIBUIDO",
                titulo="Chamado atribuído a você",
                mensagem=f"O chamado #{chamado_id}: {titulo} foi atribuído a você.",
            )

        _notificar_setor(
            cursor,
            chamado_id,
            setor,
            atual["nome"],
            titulo,
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Chamado criado com sucesso.",
            "chamado_id": chamado_id,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao criar chamado.")
        return _erro("Erro interno ao criar chamado.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: DETALHES
# ============================================================

@chamados_bp.get("/<int:chamado_id>")
def obter_chamado(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado_autorizado(
            cursor,
            chamado_id,
            atual,
        )

        if not chamado:
            return _erro(
                "Chamado não encontrado ou sem permissão.",
                404,
            )

        cursor.execute(
            """
            SELECT
                h.*,
                f.nome AS funcionario_nome

            FROM sigel_chamados_historico h

            INNER JOIN funcionarios_guarda f
                ON f.id = h.funcionario_id

            WHERE h.chamado_id = %s
            ORDER BY h.criado_em ASC, h.id ASC
            """,
            (chamado_id,),
        )

        historico = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        cursor.execute(
            """
            SELECT
                c.*,
                f.nome AS funcionario_nome

            FROM sigel_chamados_comentarios c

            INNER JOIN funcionarios_guarda f
                ON f.id = c.funcionario_id

            WHERE c.chamado_id = %s
            ORDER BY c.criado_em ASC, c.id ASC
            """,
            (chamado_id,),
        )

        comentarios = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        return _sucesso({
            "chamado": _linha_dict(cursor, chamado),
            "historico": historico,
            "comentarios": comentarios,
        })

    except Exception:
        _log(
            "exception",
            "Erro ao obter chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao obter chamado.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ROTAS: ASSUMIR CHAMADO
@chamados_bp.patch("/<int:chamado_id>/assumir")
def assumir_chamado(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado(cursor, chamado_id)

        if not chamado:
            return _erro("Chamado não encontrado.", 404)

        if chamado["cancelado"]:
            return _erro("Este chamado foi cancelado.", 409)

        if not _usuario_do_setor(chamado, atual):
            return _erro(
                "Somente funcionários do setor destinatário "
                "ou administradores podem assumir este chamado.",
                403,
            )

        if chamado["status"] == "RESOLVIDO":
            return _erro("Este chamado já foi resolvido.", 409)

        if chamado["atendente_id"] is not None:
            if int(chamado["atendente_id"]) == int(atual["id"]):
                return _erro("Você já assumiu este chamado.", 409)

            return _erro(
                "Este chamado já foi assumido por outro funcionário.",
                409,
            )

        cursor.execute(
            """
            UPDATE sigel_chamados
            SET
                atendente_id = %s,
                status = 'EM_ATENDIMENTO'
            WHERE id = %s
              AND atendente_id IS NULL
              AND cancelado = 0
            """,
            (
                atual["id"],
                chamado_id,
            ),
        )

        if cursor.rowcount != 1:
            _rollback(conexao)
            return _erro(
                "Não foi possível assumir. O chamado pode ter sido "
                "assumido por outro funcionário.",
                409,
            )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "CHAMADO_ASSUMIDO",
            f"Assumido por {atual['nome']}.",
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Chamado assumido com sucesso.",
        })

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao assumir chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao assumir chamado.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: ATRIBUIR CHAMADO A COLABORADOR
# ============================================================

@chamados_bp.patch("/<int:chamado_id>/atribuir")
def atribuir_chamado(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    dados = _ler_json()
    if dados is None:
        return _erro("JSON inválido.")

    atendente_id = _inteiro(dados.get("atendente_id"))
    if not atendente_id:
        return _erro("Selecione um colaborador válido.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)
        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado(cursor, chamado_id)
        if not chamado:
            return _erro("Chamado não encontrado.", 404)

        if chamado["cancelado"]:
            return _erro("Não é possível atribuir um chamado cancelado.", 409)

        if chamado["status"] == "RESOLVIDO":
            return _erro("Não é possível atribuir um chamado resolvido.", 409)

        if not _pode_gerenciar_chamado(chamado, atual):
            return _erro(
                "Somente um superior do setor responsável pode atribuir chamados.",
                403,
            )

        cursor.execute(
            """
            SELECT id, codigo, nome, setor
            FROM funcionarios_guarda
            WHERE id = %s AND ativo = 1
              AND UPPER(TRIM(setor)) = %s
            LIMIT 1
            """,
            (atendente_id, chamado["setor_destino"]),
        )
        destinatario = cursor.fetchone()

        if not destinatario:
            return _erro(
                "O colaborador selecionado não pertence ao setor do chamado ou está inativo.",
                400,
            )

        if int(chamado.get("atendente_id") or 0) == atendente_id:
            return _erro("Este colaborador já está responsável pelo chamado.", 409)

        status_novo = (
            "EM_ATENDIMENTO"
            if chamado["status"] == "ABERTO"
            else chamado["status"]
        )

        cursor.execute(
            """
            UPDATE sigel_chamados
            SET atendente_id = %s
            WHERE id = %s AND cancelado = 0
            """,
            (atendente_id, chamado_id),
        )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "CHAMADO_ATRIBUIDO",
            (
                f"Atribuído por {atual['nome']} para {destinatario['nome']} "
                f"(código {destinatario['codigo'] if 'codigo' in destinatario else atendente_id})."
            ),
        )

        _criar_notificacao(
            cursor=cursor,
            funcionario_id=atendente_id,
            tipo="CHAMADO_ATRIBUIDO",
            titulo="Chamado atribuído a você",
            mensagem=f"O chamado #{chamado_id}: {chamado['titulo']} foi atribuído a você.",
        )

        conexao.commit()
        return _sucesso({"mensagem": f"Chamado atribuído para {destinatario['nome']} com sucesso."})

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao atribuir chamado %s.", chamado_id)
        return _erro("Erro interno ao atribuir chamado.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: ATUALIZAR STATUS
# ============================================================

@chamados_bp.patch("/<int:chamado_id>/status")
def atualizar_status_chamado(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    novo_status = _normalizar_status(
        dados.get("status")
    )

    if not novo_status:
        return _erro("Status inválido.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado(cursor, chamado_id)

        if not chamado:
            return _erro("Chamado não encontrado.", 404)

        if chamado["cancelado"]:
            return _erro(
                "Chamado cancelado não pode ser alterado.",
                409,
            )

        if not _eh_superior(atual):
            return _erro(
                "Somente superiores podem alterar o status dos chamados.",
                403,
            )

        if not _pode_gerenciar_chamado(chamado, atual):
            return _erro(
                "Você só pode alterar o status de chamados do seu setor.",
                403,
            )

        status_anterior = chamado["status"]

        if status_anterior == novo_status:
            return _erro(
                "O chamado já está nesse status.",
                409,
            )


        # Atualiza a data de resolução ou limpa ao reabrir.
        resolvido_em = (
            datetime.now()
            if novo_status == "RESOLVIDO"
            else None
        )

        cursor.execute(
            """
            UPDATE sigel_chamados
            SET
                status = %s,
                resolvido_em = %s
            WHERE id = %s
            """,
            (
                novo_status,
                resolvido_em,
                chamado_id,
            ),
        )

        # Diferencia uma reabertura de uma alteração comum.
        if status_anterior == "RESOLVIDO":
            acao = "CHAMADO_REABERTO"

            detalhes = (
                f"Chamado reaberto por {atual['nome']}. "
                f"Status: {status_anterior} -> {novo_status}."
            )

        else:
            acao = "STATUS_ALTERADO"

            detalhes = (
                f"{status_anterior} -> {novo_status}"
            )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            acao,
            detalhes,
        )

        conexao.commit()

        return _sucesso({
            "mensagem": (
                "Chamado reaberto com sucesso."
                if status_anterior == "RESOLVIDO"
                else "Status atualizado com sucesso."
            ),
        })

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao atualizar status do chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao atualizar status.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: COMENTÁRIOS
# ============================================================

@chamados_bp.post("/<int:chamado_id>/comentarios")
def adicionar_comentario(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    comentario = _texto(dados, "comentario", 10000)

    if not comentario:
        return _erro("O comentário não pode ficar vazio.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado_autorizado(
            cursor,
            chamado_id,
            atual,
        )

        if not chamado:
            return _erro(
                "Chamado não encontrado ou sem permissão.",
                404,
            )

        if chamado["cancelado"]:
            return _erro(
                "Não é possível comentar em um chamado cancelado.",
                409,
            )

        cursor.execute(
            """
            INSERT INTO sigel_chamados_comentarios (
                chamado_id,
                funcionario_id,
                comentario
            )
            VALUES (%s, %s, %s)
            """,
            (
                chamado_id,
                atual["id"],
                comentario,
            ),
        )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "COMENTARIO_ADICIONADO",
            "Comentário registrado.",
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Comentário adicionado.",
            "comentario_id": cursor.lastrowid,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao adicionar comentário no chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao adicionar comentário.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: CANCELAR CHAMADO
# ============================================================

@chamados_bp.post("/<int:chamado_id>/cancelar")
def cancelar_chamado(chamado_id):
    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    motivo = _texto(dados, "motivo", 2000)

    if not motivo:
        return _erro("Informe o motivo do cancelamento.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado(cursor, chamado_id)

        if not chamado:
            return _erro("Chamado não encontrado.", 404)

        administrador = _eh_administrador_chamados(atual)

        if (
            int(chamado["solicitante_id"]) != int(atual["id"])
            and not administrador
        ):
            return _erro(
                "Somente o solicitante, TI ou GERÊNCIA podem cancelar o chamado.",
                403,
            )

        if chamado["cancelado"]:
            return _erro("Este chamado já foi cancelado.", 409)

        cursor.execute(
            """
            UPDATE sigel_chamados
            SET
                cancelado = 1,
                cancelado_em = NOW(),
                cancelado_por = %s,
                motivo_cancelamento = %s
            WHERE id = %s
            """,
            (
                atual["id"],
                motivo,
                chamado_id,
            ),
        )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "CHAMADO_CANCELADO",
            (
                f"Cancelado por {atual['nome']}. "
                f"Motivo: {motivo}"
            ),
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Chamado cancelado com sucesso.",
        })

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao cancelar chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao cancelar chamado.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: CRIAR TAREFA NO KANBAN PESSOAL
# ============================================================

@chamados_bp.post("/<int:chamado_id>/criar-tarefa")
def criar_tarefa_kanban(chamado_id):
    """
    Cria uma tarefa no quadro pessoal do funcionário autenticado.

    A tarefa recebe:
        - título baseado no chamado;
        - descrição com referência ao chamado;
        - prioridade original;
        - criador e responsável iguais ao funcionário atual.

    O vínculo impede que o mesmo funcionário crie duas tarefas
    para o mesmo chamado.
    """

    info = _autenticar()

    if not info:
        return _erro("Usuário não autenticado.", 401)

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not _usuario_valido(atual):
            return _erro("Funcionário inválido ou inativo.", 403)

        chamado = _buscar_chamado_autorizado(
            cursor,
            chamado_id,
            atual,
        )

        if not chamado:
            return _erro(
                "Chamado não encontrado ou sem permissão.",
                404,
            )

        if chamado["cancelado"]:
            return _erro(
                "Não é possível criar uma tarefa de um chamado cancelado.",
                409,
            )

        cursor.execute(
            """
            SELECT tarefa_id
            FROM sigel_chamados_kanban
            WHERE chamado_id = %s
              AND funcionario_id = %s
            LIMIT 1
            """,
            (
                chamado_id,
                atual["id"],
            ),
        )

        existente = cursor.fetchone()

        if existente:
            return _erro(
                f"Você já criou uma tarefa para este chamado. "
                f"ID da tarefa: {existente['tarefa_id']}.",
                409,
            )

        # Obtém ou cria o quadro pessoal.
        cursor.execute(
            """
            SELECT id
            FROM kanban_quadros
            WHERE funcionario_id = %s
            LIMIT 1
            """,
            (atual["id"],),
        )

        quadro = cursor.fetchone()

        if quadro:
            quadro_id = quadro["id"]

        else:
            cursor.execute(
                """
                INSERT INTO kanban_quadros (
                    funcionario_id,
                    nome
                )
                VALUES (%s, 'Meu quadro')
                """,
                (atual["id"],),
            )

            quadro_id = cursor.lastrowid

            for nome, ordem in (
                ("A fazer", 1),
                ("Em andamento", 2),
                ("Concluído", 3),
            ):
                cursor.execute(
                    """
                    INSERT INTO kanban_colunas (
                        quadro_id,
                        nome,
                        ordem
                    )
                    VALUES (%s, %s, %s)
                    """,
                    (
                        quadro_id,
                        nome,
                        ordem,
                    ),
                )

        # Obtém a primeira coluna.
        cursor.execute(
            """
            SELECT id
            FROM kanban_colunas
            WHERE quadro_id = %s
            ORDER BY ordem ASC, id ASC
            LIMIT 1
            """,
            (quadro_id,),
        )

        coluna = cursor.fetchone()

        if not coluna:
            _rollback(conexao)
            return _erro(
                "O quadro pessoal não possui uma coluna inicial.",
                500,
            )

        titulo = (
            f"Chamado #{chamado_id} - {chamado['titulo']}"
        )[:255]

        descricao = (
            f"Atividade originada do SIGEL Chamados.\n\n"
            f"Chamado: #{chamado_id}\n"
            f"Setor: {chamado['setor_destino']}\n"
            f"Solicitante: {chamado['solicitante_nome']}\n"
            f"Prioridade: {chamado['prioridade']}\n\n"
            f"Descrição original:\n{chamado['descricao']}"
        )

        cursor.execute(
            """
            INSERT INTO kanban_tarefas (
                quadro_id,
                coluna_id,
                criador_id,
                responsavel_id,
                titulo,
                descricao,
                prioridade,
                prazo
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, NULL)
            """,
            (
                quadro_id,
                coluna["id"],
                atual["id"],
                atual["id"],
                titulo,
                descricao,
                chamado["prioridade"],
            ),
        )

        tarefa_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO sigel_chamados_kanban (
                chamado_id,
                funcionario_id,
                tarefa_id
            )
            VALUES (%s, %s, %s)
            """,
            (
                chamado_id,
                atual["id"],
                tarefa_id,
            ),
        )

        cursor.execute(
            """
            INSERT INTO kanban_historico (
                tarefa_id,
                funcionario_id,
                acao,
                detalhes
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                tarefa_id,
                atual["id"],
                "TAREFA_CRIADA_A_PARTIR_DE_CHAMADO",
                f"Chamado de origem: #{chamado_id}",
            ),
        )

        _registrar_historico(
            cursor,
            chamado_id,
            atual["id"],
            "TAREFA_KANBAN_CRIADA",
            f"Tarefa #{tarefa_id} criada no Kanban pessoal.",
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Tarefa criada no seu Kanban pessoal.",
            "chamado_id": chamado_id,
            "tarefa_id": tarefa_id,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao criar tarefa Kanban do chamado %s.",
            chamado_id,
        )
        return _erro("Erro interno ao criar tarefa no Kanban.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)
