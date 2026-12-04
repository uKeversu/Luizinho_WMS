"""
SIGEL Chat
==========

Módulo de chat interno do SIGEL.

Ele é registrado como Blueprint dentro do mesmo processo do guarda.py,
pois a autenticação do SIGEL utiliza a sessão em memória existente no
processo principal.

Integração esperada no guarda.py:

    from sigel_chat import chat_bp, configurar_chat

    configurar_chat(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
    )

    app.register_blueprint(chat_bp)
"""

from __future__ import annotations

import mimetypes
import os
import re
import uuid
from pathlib import Path
from typing import Any, Optional

from flask import (
    Blueprint,
    jsonify,
    request,
    send_file,
)

try:
    from werkzeug.utils import secure_filename
except ImportError:
    secure_filename = None


# ============================================================================
# DEPENDÊNCIAS INJETADAS PELO GUARDA.PY
# ============================================================================

_get_mysql_connection = None
_logger = None
_verificar_autenticacao = None


def configurar_chat(
    get_mysql_connection,
    logger=None,
    verificar_autenticacao=None,
):
    """
    Injeta as dependências do guarda.py.
    """

    global _get_mysql_connection
    global _logger
    global _verificar_autenticacao

    _get_mysql_connection = get_mysql_connection
    _logger = logger
    _verificar_autenticacao = verificar_autenticacao


def _log(level: str, message: str, *args):
    """
    Logger tolerante para não quebrar o chat caso o logger não tenha
    exatamente a mesma interface esperada.
    """

    try:
        if _logger is None:
            return

        method = getattr(_logger, level, None)

        if callable(method):
            method(message, *args)

    except Exception:
        pass


def _validar_dependencias():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL Chat não foi configurado. "
            "Execute configurar_chat(...) antes de registrar o Blueprint."
        )


# ============================================================================
# BLUEPRINT
# ============================================================================

chat_bp = Blueprint(
    "chat_bp",
    __name__,
    url_prefix="/api/chat",
)


# ============================================================================
# CONFIGURAÇÕES
# ============================================================================

BASE_DIR = Path(__file__).resolve().parent

CHAT_UPLOAD_DIR = BASE_DIR / "chat_uploads"

CHAT_IMAGE_MAX_SIZE = 5 * 1024 * 1024
CHAT_AUDIO_MAX_SIZE = 25 * 1024 * 1024
CHAT_VIDEO_MAX_SIZE = 50 * 1024 * 1024
CHAT_FILE_MAX_SIZE = 50 * 1024 * 1024

CHAT_MAX_MESSAGE_LENGTH = 30_000

CHAT_UPLOAD_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


ALLOWED_IMAGE_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "webp",
    "gif",
}

ALLOWED_AUDIO_EXTENSIONS = {
    "mp3",
    "wav",
    "ogg",
    "oga",
    "webm",
    "m4a",
    "aac",
}

ALLOWED_VIDEO_EXTENSIONS = {
    "mp4",
    "webm",
    "mov",
    "avi",
    "mkv",
}

ALLOWED_FILE_EXTENSIONS = {
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "txt",
    "csv",
    "zip",
    "rar",
}


IMAGE_SIGNATURES = {
    "jpg": (
        b"\xff\xd8\xff",
    ),
    "jpeg": (
        b"\xff\xd8\xff",
    ),
    "png": (
        b"\x89PNG\r\n\x1a\n",
    ),
    "webp": (
        b"RIFF",
    ),
    "gif": (
        b"GIF87a",
        b"GIF89a",
    ),
}


# ============================================================================
# HELPERS HTTP
# ============================================================================

def _json_error(
    message: str,
    status: int = 400,
    **extra,
):
    payload = {
        "status": "ERRO",
        "erro": message,
    }

    payload.update(extra)

    return jsonify(payload), status


def _json_ok(**payload):
    response = {
        "status": "OK",
    }

    response.update(payload)

    return jsonify(response)


def _obter_token():
    return request.headers.get("X-Auth-Token")


def _auth():
    """
    Executa a autenticação existente do guarda.py.

    O retorno aceito pelo módulo pode ser:

        funcionario_info

    ou:

        (funcionario_info, status)

    ou:

        (resposta_flask, status)

    Isso deixa o Blueprint compatível com pequenas diferenças da função
    verificar_autenticacao existente no projeto.
    """

    if _verificar_autenticacao is None:
        return None, _json_error(
            "Sistema de autenticação do SIGEL não foi configurado.",
            500,
        )

    try:
        token = _obter_token()

        resultado = _verificar_autenticacao(token)

    except TypeError:
        try:
            resultado = _verificar_autenticacao()
        except Exception as exc:
            _log("exception", "Erro na autenticação do chat: %s", exc)
            return None, _json_error(
                "Erro ao validar autenticação.",
                500,
            )

    except Exception as exc:
        _log("exception", "Erro na autenticação do chat: %s", exc)

        return None, _json_error(
            "Erro ao validar autenticação.",
            500,
        )

    if resultado is None:
        return None, _json_error(
            "Não autenticado.",
            401,
        )

    # Alguns projetos retornam diretamente um dict.
    if isinstance(resultado, dict):
        return resultado, None

    # Outros retornam (resultado, status).
    if isinstance(resultado, tuple) and len(resultado) == 2:
        primeiro, segundo = resultado

        if isinstance(segundo, int):
            if segundo >= 400:
                return None, _json_error(
                    "Não autenticado.",
                    segundo,
                )

            if isinstance(primeiro, dict):
                return primeiro, None

    return resultado, None


# ============================================================================
# BANCO
# ============================================================================

def _obter_conexao():
    _validar_dependencias()

    return _get_mysql_connection()


def _fechar_cursor(cursor):
    try:
        if cursor:
            cursor.close()
    except Exception:
        pass


def _fechar_conexao(conn):
    try:
        if conn:
            conn.close()
    except Exception:
        pass


