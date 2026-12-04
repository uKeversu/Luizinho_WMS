
"""
SIGEL Kanban
============

Módulo de controle pessoal e colaborativo de tarefas do SIGEL.

Este módulo funciona como Blueprint dentro do mesmo processo Flask
do guarda.py. Não cria outro servidor.

Integração:

    from sigel_kanban import (
        kanban_bp,
        configurar_kanban,
        create_kanban_tables_if_not_exists,
    )

    configurar_kanban(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
    )

    app.register_blueprint(kanban_bp)
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Optional

from flask import Blueprint, jsonify, request


# ============================================================
# DEPENDÊNCIAS INJETADAS
# ============================================================

_get_mysql_connection = None
_logger = None
_verificar_autenticacao = None


def configurar_kanban(
    get_mysql_connection,
    logger,
    verificar_autenticacao,
    criar_notificacao_func
):

    # INJETA AS DEPENDÊNCIAS DO GUARDA.PY
    
    global _get_mysql_connection
    global _logger
    global _verificar_autenticacao
    global criar_notificacao

    _get_mysql_connection = get_mysql_connection
    _logger = logger
    _verificar_autenticacao = verificar_autenticacao
    criar_notificacao = criar_notificacao_func


def _log(level: str, message: str, *args):
    """
    Logger tolerante para evitar que falhas de logging
    interrompam uma operação do Kanban.
    """

    try:
        logger = _logger or logging.getLogger("sigel_kanban")
        method = getattr(logger, level, None)

        if callable(method):
            method(message, *args)

    except Exception:
        pass


def _validar_dependencias():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL Kanban não foi configurado. "
            "Execute configurar_kanban(...) antes de utilizar o Blueprint."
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

kanban_bp = Blueprint(
    "kanban_bp",
    __name__,
    url_prefix="/api/kanban",
)


# ============================================================
# AUTENTICAÇÃO
# ============================================================

def _obter_token():
    return request.headers.get("X-Auth-Token")


def _extrair_funcionario_info(resultado):
    """
    Aceita diferentes formatos possíveis de retorno da autenticação:

    - dict
    - (dict, status_code)
    - (dict, qualquer_valor)
    """

    if isinstance(resultado, tuple):
        if not resultado:
            return None

        resultado = resultado[0]

    if isinstance(resultado, dict):
        return resultado

    return None


def _autenticar():
    """
    Retorna as informações do funcionário autenticado.

    Retorno:
        dict com os dados do funcionário
        ou None caso não autenticado.
    """

    if _verificar_autenticacao is None:
        return None

    token = _obter_token()

    try:
        try:
            resultado = _verificar_autenticacao(token)
        except TypeError:
            resultado = _verificar_autenticacao()

        return _extrair_funcionario_info(resultado)

    except Exception as exc:
        _log(
            "warning",
            "Falha ao validar autenticação do Kanban: %s",
            exc,
        )
        return None


def _resposta_nao_autorizado():
    return jsonify({
        "sucesso": False,
        "erro": "Usuário não autenticado.",
    }), 401


def _obter_codigo_funcionario(info):
    """
    Identifica o código do funcionário a partir dos formatos
    utilizados pelo sistema existente.
    """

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


def _buscar_funcionario_autenticado(cursor, info):
    """
    Busca o registro correspondente em funcionarios_guarda.

    A implementação utiliza os campos já conhecidos:
    codigo, nome e ativo.
    """

    codigo = _obter_codigo_funcionario(info)

    if codigo is None:
        return None

    cursor.execute(
        """
        SELECT
            id,
            codigo,
            nome,
            ativo
        FROM funcionarios_guarda
        WHERE CAST(codigo AS CHAR) = %s
        LIMIT 1
        """,
        (codigo,),
    )

    return cursor.fetchone()


def _obter_usuario_atual(cursor, info):
    """
    Retorna o registro do funcionário autenticado.

    Formato esperado:
        {
            "id": ...,
            "codigo": ...,
            "nome": ...,
            "ativo": ...
        }
    """

    funcionario = _buscar_funcionario_autenticado(cursor, info)

    if not funcionario:
        return None

    if isinstance(funcionario, dict):
        return funcionario

    # Compatibilidade com cursores que retornam tuplas.
    return {
        "id": funcionario[0],
        "codigo": funcionario[1],
        "nome": funcionario[2],
        "ativo": funcionario[3],
    }


# ============================================================
# HELPERS
# ============================================================

COLUNAS_PADRAO = (
    ("A fazer", 1),
    ("Em andamento", 2),
    ("Concluído", 3),
)

PRIORIDADES_VALIDAS = {
    "BAIXA",
    "MEDIA",
    "ALTA",
    "URGENTE",
}


def _agora():
    return datetime.now()


def _jsonificar(valor):
    """
    Converte tipos comuns do MySQL para JSON.
    """

    if isinstance(valor, (datetime, date)):
        return valor.isoformat()

    return valor


def _linha_para_dict(cursor, linha):
    """
    Converte uma linha em dict utilizando os nomes das colunas
    retornados pelo cursor.
    """

    if linha is None:
        return None

    if isinstance(linha, dict):
        resultado = dict(linha)
    else:
        descricao = cursor.description or []
        nomes = [coluna[0] for coluna in descricao]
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

    if not isinstance(dados, dict):
        return None

    return dados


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


def _validar_prioridade(valor):
    if valor is None:
        return "MEDIA"

    valor = str(valor).upper().strip()

    if valor not in PRIORIDADES_VALIDAS:
        return None

    return valor


def _validar_data(valor):
    if valor in (None, ""):
        return None

    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        return None


def _obter_ids_compartilhamento(dados):
    """
    Recebe:

        {
            "compartilhar_com": [1, 2, 3]
        }

    Os IDs representam funcionarios_guarda.id.
    """

    valores = dados.get("compartilhar_com", [])

    if valores is None:
        return []

    if not isinstance(valores, list):
        return None

    ids = set()

    for valor in valores:
        try:
            funcionario_id = int(valor)
        except (TypeError, ValueError):
            return None

        if funcionario_id > 0:
            ids.add(funcionario_id)

    return list(ids)


def _erro(mensagem, status=400):
    return jsonify({
        "sucesso": False,
        "erro": mensagem,
    }), status


def _sucesso(dados=None, status=200):
    resposta = {
        "sucesso": True,
    }

    if isinstance(dados, dict):
        resposta.update(dados)

    return jsonify(resposta), status


# ============================================================
# BANCO DE DADOS
# ============================================================

def create_kanban_tables_if_not_exists():
    """
    Cria as tabelas do Kanban.

    Deve ser executada depois de init_pools() no guarda.py.
    """

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_quadros (
                id INT AUTO_INCREMENT PRIMARY KEY,
                funcionario_id INT NOT NULL,
                nome VARCHAR(150) NOT NULL DEFAULT 'Meu quadro',
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,

                UNIQUE KEY uq_kanban_quadro_funcionario (
                    funcionario_id
                ),

                CONSTRAINT fk_kanban_quadro_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_colunas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                quadro_id INT NOT NULL,
                nome VARCHAR(100) NOT NULL,
                ordem INT NOT NULL DEFAULT 0,
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_kanban_coluna_quadro_nome (
                    quadro_id,
                    nome
                ),

                CONSTRAINT fk_kanban_coluna_quadro
                    FOREIGN KEY (quadro_id)
                    REFERENCES kanban_quadros(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_tarefas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                quadro_id INT NOT NULL,
                coluna_id INT NOT NULL,
                criador_id INT NOT NULL,
                responsavel_id INT NULL,

                titulo VARCHAR(255) NOT NULL,
                descricao TEXT NULL,
                prioridade ENUM(
                    'BAIXA',
                    'MEDIA',
                    'ALTA',
                    'URGENTE'
                ) NOT NULL DEFAULT 'MEDIA',

                prazo DATE NULL,

                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,
                concluido_em DATETIME NULL,

                INDEX idx_kanban_tarefa_quadro (
                    quadro_id
                ),
                INDEX idx_kanban_tarefa_coluna (
                    coluna_id
                ),
                INDEX idx_kanban_tarefa_criador (
                    criador_id
                ),
                INDEX idx_kanban_tarefa_responsavel (
                    responsavel_id
                ),

                CONSTRAINT fk_kanban_tarefa_quadro
                    FOREIGN KEY (quadro_id)
                    REFERENCES kanban_quadros(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_kanban_tarefa_coluna
                    FOREIGN KEY (coluna_id)
                    REFERENCES kanban_colunas(id)
                    ON DELETE RESTRICT,

                CONSTRAINT fk_kanban_tarefa_criador
                    FOREIGN KEY (criador_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT,

                CONSTRAINT fk_kanban_tarefa_responsavel
                    FOREIGN KEY (responsavel_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE SET NULL
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_compartilhamentos (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tarefa_id INT NOT NULL,
                funcionario_id INT NOT NULL,
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_kanban_compartilhamento (
                    tarefa_id,
                    funcionario_id
                ),

                CONSTRAINT fk_kanban_compartilhamento_tarefa
                    FOREIGN KEY (tarefa_id)
                    REFERENCES kanban_tarefas(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_kanban_compartilhamento_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE CASCADE
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_comentarios (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tarefa_id INT NOT NULL,
                funcionario_id INT NOT NULL,
                comentario TEXT NOT NULL,
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_kanban_comentario_tarefa (
                    tarefa_id
                ),

                CONSTRAINT fk_kanban_comentario_tarefa
                    FOREIGN KEY (tarefa_id)
                    REFERENCES kanban_tarefas(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_kanban_comentario_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS kanban_historico (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tarefa_id INT NOT NULL,
                funcionario_id INT NOT NULL,
                acao VARCHAR(100) NOT NULL,
                detalhes TEXT NULL,
                criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_kanban_historico_tarefa (
                    tarefa_id
                ),

                CONSTRAINT fk_kanban_historico_tarefa
                    FOREIGN KEY (tarefa_id)
                    REFERENCES kanban_tarefas(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_kanban_historico_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            """
        )

        conexao.commit()

        _log("info", "Tabelas do SIGEL Kanban verificadas/criadas.")

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao criar tabelas do SIGEL Kanban.")
        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


def _obter_ou_criar_quadro(cursor, funcionario_id):
    """
    Obtém o quadro pessoal do funcionário ou cria um novo.
    """

    cursor.execute(
        """
        SELECT id, funcionario_id, nome
        FROM kanban_quadros
        WHERE funcionario_id = %s
        LIMIT 1
        """,
        (funcionario_id,),
    )

    quadro = cursor.fetchone()

    if quadro:
        return quadro["id"] if isinstance(quadro, dict) else quadro[0]

    cursor.execute(
        """
        INSERT INTO kanban_quadros (
            funcionario_id,
            nome
        )
        VALUES (%s, %s)
        """,
        (funcionario_id, "Meu quadro"),
    )

    quadro_id = cursor.lastrowid

    for nome, ordem in COLUNAS_PADRAO:
        cursor.execute(
            """
            INSERT INTO kanban_colunas (
                quadro_id,
                nome,
                ordem
            )
            VALUES (%s, %s, %s)
            """,
            (quadro_id, nome, ordem),
        )

    return quadro_id


def _obter_coluna_inicial(cursor, quadro_id):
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
        return None

    return coluna["id"] if isinstance(coluna, dict) else coluna[0]


def _buscar_tarefa_acessivel(cursor, tarefa_id, funcionario_id):
    """
    Retorna a tarefa somente se o funcionário for:

    - criador;
    - responsável;
    - pessoa com quem a tarefa foi compartilhada.
    """

    cursor.execute(
        """
        SELECT
            t.*,
            c.nome AS coluna_nome,
            c.ordem AS coluna_ordem,
            q.nome AS quadro_nome
        FROM kanban_tarefas t
        INNER JOIN kanban_colunas c
            ON c.id = t.coluna_id
        INNER JOIN kanban_quadros q
            ON q.id = t.quadro_id
        WHERE t.id = %s
          AND (
                t.criador_id = %s
                OR t.responsavel_id = %s
                OR EXISTS (
                    SELECT 1
                    FROM kanban_compartilhamentos cp
                    WHERE cp.tarefa_id = t.id
                      AND cp.funcionario_id = %s
                )
          )
        LIMIT 1
        """,
        (
            tarefa_id,
            funcionario_id,
            funcionario_id,
            funcionario_id,
        ),
    )

    return cursor.fetchone()