def _buscar_funcionario_autenticado(
    cursor,
    funcionario_info: dict,
):
    """
    Localiza o funcionário autenticado em funcionarios_guarda.

    O login do SIGEL utiliza o código do funcionário.
    """

    if not funcionario_info:
        return None

    codigo = funcionario_info.get("codigo")

    if codigo is None:
        codigo = funcionario_info.get("cod_funcionario")

    if codigo is None:
        codigo = funcionario_info.get("funcionario_codigo")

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
        WHERE UPPER(TRIM(codigo)) = UPPER(TRIM(%s))
          AND ativo = TRUE
        LIMIT 1
        """,
        (str(codigo),),
    )

    return cursor.fetchone()


def _buscar_participacao(
    cursor,
    conversa_id: int,
    funcionario_id: int,
):
    cursor.execute(
        """
        SELECT
            cp.id,
            cp.conversa_id,
            cp.funcionario_id,
            cp.entrou_em,
            cp.saiu_em,
            cp.ultima_leitura_id,
            cp.ativo,
            cc.tipo,
            cc.nome,
            cc.criado_por,
            cc.criada_em,
            cc.ativa
        FROM chat_participantes cp
        INNER JOIN chat_conversas cc
            ON cc.id = cp.conversa_id
        WHERE cp.conversa_id = %s
          AND cp.funcionario_id = %s
          AND cp.ativo = TRUE
          AND cc.ativa = TRUE
        LIMIT 1
        """,
        (
            conversa_id,
            funcionario_id,
        ),
    )

    return cursor.fetchone()


def _garantir_participante(
    cursor,
    conversa_id: int,
    funcionario_id: int,
):
    participante = _buscar_participacao(
        cursor,
        conversa_id,
        funcionario_id,
    )

    if not participante:
        return None

    return participante


def _buscar_conversa(
    cursor,
    conversa_id: int,
):
    cursor.execute(
        """
        SELECT
            id,
            tipo,
            nome,
            criado_por,
            criada_em,
            ativa
        FROM chat_conversas
        WHERE id = %s
        LIMIT 1
        """,
        (conversa_id,),
    )

    return cursor.fetchone()


def _buscar_mensagem(
    cursor,
    mensagem_id: int,
):
    cursor.execute(
        """
        SELECT
            cm.id,
            cm.conversa_id,
            cm.remetente_id,
            cm.tipo,
            cm.texto,
            cm.criada_em,
            cm.editada_em,
            cm.apagada_em,
            cm.mensagem_pai_id,
            cm.mensagem_original_id,
            cm.encaminhada,
            cm.apagada_por,

            fg.codigo AS remetente_codigo,
            fg.nome AS remetente_nome

        FROM chat_mensagens cm

        INNER JOIN funcionarios_guarda fg
            ON fg.id = cm.remetente_id

        WHERE cm.id = %s
        LIMIT 1
        """,
        (mensagem_id,),
    )

    return cursor.fetchone()


# ============================================================================
# NORMALIZAÇÃO
# ============================================================================

def _row_value(row, key, default=None):
    if row is None:
        return default

    if isinstance(row, dict):
        return row.get(key, default)

    return default


def _int(value):
    try:
        return int(value)
    except Exception:
        return None


def _datetime_to_json(value):
    """
    Mantém compatibilidade com o frontend sem depender de um formato
    específico do cursor MySQL.
    """

    if value is None:
        return None

    try:
        return value.isoformat(sep=" ")
    except Exception:
        return str(value)


# ============================================================================
# SERIALIZAÇÃO DE ANEXOS
# ============================================================================

def _serializar_anexo(row):
    if not row:
        return None

    anexo_id = _row_value(row, "anexo_id")

    if anexo_id is None:
        anexo_id = _row_value(row, "id")

    if anexo_id is None:
        return None

    return {
        "id": anexo_id,
        "nome_original": _row_value(
            row,
            "nome_original",
        ),
        "nome_arquivo": _row_value(
            row,
            "nome_arquivo",
        ),
        "mime_type": _row_value(
            row,
            "mime_type",
        ),
        "tamanho": _row_value(
            row,
            "tamanho",
        ),
        "url": f"/api/chat/anexos/{anexo_id}",
    }


# ============================================================================
# SERIALIZAÇÃO DE MENSAGENS
# ============================================================================

def _serializar_mensagem(
    row,
    anexo=None,
    reacoes=None,
    favoritada=False,
    fixada=False,
):
    """
    Contrato principal entregue ao Chat.jsx.

    O frontend trabalha com:

        mensagem.remetente.id
        mensagem.remetente.nome
        mensagem.remetente.codigo

    e:

        mensagem.criado_em

    portanto NÃO devolvemos apenas remetente_id/remetente_nome.
    """

    if not row:
        return None

    remetente_id = _row_value(
        row,
        "remetente_id",
    )

    remetente_codigo = _row_value(
        row,
        "remetente_codigo",
    )

    remetente_nome = _row_value(
        row,
        "remetente_nome",
    )

    texto = _row_value(
        row,
        "texto",
    )

    apagada_em = _row_value(
        row,
        "apagada_em",
    )

    mensagem = {
        "id": _row_value(row, "id"),
        "conversa_id": _row_value(row, "conversa_id"),

        "remetente": {
            "id": remetente_id,
            "codigo": remetente_codigo,
            "nome": remetente_nome,
        },

        "tipo": _row_value(
            row,
            "tipo",
            "texto",
        ),

        "texto": (
            "Mensagem apagada"
            if apagada_em
            else texto
        ),

        "criado_em": _datetime_to_json(
            _row_value(row, "criada_em")
        ),

        "editado_em": _datetime_to_json(
            _row_value(row, "editada_em")
        ),

        "apagado_em": _datetime_to_json(
            apagada_em
        ),

        "encaminhada": bool(
            _row_value(
                row,
                "encaminhada",
                False,
            )
        ),

        "mensagem_pai_id": _row_value(
            row,
            "mensagem_pai_id",
        ),

        "mensagem_original_id": _row_value(
            row,
            "mensagem_original_id",
        ),

        "anexo": anexo,

        "reacoes": reacoes or [],

        "favoritada": bool(favoritada),

        "fixada": bool(fixada),
    }

    # Compatibilidade adicional.
    #
    # Caso alguma parte antiga do frontend ainda utilize os campos planos,
    # eles continuam disponíveis sem prejudicar o novo contrato.
    mensagem["remetente_id"] = remetente_id
    mensagem["remetente_codigo"] = remetente_codigo
    mensagem["remetente_nome"] = remetente_nome

    # Alguns frontends usam criadoEm em alguma função interna.
    mensagem["criada_em"] = mensagem["criado_em"]

    return mensagem


# ============================================================================
# ANEXOS / REAÇÕES / FAVORITOS / FIXADOS
# ============================================================================

def _buscar_anexo_mensagem(
    cursor,
    mensagem_id,
):
    cursor.execute(
        """
        SELECT
            id AS anexo_id,
            nome_original,
            nome_arquivo,
            mime_type,
            tamanho
        FROM chat_anexos
        WHERE mensagem_id = %s
        ORDER BY id ASC
        LIMIT 1
        """,
        (mensagem_id,),
    )

    return cursor.fetchone()


def _buscar_reacoes(
    cursor,
    mensagem_id,
):
    cursor.execute(
        """
        SELECT
            cr.reacao,
            COUNT(*) AS quantidade
        FROM chat_reacoes cr
        WHERE cr.mensagem_id = %s
        GROUP BY cr.reacao
        ORDER BY cr.reacao
        """,
        (mensagem_id,),
    )

    return [
        {
            "reacao": _row_value(row, "reacao"),
            "quantidade": int(
                _row_value(row, "quantidade", 0)
            ),
        }
        for row in cursor.fetchall()
    ]


def _mensagem_favoritada(
    cursor,
    mensagem_id,
    funcionario_id,
):
    cursor.execute(
        """
        SELECT 1
        FROM chat_favoritos
        WHERE mensagem_id = %s
          AND funcionario_id = %s
        LIMIT 1
        """,
        (
            mensagem_id,
            funcionario_id,
        ),
    )

    return cursor.fetchone() is not None


def _mensagem_fixada(
    cursor,
    mensagem_id,
):
    cursor.execute(
        """
        SELECT 1
        FROM chat_mensagens_fixadas
        WHERE mensagem_id = %s
        LIMIT 1
        """,
        (mensagem_id,),
    )

    return cursor.fetchone() is not None


def _serializar_mensagem_completa(

    cursor,

    row,

    funcionario_id,

):

    if not row:

        return None

    mensagem_id = _row_value(

        row,

        "id",

    )

    conversa_id = _row_value(

        row,

        "conversa_id",

    )

    remetente_id = _row_value(

        row,

        "remetente_id",

    )

    anexo_row = _buscar_anexo_mensagem(

        cursor,

        mensagem_id,

    )

    anexo = _serializar_anexo(

        anexo_row

    )

    reacoes = _buscar_reacoes(

        cursor,

        mensagem_id,

    )

    favoritada = _mensagem_favoritada(

        cursor,

        mensagem_id,

        funcionario_id,

    )

    fixada = _mensagem_fixada(

        cursor,

        mensagem_id,

    )

    mensagem = _serializar_mensagem(

        row,

        anexo=anexo,

        reacoes=reacoes,

        favoritada=favoritada,

        fixada=fixada,

    )

    visualizada = False

    # Só precisamos verificar leitura do outro

    # quando a mensagem foi enviada pelo usuário atual.

    if (

        conversa_id is not None

        and remetente_id is not None

        and str(remetente_id) == str(funcionario_id)

    ):

        visualizada = _mensagem_visualizada_pelo_outro(

            cursor,

            conversa_id,

            mensagem_id,

            funcionario_id,

        )

    mensagem["visualizada"] = visualizada

    return mensagem


def _mensagem_visualizada_pelo_outro(

    cursor,

    conversa_id,

    mensagem_id,

    funcionario_id,

):

    cursor.execute(

        """

        SELECT

            ultima_leitura_id

        FROM chat_participantes

        WHERE conversa_id = %s

          AND funcionario_id <> %s

          AND ativo = 1

        LIMIT 1

        """,

        (

            conversa_id,

            funcionario_id,

        ),

    )

    row = cursor.fetchone()

    if not row:

        return False

    ultima_leitura_id = _row_value(

        row,

        "ultima_leitura_id",

    )

    if ultima_leitura_id is None:

        return False

    return int(ultima_leitura_id) >= int(mensagem_id)

# ============================================================================
# CRIAÇÃO / MIGRAÇÃO DAS TABELAS
# ============================================================================

def create_chat_tables_if_not_exists():
    """
    Cria as tabelas do chat.

    Pode ser chamada durante a inicialização do guarda.py.
    """

    _validar_dependencias()

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_conversas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tipo VARCHAR(20) NOT NULL DEFAULT 'individual',
                nome VARCHAR(150) NULL,
                criado_por INT NOT NULL,
                criada_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                ativa BOOLEAN NOT NULL DEFAULT TRUE,

                INDEX idx_chat_conversas_criado_por (
                    criado_por
                ),

                INDEX idx_chat_conversas_ativa (
                    ativa
                ),

                CONSTRAINT fk_chat_conversa_criador
                    FOREIGN KEY (criado_por)
                    REFERENCES funcionarios_guarda(id)
            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_mensagens (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,

                conversa_id INT NOT NULL,

                remetente_id INT NOT NULL,

                tipo VARCHAR(30) NOT NULL DEFAULT 'texto',

                texto TEXT NULL,

                criada_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                editada_em TIMESTAMP NULL DEFAULT NULL,

                apagada_em TIMESTAMP NULL DEFAULT NULL,

                apagada_por INT NULL,

                mensagem_pai_id BIGINT NULL,

                mensagem_original_id BIGINT NULL,

                encaminhada BOOLEAN NOT NULL DEFAULT FALSE,

                INDEX idx_chat_mensagens_conversa (
                    conversa_id,
                    id
                ),

                INDEX idx_chat_mensagens_remetente (
                    remetente_id
                ),

                INDEX idx_chat_mensagens_pai (
                    mensagem_pai_id
                ),

                INDEX idx_chat_mensagens_original (
                    mensagem_original_id
                ),

                CONSTRAINT fk_chat_mensagem_conversa
                    FOREIGN KEY (conversa_id)
                    REFERENCES chat_conversas(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chat_mensagem_remetente
                    FOREIGN KEY (remetente_id)
                    REFERENCES funcionarios_guarda(id),

                CONSTRAINT fk_chat_mensagem_pai
                    FOREIGN KEY (mensagem_pai_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE SET NULL,

                CONSTRAINT fk_chat_mensagem_original
                    FOREIGN KEY (mensagem_original_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE SET NULL,

                CONSTRAINT fk_chat_mensagem_apagada_por
                    FOREIGN KEY (apagada_por)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE SET NULL

            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_participantes (
                id INT AUTO_INCREMENT PRIMARY KEY,

                conversa_id INT NOT NULL,

                funcionario_id INT NOT NULL,

                entrou_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                saiu_em TIMESTAMP NULL DEFAULT NULL,

                ultima_leitura_id BIGINT NULL,

                ativo BOOLEAN NOT NULL DEFAULT TRUE,

                UNIQUE KEY uq_chat_participante (
                    conversa_id,
                    funcionario_id
                ),

                INDEX idx_chat_participante_funcionario (
                    funcionario_id,
                    ativo
                ),

                CONSTRAINT fk_chat_participante_conversa
                    FOREIGN KEY (conversa_id)
                    REFERENCES chat_conversas(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chat_participante_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id),

                CONSTRAINT fk_chat_participante_leitura
                    FOREIGN KEY (ultima_leitura_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE SET NULL

            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_anexos (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,

                mensagem_id BIGINT NOT NULL,

                nome_original VARCHAR(255) NOT NULL,

                nome_arquivo VARCHAR(255) NOT NULL,

                caminho TEXT NOT NULL,

                mime_type VARCHAR(150) NOT NULL,

                tamanho BIGINT NOT NULL,

                criado_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_chat_anexos_mensagem (
                    mensagem_id
                ),

                CONSTRAINT fk_chat_anexo_mensagem
                    FOREIGN KEY (mensagem_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE CASCADE

            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_reacoes (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,

                mensagem_id BIGINT NOT NULL,

                funcionario_id INT NOT NULL,

                reacao VARCHAR(30) NOT NULL,

                criada_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_chat_reacao (
                    mensagem_id,
                    funcionario_id,
                    reacao
                ),

                INDEX idx_chat_reacao_mensagem (
                    mensagem_id
                ),

                CONSTRAINT fk_chat_reacao_mensagem
                    FOREIGN KEY (mensagem_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chat_reacao_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE CASCADE

            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_favoritos (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,

                mensagem_id BIGINT NOT NULL,

                funcionario_id INT NOT NULL,

                criada_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_chat_favorito (
                    mensagem_id,
                    funcionario_id
                ),

                CONSTRAINT fk_chat_favorito_mensagem
                    FOREIGN KEY (mensagem_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chat_favorito_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE CASCADE

            ) ENGINE=InnoDB
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_mensagens_fixadas (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,

                mensagem_id BIGINT NOT NULL,

                fixada_por INT NOT NULL,

                fixada_em TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_chat_mensagem_fixada (
                    mensagem_id
                ),

                CONSTRAINT fk_chat_fixada_mensagem
                    FOREIGN KEY (mensagem_id)
                    REFERENCES chat_mensagens(id)
                    ON DELETE CASCADE,

                CONSTRAINT fk_chat_fixada_funcionario
                    FOREIGN KEY (fixada_por)
                    REFERENCES funcionarios_guarda(id)

            ) ENGINE=InnoDB
            """
        )

        conn.commit()

        _log(
            "info",
            "Tabelas do SIGEL Chat verificadas/criadas.",
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro criando tabelas do chat: %s",
            exc,
        )

        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# CONVERSAS