def _tarefa_dict(cursor, tarefa):
    return _linha_para_dict(cursor, tarefa)


def _registrar_historico(
    cursor,
    tarefa_id,
    funcionario_id,
    acao,
    detalhes=None,
):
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
            funcionario_id,
            acao,
            detalhes,
        ),
    )

def _criar_notificacao_compartilhamento(
    cursor,
    compartilhamento_ids,
    usuario_criador_id,
    nome_criador,
    titulo_tarefa
):
    """
    Cria uma notificação para cada usuário com quem a tarefa foi compartilhada.

    O criador não recebe uma notificação própria.
    """

    if not compartilhamento_ids:
        return

    titulo_notificacao = "Nova tarefa compartilhada"

    mensagem = (
        f'{nome_criador} criou a tarefa '
        f'"{titulo_tarefa}" no SIGEL Kanban '
        f'e compartilhou com você.'
    )

    for usuario_id in compartilhamento_ids:

        # Não notificar o próprio criador
        if str(usuario_id) == str(usuario_criador_id):
            continue

        criar_notificacao(
            cursor=cursor,
            usuario_id=usuario_id,
            tipo="KANBAN_TAREFA_COMPARTILHADA",
            titulo=titulo_notificacao,
            mensagem=mensagem,
            nfe_id=None
        )

def verificar_tarefas_atrasadas(cursor, funcionario_id):
    """
    Verifica tarefas atrasadas acessíveis pelo funcionário
    e cria uma notificação para cada tarefa que ainda
    não tenha sido notificada.

    Uma mesma tarefa gera apenas uma notificação de atraso.
    """

    cursor.execute(
        """
        SELECT DISTINCT
            t.id,
            t.titulo,
            t.prazo
        FROM kanban_tarefas t
        WHERE t.prazo IS NOT NULL
          AND t.prazo < CURDATE()
          AND t.concluido_em IS NULL
          AND (
                t.criador_id = %s
                OR t.responsavel_id = %s
                OR EXISTS (
                    SELECT 1
                    FROM kanban_compartilhamentos cp
                    WHERE cp.tarefa_id = t.id
                      AND cp.funcionario_id = %s
                )
          )
        ORDER BY
            t.prazo ASC,
            t.id ASC
        """,
        (
            funcionario_id,
            funcionario_id,
            funcionario_id,
        ),
    )

    tarefas_atrasadas = cursor.fetchall() or []

    for tarefa in tarefas_atrasadas:

        if isinstance(tarefa, dict):
            tarefa_id = tarefa["id"]
            titulo_tarefa = tarefa["titulo"]
            prazo = tarefa["prazo"]
        else:
            tarefa_id = tarefa[0]
            titulo_tarefa = tarefa[1]
            prazo = tarefa[2]

        # Verifica se esta tarefa já gerou uma notificação
        cursor.execute(
            """
            SELECT id
            FROM notificacoes
            WHERE usuario_id = %s
              AND tipo = 'KANBAN_TAREFA_ATRASADA'
              AND mensagem LIKE %s
            LIMIT 1
            """,
            (
                funcionario_id,
                f'%[tarefa_id={tarefa_id}]%',
            ),
        )

        if cursor.fetchone():
            continue

        mensagem = (
            f'A tarefa "{titulo_tarefa}" está atrasada. '
            f'Prazo: {prazo}. '
            f'[tarefa_id={tarefa_id}]'
        )

        criar_notificacao(
            cursor=cursor,
            usuario_id=funcionario_id,
            tipo="KANBAN_TAREFA_ATRASADA",
            titulo="Tarefa atrasada",
            mensagem=mensagem,
            nfe_id=None,
        )

def verificar_tarefas_atrasadas_no_login(funcionario_id):
    """
    Verifica tarefas atrasadas durante o login.

    Função pública utilizada pelo guarda.py.
    """

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        verificar_tarefas_atrasadas(
            cursor,
            funcionario_id,
        )

        conexao.commit()

    except Exception:
        _rollback(conexao)

        _log(
            "exception",
            "Erro ao verificar tarefas atrasadas do funcionário %s.",
            funcionario_id,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)