# ============================================================================

@chat_bp.get("/conversas")
def listar_conversas():
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário autenticado não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        cursor.execute(
            """
            SELECT
                cc.id,
                cc.tipo,
                cc.nome,
                cc.criado_por,
                cc.criada_em,
                cc.ativa,

                cp.entrou_em,
                cp.saiu_em,
                cp.ultima_leitura_id

            FROM chat_participantes cp

            INNER JOIN chat_conversas cc
                ON cc.id = cp.conversa_id

            WHERE cp.funcionario_id = %s
              AND cp.ativo = TRUE
              AND cc.ativa = TRUE

            ORDER BY cc.criada_em DESC
            """,
            (funcionario_id,),
        )

        conversas = cursor.fetchall()

        resultado = []

        for conversa in conversas:
            conversa_id = conversa["id"]

            ultima_leitura_id = conversa.get(
                "ultima_leitura_id"
            )

            # --------------------------------------------------------------
            # Última mensagem
            # --------------------------------------------------------------

            cursor.execute(
                """
                SELECT
                    cm.id,
                    cm.tipo,
                    cm.texto,
                    cm.criada_em,
                    cm.remetente_id
                FROM chat_mensagens cm
                WHERE cm.conversa_id = %s
                ORDER BY cm.id DESC
                LIMIT 1
                """,
                (conversa_id,),
            )

            ultima = cursor.fetchone()

            # --------------------------------------------------------------
            # Não lidas
            #
            # Importante:
            # mensagens enviadas pelo próprio funcionário não contam.
            # --------------------------------------------------------------

            if ultima_leitura_id is None:
                cursor.execute(
                    """
                    SELECT COUNT(*) AS quantidade
                    FROM chat_mensagens cm
                    WHERE cm.conversa_id = %s
                      AND cm.remetente_id <> %s
                      AND cm.apagada_em IS NULL
                    """,
                    (
                        conversa_id,
                        funcionario_id,
                    ),
                )
            else:
                cursor.execute(
                    """
                    SELECT COUNT(*) AS quantidade
                    FROM chat_mensagens cm
                    WHERE cm.conversa_id = %s
                      AND cm.id > %s
                      AND cm.remetente_id <> %s
                      AND cm.apagada_em IS NULL
                    """,
                    (
                        conversa_id,
                        ultima_leitura_id,
                        funcionario_id,
                    ),
                )

            nao_lidas_row = cursor.fetchone()

            mensagens_nao_lidas = int(
                nao_lidas_row["quantidade"]
                if nao_lidas_row
                else 0
            )

            # --------------------------------------------------------------
            # Participantes
            # --------------------------------------------------------------

            cursor.execute(

                """

                SELECT

                    cp.funcionario_id AS id,

                    fg.codigo,

                    fg.nome,

                    cp.ativo,

                    cp.ultima_leitura_id

                FROM chat_participantes cp

                INNER JOIN funcionarios_guarda fg

                    ON fg.id = cp.funcionario_id

                WHERE cp.conversa_id = %s

                AND cp.ativo = TRUE

                ORDER BY fg.nome

                """,

                (conversa_id,),

            )

            participantes = cursor.fetchall()

            # --------------------------------------------------------------
            # Nome da conversa individual
            # --------------------------------------------------------------

            nome = conversa.get("nome")

            if (
                conversa["tipo"] == "individual"
                and not nome
            ):
                for participante in participantes:
                    if participante["id"] != funcionario_id:
                        nome = participante["nome"]
                        break

            item = {
                "id": conversa["id"],
                "tipo": conversa["tipo"],
                "nome": nome,
                "criado_por": conversa["criado_por"],
                "criada_em": _datetime_to_json(
                    conversa["criada_em"]
                ),
                "ativa": bool(conversa["ativa"]),

                "entrou_em": _datetime_to_json(
                    conversa["entrou_em"]
                ),

                "saiu_em": _datetime_to_json(
                    conversa["saiu_em"]
                ),

                "ultima_leitura_id": ultima_leitura_id,

                "mensagens_nao_lidas": mensagens_nao_lidas,

                "ultima_mensagem_id": (
                    ultima["id"]
                    if ultima
                    else None
                ),

                "ultima_mensagem_remetente_id": (
                    ultima["remetente_id"]
                    if ultima
                    else None
                ),

                "ultima_mensagem": (
                    ultima["texto"]
                    if ultima
                    and ultima["tipo"] == "texto"
                    else (
                        "📷 Imagem"
                        if ultima
                        and ultima["tipo"] == "imagem"
                        else (
                            "🎤 Áudio"
                            if ultima
                            and ultima["tipo"] == "audio"
                            else (
                                "🎥 Vídeo"
                                if ultima
                                and ultima["tipo"] == "video"
                                else (
                                    "📎 Anexo"
                                    if ultima
                                    else None
                                )
                            )
                        )
                    )
                ),

                "ultima_mensagem_em": (
                    _datetime_to_json(
                        ultima["criada_em"]
                    )
                    if ultima
                    else None
                ),

                "participantes": [
                    {
                        "id": p["id"],
                        "codigo": p["codigo"],
                        "nome": p["nome"],
                        "ativo": bool(p["ativo"]),
                        "ultima_leitura_id": p["ultima_leitura_id"],
                    }
                    for p in participantes
                ],
            }

            resultado.append(item)

        return _json_ok(
            conversas=resultado
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro listando conversas: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar conversas.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.post("/conversas")

def criar_conversa():

    funcionario_info, erro = _auth()

    if erro:

        return erro

    dados = request.get_json(silent=True) or {}

    tipo = str(

        dados.get("tipo", "individual")

    ).strip().lower()

    nome = dados.get("nome")

    participantes = dados.get(

        "participantes",

        [],

    )

    if not isinstance(

        participantes,

        list,

    ):

        return _json_error(

            "participantes deve ser uma lista."

        )

    if tipo not in {

        "individual",

        "grupo",

    }:

        return _json_error(

            "Tipo de conversa inválido."

        )

    conn = None

    cursor = None

    try:

        conn = _obter_conexao()

        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(

            cursor,

            funcionario_info,

        )

        if not funcionario:

            return _json_error(

                "Funcionário autenticado não encontrado.",

                401,

            )

        funcionario_id = funcionario["id"]

        ids = []

        for participante in participantes:

            if isinstance(

                participante,

                dict,

            ):

                participante_id = (

                    participante.get("id")

                    or participante.get(

                        "funcionario_id"

                    )

                )

            else:

                participante_id = participante

            try:

                participante_id = int(

                    participante_id

                )

            except Exception:

                continue

            if participante_id not in ids:

                ids.append(

                    participante_id

                )

        if funcionario_id not in ids:

            ids.append(funcionario_id)

        # --------------------------------------------------------------

        # Verifica se conversa individual já existe

        # --------------------------------------------------------------

        if tipo == "individual":

            outros = [

                item

                for item in ids

                if item != funcionario_id

            ]

            if len(outros) != 1:

                return _json_error(

                    "Uma conversa individual precisa ter exatamente um outro participante."

                )

            outro_id = outros[0]

            cursor.execute(

                """

                SELECT

                    cc.id

                FROM chat_conversas cc

                INNER JOIN chat_participantes cp1

                    ON cp1.conversa_id = cc.id

                INNER JOIN chat_participantes cp2

                    ON cp2.conversa_id = cc.id

                WHERE cc.tipo = 'individual'

                  AND cc.ativa = TRUE

                  AND cp1.funcionario_id = %s

                  AND cp1.ativo = TRUE

                  AND cp2.funcionario_id = %s

                  AND cp2.ativo = TRUE

                LIMIT 1

                """,

                (

                    funcionario_id,

                    outro_id,

                ),

            )

            existente = cursor.fetchone()

            if existente:

                conn.commit()

                return _json_ok(

                    id=existente["id"],

                    conversa_id=existente["id"],

                    existente=True,

                )

        placeholders = ",".join(
            ["%s"] * len(ids)
        )

        cursor.execute(
            f"""
            SELECT id
            FROM funcionarios_guarda
            WHERE ativo = TRUE
              AND id IN ({placeholders})
            """,
            tuple(ids),
        )

        funcionarios_validos = {
            int(row["id"])
            for row in cursor.fetchall()
        }

        ids = [
            item
            for item in ids
            if item in funcionarios_validos
        ]

        if funcionario_id not in ids:
            ids.append(funcionario_id)

        if tipo == "individual" and len(ids) != 2:
            return _json_error(
                "Participante da conversa não encontrado."
            )

        cursor.execute(
            """
            INSERT INTO chat_conversas (
                tipo,
                nome,
                criado_por
            )
            VALUES (
                %s,
                %s,
                %s
            )
            """,
            (
                tipo,
                nome,
                funcionario_id,
            ),
        )

        conversa_id = cursor.lastrowid

        for participante_id in ids:

            cursor.execute(

                """

                INSERT INTO chat_participantes (
                    conversa_id,
                    funcionario_id,
                    ativo
                )

                VALUES (
                    %s,
                    %s,
                    TRUE
                )
                """,
                (
                    conversa_id,
                    participante_id,
                ),
            )

        conn.commit()

        return _json_ok(
            id=conversa_id,
            conversa_id=conversa_id,
            existente=False,
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro criando conversa: %s",
            exc,
        )

        return _json_error(
            "Erro ao criar conversa.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.get("/conversas/<int:conversa_id>")
def obter_conversa(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        participante = _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        )

        if not participante:
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        conversa = _buscar_conversa(
            cursor,
            conversa_id,
        )

        if not conversa:
            return _json_error(
                "Conversa não encontrada.",
                404,
            )

        cursor.execute(
            """
            SELECT
                cp.funcionario_id AS id,
                fg.codigo,
                fg.nome,
                cp.entrou_em,
                cp.saiu_em,
                cp.ativo
            FROM chat_participantes cp

            INNER JOIN funcionarios_guarda fg
                ON fg.id = cp.funcionario_id

            WHERE cp.conversa_id = %s

            ORDER BY fg.nome
            """,
            (conversa_id,),
        )

        participantes = cursor.fetchall()

        nome = conversa["nome"]

        if (
            conversa["tipo"] == "individual"
            and not nome
        ):
            for p in participantes:
                if p["id"] != funcionario_id:
                    nome = p["nome"]
                    break

        return _json_ok(
            conversa={
                "id": conversa["id"],
                "tipo": conversa["tipo"],
                "nome": nome,
                "criado_por": conversa["criado_por"],
                "criada_em": _datetime_to_json(
                    conversa["criada_em"]
                ),
                "ativa": bool(conversa["ativa"]),
                "participantes": [
                    {
                        "id": p["id"],
                        "codigo": p["codigo"],
                        "nome": p["nome"],
                        "entrou_em": _datetime_to_json(
                            p["entrou_em"]
                        ),
                        "saiu_em": _datetime_to_json(
                            p["saiu_em"]
                        ),
                        "ativo": bool(
                            p["ativo"]
                        ),
                    }
                    for p in participantes
                ],
            }
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro obtendo conversa: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar conversa.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# PARTICIPANTES
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/participantes")
def adicionar_participante(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(silent=True) or {}

    participante_id = (
        dados.get("funcionario_id")
        or dados.get("id")
    )

    try:
        participante_id = int(
            participante_id
        )
    except Exception:
        return _json_error(
            "funcionario_id inválido."
        )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        atual_id = funcionario["id"]

        participacao = _garantir_participante(
            cursor,
            conversa_id,
            atual_id,
        )

        if not participacao:
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        if participacao["tipo"] != "grupo":
            return _json_error(
                "Somente grupos podem receber novos participantes."
            )

        cursor.execute(
            """
            SELECT id
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = TRUE
            LIMIT 1
            """,
            (participante_id,),
        )

        if not cursor.fetchone():
            return _json_error(
                "Funcionário não encontrado."
            )

        cursor.execute(
            """
            SELECT id
            FROM chat_participantes
            WHERE conversa_id = %s
              AND funcionario_id = %s
            LIMIT 1
            """,
            (
                conversa_id,
                participante_id,
            ),
        )

        existente = cursor.fetchone()

        if existente:
            cursor.execute(
                """
                UPDATE chat_participantes
                SET
                    ativo = TRUE,
                    saiu_em = NULL,
                    entrou_em = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (existente["id"],),
            )
        else:
            cursor.execute(
                """
                INSERT INTO chat_participantes (
                    conversa_id,
                    funcionario_id,
                    ativo
                )
                VALUES (
                    %s,
                    %s,
                    TRUE
                )
                """,
                (
                    conversa_id,
                    participante_id,
                ),
            )

        conn.commit()

        return _json_ok()

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro adicionando participante: %s",
            exc,
        )

        return _json_error(
            "Erro ao adicionar participante.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.post("/conversas/<int:conversa_id>/sair")
def sair_conversa(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        cursor.execute(
            """
            UPDATE chat_participantes
            SET
                ativo = FALSE,
                saiu_em = CURRENT_TIMESTAMP
            WHERE conversa_id = %s
              AND funcionario_id = %s
              AND ativo = TRUE
            """,
            (
                conversa_id,
                funcionario["id"],
            ),
        )

        if cursor.rowcount == 0:
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        conn.commit()

        return _json_ok()

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro saindo da conversa: %s",
            exc,
        )

        return _json_error(
            "Erro ao sair da conversa.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# MENSAGENS
# ============================================================================

def _obter_limite():
    try:
        limite = int(
            request.args.get(
                "limite",
                50,
            )
        )
    except Exception:
        limite = 50

    return max(
        1,
        min(limite, 100),
    )


@chat_bp.get("/conversas/<int:conversa_id>/mensagens")
def listar_mensagens(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        limite = _obter_limite()

        antes_de_raw = request.args.get(
            "antes_de"
        )

        antes_de = None

        if antes_de_raw:
            try:
                antes_de = int(
                    antes_de_raw
                )
            except Exception:
                return _json_error(
                    "antes_de inválido."
                )

        # Busca uma mensagem adicional para descobrir se existe página anterior.
        quantidade_busca = limite + 1

        if antes_de is None:
            cursor.execute(
                f"""
                SELECT
                    cm.id,
                    cm.conversa_id,
                    cm.remetente_id,
                    cm.tipo,
                    cm.texto,
                    cm.criada_em,
                    cm.editada_em,
                    cm.apagada_em,
                    cm.mensagem_pai_id,
                    cm.mensagem_original_id,
                    cm.encaminhada,
                    cm.apagada_por,

                    fg.codigo AS remetente_codigo,
                    fg.nome AS remetente_nome

                FROM chat_mensagens cm

                INNER JOIN funcionarios_guarda fg
                    ON fg.id = cm.remetente_id

                WHERE cm.conversa_id = %s

                ORDER BY cm.id DESC

                LIMIT {quantidade_busca}
                """,
                (conversa_id,),
            )
        else:
            cursor.execute(
                f"""
                SELECT
                    cm.id,
                    cm.conversa_id,
                    cm.remetente_id,
                    cm.tipo,
                    cm.texto,
                    cm.criada_em,
                    cm.editada_em,
                    cm.apagada_em,
                    cm.mensagem_pai_id,
                    cm.mensagem_original_id,
                    cm.encaminhada,
                    cm.apagada_por,

                    fg.codigo AS remetente_codigo,
                    fg.nome AS remetente_nome

                FROM chat_mensagens cm

                INNER JOIN funcionarios_guarda fg
                    ON fg.id = cm.remetente_id

                WHERE cm.conversa_id = %s
                  AND cm.id < %s

                ORDER BY cm.id DESC

                LIMIT {quantidade_busca}
                """,
                (
                    conversa_id,
                    antes_de,
                ),
            )

        rows = cursor.fetchall()

        tem_mais = len(rows) > limite

        if tem_mais:
            rows = rows[:limite]

        rows.reverse()

        mensagens = []

        for row in rows:
            mensagens.append(
                _serializar_mensagem_completa(
                    cursor,
                    row,
                    funcionario_id,
                )
            )

        return _json_ok(
            mensagens=mensagens,
            limite=limite,
            antes_de=antes_de,
            tem_mais=tem_mais,
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro listando mensagens: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar mensagens.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


def _texto_da_mensagem(dados):
    texto = dados.get("texto")

    if texto is None:
        texto = dados.get("mensagem")

    if texto is None:
        texto = ""

    return str(texto).strip()


@chat_bp.post("/conversas/<int:conversa_id>/mensagens")
def enviar_mensagem(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(silent=True) or {}

    texto = _texto_da_mensagem(
        dados
    )

    if not texto:
        return _json_error(
            "Digite uma mensagem."
        )

    if len(texto) > CHAT_MAX_MESSAGE_LENGTH:
        return _json_error(
            f"A mensagem pode ter no máximo {CHAT_MAX_MESSAGE_LENGTH} caracteres."
        )

    mensagem_pai_id = dados.get(
        "mensagem_pai_id"
    )

    if mensagem_pai_id is None:
        mensagem_pai_id = dados.get(
            "responder_id"
        )

    if mensagem_pai_id is not None:
        try:
            mensagem_pai_id = int(
                mensagem_pai_id
            )
        except Exception:
            return _json_error(
                "mensagem_pai_id inválido."
            )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        # --------------------------------------------------------------
        # Mensagem respondida
        # --------------------------------------------------------------

        if mensagem_pai_id is not None:
            pai = _buscar_mensagem(
                cursor,
                mensagem_pai_id,
            )

            if not pai:
                return _json_error(
                    "Mensagem respondida não encontrada.",
                    404,
                )

            if pai["conversa_id"] != conversa_id:
                return _json_error(
                    "A mensagem respondida pertence a outra conversa."
                )

        cursor.execute(
            """
            INSERT INTO chat_mensagens (
                conversa_id,
                remetente_id,
                tipo,
                texto,
                mensagem_pai_id
            )
            VALUES (
                %s,
                %s,
                'texto',
                %s,
                %s
            )
            """,
            (
                conversa_id,
                funcionario_id,
                texto,
                mensagem_pai_id,
            ),
        )

        mensagem_id = cursor.lastrowid

        conn.commit()

        mensagem = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                mensagem,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro enviando mensagem: %s",
            exc,
        )

        return _json_error(
            "Erro ao enviar mensagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# EDIÇÃO DE MENSAGEM
# ============================================================================

# ============================================================================

# EDIÇÃO DE MENSAGEM

# ============================================================================

@chat_bp.put(

    "/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>"

)

def editar_mensagem(

    conversa_id,

    mensagem_id,

):

    funcionario_info, erro = _auth()

    if erro:

        return erro

    dados = request.get_json(silent=True) or {}

    texto = _texto_da_mensagem(

        dados

    )

    if not texto:

        return _json_error(

            "A mensagem não pode ficar vazia."

        )

    if len(texto) > CHAT_MAX_MESSAGE_LENGTH:

        return _json_error(

            "Mensagem muito grande."

        )

    conn = None

    cursor = None

    try:

        conn = _obter_conexao()

        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(

            cursor,

            funcionario_info,

        )

        if not funcionario:

            return _json_error(

                "Funcionário não encontrado.",

                401,

            )

        funcionario_id = funcionario["id"]

        # --------------------------------------------------------------

        # Busca mensagem

        # --------------------------------------------------------------

        mensagem = _buscar_mensagem(

            cursor,

            mensagem_id,

        )

        if not mensagem:

            return _json_error(

                "Mensagem não encontrada.",

                404,

            )

        # --------------------------------------------------------------

        # Garante que a mensagem pertence à conversa informada

        # --------------------------------------------------------------

        if int(mensagem["conversa_id"]) != int(conversa_id):

            return _json_error(

                "A mensagem não pertence a esta conversa.",

                400,

            )

        # --------------------------------------------------------------

        # Verifica remetente

        # --------------------------------------------------------------

        if int(mensagem["remetente_id"]) != int(funcionario_id):

            return _json_error(

                "Você só pode editar suas próprias mensagens.",

                403,

            )

        # --------------------------------------------------------------

        # Mensagem apagada não pode ser editada

        # --------------------------------------------------------------

        if mensagem["apagada_em"]:

            return _json_error(

                "Não é possível editar uma mensagem apagada."

            )

        # --------------------------------------------------------------

        # Atualiza mensagem

        # --------------------------------------------------------------

        cursor.execute(

            """

            UPDATE chat_mensagens

            SET

                texto = %s,

                editada_em = CURRENT_TIMESTAMP

            WHERE id = %s

              AND conversa_id = %s

            """,

            (

                texto,

                mensagem_id,

                conversa_id,

            ),

        )

        conn.commit()

        # --------------------------------------------------------------

        # Busca novamente para retornar o objeto completo

        # --------------------------------------------------------------

        mensagem = _buscar_mensagem(

            cursor,

            mensagem_id,

        )

        if not mensagem:

            return _json_error(

                "Mensagem não encontrada após edição.",

                404,

            )

        return _json_ok(

            mensagem=_serializar_mensagem_completa(

                cursor,

                mensagem,

                funcionario_id,

            )

        )

    except Exception as exc:

        if conn:

            try:

                conn.rollback()

            except Exception:

                pass

        _log(

            "exception",

            "Erro editando mensagem: %s",

            exc,

        )

        return _json_error(

            "Erro ao editar mensagem.",

            500,

        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================

# EXCLUSÃO LÓGICA

# ============================================================================

@chat_bp.delete(

    "/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>"

)

def excluir_mensagem(

    conversa_id,

    mensagem_id,

):

    funcionario_info, erro = _auth()

    if erro:

        return erro

    conn = None

    cursor = None

    try:

        conn = _obter_conexao()

        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(

            cursor,

            funcionario_info,

        )

        if not funcionario:

            return _json_error(

                "Funcionário não encontrado.",

                401,

            )

        funcionario_id = funcionario["id"]

        # --------------------------------------------------------------

        # Busca mensagem

        # --------------------------------------------------------------

        mensagem = _buscar_mensagem(

            cursor,

            mensagem_id,

        )

        if not mensagem:

            return _json_error(

                "Mensagem não encontrada.",

                404,

            )

        # --------------------------------------------------------------

        # Confirma que a mensagem pertence à conversa

        # --------------------------------------------------------------

        if int(mensagem["conversa_id"]) != int(conversa_id):

            return _json_error(

                "A mensagem não pertence a esta conversa.",

                400,

            )

        # --------------------------------------------------------------

        # Apenas o remetente pode apagar

        # --------------------------------------------------------------

        if int(mensagem["remetente_id"]) != int(funcionario_id):

            return _json_error(

                "Você só pode apagar suas próprias mensagens.",

                403,

            )

        # --------------------------------------------------------------

        # Verifica se já foi apagada

        # --------------------------------------------------------------

        if mensagem["apagada_em"]:

            return _json_error(

                "Mensagem já foi apagada."

            )

        # --------------------------------------------------------------

        # Exclusão lógica

        # --------------------------------------------------------------

        cursor.execute(

            """

            UPDATE chat_mensagens

            SET

                apagada_em = CURRENT_TIMESTAMP,

                apagada_por = %s,

                texto = NULL

            WHERE id = %s

              AND conversa_id = %s

              AND apagada_em IS NULL

            """,

            (

                funcionario_id,

                mensagem_id,

                conversa_id,

            ),

        )

        conn.commit()

        # --------------------------------------------------------------

        # Busca novamente para devolver a mensagem atualizada

        # --------------------------------------------------------------

        mensagem = _buscar_mensagem(

            cursor,

            mensagem_id,

        )

        if not mensagem:

            return _json_error(

                "Mensagem não encontrada após exclusão.",

                404,

            )

        # --------------------------------------------------------------

        # Retorna no formato esperado pelo Chat.jsx

        # --------------------------------------------------------------

        return _json_ok(

            mensagem=_serializar_mensagem_completa(

                cursor,

                mensagem,

                funcionario_id,

            )

        )

    except Exception as exc:

        if conn:

            try:

                conn.rollback()

            except Exception:

                pass

        _log(

            "exception",

            "Erro excluindo mensagem: %s",

            exc,

        )

        return _json_error(

            "Erro ao excluir mensagem.",

            500,

        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# MARCAR COMO LIDA
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/ler")
def marcar_como_lida(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(silent=True) or {}

    mensagem_id = dados.get(
        "mensagem_id"
    )

    if mensagem_id is None:
        mensagem_id = dados.get(
            "id"
        )

    try:
        mensagem_id = int(
            mensagem_id
        )
    except Exception:
        return _json_error(
            "mensagem_id inválido."
        )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            SELECT id
            FROM chat_mensagens
            WHERE id = %s
              AND conversa_id = %s
            LIMIT 1
            """,
            (
                mensagem_id,
                conversa_id,
            ),
        )

        if not cursor.fetchone():
            return _json_error(
                "Mensagem não encontrada.",
                404,
            )

        cursor.execute(
            """
            UPDATE chat_participantes
            SET ultima_leitura_id = CASE
                WHEN ultima_leitura_id IS NULL
                    THEN %s
                WHEN ultima_leitura_id < %s
                    THEN %s
                ELSE ultima_leitura_id
            END
            WHERE conversa_id = %s
              AND funcionario_id = %s
              AND ativo = TRUE
            """,
            (
                mensagem_id,
                mensagem_id,
                mensagem_id,
                conversa_id,
                funcionario_id,
            ),
        )

        conn.commit()

        return _json_ok()

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro marcando conversa como lida: %s",
            exc,
        )

        return _json_error(
            "Erro ao marcar mensagens como lidas.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# REAÇÕES
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/reacoes")
def adicionar_reacao(conversa_id, mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(silent=True) or {}

    reacao = (
        dados.get("reacao")
        or dados.get("emoji")
    )

    if not reacao:
        return _json_error(
            "Reação não informada."
        )

    reacao = str(reacao).strip()

    if len(reacao) > 30:
        return _json_error(
            "Reação inválida."
        )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        mensagem = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        if not mensagem:
            return _json_error(
                "Mensagem não encontrada.",
                404,
            )

        if not _garantir_participante(
            cursor,
            mensagem["conversa_id"],
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            INSERT IGNORE INTO chat_reacoes (
                mensagem_id,
                funcionario_id,
                reacao
            )
            VALUES (
                %s,
                %s,
                %s
            )
            """,
            (
                mensagem_id,
                funcionario_id,
                reacao,
            ),
        )

        conn.commit()

        return _json_ok(
            reacoes=_buscar_reacoes(
                cursor,
                mensagem_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro adicionando reação: %s",
            exc,
        )

        return _json_error(
            "Erro ao adicionar reação.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.delete("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/reacoes")
def remover_reacao(conversa_id, mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(
        silent=True
    ) or {}

    reacao = (
        dados.get("reacao")
        or dados.get("emoji")
    )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        mensagem = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        if not mensagem:
            return _json_error(
                "Mensagem não encontrada.",
                404,
            )

        if reacao:
            cursor.execute(
                """
                DELETE FROM chat_reacoes
                WHERE mensagem_id = %s
                  AND funcionario_id = %s
                  AND reacao = %s
                """,
                (
                    mensagem_id,
                    funcionario_id,
                    str(reacao),
                ),
            )
        else:
            cursor.execute(
                """
                DELETE FROM chat_reacoes
                WHERE mensagem_id = %s
                  AND funcionario_id = %s
                """,
                (
                    mensagem_id,
                    funcionario_id,
                ),
            )

        conn.commit()

        return _json_ok(
            reacoes=_buscar_reacoes(
                cursor,
                mensagem_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro removendo reação: %s",
            exc,
        )

        return _json_error(
            "Erro ao remover reação.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# FAVORITOS
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/favorito")
def favoritar_mensagem(conversa_id, mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        mensagem = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        if not mensagem:
            return _json_error(
                "Mensagem não encontrada.",
                404,
            )

        if not _garantir_participante(
            cursor,
            mensagem["conversa_id"],
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            INSERT IGNORE INTO chat_favoritos (
                mensagem_id,
                funcionario_id
            )
            VALUES (
                %s,
                %s
            )
            """,
            (
                mensagem_id,
                funcionario_id,
            ),
        )

        conn.commit()

        return _json_ok(
            favoritada=True,
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro favoritando mensagem: %s",
            exc,
        )

        return _json_error(
            "Erro ao favoritar mensagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.delete("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/favorito")
def desfavoritar_mensagem(conversa_id, mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        cursor.execute(
            """
            DELETE FROM chat_favoritos
            WHERE mensagem_id = %s
              AND funcionario_id = %s
            """,
            (
                mensagem_id,
                funcionario["id"],
            ),
        )

        conn.commit()

        return _json_ok(
            favoritada=False,
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro removendo favorito: %s",
            exc,
        )

        return _json_error(
            "Erro ao remover favorito.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# FIXAR MENSAGEM
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/fixar")
def fixar_mensagem(mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        mensagem = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        if not mensagem:
            return _json_error(
                "Mensagem não encontrada.",
                404,
            )

        if not _garantir_participante(
            cursor,
            mensagem["conversa_id"],
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            INSERT IGNORE INTO chat_mensagens_fixadas (
                mensagem_id,
                fixada_por
            )
            VALUES (
                %s,
                %s
            )
            """,
            (
                mensagem_id,
                funcionario_id,
            ),
        )

        conn.commit()

        return _json_ok(
            fixada=True,
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro fixando mensagem: %s",
            exc,
        )

        return _json_error(
            "Erro ao fixar mensagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.delete("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/fixar")
def desafixar_mensagem(mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        cursor.execute(
            """
            DELETE FROM chat_mensagens_fixadas
            WHERE mensagem_id = %s
            """,
            (mensagem_id,),
        )

        conn.commit()

        return _json_ok(
            fixada=False,
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        return _json_error(
            "Erro ao desafixar mensagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


@chat_bp.get("/conversas/<int:conversa_id>/fixadas")
def listar_mensagens_fixadas(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            SELECT
                cm.id,
                cm.conversa_id,
                cm.remetente_id,
                cm.tipo,
                cm.texto,
                cm.criada_em,
                cm.editada_em,
                cm.apagada_em,
                cm.mensagem_pai_id,
                cm.mensagem_original_id,
                cm.encaminhada,
                cm.apagada_por,

                fg.codigo AS remetente_codigo,
                fg.nome AS remetente_nome

            FROM chat_mensagens_fixadas cf

            INNER JOIN chat_mensagens cm
                ON cm.id = cf.mensagem_id

            INNER JOIN funcionarios_guarda fg
                ON fg.id = cm.remetente_id

            WHERE cm.conversa_id = %s

            ORDER BY cf.fixada_em DESC
            """,
            (conversa_id,),
        )

        mensagens = [
            _serializar_mensagem_completa(
                cursor,
                row,
                funcionario_id,
            )
            for row in cursor.fetchall()
        ]

        return _json_ok(
            mensagens=mensagens
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro listando mensagens fixadas: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar mensagens fixadas.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# ENCAMINHAR
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/<int:mensagem_id>/encaminhar")
def encaminhar_mensagem(mensagem_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    dados = request.get_json(silent=True) or {}

    conversa_destino_id = (
        dados.get("conversa_id")
        or dados.get("destino_id")
    )

    try:
        conversa_destino_id = int(
            conversa_destino_id
        )
    except Exception:
        return _json_error(
            "conversa_id inválido."
        )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        original = _buscar_mensagem(
            cursor,
            mensagem_id,
        )

        if not original:
            return _json_error(
                "Mensagem original não encontrada.",
                404,
            )

        if not _garantir_participante(
            cursor,
            original["conversa_id"],
            funcionario_id,
        ):
            return _json_error(
                "Você não pode acessar esta mensagem.",
                403,
            )

        if not _garantir_participante(
            cursor,
            conversa_destino_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa da conversa de destino.",
                403,
            )

        cursor.execute(
            """
            INSERT INTO chat_mensagens (
                conversa_id,
                remetente_id,
                tipo,
                texto,
                mensagem_original_id,
                encaminhada
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                TRUE
            )
            """,
            (
                conversa_destino_id,
                funcionario_id,
                original["tipo"],
                original["texto"],
                original["id"],
            ),
        )

        nova_id = cursor.lastrowid

        # Se existir anexo, duplica o vínculo para a nova mensagem.
        cursor.execute(
            """
            SELECT
                nome_original,
                nome_arquivo,
                caminho,
                mime_type,
                tamanho
            FROM chat_anexos
            WHERE mensagem_id = %s
            LIMIT 1
            """,
            (mensagem_id,),
        )

        anexo = cursor.fetchone()

        if anexo:
            cursor.execute(
                """
                INSERT INTO chat_anexos (
                    mensagem_id,
                    nome_original,
                    nome_arquivo,
                    caminho,
                    mime_type,
                    tamanho
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s
                )
                """,
                (
                    nova_id,
                    anexo["nome_original"],
                    anexo["nome_arquivo"],
                    anexo["caminho"],
                    anexo["mime_type"],
                    anexo["tamanho"],
                ),
            )

        conn.commit()

        nova = _buscar_mensagem(
            cursor,
            nova_id,
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                nova,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro encaminhando mensagem: %s",
            exc,
        )

        return _json_error(
            "Erro ao encaminhar mensagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# UPLOADS
# ============================================================================

def _extensao(nome):
    nome = str(nome or "")

    if "." not in nome:
        return ""

    return nome.rsplit(
        ".",
        1,
    )[1].lower()


def _nome_seguro(nome):
    if secure_filename:
        nome = secure_filename(
            nome
        )

    nome = str(nome or "arquivo")

    nome = re.sub(
        r"[^a-zA-Z0-9._-]",
        "_",
        nome,
    )

    return nome[:255] or "arquivo"


def _validar_tamanho(
    arquivo,
    limite,
):
    try:
        arquivo.seek(
            0,
            os.SEEK_END,
        )

        tamanho = arquivo.tell()

        arquivo.seek(
            0
        )

        if tamanho > limite:
            return False, tamanho

        return True, tamanho

    except Exception:
        return False, 0


def _validar_imagem_upload(
    arquivo,
):
    if not arquivo:
        return False, "Arquivo não enviado.", 0

    nome = _nome_seguro(
        arquivo.filename
    )

    extensao = _extensao(
        nome
    )

    if extensao not in ALLOWED_IMAGE_EXTENSIONS:
        return False, "Formato de imagem não permitido.", 0

    valido, tamanho = _validar_tamanho(
        arquivo,
        CHAT_IMAGE_MAX_SIZE,
    )

    if not valido:
        return (
            False,
            "A imagem excede o limite de 5 MB.",
            tamanho,
        )

    cabecalho = arquivo.read(
        16
    )

    arquivo.seek(0)

    if extensao in IMAGE_SIGNATURES:
        assinaturas = IMAGE_SIGNATURES[
            extensao
        ]

        if not any(
            cabecalho.startswith(
                assinatura
            )
            for assinatura in assinaturas
        ):
            # WEBP possui RIFF nos primeiros bytes.
            if extensao != "webp":
                return (
                    False,
                    "O arquivo enviado não parece ser uma imagem válida.",
                    tamanho,
                )

    return True, None, tamanho


def _salvar_upload(
    arquivo,
):
    nome_original = _nome_seguro(
        arquivo.filename
    )

    extensao = _extensao(
        nome_original
    )

    nome_arquivo = (
        f"{uuid.uuid4().hex}"
        f".{extensao}"
    )

    caminho = (
        CHAT_UPLOAD_DIR
        / nome_arquivo
    )

    arquivo.save(
        str(caminho)
    )

    return (
        nome_original,
        nome_arquivo,
        caminho,
    )


def _criar_mensagem_anexo(
    cursor,
    conversa_id,
    funcionario_id,
    tipo,
    arquivo,
    limite,
):
    if not arquivo:
        return None, "Arquivo não enviado."

    nome_original = _nome_seguro(
        arquivo.filename
    )

    extensao = _extensao(
        nome_original
    )

    permitido = (
        ALLOWED_IMAGE_EXTENSIONS
        if tipo == "imagem"
        else (
            ALLOWED_AUDIO_EXTENSIONS
            if tipo == "audio"
            else (
                ALLOWED_VIDEO_EXTENSIONS
                if tipo == "video"
                else ALLOWED_FILE_EXTENSIONS
            )
        )
    )

    if extensao not in permitido:
        return (
            None,
            "Formato de arquivo não permitido.",
        )

    valido, tamanho = _validar_tamanho(
        arquivo,
        limite,
    )

    if not valido:
        return (
            None,
            "Arquivo excede o limite permitido.",
        )

    mime_type = (
        arquivo.mimetype
        or mimetypes.guess_type(
            nome_original
        )[0]
        or "application/octet-stream"
    )

    nome_original, nome_arquivo, caminho = (
        _salvar_upload(
            arquivo
        )
    )

    try:
        cursor.execute(
            """
            INSERT INTO chat_mensagens (
                conversa_id,
                remetente_id,
                tipo
            )
            VALUES (
                %s,
                %s,
                %s
            )
            """,
            (
                conversa_id,
                funcionario_id,
                tipo,
            ),
        )

        mensagem_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO chat_anexos (
                mensagem_id,
                nome_original,
                nome_arquivo,
                caminho,
                mime_type,
                tamanho
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            """,
            (
                mensagem_id,
                nome_original,
                nome_arquivo,
                str(caminho),
                mime_type,
                tamanho,
            ),
        )

        anexo_id = cursor.lastrowid

        return {
            "mensagem_id": mensagem_id,
            "anexo_id": anexo_id,
            "caminho": caminho,
        }, None

    except Exception:
        try:
            caminho.unlink(
                missing_ok=True
            )
        except Exception:
            pass

        raise


# ============================================================================
# IMAGEM
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/imagem")
def enviar_imagem(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        arquivo = request.files.get(
            "imagem"
        )

        if not arquivo:
            arquivo = request.files.get(
                "file"
            )

        valido, mensagem_erro, _ = (
            _validar_imagem_upload(
                arquivo
            )
        )

        if not valido:
            return _json_error(
                mensagem_erro
            )

        dados, erro_upload = (
            _criar_mensagem_anexo(
                cursor,
                conversa_id,
                funcionario_id,
                "imagem",
                arquivo,
                CHAT_IMAGE_MAX_SIZE,
            )
        )

        if erro_upload:
            return _json_error(
                erro_upload
            )

        conn.commit()

        mensagem = _buscar_mensagem(
            cursor,
            dados["mensagem_id"],
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                mensagem,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro enviando imagem: %s",
            exc,
        )

        return _json_error(
            "Erro ao enviar imagem.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# ÁUDIO
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/audio")
def enviar_audio(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        arquivo = (
            request.files.get("audio")
            or request.files.get("file")
        )

        dados, erro_upload = (
            _criar_mensagem_anexo(
                cursor,
                conversa_id,
                funcionario_id,
                "audio",
                arquivo,
                CHAT_AUDIO_MAX_SIZE,
            )
        )

        if erro_upload:
            return _json_error(
                erro_upload
            )

        conn.commit()

        mensagem = _buscar_mensagem(
            cursor,
            dados["mensagem_id"],
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                mensagem,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro enviando áudio: %s",
            exc,
        )

        return _json_error(
            "Erro ao enviar áudio.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# VÍDEO
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/video")
def enviar_video(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        arquivo = (
            request.files.get("video")
            or request.files.get("file")
        )

        dados, erro_upload = (
            _criar_mensagem_anexo(
                cursor,
                conversa_id,
                funcionario_id,
                "video",
                arquivo,
                CHAT_VIDEO_MAX_SIZE,
            )
        )

        if erro_upload:
            return _json_error(
                erro_upload
            )

        conn.commit()

        mensagem = _buscar_mensagem(
            cursor,
            dados["mensagem_id"],
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                mensagem,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro enviando vídeo: %s",
            exc,
        )

        return _json_error(
            "Erro ao enviar vídeo.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# ARQUIVOS
# ============================================================================

@chat_bp.post("/conversas/<int:conversa_id>/mensagens/arquivo")
def enviar_arquivo(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario_id,
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        arquivo = (
            request.files.get("arquivo")
            or request.files.get("file")
        )

        dados, erro_upload = (
            _criar_mensagem_anexo(
                cursor,
                conversa_id,
                funcionario_id,
                "arquivo",
                arquivo,
                CHAT_FILE_MAX_SIZE,
            )
        )

        if erro_upload:
            return _json_error(
                erro_upload
            )

        conn.commit()

        mensagem = _buscar_mensagem(
            cursor,
            dados["mensagem_id"],
        )

        return _json_ok(
            mensagem=_serializar_mensagem_completa(
                cursor,
                mensagem,
                funcionario_id,
            )
        )

    except Exception as exc:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass

        _log(
            "exception",
            "Erro enviando arquivo: %s",
            exc,
        )

        return _json_error(
            "Erro ao enviar arquivo.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# ANEXOS
# ============================================================================

def _caminho_seguro_anexo(
    caminho,
):
    try:
        base = CHAT_UPLOAD_DIR.resolve()

        arquivo = Path(
            caminho
        ).resolve()

        arquivo.relative_to(
            base
        )

        return arquivo

    except Exception:
        return None


@chat_bp.get("/anexos/<int:anexo_id>")
def obter_anexo(anexo_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        cursor.execute(
            """
            SELECT
                ca.id,
                ca.mensagem_id,
                ca.nome_original,
                ca.nome_arquivo,
                ca.caminho,
                ca.mime_type,
                ca.tamanho,
                cm.conversa_id
            FROM chat_anexos ca

            INNER JOIN chat_mensagens cm
                ON cm.id = ca.mensagem_id

            WHERE ca.id = %s

            LIMIT 1
            """,
            (anexo_id,),
        )

        anexo = cursor.fetchone()

        if not anexo:
            return _json_error(
                "Anexo não encontrado.",
                404,
            )

        if not _garantir_participante(
            cursor,
            anexo["conversa_id"],
            funcionario_id,
        ):
            return _json_error(
                "Você não possui acesso a este anexo.",
                403,
            )

        caminho = _caminho_seguro_anexo(
            anexo["caminho"]
        )

        if not caminho:
            return _json_error(
                "Caminho de arquivo inválido.",
                500,
            )

        if not caminho.is_file():
            return _json_error(
                "Arquivo não encontrado no servidor.",
                404,
            )

        return send_file(
            str(caminho),
            mimetype=anexo["mime_type"],
            as_attachment=False,
            download_name=anexo["nome_original"],
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro obtendo anexo: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar anexo.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# BUSCA
# ============================================================================

@chat_bp.get("/buscar")
def buscar_mensagens():
    funcionario_info, erro = _auth()

    if erro:
        return erro

    termo = (
        request.args.get(
            "q",
            "",
        )
        .strip()
    )

    conversa_id = request.args.get(
        "conversa_id"
    )

    if len(termo) < 2:
        return _json_error(
            "Digite pelo menos 2 caracteres para pesquisar."
        )

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        funcionario_id = funcionario["id"]

        params = [
            funcionario_id,
            f"%{termo}%",
        ]

        filtro_conversa = ""

        if conversa_id:
            try:
                conversa_id = int(
                    conversa_id
                )
            except Exception:
                return _json_error(
                    "conversa_id inválido."
                )

            filtro_conversa = """
                AND cm.conversa_id = %s
            """

            params.append(
                conversa_id
            )

        cursor.execute(
            f"""
            SELECT
                cm.id,
                cm.conversa_id,
                cm.remetente_id,
                cm.tipo,
                cm.texto,
                cm.criada_em,
                cm.editada_em,
                cm.apagada_em,
                cm.mensagem_pai_id,
                cm.mensagem_original_id,
                cm.encaminhada,
                cm.apagada_por,

                fg.codigo AS remetente_codigo,
                fg.nome AS remetente_nome

            FROM chat_mensagens cm

            INNER JOIN funcionarios_guarda fg
                ON fg.id = cm.remetente_id

            INNER JOIN chat_participantes cp
                ON cp.conversa_id = cm.conversa_id
               AND cp.funcionario_id = %s
               AND cp.ativo = TRUE

            WHERE cm.texto LIKE %s
              AND cm.apagada_em IS NULL

              {filtro_conversa}

            ORDER BY cm.id DESC

            LIMIT 100
            """,
            tuple(params),
        )

        mensagens = [
            _serializar_mensagem_completa(
                cursor,
                row,
                funcionario_id,
            )
            for row in cursor.fetchall()
        ]

        return _json_ok(
            mensagens=mensagens,
            total=len(mensagens),
            termo=termo,
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro buscando mensagens: %s",
            exc,
        )

        return _json_error(
            "Erro ao pesquisar mensagens.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# COMPATIBILIDADE COM ALGUNS CLIENTES
# ============================================================================

@chat_bp.get("/conversas/<int:conversa_id>/participantes")
def listar_participantes(conversa_id):
    funcionario_info, erro = _auth()

    if erro:
        return erro

    conn = None
    cursor = None

    try:
        conn = _obter_conexao()
        cursor = conn.cursor(dictionary=True)

        funcionario = _buscar_funcionario_autenticado(
            cursor,
            funcionario_info,
        )

        if not funcionario:
            return _json_error(
                "Funcionário não encontrado.",
                401,
            )

        if not _garantir_participante(
            cursor,
            conversa_id,
            funcionario["id"],
        ):
            return _json_error(
                "Você não participa desta conversa.",
                403,
            )

        cursor.execute(
            """
            SELECT
                cp.funcionario_id AS id,
                fg.codigo,
                fg.nome,
                cp.entrou_em,
                cp.saiu_em,
                cp.ativo
            FROM chat_participantes cp

            INNER JOIN funcionarios_guarda fg
                ON fg.id = cp.funcionario_id

            WHERE cp.conversa_id = %s

            ORDER BY fg.nome
            """,
            (conversa_id,),
        )

        participantes = [
            {
                "id": row["id"],
                "codigo": row["codigo"],
                "nome": row["nome"],
                "entrou_em": _datetime_to_json(
                    row["entrou_em"]
                ),
                "saiu_em": _datetime_to_json(
                    row["saiu_em"]
                ),
                "ativo": bool(
                    row["ativo"]
                ),
            }
            for row in cursor.fetchall()
        ]

        return _json_ok(
            participantes=participantes
        )

    except Exception as exc:
        _log(
            "exception",
            "Erro listando participantes: %s",
            exc,
        )

        return _json_error(
            "Erro ao carregar participantes.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conn)


# ============================================================================
# HEALTHCHECK
# ============================================================================

@chat_bp.get("/health")
def chat_health():
    return _json_ok(
        modulo="sigel-chat",
        status_chat="online",
    )


# ============================================================================
# INICIALIZAÇÃO OPCIONAL
# ============================================================================

def inicializar_chat():
    """
    Pode ser chamado uma vez pelo guarda.py depois de configurar_chat().
    """

    create_chat_tables_if_not_exists()