def _validar_funcionarios_compartilhamento(
    cursor,
    ids,
    funcionario_atual_id,
):
    """
    Confere se todos os IDs existem e estão ativos.

    O funcionário atual é removido da lista, pois o criador
    já possui acesso automaticamente.
    """

    ids = {
        int(funcionario_id)
        for funcionario_id in ids
        if int(funcionario_id) != int(funcionario_atual_id)
    }

    if not ids:
        return []

    placeholders = ", ".join(["%s"] * len(ids))

    cursor.execute(
        f"""
        SELECT id
        FROM funcionarios_guarda
        WHERE ativo = 1
          AND id IN ({placeholders})
        """,
        tuple(ids),
    )

    encontrados = cursor.fetchall() or []

    encontrados_ids = set()

    for linha in encontrados:
        if isinstance(linha, dict):
            encontrados_ids.add(int(linha["id"]))
        else:
            encontrados_ids.add(int(linha[0]))

    if encontrados_ids != ids:
        return None

    return list(encontrados_ids)


def _substituir_compartilhamentos(
    cursor,
    tarefa_id,
    ids,
):
    cursor.execute(
        """
        DELETE FROM kanban_compartilhamentos
        WHERE tarefa_id = %s
        """,
        (tarefa_id,),
    )

    for funcionario_id in ids:
        cursor.execute(
            """
            INSERT INTO kanban_compartilhamentos (
                tarefa_id,
                funcionario_id
            )
            VALUES (%s, %s)
            """,
            (
                tarefa_id,
                funcionario_id,
            ),
        )


def _buscar_compartilhamentos(cursor, tarefa_id):
    cursor.execute(
        """
        SELECT
            cp.funcionario_id,
            f.codigo,
            f.nome
        FROM kanban_compartilhamentos cp
        INNER JOIN funcionarios_guarda f
            ON f.id = cp.funcionario_id
        WHERE cp.tarefa_id = %s
        ORDER BY f.nome ASC
        """,
        (tarefa_id,),
    )

    return _linhas_para_lista(cursor, cursor.fetchall())


# ============================================================
# ROTAS: USUÁRIOS E QUADRO
# ============================================================

@kanban_bp.get("/usuarios")
def listar_usuarios_kanban():
    """
    Lista funcionários ativos para o compartilhamento individual.
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        cursor.execute(
            """
            SELECT
                id,
                codigo,
                nome
            FROM funcionarios_guarda
            WHERE ativo = 1
              AND id <> %s
            ORDER BY nome ASC
            """,
            (atual["id"],),
        )

        usuarios = _linhas_para_lista(cursor, cursor.fetchall())

        return _sucesso({
            "usuarios": usuarios,
        })

    except Exception:
        _log("exception", "Erro ao listar usuários do Kanban.")
        return _erro("Erro interno ao listar usuários.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@kanban_bp.get("")
def obter_kanban():
    """
    Retorna as colunas e todas as tarefas acessíveis ao usuário.

    O quadro pessoal do usuário é criado automaticamente na
    primeira consulta.
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        verificar_tarefas_atrasadas(
            cursor,
            atual["id"],
        )

        quadro_id = _obter_ou_criar_quadro(
            cursor,
            atual["id"],
        )

        cursor.execute(
            """
            SELECT
                id,
                nome,
                ordem
            FROM kanban_colunas
            WHERE quadro_id = %s
            ORDER BY ordem ASC, id ASC
            """,
            (quadro_id,),
        )

        colunas = _linhas_para_lista(cursor, cursor.fetchall())

        cursor.execute(
            """
            SELECT DISTINCT
                t.*,
                c.nome AS coluna_nome,
                c.ordem AS coluna_ordem
            FROM kanban_tarefas t
            INNER JOIN kanban_colunas c
                ON c.id = t.coluna_id
            WHERE t.criador_id = %s
               OR t.responsavel_id = %s
               OR EXISTS (
                    SELECT 1
                    FROM kanban_compartilhamentos cp
                    WHERE cp.tarefa_id = t.id
                      AND cp.funcionario_id = %s
               )
            ORDER BY
                t.prioridade DESC,
                t.prazo IS NULL ASC,
                t.prazo ASC,
                t.id DESC
            """,
            (
                atual["id"],
                atual["id"],
                atual["id"],
            ),
        )

        tarefas = _linhas_para_lista(cursor, cursor.fetchall())

        for tarefa in tarefas:
            tarefa["compartilhamentos"] = _buscar_compartilhamentos(
                cursor,
                tarefa["id"],
            )

        conexao.commit()

        return _sucesso({
            "quadro": {
                "id": quadro_id,
                "nome": "Meu quadro",
            },
            "colunas": colunas,
            "tarefas": tarefas,
        })

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao obter quadro do Kanban.")
        return _erro("Erro interno ao carregar o Kanban.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: TAREFAS
# ============================================================

@kanban_bp.post("/tarefas")
def criar_tarefa():
    """
    Cria uma tarefa no quadro pessoal do usuário.

    Campos aceitos:

        titulo: obrigatório
        descricao: opcional
        prioridade: BAIXA, MEDIA, ALTA ou URGENTE
        prazo: YYYY-MM-DD
        responsavel_id: opcional
        compartilhar_com: lista de funcionarios_guarda.id
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    titulo = _texto(dados, "titulo", 255)

    if not titulo:
        return _erro("O título da tarefa é obrigatório.")

    descricao = _texto(dados, "descricao", 10000) or None

    prioridade = _validar_prioridade(
        _texto(dados, "prioridade", 20)
    )

    if prioridade is None:
        return _erro(
            "Prioridade inválida. Utilize BAIXA, MEDIA, ALTA ou URGENTE."
        )

    prazo_informado = dados.get("prazo")
    prazo = _validar_data(prazo_informado)

    if prazo_informado not in (None, "") and prazo is None:
        return _erro("O prazo deve estar no formato YYYY-MM-DD.")

    responsavel_id = _inteiro(dados, "responsavel_id")

    compartilhamento_ids = _obter_ids_compartilhamento(dados)

    if compartilhamento_ids is None:
        return _erro(
            "compartilhar_com deve ser uma lista de IDs."
        )

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        quadro_id = _obter_ou_criar_quadro(
            cursor,
            atual["id"],
        )

        coluna_id = _obter_coluna_inicial(
            cursor,
            quadro_id,
        )

        if not coluna_id:
            _rollback(conexao)
            return _erro(
                "Não foi possível localizar a coluna inicial.",
                500,
            )

        if responsavel_id is not None:
            cursor.execute(
                """
                SELECT id
                FROM funcionarios_guarda
                WHERE id = %s
                  AND ativo = 1
                LIMIT 1
                """,
                (responsavel_id,),
            )

            if not cursor.fetchone():
                _rollback(conexao)
                return _erro(
                    "Responsável não encontrado ou inativo."
                )

        compartilhamento_ids = _validar_funcionarios_compartilhamento(
            cursor,
            compartilhamento_ids,
            atual["id"],
        )

        if compartilhamento_ids is None:
            _rollback(conexao)
            return _erro(
                "Um ou mais funcionários selecionados não existem "
                "ou estão inativos."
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
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                quadro_id,
                coluna_id,
                atual["id"],
                responsavel_id,
                titulo,
                descricao,
                prioridade,
                prazo,
            ),
        )

        tarefa_id = cursor.lastrowid

        _substituir_compartilhamentos(
            cursor,
            tarefa_id,
            compartilhamento_ids,
        )

        _criar_notificacao_compartilhamento(
            cursor=cursor,
            compartilhamento_ids=compartilhamento_ids,
            usuario_criador_id=atual["id"],
            nome_criador=atual["nome"],
            titulo_tarefa=titulo,
        )

        _registrar_historico(
            cursor,
            tarefa_id,
            atual["id"],
            "TAREFA_CRIADA",
            titulo,
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Tarefa criada com sucesso.",
            "tarefa_id": tarefa_id,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao criar tarefa no Kanban.")
        return _erro("Erro interno ao criar tarefa.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@kanban_bp.put("/tarefas/<int:tarefa_id>")
def atualizar_tarefa(tarefa_id):
    """
    Atualiza os dados de uma tarefa.

    Apenas o criador pode alterar os dados estruturais,
    como título, descrição e compartilhamentos.
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        tarefa = _buscar_tarefa_acessivel(
            cursor,
            tarefa_id,
            atual["id"],
        )

        if not tarefa:
            return _erro(
                "Tarefa não encontrada ou sem permissão.",
                404,
            )

        if isinstance(tarefa, dict):
            criador_id = tarefa["criador_id"]
        else:
            criador_id = tarefa[3]

        if int(criador_id) != int(atual["id"]):
            return _erro(
                "Somente o criador pode editar os dados da tarefa.",
                403,
            )

        campos = []
        valores = []

        if "titulo" in dados:
            titulo = _texto(dados, "titulo", 255)

            if not titulo:
                return _erro("O título não pode ficar vazio.")

            campos.append("titulo = %s")
            valores.append(titulo)

        if "descricao" in dados:
            descricao = _texto(dados, "descricao", 10000)

            campos.append("descricao = %s")
            valores.append(descricao or None)

        if "prioridade" in dados:
            prioridade = _validar_prioridade(
                _texto(dados, "prioridade", 20)
            )

            if prioridade is None:
                return _erro("Prioridade inválida.")

            campos.append("prioridade = %s")
            valores.append(prioridade)

        if "prazo" in dados:
            prazo_informado = dados.get("prazo")
            prazo = _validar_data(prazo_informado)

            if prazo_informado not in (None, "") and prazo is None:
                return _erro(
                    "O prazo deve estar no formato YYYY-MM-DD."
                )

            campos.append("prazo = %s")
            valores.append(prazo)

        if "responsavel_id" in dados:
            responsavel_id = _inteiro(dados, "responsavel_id")

            if responsavel_id is not None:
                cursor.execute(
                    """
                    SELECT id
                    FROM funcionarios_guarda
                    WHERE id = %s
                      AND ativo = 1
                    LIMIT 1
                    """,
                    (responsavel_id,),
                )

                if not cursor.fetchone():
                    return _erro(
                        "Responsável não encontrado ou inativo."
                    )

            campos.append("responsavel_id = %s")
            valores.append(responsavel_id)

        compartilhamentos = None

        if "compartilhar_com" in dados:
            compartilhamentos = _obter_ids_compartilhamento(dados)

            if compartilhamentos is None:
                return _erro(
                    "compartilhar_com deve ser uma lista de IDs."
                )

            compartilhamentos = _validar_funcionarios_compartilhamento(
                cursor,
                compartilhamentos,
                atual["id"],
            )

            if compartilhamentos is None:
                return _erro(
                    "Um ou mais funcionários são inválidos ou inativos."
                )

        if campos:
            valores.append(tarefa_id)

            cursor.execute(
                f"""
                UPDATE kanban_tarefas
                SET {", ".join(campos)}
                WHERE id = %s
                """,
                tuple(valores),
            )

        if compartilhamentos is not None:
            _substituir_compartilhamentos(
                cursor,
                tarefa_id,
                compartilhamentos,
            )

        _registrar_historico(
            cursor,
            tarefa_id,
            atual["id"],
            "TAREFA_ATUALIZADA",
            None,
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Tarefa atualizada com sucesso.",
        })

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao atualizar tarefa %s.", tarefa_id)
        return _erro("Erro interno ao atualizar tarefa.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@kanban_bp.patch("/tarefas/<int:tarefa_id>/mover")
def mover_tarefa(tarefa_id):
    """
    Move uma tarefa para outra coluna.

    Campos:

        coluna_id: obrigatório
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    dados = _ler_json()

    if dados is None:
        return _erro("JSON inválido.")

    coluna_id = _inteiro(dados, "coluna_id")

    if coluna_id is None:
        return _erro("coluna_id é obrigatório.")

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        tarefa = _buscar_tarefa_acessivel(
            cursor,
            tarefa_id,
            atual["id"],
        )

        if not tarefa:
            return _erro(
                "Tarefa não encontrada ou sem permissão.",
                404,
            )

        cursor.execute(
            """
            SELECT id, quadro_id, nome
            FROM kanban_colunas
            WHERE id = %s
            LIMIT 1
            """,
            (coluna_id,),
        )

        coluna = cursor.fetchone()

        if not coluna:
            return _erro("Coluna não encontrada.")

        quadro_id = (
            tarefa["quadro_id"]
            if isinstance(tarefa, dict)
            else tarefa[1]
        )

        coluna_quadro_id = (
            coluna["quadro_id"]
            if isinstance(coluna, dict)
            else coluna[1]
        )

        if int(quadro_id) != int(coluna_quadro_id):
            return _erro(
                "A coluna não pertence ao quadro da tarefa."
            )

        coluna_nome = (
            coluna["nome"]
            if isinstance(coluna, dict)
            else coluna[2]
        )

        concluido_em = _agora() if coluna_nome == "Concluído" else None

        cursor.execute(
            """
            UPDATE kanban_tarefas
            SET
                coluna_id = %s,
                concluido_em = %s
            WHERE id = %s
            """,
            (
                coluna_id,
                concluido_em,
                tarefa_id,
            ),
        )

        _registrar_historico(
            cursor,
            tarefa_id,
            atual["id"],
            "TAREFA_MOVIDA",
            f"Coluna: {coluna_nome}",
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Tarefa movida com sucesso.",
        })

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao mover tarefa %s.", tarefa_id)
        return _erro("Erro interno ao mover tarefa.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@kanban_bp.delete("/tarefas/<int:tarefa_id>")
def excluir_tarefa(tarefa_id):
    """
    Exclui uma tarefa.

    Somente o criador pode excluir.
    """

    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        tarefa = _buscar_tarefa_acessivel(
            cursor,
            tarefa_id,
            atual["id"],
        )

        if not tarefa:
            return _erro(
                "Tarefa não encontrada ou sem permissão.",
                404,
            )

        criador_id = (
            tarefa["criador_id"]
            if isinstance(tarefa, dict)
            else tarefa[3]
        )

        if int(criador_id) != int(atual["id"]):
            return _erro(
                "Somente o criador pode excluir a tarefa.",
                403,
            )

        cursor.execute(
            """
            DELETE FROM kanban_tarefas
            WHERE id = %s
            """,
            (tarefa_id,),
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Tarefa excluída com sucesso.",
        })

    except Exception:
        _rollback(conexao)
        _log("exception", "Erro ao excluir tarefa %s.", tarefa_id)
        return _erro("Erro interno ao excluir tarefa.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ============================================================
# ROTAS: COMENTÁRIOS
# ============================================================

@kanban_bp.get("/tarefas/<int:tarefa_id>/comentarios")
def listar_comentarios(tarefa_id):
    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        atual = _obter_usuario_atual(cursor, info)

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        tarefa = _buscar_tarefa_acessivel(
            cursor,
            tarefa_id,
            atual["id"],
        )

        if not tarefa:
            return _erro(
                "Tarefa não encontrada ou sem permissão.",
                404,
            )

        cursor.execute(
            """
            SELECT
                c.id,
                c.tarefa_id,
                c.funcionario_id,
                f.nome AS funcionario_nome,
                c.comentario,
                c.criado_em
            FROM kanban_comentarios c
            INNER JOIN funcionarios_guarda f
                ON f.id = c.funcionario_id
            WHERE c.tarefa_id = %s
            ORDER BY c.criado_em ASC, c.id ASC
            """,
            (tarefa_id,),
        )

        return _sucesso({
            "comentarios": _linhas_para_lista(
                cursor,
                cursor.fetchall(),
            ),
        })

    except Exception:
        _log(
            "exception",
            "Erro ao listar comentários da tarefa %s.",
            tarefa_id,
        )
        return _erro("Erro interno ao listar comentários.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@kanban_bp.post("/tarefas/<int:tarefa_id>/comentarios")
def criar_comentario(tarefa_id):
    info = _autenticar()

    if not info:
        return _resposta_nao_autorizado()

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

        if not atual:
            return _erro(
                "Funcionário autenticado não encontrado.",
                403,
            )

        tarefa = _buscar_tarefa_acessivel(
            cursor,
            tarefa_id,
            atual["id"],
        )

        if not tarefa:
            return _erro(
                "Tarefa não encontrada ou sem permissão.",
                404,
            )

        cursor.execute(
            """
            INSERT INTO kanban_comentarios (
                tarefa_id,
                funcionario_id,
                comentario
            )
            VALUES (%s, %s, %s)
            """,
            (
                tarefa_id,
                atual["id"],
                comentario,
            ),
        )

        _registrar_historico(
            cursor,
            tarefa_id,
            atual["id"],
            "COMENTARIO_ADICIONADO",
            None,
        )

        conexao.commit()

        return _sucesso({
            "mensagem": "Comentário adicionado com sucesso.",
            "comentario_id": cursor.lastrowid,
        }, 201)

    except Exception:
        _rollback(conexao)
        _log(
            "exception",
            "Erro ao criar comentário da tarefa %s.",
            tarefa_id,
        )
        return _erro("Erro interno ao criar comentário.", 500)

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)
