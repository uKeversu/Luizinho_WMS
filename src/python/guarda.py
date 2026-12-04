from flask import Flask, jsonify, request
import csv
import io
import psycopg2
import psycopg2.pool
import mysql.connector
from mysql.connector import pooling
import secrets
import re
import pytz
import traceback
import xml.etree.ElementTree as ET
import logging
from logging.handlers import RotatingFileHandler
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, time as dt_time
from datetime import date
from decimal import Decimal
import time
import os
import json
import redis
import hashlib
from functools import wraps
from dotenv import load_dotenv
from pythonjsonlogger import jsonlogger
from flask_cors import CORS
from collections import defaultdict
from difflib import SequenceMatcher
from PIL import Image, ImageDraw, ImageFont
import qrcode
from io import BytesIO
from flask import send_file
import win32print
import string
import random
import bcrypt
import threading   # <-- NOVO: para locks na recriação de pools
from flask import request, jsonify

# Blueprints de outros módulos
from sigel_chat import (
    chat_bp,
    configurar_chat,
    create_chat_tables_if_not_exists
)

from sigel_kanban import (
    kanban_bp,
    configurar_kanban,
    create_kanban_tables_if_not_exists,
    verificar_tarefas_atrasadas_no_login,
)

from sigel_wiselog import (
    wiselog_bp,
    configurar_wiselog,
    create_wiselog_tables_if_not_exists,
)

from sigel_chamados import (
    chamados_bp,
    configurar_chamados,
    create_chamados_tables_if_not_exists,
)

from sigel_certificados import (
    certificados_bp,
    configurar_certificados,
    create_certificados_tables_if_not_exists,
)

from sigel_ecommerce import (
    ecommerce_full_bp,
    configurar_ecommerce_full,
    create_ecommerce_full_tables_if_not_exists,
)

pin = "122772"

hash_pin = bcrypt.hashpw(
    pin.encode("utf-8"),
    bcrypt.gensalt()
)

print(hash_pin.decode("utf-8"))

load_dotenv()

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=True)

# ======================================
# LOGGER JSON
# ======================================
logHandler = logging.StreamHandler()
formatter = jsonlogger.JsonFormatter()
logHandler.setFormatter(formatter)
logger = logging.getLogger()
logger.addHandler(logHandler)
logger.setLevel(logging.INFO)

# ======================================
# CONFIGURAÇÕES
# ======================================
MYSQL_CONFIG = {
    'host': os.getenv('MYSQL_HOST', 'localhost'),
    'user': os.getenv('MYSQL_USER', 'root'),
    'password': os.getenv('MYSQL_PASSWORD', 'Nova100378'),
    'database': os.getenv('MYSQL_DATABASE', 'guarda_sistema'),
    'port': int(os.getenv('MYSQL_PORT', 3306))
}

POSTGRES_CONFIG = {
    'dbname': os.getenv('PG_DBNAME', 'ssplus'),
    'user': os.getenv('PG_USER', 'ssplus'),
    'password': os.getenv('PG_PASSWORD', 'SSs1st3m@s2o!7'),
    'host': os.getenv('PG_HOST', '192.168.0.99'),
    'port': os.getenv('PG_PORT', '8745')
}

ADMIN_USERS = {
    "ADMIN": "admin123",
    "SUPERVISOR": "super123"
}

SESSOES = {}

# ======================================
# POOLS DE CONEXÃO
# ======================================
mysql_pool = None
pg_pool = None

# Locks para evitar recriação concorrente dos pools
mysql_pool_lock = threading.Lock()
pg_pool_lock = threading.Lock()

def init_pools():
    global mysql_pool, pg_pool
    try:
        mysql_pool = pooling.MySQLConnectionPool(
            pool_name="guarda_mysql_pool",
            pool_size=30,
            pool_reset_session=True,
            **MYSQL_CONFIG
        )
        logger.info(" Pool MySQL criado")
    except Exception as e:
        logger.error(f" Erro pool MySQL: {e}")

    try:
        pg_pool = psycopg2.pool.SimpleConnectionPool(
            minconn=1, maxconn=20, **POSTGRES_CONFIG
        )
        logger.info(" Pool PostgreSQL criado")
    except Exception as e:
        logger.error(f" Erro pool PostgreSQL: {e}")

# ------------------------------------------------------------
# Funções para recriar os pools automaticamente (pool exaustão)
# ------------------------------------------------------------
def recreate_mysql_pool():
    global mysql_pool
    with mysql_pool_lock:
        try:
            if mysql_pool:
                # Tenta fechar conexões antigas (método pode não existir em todas versões)
                try:
                    mysql_pool._remove_connections()
                except AttributeError:
                    pass
        except Exception as e:
            logger.warning(f"Erro ao limpar pool MySQL antigo: {e}")
        try:
            mysql_pool = pooling.MySQLConnectionPool(
                pool_name="guarda_mysql_pool",
                pool_size=30,
                pool_reset_session=True,
                **MYSQL_CONFIG
            )
            logger.info("Pool MySQL recriado após exaustão")
        except Exception as e:
            logger.error(f"Falha ao recriar pool MySQL: {e}")
            raise

def recreate_pg_pool():
    global pg_pool
    with pg_pool_lock:
        try:
            if pg_pool:
                pg_pool.closeall()
        except Exception as e:
            logger.warning(f"Erro ao fechar pool PostgreSQL antigo: {e}")
        try:
            pg_pool = psycopg2.pool.SimpleConnectionPool(
                minconn=1, maxconn=20, **POSTGRES_CONFIG
            )
            logger.info("Pool PostgreSQL recriado após exaustão")
        except Exception as e:
            logger.error(f"Falha ao recriar pool PostgreSQL: {e}")
            raise

# ------------------------------------------------------------
# Funções modificadas para capturar PoolError e recriar pool
# ------------------------------------------------------------
def get_mysql_connection():
    global mysql_pool
    try:
        if mysql_pool:
            return mysql_pool.get_connection()
        else:
            init_pools()
            return mysql_pool.get_connection()
    except pooling.PoolError as e:
        logger.error(f"Pool MySQL exausto: {e}. Tentando recriar...")
        recreate_mysql_pool()
        # Tenta novamente com o novo pool
        return mysql_pool.get_connection()
    except Exception as e:
        logger.error(f"Erro ao obter conexão MySQL: {e}")
        raise

def get_pg_connection():
    global pg_pool
    try:
        if pg_pool:
            return pg_pool.getconn()
        else:
            init_pools()
            return pg_pool.getconn()
    except psycopg2.pool.PoolError as e:
        logger.error(f"Pool PostgreSQL exausto: {e}. Tentando recriar...")
        recreate_pg_pool()
        return pg_pool.getconn()
    except Exception as e:
        logger.error(f"Erro ao obter conexão PostgreSQL: {e}")
        raise

def release_pg_connection(conn):
    global pg_pool
    if pg_pool and conn:
        try:
            pg_pool.putconn(conn)
        except Exception as e:
            # Se o pool atual não aceitar a conexão (ex: pool foi recriado), fecha diretamente
            logger.warning(f"Não foi possível devolver conexão ao pool (será fechada): {e}")
            try:
                conn.close()
            except:
                pass
    elif conn:
        conn.close()

def release_mysql_connection(conn):
    if conn:
        try:
            conn.close()  # MySQL pool gerencia internamente; apenas fecha
        except Exception as e:
            logger.warning(f"Erro ao fechar conexão MySQL: {e}")

# ======================================
# REDIS CACHE
# ======================================
redis_client = None
CACHE_ENABLED = False

try:
    redis_client = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=0,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3
    )
    redis_client.ping()
    CACHE_ENABLED = True
    logger.info(" Redis conectado")
except Exception as e:
    logger.warning(f" Redis não disponível: {e}")

def cache_key(route, params):
    key_data = f"{route}:{json.dumps(params, sort_keys=True)}"
    return hashlib.md5(key_data.encode()).hexdigest()

def cached(ttl=30):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not CACHE_ENABLED:
                return func(*args, **kwargs)

            all_params = {**request.view_args, **request.args.to_dict()}
            key = cache_key(request.path, all_params)

            try:
                cached_data = redis_client.get(key)
                if cached_data:
                    logger.info({"route": request.path, "cache": "hit"})
                    return jsonify(json.loads(cached_data))
            except Exception as e:
                logger.error(f"Erro cache: {e}")

            response = func(*args, **kwargs)

            try:
                if hasattr(response, 'get_json'):
                    data = response.get_json()
                    if response.status_code == 200 and data is not None:
                        redis_client.setex(key, ttl, json.dumps(data))
                elif isinstance(response, tuple):
                    resp_obj, status = response
                    if hasattr(resp_obj, 'get_json') and status == 200:
                        data = resp_obj.get_json()
                        if data is not None:
                            redis_client.setex(key, ttl, json.dumps(data))
                elif isinstance(response, (dict, list)):
                    redis_client.setex(key, ttl, json.dumps(response))
            except Exception as e:
                logger.error(f"Erro ao salvar cache: {e}")

            return response
        return wrapper
    return decorator

# ======================================
# INVALIDAÇÃO DE CACHE
# ======================================
def invalidar_cache_prefix(prefix):
    """Remove todas as chaves do Redis que começam com determinado prefixo."""
    if not CACHE_ENABLED:
        return
    try:
        for key in redis_client.scan_iter(f"{prefix}*"):
            redis_client.delete(key)
        logger.info(f"Cache invalidado para prefixo: {prefix}")
    except Exception as e:
        logger.error(f"Erro ao invalidar cache: {e}")

# ======================================
# TIMEOUT DE QUERIES (PostgreSQL)
# ======================================
def set_pg_timeout(cursor, seconds=5):
    try:
        cursor.execute(f"SET LOCAL statement_timeout = {seconds * 1000}")
    except Exception as e:
        logger.warning(f"Timeout não configurado: {e}")

# ======================================
# FUNÇÕES AUXILIARES
# ======================================
def get_brasil_time():
    try:
        brasil_tz = pytz.timezone('America/Sao_Paulo')
        return datetime.now(brasil_tz)
    except:
        return datetime.utcnow() - timedelta(hours=3)

def format_brasil_datetime(dt=None):
    if dt is None:
        dt = get_brasil_time()
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def normalizar_codigo(codigo):
    if not codigo:
        return ""
    return re.sub(r'\s+', '', str(codigo)).upper()

def obter_funcionario_do_token():
    try:

        token = request.headers.get("X-Auth-Token")

        if not token:
            return None

        sessao = SESSOES.get(token)

        if not sessao:
            return None

        return {
            "id": sessao.get("id"),

            "codigo": (
                sessao.get("codigo")
                or sessao.get("funcionario")
            ),

            "nome": (
                sessao.get("nome")
                or sessao.get("funcionario")
            ),

            "tipo": sessao.get(
                "tipo",
                "funcionario"
            ),

            # Permissões de páginas
            "pode_acessar_alertas": sessao.get(
                "pode_acessar_alertas", 0
            ),

            "pode_acessar_cadastrar_funcionario": sessao.get(
                "pode_acessar_cadastrar_funcionario", 0
            ),

            "pode_acessar_painel_games": sessao.get(
                "pode_acessar_painel_games", 0
            ),

            "pode_acessar_painel_gerencial": sessao.get(
                "pode_acessar_painel_gerencial", 0
            ),

            "pode_acessar_reimprimir_senhas": sessao.get(
                "pode_acessar_reimprimir_senhas", 0
            ),

            "pode_acessar_tarefas": sessao.get(
                "pode_acessar_tarefas", 0
            ),

            "token": token,
            "data_login": sessao.get("data_login")
        }

    except Exception as e:

        logger.error(
            f"Erro ao obter funcionário do token: {e}"
        )

        return None

def verificar_autenticacao():
    funcionario_info = obter_funcionario_do_token()
    if not funcionario_info:
        return jsonify({"erro": "Sessão expirada ou inválida", "codigo": "SESSION_EXPIRED"}), 401
    return funcionario_info

def requer_autenticacao(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        funcionario = obter_funcionario_do_token()
        if not funcionario:
            return jsonify({
                "erro": "Sessão expirada ou inválida",
                "codigo": "SESSION_EXPIRED"
            }), 401
        return f(
            *args,
            funcionario=funcionario,
            **kwargs
        )
    return decorated_function

# PERMISSÕES PARA CORREÇÃO DE NOTAS
def requer_correcao_nfe(f):

    @wraps(f)
    def decorated_function(*args, **kwargs):

        funcionario = obter_funcionario_do_token()

        if not funcionario:
            return jsonify({
                "erro": "Sessão expirada ou inválida",
                "codigo": "SESSION_EXPIRED"
            }), 401

        if not funcionario_pode_corrigir_nfe(funcionario):

            logger.warning(
                f"Funcionário {funcionario['codigo']} "
                f"tentou acessar correção de NFE sem permissão"
            )

            return jsonify({
                "erro": "Você não possui permissão para corrigir NFE",
                "codigo": "NFE_PERMISSION_DENIED"
            }), 403

        return f(
            *args,
            funcionario=funcionario,
            **kwargs
        )

    return decorated_function

def funcionario_pode_corrigir_nfe(funcionario):

    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    try:

        cursor.execute("""
            SELECT pode_corrigir_nfe
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = TRUE
        """, (funcionario["id"],))

        resultado = cursor.fetchone()

        if not resultado:
            return False

        return bool(resultado["pode_corrigir_nfe"])

    except Exception as e:

        logger.error(
            f"Erro ao verificar permissão de correção NFE: {e}",
            exc_info=True
        )

        return False

    finally:

        cursor.close()
        conn.close()

# PERMISSÕES PARA ACESSAR TAREFAS
def requer_acesso_tarefas(f):

    @wraps(f)
    def decorated_function(*args, **kwargs):

        funcionario = obter_funcionario_do_token()

        if not funcionario:
            return jsonify({
                "erro": "Sessão expirada ou inválida",
                "codigo": "SESSION_EXPIRED"
            }), 401

        if not funcionario_pode_acessar_tarefas(funcionario):

            logger.warning(
                f"Funcionário {funcionario['codigo']} "
                f"tentou acessar tarefas sem permissão"
            )

            return jsonify({
                "erro": "Você não possui permissão para acessar tarefas",
                "codigo": "TASKS_PERMISSION_DENIED"
            }), 403

        return f(
            *args,
            funcionario=funcionario,
            **kwargs
        )

    return decorated_function

def funcionario_pode_acessar_tarefas(funcionario):

    conn = None
    cursor = None

    try:

        conn = get_mysql_connection()

        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT pode_acessar_tarefas
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = TRUE
            LIMIT 1
        """, (
            funcionario["id"],
        ))

        resultado = cursor.fetchone()

        if not resultado:
            return False

        return bool(
            resultado["pode_acessar_tarefas"]
        )

    except Exception as e:

        logger.error(
            f"Erro ao verificar permissão de tarefas: {e}",
            exc_info=True
        )

        # Fail closed:
        # se não conseguir verificar, NÃO permite.
        return False

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

def requer_finalizar_nfe(f):

    @wraps(f)
    def decorated_function(*args, **kwargs):

        funcionario = obter_funcionario_do_token()

        if not funcionario:
            return jsonify({
                "erro": "Sessão expirada ou inválida",
                "codigo": "SESSION_EXPIRED"
            }), 401

        if not funcionario_pode_finalizar_nfe(funcionario):

            logger.warning(
                f"Funcionário {funcionario['codigo']} "
                f"tentou finalizar sem permissão"
            )

            return jsonify({
                "erro": "Você não possui permissão para finalizar NFE",
                "codigo": "NFE_PERMISSION_DENIED"
            }), 403

        return f(
            *args,
            funcionario=funcionario,
            **kwargs
        )

    return decorated_function

def funcionario_pode_finalizar_nfe(funcionario):

    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    try:

        cursor.execute("""
            SELECT pode_finalizar_nfe
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = TRUE
        """, (funcionario["id"],))

        resultado = cursor.fetchone()

        if not resultado:
            return False

        return bool(resultado["pode_finalizar_nfe"])

    except Exception as e:

        logger.error(
            f"Erro ao verificar permissão de finalizar NFE: {e}",
            exc_info=True
        )

        return False

    finally:

        cursor.close()
        conn.close()

def criar_notificacao(
    cursor,
    usuario_id,
    tipo,
    titulo,
    mensagem,
    nfe_id=None
):
    cursor.execute("""
        INSERT INTO notificacoes (
            usuario_id,
            tipo,
            titulo,
            mensagem,
            nfe_id
        )
        VALUES (%s, %s, %s, %s, %s)
    """, (
        usuario_id,
        tipo,
        titulo,
        mensagem,
        nfe_id
    ))

def obter_funcionarios_por_codigos(cursor, codigos):
    if not codigos:
        return []
    placeholders = ", ".join(
        ["%s"] * len(codigos)
    )
    query = f"""
        SELECT
            id,
            codigo,
            nome
        FROM funcionarios_guarda
        WHERE codigo IN ({placeholders})
          AND ativo = TRUE
    """
    cursor.execute(query, tuple(codigos))

    return cursor.fetchall()

def requer_acesso_painel_gerencial(f):

    @wraps(f)

    def decorated_function(*args, **kwargs):

        funcionario = obter_funcionario_do_token()

        if not funcionario:

            return jsonify({

                "erro": "Sessão expirada ou inválida",

                "codigo": "SESSION_EXPIRED"

            }), 401

        if not funcionario_pode_acessar_painel_gerencial(

            funcionario

        ):

            logger.warning(

                f"Funcionário {funcionario['codigo']} "

                f"tentou acessar painel gerencial sem permissão"

            )

            return jsonify({

                "erro": (

                    "Você não possui permissão "

                    "para acessar o painel gerencial"

                ),

                "codigo": "GERENCIAL_PERMISSION_DENIED"

            }), 403

        return f(

            *args,

            funcionario=funcionario,

            **kwargs

        )

    return decorated_function

def funcionario_pode_acessar_painel_gerencial(funcionario):
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT pode_acessar_painel_gerencial
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = TRUE
            LIMIT 1

        """, (

            funcionario["id"],

        ))

        resultado = cursor.fetchone()

        if not resultado:

            return False

        return bool(

            resultado[

                "pode_acessar_painel_gerencial"

            ]

        )

    except Exception as e:

        logger.error(

            "Erro ao verificar permissão "

            f"do painel gerencial: {e}",

            exc_info=True

        )

        return False

    finally:

        if cursor:

            cursor.close()

        if conn:

            conn.close()


def limpar_sessoes_antigas():

    agora = get_brasil_time()

    tokens_remover = []

    for token, sessao in list(SESSOES.items()):

        if "data_login" not in sessao:

            continue

        try:

            data_login = datetime.fromisoformat(

                sessao["data_login"]

            )

            # Garante que ambos tenham timezone

            if data_login.tzinfo is None:

                data_login = data_login.replace(

                    tzinfo=agora.tzinfo

                )

            diferenca = (

                agora - data_login

            ).total_seconds()

            if diferenca > 28800:

                tokens_remover.append(token)

        except Exception as e:

            logger.error(

                f"Erro ao verificar sessão {token}: {e}"

            )

            # NÃO remove a sessão por causa de erro de parsing

            continue

    for token in tokens_remover:

        del SESSOES[token]

    if tokens_remover:

        logger.info(

            f"Limpeza: removidas "

            f"{len(tokens_remover)} sessões antigas"

        )

def obter_nome_funcionario(codigo):
    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT nome FROM funcionarios_guarda WHERE codigo = %s AND ativo = TRUE", (codigo.upper(),))
        resultado = cursor.fetchone()
        return resultado['nome'] if resultado else None
    except Exception as e:
        logger.error(f"Erro ao buscar nome: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def gerar_id_unico():
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=6))

def create_tables_if_not_exists():
    conn = get_mysql_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS guarda_itens (
                id INT AUTO_INCREMENT PRIMARY KEY,
                planil VARCHAR(20) NOT NULL,
                empfil VARCHAR(10) NOT NULL,
                clifor VARCHAR(20) NOT NULL,
                descri VARCHAR(255),
                nronff VARCHAR(20) NOT NULL,
                serie VARCHAR(10) NOT NULL,
                dtemis DATE,
                operac VARCHAR(20),
                dtmovi DATE,
                observ1 VARCHAR(255),
                opid VARCHAR(50),
                codigo VARCHAR(60) NOT NULL,
                marca VARCHAR(150),
                descr1 VARCHAR(255),
                cod_fornecedor VARCHAR(50),
                cod_barras VARCHAR(100),
                localiza VARCHAR(120),
                local_extra VARCHAR(120),
                classe VARCHAR(50),
                funcionario VARCHAR(120),
                horario DATETIME,
                status VARCHAR(30),
                quanti DECIMAL(10,2) DEFAULT 1.0,
                data_importacao DATETIME,
                importado BOOLEAN DEFAULT FALSE,
                guardado BOOLEAN DEFAULT FALSE,
                usuario_guarda VARCHAR(100),
                data_guarda DATETIME,
                data_hora_guarda_brasil DATETIME,
                hora_guarda TIME,
                INDEX idx_nronff_serie_clifor_codigo (nronff, serie, clifor, codigo),
                INDEX idx_cod_barras (cod_barras),
                INDEX idx_cod_fornecedor (cod_fornecedor),
                INDEX idx_status (status),
                INDEX idx_horario (horario),
                INDEX idx_funcionario (funcionario),
                INDEX idx_localiza (localiza),
                INDEX idx_importado (importado),
                INDEX idx_guardado (guardado),
                INDEX idx_data_importacao (data_importacao),
                INDEX idx_data_guarda (data_guarda),
                UNIQUE KEY unique_registro (nronff, serie, clifor, codigo)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS guarda_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                planil VARCHAR(20),
                nronff VARCHAR(20),
                serie VARCHAR(10),
                clifor VARCHAR(20),
                codigo VARCHAR(60),
                marca VARCHAR(150),
                descr1 VARCHAR(255),
                cod_fornecedor VARCHAR(50),
                cod_barras VARCHAR(100),
                tipo_erro VARCHAR(50) NOT NULL,
                mensagem_erro VARCHAR(500) NOT NULL,
                local_informado VARCHAR(120),
                local_extra VARCHAR(120),
                classe VARCHAR(50),
                funcionario VARCHAR(120),
                horario DATETIME NOT NULL,
                INDEX idx_tipo_erro (tipo_erro),
                INDEX idx_horario (horario),
                INDEX idx_funcionario (funcionario),
                INDEX idx_codigo (codigo),
                INDEX idx_cod_barras (cod_barras)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS funcionarios_guarda (
                id INT AUTO_INCREMENT PRIMARY KEY,
                codigo VARCHAR(20) UNIQUE NOT NULL,
                nome VARCHAR(100) NOT NULL,
                ativo BOOLEAN DEFAULT TRUE,
                data_cadastro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_codigo (codigo),
                INDEX idx_nome (nome),
                INDEX idx_ativo (ativo)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS guarda_avulsa_log (
                id INT AUTO_INCREMENT PRIMARY KEY,
                codigo_barras VARCHAR(100),
                descricao VARCHAR(255),
                quantidade DECIMAL(10,2),
                tipo_guarda VARCHAR(20),
                local_informado VARCHAR(100),
                local_sistema VARCHAR(100),
                conferido BOOLEAN,
                funcionario VARCHAR(100),
                observacoes TEXT,
                data_guarda DATETIME
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS guarda_avulsa_erro (
                id INT AUTO_INCREMENT PRIMARY KEY,
                timestamp DATETIME,
                tipo VARCHAR(50),
                mensagem TEXT,
                detalhes TEXT,
                funcionario VARCHAR(100)
            )
        """)
        
        
        cursor.execute("""
         CREATE TABLE IF NOT EXISTS xml_processed_files (
        id INT AUTO_INCREMENT PRIMARY KEY,
        filename VARCHAR(255) NOT NULL,
        filepath VARCHAR(500) NOT NULL,
        file_modified DATETIME NOT NULL,
        chave_acesso VARCHAR(44),
        status VARCHAR(20) DEFAULT 'PENDING',
        processed_at DATETIME NOT NULL,
        error_message TEXT,
        UNIQUE KEY unique_file (filename, filepath)
          )
         """)

        cursor.execute("""
         CREATE TABLE IF NOT EXISTS nfe_item_movimentacao_log (
        id INT AUTO_INCREMENT PRIMARY KEY,
        nfe_item_id INT NOT NULL,
        nota_id VARCHAR(50) NOT NULL,
        usuario VARCHAR(100) NOT NULL,
        data_hora DATETIME NOT NULL,
        acao VARCHAR(50) NOT NULL,
        local_anterior VARCHAR(120),
        local_novo VARCHAR(120),
        status_anterior VARCHAR(50),
        status_novo VARCHAR(50),
        cod_produto VARCHAR(60),
        cod_barras VARCHAR(100),
        quantidade DECIMAL(10,3),
        lote VARCHAR(50),
        quantidade_lote DECIMAL(10,3),
        caixa VARCHAR(20),
        quantidade_bipes INT DEFAULT 0,
        observacoes TEXT,
        INDEX idx_nfe_item_id (nfe_item_id),
        INDEX idx_nota_id (nota_id),
        INDEX idx_usuario (usuario),
        INDEX idx_data_hora (data_hora),
        INDEX idx_acao (acao),
        FOREIGN KEY (nfe_item_id) REFERENCES nfe_item(id) ON DELETE CASCADE
          )
         """)
        
        
        cursor.execute("""
         CREATE TABLE IF NOT EXISTS relatorio_similares (
            id INT AUTO_INCREMENT PRIMARY KEY,
            solicitacao_id INT NULL,
            vendedor VARCHAR(100),
            cliente VARCHAR(100),
            nronff VARCHAR(50) NULL,
            serie VARCHAR(20) NULL,
            fornecedor VARCHAR(150) NULL,
            quantidade_solicitada DECIMAL(10,3) NULL,
            produto_original_cod VARCHAR(50),
            produto_original_descr VARCHAR(255),
            produto_original_marca VARCHAR(150) NULL,
            produto_original_estoque VARCHAR(50) NULL,
            produto_similar_cod VARCHAR(50),
            produto_similar_descr VARCHAR(255),
            produto_similar_marca VARCHAR(150) NULL,
            produto_similar_estoque VARCHAR(50) NULL,
            observacao TEXT NULL,
            data_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
         )
        """)
        # Migração automática de colunas para bancos existentes
        colunas_relatorio = [
            ("produto_original_marca", "VARCHAR(150) NULL"),
            ("produto_original_estoque", "VARCHAR(50) NULL"),
            ("produto_similar_marca", "VARCHAR(150) NULL"),
            ("produto_similar_estoque", "VARCHAR(50) NULL"),
            ("observacao", "TEXT NULL"),
            ("nronff", "VARCHAR(50) NULL"),
            ("serie", "VARCHAR(20) NULL"),
            ("fornecedor", "VARCHAR(150) NULL"),
            ("quantidade_solicitada", "DECIMAL(10,3) NULL")
        ]
        for col_name, col_type in colunas_relatorio:
            try:
                cursor.execute(f"ALTER TABLE relatorio_similares ADD COLUMN {col_name} {col_type}")
            except Exception:
                pass



        cursor.execute("""
            CREATE TABLE IF NOT EXISTS operador_status_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                timestamp DATETIME NOT NULL,
                operator_codigo VARCHAR(20) NOT NULL,
                operator_nome VARCHAR(100) NOT NULL,
                reason VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_operator_codigo (operator_codigo),
                INDEX idx_timestamp (timestamp)
            )
        """)


        
        cursor.execute("""
         CREATE TABLE IF NOT EXISTS solicitacoes_encomenda (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nronff VARCHAR(20) NULL,
            serie VARCHAR(10) NULL,
            cliente VARCHAR(20) NULL,
            item_codire VARCHAR(100) NULL,
            item_descricao VARCHAR(255) NULL,
            quantidade_original DECIMAL(10,3) NULL,
            quantidade_solicitada DECIMAL(10,3) NOT NULL,
            fornecedor VARCHAR(100) NOT NULL,
            observacao TEXT NULL,
            criado_por VARCHAR(100) NULL,
            cod_fabricante VARCHAR(50) NULL,
            fornecedor_codigo VARCHAR(50) NULL,
            modo_entrega INT NULL,
            descri VARCHAR(255) NULL,
            marca VARCHAR(150) NULL,
            status VARCHAR(20) DEFAULT 'ABERTO',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
         )
        """)


        cursor.execute("""
            CREATE TABLE IF NOT EXISTS controle_separacao (
                pedido VARCHAR(20) NOT NULL,
                serie VARCHAR(10) NOT NULL,
                status_separacao_conferencia INT NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (pedido, serie)
            )
        """)
    
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS separacao_tentativas_erradas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                pedido VARCHAR(20) NOT NULL,
                serie VARCHAR(10) NOT NULL,
                separador_codigo VARCHAR(50) NOT NULL,
                separador_nome VARCHAR(100),
                codigo_barras VARCHAR(100) NOT NULL,
                erro VARCHAR(255) NOT NULL,
                data_hora TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_pedido_serie (pedido, serie),
                INDEX idx_separador (separador_codigo),
                INDEX idx_data_hora (data_hora)
            )
        """)
        
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS separacao_itens_nao_encontrados (
                id INT AUTO_INCREMENT PRIMARY KEY,
                pedido VARCHAR(20) NOT NULL,
                serie VARCHAR(10) NOT NULL,
                separador_codigo VARCHAR(50) NOT NULL,
                separador_nome VARCHAR(100),
                codigo_item VARCHAR(60) NOT NULL,
                descricao_item VARCHAR(255),
                quantidade_solicitada DECIMAL(10,2) NOT NULL,
                quantidade_atendida DECIMAL(10,2) NOT NULL,
                motivo VARCHAR(255) NOT NULL,
                data_hora TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_pedido_serie (pedido, serie),
                INDEX idx_separador (separador_codigo),
                INDEX idx_data_hora (data_hora)
            )
        """)
        
        conn.commit()
        logger.info(" Tabelas verificadas/criadas")
    except Exception as e:
        logger.error(f" Erro ao criar tabelas: {e}")
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

CACHE_PRODUTOS = {}

def normalizar_texto(texto):
    if not texto:
        return ""
    texto = texto.upper()
    texto = re.sub(r'[^A-Z0-9 ]', ' ', texto)
    texto = re.sub(r'\s+', ' ', texto)
    return texto.strip()

def extrair_codigo_descricao(xprod):
    if not xprod:
        return None
    match = re.match(r'^([A-Z0-9]+)', xprod.strip().upper())
    if match:
        return match.group(1)
    return None

def similaridade(a, b):
    return SequenceMatcher(None, a, b).ratio()

def buscar_pg_cache(pg_cursor, chave_cache, query, valor):
    if chave_cache in CACHE_PRODUTOS:
        return CACHE_PRODUTOS[chave_cache]
    pg_cursor.execute(query, (valor,))
    rows = pg_cursor.fetchall()
    CACHE_PRODUTOS[chave_cache] = rows
    return rows

def registrar_log(mysql_cursor, mysql_conn, tipo, mensagem, nfe, codigo=None, marca=None, descr1=None,
                  cod_fornecedor=None, cod_barras=None, loc=None, funcionario="desconhecido"):
    horario = format_brasil_datetime()
    mysql_cursor.execute("""
        INSERT INTO guarda_logs (
            planil, nronff, serie, clifor,
            codigo, marca, descr1, cod_fornecedor, cod_barras,
            tipo_erro, mensagem_erro,
            local_informado, local_extra, classe,
            funcionario, horario
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (
        nfe.get("planil"), nfe.get("nronff"), nfe.get("serie"), nfe.get("clifor"),
        codigo, marca, descr1, cod_fornecedor, cod_barras,
        tipo, mensagem,
        loc[0] if loc else None,
        loc[1] if loc else None,
        loc[2] if loc else None,
        funcionario, horario
    ))
    mysql_conn.commit()

def log_erro_avulsa(tipo, mensagem, detalhes=None, funcionario="sistema"):
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO guarda_avulsa_erro 
            (timestamp, tipo, mensagem, detalhes, funcionario)
            VALUES (NOW(), %s, %s, %s, %s)
        """, (tipo, mensagem, detalhes, funcionario))
        conn.commit()
    except Exception as e:
        logger.error(f"Erro ao salvar log: {e}")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# ======================================
# ROTAS DE AUTENTICAÇÃO (não cacheadas)
# ======================================
@app.route("/api/funcionario/login", methods=["POST"])

def funcionario_login():

    data = request.json

    codigo_funcionario = (

        data.get("codigo")

        or data.get("funcionario")

    )

    if not codigo_funcionario:

        return jsonify({

            "erro": "Código do funcionário não informado"

        }), 400

    limpar_sessoes_antigas()

    funcionario = obter_funcionario(
        codigo_funcionario
    )

    if not funcionario:
        return jsonify({
            "erro": "Funcionário não encontrado ou inativo"
        }), 401

    token = secrets.token_hex(16)
    print("\n========== LOGIN ==========")
    print("Funcionário:", funcionario["nome"])
    print("ID:", funcionario["id"])
    print("Token gerado:", token)
    print("\nSESSÕES ANTES:")

    for t, sessao in SESSOES.items():
        print(
            t,
            "=>",
            sessao.get("id"),
            sessao.get("nome"),
            sessao.get("data_login")
        )

    SESSOES[token] = {
    "id": funcionario["id"],
    "codigo": funcionario["codigo"],
    "nome": funcionario["nome"],
    "data_login": get_brasil_time().isoformat(),
    "ip": request.remote_addr,
    "tipo": "funcionario",

    # Permissões existentes
    "pode_autorizar_conferencia": bool(
        funcionario.get("pode_autorizar_conferencia", 0)
    ),

    "pode_corrigir_nfe": bool(
        funcionario.get("pode_corrigir_nfe", 0)
    ),

    "pode_finalizar_nfe": bool(
        funcionario.get("pode_finalizar_nfe", 0)
    ),

    "pode_acessar_alertas": bool(
        funcionario.get("pode_acessar_alertas", 0)
    ),

    "pode_acessar_cadastrar_funcionario": bool(
        funcionario.get("pode_acessar_cadastrar_funcionario", 0)
    ),

    "pode_acessar_painel_games": bool(
        funcionario.get("pode_acessar_painel_games", 0)
    ),

    "pode_acessar_painel_gerencial": bool(
        funcionario.get("pode_acessar_painel_gerencial", 0)
    ),

    "pode_acessar_reimprimir_senhas": bool(
        funcionario.get("pode_acessar_reimprimir_senhas", 0)
    ),

    "pode_acessar_tarefas": bool(
        funcionario.get("pode_acessar_tarefas", 0)
    )
    }

    verificar_tarefas_atrasadas_no_login(
        funcionario["id"]
    )

    print("\nSESSÕES DEPOIS:")

    for t, sessao in SESSOES.items():
        print(
            t,
            "=>",
            sessao.get("id"),
            sessao.get("nome"),
            sessao.get("data_login")
        )

    print("===========================\n")

    print("\n========== LOGIN ==========")
    print("TOKEN GERADO:", token)
    print("SESSÕES ATUAIS:", list(SESSOES.keys()))
    print("TOTAL:", len(SESSOES))
    print("===========================\n")

    return jsonify({
    "status": "OK",
    "id": funcionario["id"],
    "codigo": funcionario["codigo"],
    "nome": funcionario["nome"],
    "token": token,
    "tipo": "funcionario",

    "pode_autorizar_conferencia": bool(
        funcionario.get("pode_autorizar_conferencia", 0)
    ),

    "pode_corrigir_nfe": bool(
        funcionario.get("pode_corrigir_nfe", 0)
    ),

    "pode_finalizar_nfe": bool(
        funcionario.get("pode_finalizar_nfe", 0)
    ),

    "pode_acessar_alertas": bool(
        funcionario.get("pode_acessar_alertas", 0)
    ),

    "pode_acessar_cadastrar_funcionario": bool(
        funcionario.get("pode_acessar_cadastrar_funcionario", 0)
    ),

    "pode_acessar_painel_games": bool(
        funcionario.get("pode_acessar_painel_games", 0)
    ),

    "pode_acessar_painel_gerencial": bool(
        funcionario.get("pode_acessar_painel_gerencial", 0)
    ),

    "pode_acessar_reimprimir_senhas": bool(
        funcionario.get("pode_acessar_reimprimir_senhas", 0)
    ),

    "pode_acessar_tarefas": bool(
        funcionario.get("pode_acessar_tarefas", 0)
    )
    })

@app.route("/api/funcionario/logout", methods=["POST"])
def funcionario_logout():
    token = request.headers.get("X-Auth-Token")
    if token and token in SESSOES:
        del SESSOES[token]
    return jsonify({"status": "OK", "mensagem": "Logout realizado"})


@app.route("/api/funcionario/sessao", methods=["GET"])
def verificar_sessao():
    sessao = obter_funcionario_do_token()

    if not sessao:
        return jsonify({
            "ativo": False,
            "mensagem": "Sessão não encontrada"
        }), 401

    return jsonify({
        "ativo": True,
        "id": sessao.get("id"),
        "codigo": sessao.get("codigo"),
        "nome": sessao.get("nome"),
        "tipo": sessao.get("tipo", "funcionario"),
        "data_login": sessao.get("data_login"),

        "permissoes": {
            "pode_autorizar_conferencia": bool(
                sessao.get("pode_autorizar_conferencia", False)
            ),
            "pode_corrigir_nfe": bool(
                sessao.get("pode_corrigir_nfe", False)
            ),
            "pode_finalizar_nfe": bool(
                sessao.get("pode_finalizar_nfe", False)
            ),
            "pode_acessar_alertas": bool(
                sessao.get("pode_acessar_alertas", False)
            ),
            "pode_acessar_cadastrar_funcionario": bool(
                sessao.get("pode_acessar_cadastrar_funcionario", False)
            ),
            "pode_acessar_painel_games": bool(
                sessao.get("pode_acessar_painel_games", False)
            ),
            "pode_acessar_painel_gerencial": bool(
                sessao.get("pode_acessar_painel_gerencial", False)
            ),
            "pode_acessar_reimprimir_senhas": bool(
                sessao.get("pode_acessar_reimprimir_senhas", False)
            ),
            "pode_acessar_tarefas": bool(
                sessao.get("pode_acessar_tarefas", False)
            )
        }
    })


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.json
    usuario = data.get("usuario")
    senha = data.get("senha")
    if not usuario or not senha:
        return jsonify({"erro": "Usuário e senha são obrigatórios"}), 400
    if usuario in ADMIN_USERS and ADMIN_USERS[usuario] == senha:
        limpar_sessoes_antigas()
        token = secrets.token_hex(16)
        SESSOES[token] = {
            "codigo": usuario,
            "nome": usuario,
            "data_login": format_brasil_datetime(),
            "ip": request.remote_addr,
            "tipo": "admin"
        }
        return jsonify({
            "status": "OK",
            "codigo": usuario,
            "nome": usuario,
            "token": token,
            "tipo": "admin"
        })
    return jsonify({"erro": "Usuário ou senha inválidos"}), 401

def obter_funcionario(codigo_funcionario):
    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                codigo,
                nome,
                ativo,
                pin_hash,

                pode_autorizar_conferencia,
                pode_corrigir_nfe,
                pode_finalizar_nfe,
                pode_acessar_alertas,
                pode_acessar_cadastrar_funcionario,
                pode_acessar_painel_games,
                pode_acessar_painel_gerencial,
                pode_acessar_reimprimir_senhas,
                pode_acessar_tarefas

            FROM funcionarios_guarda

            WHERE codigo = %s
              AND ativo = 1

            LIMIT 1
        """, (
            codigo_funcionario.upper(),
        ))

        return cursor.fetchone()

    except Exception as e:
        logger.error(f"Erro ao buscar funcionário: {e}")
        return None

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()

# ======================================
# ROTAS COM CACHE E TIMEOUT
# ======================================

def parse_nfe_xml(xml_content):
    ns = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}
    root = ET.fromstring(xml_content)
    infNFe = root.find('.//nfe:infNFe', ns)

    ide = infNFe.find('nfe:ide', ns)
    emit = infNFe.find('nfe:emit', ns)
    dest = infNFe.find('nfe:dest', ns)
    total = infNFe.find('nfe:total/nfe:ICMSTot', ns)

    nfe = {
        "chave_acesso": infNFe.attrib.get('Id', '').replace('NFe', ''),
        "versao": infNFe.attrib.get('versao'),
        "numero": ide.findtext('nfe:nNF', default=None, namespaces=ns),
        "serie": ide.findtext('nfe:serie', default=None, namespaces=ns),
        "modelo": ide.findtext('nfe:mod', default=None, namespaces=ns),
        "natureza_operacao": ide.findtext('nfe:natOp', default=None, namespaces=ns),
        "data_emissao": ide.findtext('nfe:dhEmi', default=None, namespaces=ns),
        "data_saida_entrada": ide.findtext('nfe:dhSaiEnt', default=None, namespaces=ns),
        "tipo_operacao": ide.findtext('nfe:tpNF', default=None, namespaces=ns),
        "finalidade": ide.findtext('nfe:finNFe', default=None, namespaces=ns),
        "consumidor_final": ide.findtext('nfe:indFinal', default=None, namespaces=ns),
        "presenca_comprador": ide.findtext('nfe:indPres', default=None, namespaces=ns),
        "cnpj_emitente": emit.findtext('nfe:CNPJ', default=None, namespaces=ns),
        "razao_social_emitente": emit.findtext('nfe:xNome', default=None, namespaces=ns),
        "cnpj_destinatario": dest.findtext('nfe:CNPJ', default=None, namespaces=ns) if dest is not None else None,
        "razao_social_destinatario": dest.findtext('nfe:xNome', default=None, namespaces=ns) if dest is not None else None,
        "valor_total_nf": total.findtext('nfe:vNF', default=None, namespaces=ns) if total is not None else None,
        "valor_total_produtos": total.findtext('nfe:vProd', default=None, namespaces=ns) if total is not None else None,
        "valor_icms": total.findtext('nfe:vICMS', default=None, namespaces=ns) if total is not None else None,
        "valor_tributos": total.findtext('nfe:vTotTrib', default=None, namespaces=ns) if total is not None else None,
    }

    itens = []
    for det in infNFe.findall('nfe:det', ns):
        prod = det.find('nfe:prod', ns)
        itens.append({
            "n_item": det.attrib.get('nItem'),
            "cod_produto": prod.findtext('nfe:cProd', default=None, namespaces=ns),
            "descricao": prod.findtext('nfe:xProd', default=None, namespaces=ns),
            "ncm": prod.findtext('nfe:NCM', default=None, namespaces=ns),
            "cfop": prod.findtext('nfe:CFOP', default=None, namespaces=ns),
            "unidade_comercial": prod.findtext('nfe:uCom', default=None, namespaces=ns),
            "quantidade_comercial": prod.findtext('nfe:qCom', default=None, namespaces=ns),
            "valor_unitario_comercial": prod.findtext('nfe:vUnCom', default=None, namespaces=ns),
            "valor_total_item": prod.findtext('nfe:vProd', default=None, namespaces=ns),
            "unidade_tributavel": prod.findtext('nfe:uTrib', default=None, namespaces=ns),
            "quantidade_tributavel": prod.findtext('nfe:qTrib', default=None, namespaces=ns),
            "valor_unitario_tributavel": prod.findtext('nfe:vUnTrib', default=None, namespaces=ns),
            "cEAN": prod.findtext('nfe:cEAN', default=None, namespaces=ns),
            "cProd": prod.findtext('nfe:cProd', default=None, namespaces=ns),
            "xProd": prod.findtext('nfe:xProd', default=None, namespaces=ns),
            "ind_total": prod.findtext('nfe:indTot', default=None, namespaces=ns),
            "pedido_cliente": prod.findtext('nfe:xPed', default=None, namespaces=ns),
            "item_pedido": prod.findtext('nfe:nItemPed', default=None, namespaces=ns),
            "codire": None
        })

    return {
        "nfe": nfe,
        "itens": itens,
        "xml_completo": xml_content
    }







# ======================================
# SCANNER AUTOMÁTICO DE XML (Qive)
# ======================================


agora = datetime.now()

PASTAS_QIVE = []

for dias_atras in range(5): 
    data = agora - timedelta(days=dias_atras)

    pasta = rf"\\192.168.1.125\Users\Marinho\Desktop\Qive - Notas\03978085000175\Nfe\Recebido\{data.year}\{data.month:02d}\{data.day:02d}" 

    PASTAS_QIVE.append(pasta)

print(PASTAS_QIVE)

SCANNER_LOCK = threading.Lock()
scanner_running = False




def ensure_xml_processed_table():
    """Garante que a tabela de controle exista (já foi criada no create_tables_if_not_exists, mas é seguro chamar)"""
    conn = get_mysql_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS xml_processed_files (
                id INT AUTO_INCREMENT PRIMARY KEY,
                filename VARCHAR(255) NOT NULL,
                filepath VARCHAR(500) NOT NULL,
                file_modified DATETIME NOT NULL,
                chave_acesso VARCHAR(44),
                status VARCHAR(20) DEFAULT 'PENDING',
                processed_at DATETIME NOT NULL,
                error_message TEXT,
                UNIQUE KEY unique_file (filename, filepath)
            )
        """)
        conn.commit()
    except Exception as e:
        logger.error(f"Erro ao criar tabela xml_processed_files: {e}")
    finally:
        cursor.close()
        conn.close()

def processar_xml_conteudo(xml_content, filename, observacao=None):
    """
    Processa um XML (string), insere no MySQL.
    Retorna (sucesso: bool, mensagem: str, chave_acesso: str or None)
    """
    try:
        parsed = parse_nfe_xml(xml_content)
        nfe_data = parsed['nfe']
        itens = parsed['itens']

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        try:
            # Verifica duplicidade pela chave
            mysql_cursor.execute("SELECT id FROM nfe WHERE chave_acesso = %s", (nfe_data['chave_acesso'],))
            if mysql_cursor.fetchone():
                return False, f"NF-e já cadastrada: {nfe_data['chave_acesso']}", nfe_data['chave_acesso']

            # Data de emissão
            data_emissao = None
            if nfe_data.get('data_emissao'):
                try:
                    data_emissao = datetime.fromisoformat(nfe_data['data_emissao'].replace('Z', '+00:00'))
                except:
                    pass
            data_saida = None
            if nfe_data.get('data_saida_entrada'):
                try:
                    data_saida = datetime.fromisoformat(nfe_data['data_saida_entrada'].replace('Z', '+00:00'))
                except:
                    pass

            mysql_cursor.execute("""
                INSERT INTO nfe (
                    chave_acesso, versao, data_emissao, data_saida_entrada, natureza_operacao,
                    serie, numero, modelo, tipo_operacao, finalidade,
                    consumidor_final, presenca_comprador,
                    cnpj_emitente, razao_social_emitente,
                    cnpj_destinatario, razao_social_destinatario,
                    valor_total_nf, valor_total_produtos, valor_icms, valor_tributos,
                    xml_completo, observacao
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                nfe_data['chave_acesso'], nfe_data.get('versao'), data_emissao, data_saida,
                nfe_data.get('natureza_operacao'), nfe_data.get('serie'), nfe_data.get('numero'),
                nfe_data.get('modelo'), nfe_data.get('tipo_operacao'), nfe_data.get('finalidade'),
                nfe_data.get('consumidor_final'), nfe_data.get('presenca_comprador'),
                nfe_data.get('cnpj_emitente'), nfe_data.get('razao_social_emitente'),
                nfe_data.get('cnpj_destinatario'), nfe_data.get('razao_social_destinatario'),
                nfe_data.get('valor_total_nf'), nfe_data.get('valor_total_produtos'),
                nfe_data.get('valor_icms'), nfe_data.get('valor_tributos'),
                parsed['xml_completo'], observacao
            ))
            nfe_id = mysql_cursor.lastrowid

            for item in itens:
                mysql_cursor.execute("""
                    INSERT INTO nfe_item (
                        nfe_id, n_item, cod_produto, descricao, ncm, cfop,
                        unidade_comercial, quantidade_comercial, valor_unitario_comercial, cean,
                        valor_total_item, unidade_tributavel, quantidade_tributavel,
                        valor_unitario_tributavel, ind_total, pedido_cliente, item_pedido,
                        cprod, xProd, codire
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    nfe_id, item.get('n_item'), item.get('cod_produto'), item.get('descricao'),
                    item.get('ncm'), item.get('cfop'), item.get('unidade_comercial'),
                    item.get('quantidade_comercial'), item.get('valor_unitario_comercial'),
                    item.get('cEAN'), item.get('valor_total_item'), item.get('unidade_tributavel'),
                    item.get('quantidade_tributavel'), item.get('valor_unitario_tributavel'),
                    item.get('ind_total'), item.get('pedido_cliente'), item.get('item_pedido'),
                    item.get('cProd'), item.get('xProd'), item.get('codire')
                ))

                nfe_item_id = mysql_cursor.lastrowid
                quantidade = int(float(item.get('quantidade_comercial') or 0))
                for _ in range(quantidade):
                    while True:
                        uid = gerar_id_unico()
                        mysql_cursor.execute("SELECT 1 FROM nfe_item_unidade WHERE id_unico = %s", (uid,))
                        if not mysql_cursor.fetchone():
                            break
                    mysql_cursor.execute("""
                    INSERT INTO nfe_item_unidade (
                        nfe_item_id,
                        id_unico,
                        status
                    )
                    VALUES (%s, %s, 'PENDENTE')
                    """, (nfe_item_id, uid))

            mysql_conn.commit()
            invalidar_cache_prefix("/api/notas")
            invalidar_cache_prefix("/api/dashboard")
            return True, f"NF-e {nfe_data['chave_acesso']} importada", nfe_data['chave_acesso']

        except Exception as e:
            mysql_conn.rollback()
            raise e
        finally:
            mysql_cursor.close()
            mysql_conn.close()

    except Exception as e:
        logger.error(f"Erro ao processar XML {filename}: {e}", exc_info=True)
        return False, str(e), None

def scan_and_upload_xmls():
    """Varre as pastas Qive e envia XMLs não processados."""
    global scanner_running

    if not SCANNER_LOCK.acquire(blocking=False):
        logger.info("Scanner já está em execução, ignorando nova chamada.")
        return

    try:
        scanner_running = True
        logger.info("Iniciando varredura de XMLs na pasta Qive...")

        novos = 0
        erros = 0

        for pasta_qive in PASTAS_QIVE:

            if not os.path.exists(pasta_qive):
                logger.warning(f"Pasta não acessível: {pasta_qive}")
                continue

            arquivos = [
                f for f in os.listdir(pasta_qive)
                if f.lower().endswith('.xml')
            ]

            logger.info(
                f"Encontrados {len(arquivos)} arquivos XML em {pasta_qive}"
            )

            for filename in arquivos:

                filepath = os.path.join(pasta_qive, filename)

                try:
                    mod_time = datetime.fromtimestamp(
                        os.path.getmtime(filepath)
                    )
                except Exception as e:
                    logger.warning(
                        f"Não foi possível obter modificação de {filepath}: {e}"
                    )
                    continue

                # Verificar se já foi processado
                conn = get_mysql_connection()
                cursor = conn.cursor(dictionary=True)

                try:
                    cursor.execute("""
                        SELECT id, file_modified, status
                        FROM xml_processed_files
                        WHERE filename = %s
                        AND filepath = %s
                    """, (filename, filepath))

                    registro = cursor.fetchone()

                finally:
                    cursor.close()
                    conn.close()

                # Se já processado com sucesso e não mudou
                if registro:
                    if (
                        registro['status'] == 'SUCCESS'
                        and registro['file_modified'] == mod_time
                    ):
                        continue

                    logger.info(
                        f"Reprocessando arquivo: {filename}"
                    )

                # Ler XML
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        xml_content = f.read()

                except Exception as e:
                    logger.error(
                        f"Erro ao ler arquivo {filepath}: {e}"
                    )
                    erros += 1
                    continue

                # Processar XML
                success, msg, chave = processar_xml_conteudo(
                    xml_content,
                    filename,
                )

                status = 'SUCCESS' if success else 'ERROR'

                if success:
                    novos += 1
                else:
                    erros += 1

                # Registrar processamento
                conn = get_mysql_connection()
                cursor = conn.cursor()

                try:
                    cursor.execute("""
                        INSERT INTO xml_processed_files (
                            filename,
                            filepath,
                            file_modified,
                            chave_acesso,
                            status,
                            processed_at,
                            error_message
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, NOW(), %s
                        )
                        ON DUPLICATE KEY UPDATE
                            file_modified = VALUES(file_modified),
                            chave_acesso = VALUES(chave_acesso),
                            status = VALUES(status),
                            processed_at = NOW(),
                            error_message = VALUES(error_message)
                    """, (
                        filename,
                        filepath,
                        mod_time,
                        chave,
                        status,
                        msg if not success else None
                    ))

                    conn.commit()

                except Exception as e:
                    logger.error(
                        f"Erro ao registrar processamento de {filename}: {e}"
                    )

                finally:
                    cursor.close()
                    conn.close()

        logger.info(
            f"Scan concluído: {novos} novos XMLs importados, "
            f"{erros} erros."
        )

    except Exception as e:
        logger.error(
            f"Erro no scanner: {e}",
            exc_info=True
        )

    finally:
        scanner_running = False
        SCANNER_LOCK.release()

def start_xml_scanner():
    """Inicia thread que executa o scanner a cada 60 segundos."""
    def scanner_loop():
        while True:
            scan_and_upload_xmls()
            time.sleep(60)
    thread = threading.Thread(target=scanner_loop, daemon=True)
    thread.start()
    logger.info("Scanner automático de XMLs iniciado (intervalo de 60s)")

@app.route('/api/scan_xmls', methods=['POST'])
def manual_scan_xmls():
    """Rota para acionar a varredura manualmente."""
    if scanner_running:
        return jsonify({"status": "scanner already running", "message": "Aguarde a conclusão da varredura atual"}), 409
    def run_scan():
        scan_and_upload_xmls()
    threading.Thread(target=run_scan, daemon=True).start()
    return jsonify({"status": "scan started", "message": "A varredura foi iniciada em segundo plano"}), 202
















@app.route('/api/nfe/upload', methods=['POST', 'OPTIONS'])
def upload_nfe():
    if request.method == 'OPTIONS':
        return '', 200

    request_id = str(uuid.uuid4())[:8]
    try:
        logger.info(f"[{request_id}] Início upload NF-e")

        if 'file' not in request.files:
            return jsonify({'erro': 'Nenhum arquivo enviado'}), 400
        file = request.files['file']
        if file.filename == '':
            return jsonify({'erro': 'Nome de arquivo vazio'}), 400

        observacao = request.form.get('observacao')

        try:
            xml_content = file.read().decode('utf-8')
            parsed = parse_nfe_xml(xml_content)
        except Exception as e:
            logger.error(f"[{request_id}] Erro parse XML: {e}")
            return jsonify({'erro': f'Erro ao processar XML: {str(e)}'}), 400

        nfe_data = parsed['nfe']
        itens = parsed['itens']

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        try:
            mysql_cursor.execute("SELECT id FROM nfe WHERE chave_acesso = %s", (nfe_data['chave_acesso'],))
            if mysql_cursor.fetchone():
                return jsonify({'erro': 'NF-e já cadastrada', 'chave': nfe_data['chave_acesso']}), 409

            data_emissao = None
            if nfe_data.get('data_emissao'):
                try:
                    data_emissao = datetime.fromisoformat(nfe_data['data_emissao'].replace('Z', '+00:00'))
                except:
                    pass
            data_saida = None
            if nfe_data.get('data_saida_entrada'):
                try:
                    data_saida = datetime.fromisoformat(nfe_data['data_saida_entrada'].replace('Z', '+00:00'))
                except:
                    pass

            mysql_cursor.execute("""
                INSERT INTO nfe (
                    chave_acesso, versao, data_emissao, data_saida_entrada, natureza_operacao,
                    serie, numero, modelo, tipo_operacao, finalidade,
                    consumidor_final, presenca_comprador,
                    cnpj_emitente, razao_social_emitente,
                    cnpj_destinatario, razao_social_destinatario,
                    valor_total_nf, valor_total_produtos, valor_icms, valor_tributos,
                    xml_completo, observacao
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                nfe_data['chave_acesso'], nfe_data.get('versao'), data_emissao, data_saida,
                nfe_data.get('natureza_operacao'), nfe_data.get('serie'), nfe_data.get('numero'),
                nfe_data.get('modelo'), nfe_data.get('tipo_operacao'), nfe_data.get('finalidade'),
                nfe_data.get('consumidor_final'), nfe_data.get('presenca_comprador'),
                nfe_data.get('cnpj_emitente'), nfe_data.get('razao_social_emitente'),
                nfe_data.get('cnpj_destinatario'), nfe_data.get('razao_social_destinatario'),
                nfe_data.get('valor_total_nf'), nfe_data.get('valor_total_produtos'),
                nfe_data.get('valor_icms'), nfe_data.get('valor_tributos'),
                parsed['xml_completo'], observacao
            ))
            nfe_id = mysql_cursor.lastrowid

            for item in itens:
                mysql_cursor.execute("""
                    INSERT INTO nfe_item (
                        nfe_id, n_item, cod_produto, descricao, ncm, cfop,
                        unidade_comercial, quantidade_comercial, valor_unitario_comercial, cean,
                        valor_total_item, unidade_tributavel, quantidade_tributavel,
                        valor_unitario_tributavel, ind_total, pedido_cliente, item_pedido,
                        cprod, xProd, codire
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    nfe_id, item.get('n_item'), item.get('cod_produto'), item.get('descricao'),
                    item.get('ncm'), item.get('cfop'), item.get('unidade_comercial'),
                    item.get('quantidade_comercial'), item.get('valor_unitario_comercial'),
                    item.get('cEAN'), item.get('valor_total_item'), item.get('unidade_tributavel'),
                    item.get('quantidade_tributavel'), item.get('valor_unitario_tributavel'),
                    item.get('ind_total'), item.get('pedido_cliente'), item.get('item_pedido'),
                    item.get('cProd'), item.get('xProd'), item.get('codire')
                ))

                nfe_item_id = mysql_cursor.lastrowid
                quantidade = int(float(item.get('quantidade_comercial') or 0))

                for _ in range(quantidade):
                    while True:
                        uid = gerar_id_unico()
                        mysql_cursor.execute("SELECT 1 FROM nfe_item_unidade WHERE id_unico = %s", (uid,))
                        if not mysql_cursor.fetchone():
                            break
                    mysql_cursor.execute("""
                        INSERT INTO nfe_item_unidade (
                        nfe_item_id,
                        id_unico,
                        status
                        )
                        VALUES (%s, %s, 'PENDENTE')
                        """, (nfe_item_id, uid))

            mysql_conn.commit()
            invalidar_cache_prefix("/api/notas")
            invalidar_cache_prefix("/api/dashboard")

            logger.info(f"[{request_id}] NF-e {nfe_data['chave_acesso']} importada com sucesso")
            return jsonify({
                'status': 'success',
                'mensagem': 'NF-e importada com sucesso',
                'id': nfe_id,
                'chave_acesso': nfe_data['chave_acesso']
            }), 201

        except Exception as e:
            mysql_conn.rollback()
            logger.error(f"[{request_id}] ERRO BANCO: {e}", exc_info=True)
            return jsonify({'erro': f'Erro ao salvar: {str(e)}'}), 500
        finally:
            mysql_cursor.close()
            mysql_conn.close()

    except Exception as e:
        logger.critical(f"[{request_id}] ERRO CRÍTICO: {e}", exc_info=True)
        return jsonify({'erro': 'Erro interno inesperado'}), 500

@app.route('/api/nfe/unidade/imprimir/<id_unico>', methods=['GET'])
def imprimir_etiqueta_universal(id_unico):
    nome_funcionario = "SISTEMA"

    def safe(val, size=30):
        return str(val or '')[:size]

    preview = request.args.get('preview', 'false').lower() == 'true'
    # somente_dados=true: devolve os dados da etiqueta e NÃO imprime no servidor.
    # A impressão física é responsabilidade do serviço local da estação (React).
    somente_dados = request.args.get('somente_dados', 'false').lower() == 'true'
    formato = request.args.get('formato', 'argox').lower()
    printer_name = request.args.get('printer')
    copies = int(request.args.get('copies', 1))

    frontend_base_url = request.args.get(
        'frontend_url',
        'http://192.168.1.185:3000/unidade'
    )

    reprint = request.args.get('reprint', 'false').lower() == 'true'
    motivo = safe(request.args.get('motivo', 'Reimpressão'), 255)

    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT 
                u.id_unico,
                u.status AS status_unidade,
                u.localizacao,
                u.impressa_primeira_vez,
                u.primeira_impressao_em,
                ni.basico,
                ni.conferente,
                ni.created_at,
                n.numero,
                n.serie
            FROM nfe_item_unidade u
            JOIN nfe_item ni ON ni.id = u.nfe_item_id
            JOIN nfe n ON n.id = ni.nfe_id
            WHERE u.id_unico = %s
        """, (id_unico,))

        item = cursor.fetchone()

        if not item:
            return jsonify({"erro": "Unidade não encontrada"}), 404

        id_unico_val = safe(item.get('id_unico'), 50)
        qr_url = f"{frontend_base_url}/{id_unico_val}"

        basico = safe(item.get('basico'))
        local_mostrar = safe(item.get('localizacao') or item.get('status_unidade') or 'PENDENTE')
        conferente = safe(item.get('conferente'))
        numero = safe(item.get('numero'), 10)
        serie = safe(item.get('serie'), 10)
        created_at = safe(item.get('created_at'), 20)

        if somente_dados:
            return jsonify({
                "status": "ok",
                "qr_url": qr_url,
                "id_unico": id_unico_val,
                "basico": basico,
                "localizacao": local_mostrar,
                "conferente": conferente,
                "numero": numero,
                "serie": serie,
                "created_at": created_at
            })

        largura, altura = 768, 283
        img = Image.new('RGB', (largura, altura), '#eeeeee')
        draw = ImageDraw.Draw(img)

        try:
            font_big = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 70)
            font_med = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 45)
            font_small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
            font_xsmall = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 20)
        except:
            font_big = font_med = font_small = font_xsmall = ImageFont.load_default()

        qr = qrcode.make(qr_url)
        qr = qr.resize((240, 240))
        img.paste(qr, (1, 10))

        draw.text((260, 10), basico, font=font_med, fill="black")
        draw.text((260, 70), local_mostrar, font=font_big, fill="black")
        draw.text((260, 150), conferente, font=font_small, fill="black")
        draw.text((260, 200), f"{numero}/{serie}", font=font_xsmall, fill="black")
        draw.text((260, 230), created_at, font=font_xsmall, fill="black")

        if formato == 'png' or preview:
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            buffer.seek(0)
            return send_file(buffer, mimetype='image/png')

        comando_raw = f"""
N
q272
Q136,24

A120,10,0,2,1,1,N,"{basico}"
A120,35,0,4,1,1,N,"{local_mostrar}"
A120,75,0,2,1,1,N,"{conferente}"
A120,95,0,2,1,1,N,"{numero}/{serie}"
A120,115,0,2,1,1,N,"{created_at}"

B10,20,0,QR,2,3,M,0,"{qr_url}"

P{copies}
"""

        if not printer_name:
            printer_name = win32print.GetDefaultPrinter()

        hPrinter = win32print.OpenPrinter(printer_name)
        try:
            for _ in range(copies):
                win32print.StartDocPrinter(hPrinter, 1, ("Etiqueta", None, "RAW"))
                win32print.StartPagePrinter(hPrinter)
                win32print.WritePrinter(hPrinter, comando_raw.encode('latin-1', errors='ignore'))
                win32print.EndPagePrinter(hPrinter)
                win32print.EndDocPrinter(hPrinter)
        finally:
            win32print.ClosePrinter(hPrinter)

        mysql_conn.commit()

        return jsonify({
            "status": "ok",
            "qr_url": qr_url,
            "id_unico": id_unico_val
        })

    except Exception as e:
        mysql_conn.rollback()
        return jsonify({"erro": str(e)}), 500

    finally:
        cursor.close()
        mysql_conn.close()



@app.route('/api/checar_localizacao_lote', methods=['POST'])
def checar_localizacao_lote():
    CACHE_PRODUTOS.clear()

    data = request.get_json() or {}
    limit = min(int(data.get("limit", 100)), 100)

    mysql_conn = None
    pg_conn = None

    try:
        mysql_conn = get_mysql_connection()
        pg_conn = get_pg_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id 
            FROM nfe_item
            WHERE loc_sistema IS NULL OR loc_sistema = ''
            LIMIT %s
        """, (limit,))

        itens = cursor.fetchall()

        if not itens:
            return jsonify({"mensagem": "Nenhum item pendente"}), 200

        total = len(itens)
        atualizados = 0
        nao_encontrados = 0
        erros = 0

        for idx, item in enumerate(itens):
            try:
                result = checar_localizacao_interno(
                    item['id'],
                    mysql_conn,
                    pg_conn
                )

                if result.get("encontrado"):
                    atualizados += 1
                elif "erro" in result:
                    nao_encontrados += 1
                else:
                    nao_encontrados += 1

                if idx % 20 == 0:
                    mysql_conn.commit()

            except Exception as e:
                log_erro_avulsa(
                    "sistema",
                    "Erro ao processar item",
                    detalhes=f"ID: {item['id']} | {str(e)}",
                    funcionario="sistema"
                )
                erros += 1

        mysql_conn.commit()

        return jsonify({
            "total_processados": total,
            "atualizados": atualizados,
            "nao_encontrados": nao_encontrados,
            "erros": erros
        })

    except Exception as e:
        log_erro_avulsa(
            "sistema",
            "Erro geral no lote",
            detalhes=str(e),
            funcionario="sistema"
        )
        return jsonify({"erro": str(e)}), 500

    finally:
        if mysql_conn:
            mysql_conn.close()
        if pg_conn:
            release_pg_connection(pg_conn)





@app.route('/api/sync_nfe', methods=['POST'])
def checar_localizacao_lote_por_nfe():
    CACHE_PRODUTOS.clear()

    data = request.get_json() or {}
    nfe_id = data.get("nfe_id")
    if not nfe_id:
        return jsonify({"erro": "nfe_id obrigatório"}), 400

    mysql_conn = None
    pg_conn = None

    try:
        mysql_conn = get_mysql_connection()
        pg_conn = get_pg_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id 
            FROM nfe_item
            WHERE nfe_id = %s
        """, (nfe_id,))

        itens = cursor.fetchall()

        if not itens:
            return jsonify({"mensagem": "Nenhum item pendente para esta NFE"}), 200

        total = len(itens)
        atualizados = 0
        nao_encontrados = 0
        erros = 0

        for idx, item in enumerate(itens):
            try:
                result = checar_localizacao_interno(
                    item['id'],
                    mysql_conn,
                    pg_conn
                )

                if result.get("encontrado"):
                    atualizados += 1
                elif "erro" in result:
                    erros += 1
                else:
                    nao_encontrados += 1

                if idx % 20 == 0:
                    mysql_conn.commit()

            except Exception as e:
                print("ERRO ITEM:", item['id'], str(e))
                erros += 1

        mysql_conn.commit()

        return jsonify({
            "total_processados": total,
            "atualizados": atualizados,
            "nao_encontrados": nao_encontrados,
            "erros": erros
        })

    except Exception as e:
        return jsonify({"erro": str(e)}), 500

    finally:
        if mysql_conn:
            mysql_conn.close()
        if pg_conn:
            release_pg_connection(pg_conn)



@app.route("/api/correspondencias/importar", methods=["POST"])
def importar_correspondencias():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        arquivo = request.files.get("arquivo")
        cnpj_emitente = request.form.get("cnpj_emitente")

        if not arquivo:
            return jsonify({
                "erro": "Arquivo não enviado"
            }), 400

        if not cnpj_emitente:
            return jsonify({
                "erro": "CNPJ não informado"
            }), 400

        cursor.execute("""
            DELETE
            FROM correspondencias_produtos
            WHERE cnpj_emitente = %s
        """, (cnpj_emitente,))

        conteudo = arquivo.read().decode("latin1")

        leitor = csv.reader(io.StringIO(conteudo))

        next(leitor, None)

        total = 0

        for linha in leitor:

            if len(linha) < 2:
                continue

            cean = linha[0].strip()
            basico = linha[1].strip().upper().replace(" ", "")

            if not basico or not cean:
                continue

            cursor.execute("""
                INSERT INTO correspondencias_produtos
                (
                    cnpj_emitente,
                    basico,
                    cean
                )
                VALUES
                (
                    %s,
                    %s,
                    %s
                )
                ON DUPLICATE KEY UPDATE
                    cean = VALUES(cean)
            """, (
                cnpj_emitente,
                basico,
                cean
            ))

            total += 1

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "importados": total
        })

    except Exception as e:

        logger.error(
            f"Erro importar correspondencias: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/correspondencias/aplicar", methods=["POST"])
def aplicar_correspondencias():

    try:

        data = request.json or {}

        nota_id = data.get("nota_id")

        if not nota_id:
            return jsonify({
                "erro": "Nota não informada"
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                cnpj_emitente
            FROM nfe
            WHERE id = %s
        """, (nota_id,))

        nota = cursor.fetchone()

        if not nota:
            return jsonify({
                "erro": "Nota não encontrada"
            }), 404

        cnpj = "".join(filter(str.isdigit, nota["cnpj_emitente"]))

        cursor.execute("""
            SELECT
                id,
                basico,
                cod_produto,
                descricao,
                cean
            FROM nfe_item
            WHERE
                nfe_id = %s
                AND (
                    cean IS NULL
                    OR TRIM(cean) = ''
                    OR UPPER(TRIM(cean)) = 'SEM GTIN'
                )
        """, (nota_id,))

        itens = cursor.fetchall()

        atualizados = 0

        for item in itens:

            codigo = None

            # 1. Usa o campo basico
            if item["basico"]:
                codigo = item["basico"].strip()

            # 2. Extrai da descrição (00224BRG1P - RETENTOR)
            elif "-" in (item["descricao"] or ""):
                codigo = item["descricao"].split("-", 1)[0].strip()

            # 3. Usa o código do fornecedor (DTB 017 -> DTB017)
            elif item["cod_produto"]:
                codigo = item["cod_produto"].replace(" ", "").strip()

            if not codigo:
                continue

            codigo = codigo.upper().replace(" ", "")

            cursor.execute("""
                SELECT cean
                FROM correspondencias_produtos
                WHERE
                    cnpj_emitente = %s
                    AND REPLACE(UPPER(TRIM(basico)), ' ', '') = %s
                LIMIT 1
            """, (
                cnpj,
                codigo
            ))

            correspondente = cursor.fetchone()

            if not correspondente:
                continue

            cursor.execute("""
                UPDATE nfe_item
                SET
                    cean = %s,
                    codire = %s
                WHERE id = %s
            """, (
                correspondente["cean"],
                correspondente["cean"],
                item["id"]
            ))

            atualizados += 1

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "atualizados": atualizados,
            "nao_encontrados": len(itens) - atualizados
        })

    except Exception as e:

        logger.error(
            f"Erro aplicar correspondencias: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/nfe/cean/auto", methods=["POST"])

def corrigir_cean_automaticamente():
    try:
        if not verificar_autenticacao():

            return jsonify({

                "codigo": "SESSION_EXPIRED",

                "erro": "Sessão expirada."

            }), 401

        dados = request.get_json(silent=True) or {}

        nfe_id = dados.get("nota_id")

        if not nfe_id:

            return jsonify({

                "erro": "nota_id não informado."

            }), 400

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                cnpj_emitente,
                razao_social_emitente
            FROM nfe
            WHERE id = %s
            LIMIT 1
        """, (nfe_id,))

        nota = cursor.fetchone()

        if not nota:

            return jsonify({

                "erro": "Nota fiscal não encontrada."

            }), 404

        cnpj_emitente = (nota["cnpj_emitente"] or "").strip()

        if not cnpj_emitente:

            return jsonify({

                "erro": "A nota não possui CNPJ do fornecedor."

            }), 400

        # BUSCA TODOS OS ITENS SEM CEAN

        cursor.execute("""

            SELECT
                id,
                nfe_id,
                cprod,
                cod_produto,
                descricao,
                cean
            FROM nfe_item

            WHERE nfe_id = %s

              AND (
                    cean IS NULL
                    OR TRIM(cean) = ''
                    OR UPPER(TRIM(cean)) = 'SEM GTIN'
                  )

              AND cprod IS NOT NULL
              AND TRIM(cprod) <> ''
              AND TRIM(cprod) <> '0'
            ORDER BY id

        """, (nfe_id,))

        itens = cursor.fetchall()

        resultado = {
            "total_sem_cean": len(itens),
            "atualizados": 0,
            "nao_encontrados": 0,
            "conflitos": 0,
            "itens": []
        }

        # Não existem itens para corrigir

        if not itens:

            return jsonify(resultado), 200

        cprods = list({

            str(item["cprod"]).strip()

            for item in itens

            if item["cprod"]

            and str(item["cprod"]).strip()

            and str(item["cprod"]).strip() != "0"

        })

        if not cprods:

            return jsonify(resultado), 200

        placeholders = ",".join(["%s"] * len(cprods))

        sql_historico = f"""

            SELECT
                ni.cprod,
                TRIM(ni.cean) AS cean
            FROM nfe_item ni
            INNER JOIN nfe n
                ON n.id = ni.nfe_id
            WHERE n.cnpj_emitente = %s
              AND ni.cprod IN ({placeholders})
              AND ni.nfe_id <> %s
              AND ni.cean IS NOT NULL
              AND TRIM(ni.cean) <> ''
              AND UPPER(TRIM(ni.cean)) <> 'SEM GTIN'
              AND TRIM(ni.cean) <> '0'
        """

        parametros = [cnpj_emitente]

        parametros.extend(cprods)

        parametros.append(nfe_id)

        cursor.execute(

            sql_historico,

            tuple(parametros)

        )

        historico = cursor.fetchall()

        # AGRUPA OS CEANS POR CPROD
        ceans_por_cprod = {}

        for registro in historico:

            cprod = (registro["cprod"] or "").strip()

            cean = (registro["cean"] or "").strip()

            if not cprod or not cean:

                continue

            if cprod not in ceans_por_cprod:

                ceans_por_cprod[cprod] = set()

            ceans_por_cprod[cprod].add(cean)

        atualizacoes = []

        for item in itens:
            item_id = item["id"]
            cprod = (item["cprod"] or "").strip()
            ceans_encontrados = ceans_por_cprod.get(
                cprod,
                set()
            )

            # NENHUM CEAN NO HISTÓRICO

            if len(ceans_encontrados) == 0:

                resultado["nao_encontrados"] += 1

                resultado["itens"].append({

                    "item_id": item_id,

                    "cprod": cprod,

                    "descricao": item["descricao"],

                    "status": "nao_encontrado",

                    "cean_anterior": item["cean"],

                    "cean_novo": None

                })

                continue

            # CONFLITO: MAIS DE UM CEAN

            if len(ceans_encontrados) > 1:

                ceans_lista = sorted(ceans_encontrados)

                resultado["conflitos"] += 1

                resultado["itens"].append({
                    "item_id": item_id,
                    "cprod": cprod,
                    "descricao": item["descricao"],
                    "status": "conflito",
                    "cean_anterior": item["cean"],
                    "cean_novo": None,
                    "ceans_encontrados": ceans_lista
                })

                continue

            cean_novo = next(iter(ceans_encontrados))

            atualizacoes.append({
                "item_id": item_id,
                "cprod": cprod,
                "descricao": item["descricao"],
                "cean_anterior": item["cean"],
                "cean_novo": cean_novo
            })

        for item in atualizacoes:
            cursor.execute("""
                UPDATE nfe_item
                SET
                    cean = %s,
                    codire = %s
                WHERE id = %s
                  AND (
                        cean IS NULL
                        OR TRIM(cean) = ''
                        OR UPPER(TRIM(cean)) = 'SEM GTIN'
                      )
            """, (
                item["cean_novo"],
                item["cean_novo"],
                item["item_id"]
            ))

            if cursor.rowcount > 0:

                resultado["atualizados"] += 1

                resultado["itens"].append({
                    "item_id": item["item_id"],
                    "cprod": item["cprod"],
                    "descricao": item["descricao"],
                    "status": "atualizado",
                    "cean_anterior": item["cean_anterior"],
                    "cean_novo": item["cean_novo"]
                })

        mysql_conn.commit()

        return jsonify(resultado), 200

    except Exception as e:
        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro ao corrigir CEAN automaticamente: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao corrigir CEANs."
        }), 500

    finally:

        if "cursor" in locals():
            cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()


@app.route('/api/nfe/conferir_e_imprimir', methods=['POST'])
def conferir_e_imprimir():
    auth = verificar_autenticacao()
    if isinstance(auth, tuple):
        return auth
    
    data = request.json
    nfe_item_id = data.get('nfe_item_id')
    if not nfe_item_id:
        return jsonify({"erro": "nfe_item_id obrigatório"}), 400
    
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT id_unico FROM nfe_item_unidade
        WHERE nfe_item_id = %s AND impressa_primeira_vez = FALSE
    """, (nfe_item_id,))
    unidades = cursor.fetchall()
    
    if not unidades:
        return jsonify({"mensagem": "Nenhuma unidade pendente de primeira impressão"}), 200
    
    resultados = []
    for unidade in unidades:
        ok = imprimir_etiqueta_direto(id_unico=unidade['id_unico'], 
                                      reprint=False, 
                                      funcionario=auth['nome'])
        resultados.append({
            "id_unico": unidade['id_unico'],
            "impressa": ok
        })
    
    return jsonify({
        "total": len(unidades),
        "impressas": sum(1 for r in resultados if r['impressa']),
        "detalhes": resultados
    })

@app.route('/api/nfe/item/<nfe_id>/<cean>', methods=['PUT'])
def atualizar_item_nfe(nfe_id, cean):
    request_id = str(uuid.uuid4())[:8]
    mysql_conn = None
    cursor = None

    try:
        logger.info(f"[{request_id}] Atualizando item CEAN={cean} da NFE={nfe_id}")

        data = request.json or {}
        if not data:
            return jsonify({'erro': 'Nenhum dado enviado'}), 400

        campos = []
        valores = []

        if 'conferente' in data:
            campos.append("conferente = %s")
            valores.append(data['conferente'])

        if 'guardador' in data:
            campos.append("guardador = %s")
            valores.append(data['guardador'])

        if 'localizacao' in data:
            campos.append("localizacao = %s")
            valores.append(data['localizacao'])

        if 'retirado' in data:
            campos.append("retirado = %s")
            valores.append(data['retirado'])

        if 'status_item' in data:
            campos.append("status_item = %s")
            valores.append(data['status_item'])

        if 'qtd_conferida' in data:
            campos.append("qtd_conferida = %s")
            valores.append(data['qtd_conferida'])

        if 'qtd_retirada' in data:
            campos.append("qtd_retirada = %s")
            valores.append(data['qtd_retirada'])

        if 'caixa' in data:
            campos.append("caixa = %s")
            valores.append(data['caixa'])

        if not campos:
            return jsonify({'erro': 'Nenhum campo válido para atualizar'}), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        sql = f"""
            UPDATE nfe_item
            SET {', '.join(campos)}
            WHERE cean = %s AND nfe_id = %s
        """

        valores.append(cean)
        valores.append(nfe_id)

        cursor.execute(sql, valores)

        if cursor.rowcount == 0:
            logger.warning(f"[{request_id}] Item não encontrado CEAN={cean} NFE={nfe_id}")
            return jsonify({'erro': 'Item não encontrado'}), 404

        mysql_conn.commit()

        invalidar_cache_prefix("/api/dashboard")
        invalidar_cache_prefix("/api/notas")
        invalidar_cache_prefix(f"/api/nfe/item/{cean}")

        logger.info(f"[{request_id}] Item atualizado com sucesso")

        return jsonify({
            'status': 'success',
            'mensagem': 'Item atualizado com sucesso'
        }), 200

    except Exception as e:
        logger.error(f"[{request_id}] ERRO: {e}", exc_info=True)
        return jsonify({'erro': 'Erro ao atualizar item'}), 500

    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()

@app.route('/api/nfe/itemcod/<id>', methods=['PUT'])
@requer_correcao_nfe
def atualizar_item_cod(id, funcionario):
    request_id = str(uuid.uuid4())[:8]

    logger.info(
        f"[{request_id}] "
        f"Funcionário {funcionario['codigo']} "
        f"({funcionario['nome']}) "
        f"atualizando item id={id}"
    )
    mysql_conn = None
    cursor = None

    try:
        logger.info(f"[{request_id}] Atualizando item id={id}")

        data = request.json or {}
        if not data:
            return jsonify({'erro': 'Nenhum dado enviado'}), 400

        campos = []
        valores = []

        if 'conferente' in data:
            campos.append("conferente = %s")
            valores.append(data['conferente'])

        if 'guardador' in data:
            campos.append("guardador = %s")
            valores.append(data['guardador'])

        if 'localizacao' in data:
            campos.append("localizacao = %s")
            valores.append(data['localizacao'])

        if 'retirado' in data:
            campos.append("retirado = %s")
            valores.append(data['retirado'])

        if 'status_item' in data:
            campos.append("status_item = %s")
            valores.append(data['status_item'])
        if 'cean' in data:
            campos.append("cean = %s")
            valores.append(data['cean']) 
        if 'codire' in data:
            campos.append("codire = %s")
            valores.append(data['codire'])  
        if 'loc_sistema' in data:
            campos.append("loc_sistema = %s")
            valores.append(data['loc_sistema'])  
        if 'basico' in data:
            campos.append("basico = %s")
            valores.append(data['basico'])    

        if 'qtd_conferida' in data:
            campos.append("qtd_conferida = %s")
            valores.append(data['qtd_conferida'])

        if 'qtd_retirada' in data:
            campos.append("qtd_retirada = %s")
            valores.append(data['qtd_retirada'])

        if 'caixa' in data:
            campos.append("caixa = %s")
            valores.append(data['caixa'])

        if not campos:
            return jsonify({'erro': 'Nenhum campo válido para atualizar'}), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        sql = f"""
            UPDATE nfe_item
            SET {', '.join(campos)}
            WHERE  id = %s  
        """

        valores.append(id)

        cursor.execute(sql, valores)

        if cursor.rowcount == 0:
            logger.warning(f"[{request_id}] Item não encontrado id={id}")
            return jsonify({'erro': 'Item não encontrado'}), 404

        mysql_conn.commit()

        invalidar_cache_prefix("/api/dashboard")
        invalidar_cache_prefix("/api/notas")

        logger.info(f"[{request_id}] Item atualizado com sucesso")

        return jsonify({
            'status': 'success',
            'mensagem': 'Item atualizado com sucesso'
        }), 200

    except Exception as e:
        logger.error(f"[{request_id}] ERRO: {e}", exc_info=True)
        return jsonify({'erro': 'Erro ao atualizar item'}), 500

    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()            

@app.route('/api/atualizar_item/<nfe_id>/<ceans>', methods=['PUT'])
@requer_autenticacao
def atualizar_multiplos_ceans(nfe_id, ceans, funcionario=None):
    # Identificação do item:
    #  - preferencial: "item_id" (nfe_item.id) no corpo. Inequívoco e funciona
    #    para itens sem CEAN (o React usa o código interno como segmento da URL).
    #  - legado: lista de CEANs na URL (mantido para outros chamadores).
    lista_ceans = [c for c in ceans.split(',') if c]

    data = request.json or {}

    if not data:
        return jsonify({'erro': 'Nenhum dado enviado'}), 400

    item_id = data.get('item_id')
    if item_id is not None:
        try:
            item_id = int(item_id)
        except (TypeError, ValueError):
            return jsonify({'erro': 'item_id inválido'}), 400

    campos = []
    valores = []

    if 'status_item' in data:
        campos.append("status_item = %s")
        valores.append(data['status_item'])
    if 'conferente' in data:
        # A identidade vem da sessão autenticada, nunca do corpo da requisição.
        campos.append("conferente = %s")
        valores.append(funcionario['codigo'])
    if 'cean' in data:
        campos.append("cean = %s")
        valores.append(data['cean'])
    if 'codire' in data:
        campos.append("codire = %s")
        valores.append(data['codire'])
    if 'loc_sistema' in data:
        campos.append("loc_sistema = %s")
        valores.append(data['loc_sistema'])
    if 'basico' in data:
        campos.append("basico = %s")
        valores.append(data['basico'])
    if 'caixa' in data:
        campos.append("caixa = %s")
        valores.append(data['caixa'])
    if 'qtd_conferida' in data:
        campos.append("qtd_conferida = %s")
        valores.append(data['qtd_conferida'])
    if 'loc_em_conferencia' in data:
        campos.append("loc_em_conferencia = %s")
        valores.append(data['loc_em_conferencia'])
    if 'data_conferencia' in data:
        campos.append("data_conferencia = %s")
        valores.append(data['data_conferencia'])

    if not campos:
        return jsonify({'erro': 'Nenhum campo válido'}), 400

    if item_id is not None:
        filtro = "id = %s AND nfe_id = %s"
        filtro_params = [item_id, nfe_id]
    else:
        if not lista_ceans:
            return jsonify({'erro': 'Item não identificado'}), 400
        placeholders = ','.join(['%s'] * len(lista_ceans))
        filtro = f"cean IN ({placeholders}) AND nfe_id = %s"
        filtro_params = lista_ceans + [nfe_id]

    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        cursor.execute(
            f"UPDATE nfe_item SET {', '.join(campos)} WHERE {filtro}",
            valores + filtro_params
        )
        atualizados = cursor.rowcount

        if atualizados == 0:
            # rowcount 0 significa "nada encontrado" OU "valores já iguais".
            # Só trata como erro quando o item realmente não existe.
            cursor.execute(
                f"SELECT 1 FROM nfe_item WHERE {filtro} LIMIT 1",
                filtro_params
            )
            if cursor.fetchone() is None:
                mysql_conn.rollback()
                return jsonify({'erro': 'Item não encontrado'}), 404

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "atualizados": atualizados
        }), 200

    except Exception as e:
        if mysql_conn:
            mysql_conn.rollback()
        logger.error(f"Erro ao atualizar item da NF-e {nfe_id}: {e}")
        return jsonify({'erro': 'Erro ao atualizar item'}), 500

    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()


# CONFERENCIA - ALTERA STATUS DAS UNIDADES COM IDs UNICOS

@app.route("/api/conferencia/conferir_unidades", methods=["POST"])
@requer_autenticacao
def conferir_unidades_conferencia(funcionario=None):

    mysql_conn = None
    cursor = None

    try:
        data = request.json or {}

        if not data:
            return jsonify({
                "erro": "Nenhum dado enviado"
            }), 400

        nfe_item_id = data.get("nfe_item_id")
        quantidade = data.get("quantidade")

        try:
            nfe_item_id = int(nfe_item_id)
            quantidade = int(quantidade)
        except (TypeError, ValueError):
            return jsonify({
                "erro": "nfe_item_id e quantidade devem ser números inteiros"
            }), 400

        if nfe_item_id <= 0:
            return jsonify({
                "erro": "nfe_item_id inválido"
            }), 400

        if quantidade <= 0:
            return jsonify({
                "erro": "A quantidade deve ser maior que zero"
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Busca as unidades ainda pendentes
        cursor.execute("""
            SELECT
                id,
                id_unico,
                nfe_item_id,
                status
            FROM nfe_item_unidade
            WHERE nfe_item_id = %s
              AND status = 'PENDENTE'
            ORDER BY id
            LIMIT %s
            FOR UPDATE
        """, (
            nfe_item_id,
            quantidade
        ))

        unidades = cursor.fetchall()

        if len(unidades) < quantidade:

            mysql_conn.rollback()

            return jsonify({
                "erro": "Quantidade de unidades PENDENTE insuficiente",
                "solicitado": quantidade,
                "disponivel": len(unidades)
            }), 409

        ids_unidades = [
            unidade["id"]
            for unidade in unidades
        ]

        placeholders = ",".join(
            ["%s"] * len(ids_unidades)
        )

        cursor.execute(f"""
            UPDATE nfe_item_unidade
            SET status = 'CONFERIDO'
            WHERE id IN ({placeholders})
              AND status = 'PENDENTE'
        """, ids_unidades)

        unidades_atualizadas = cursor.rowcount

        if unidades_atualizadas != quantidade:

            raise Exception(
                f"Quantidade de unidades atualizadas inesperada. "
                f"Esperado: {quantidade}, "
                f"Atualizado: {unidades_atualizadas}"
            )

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "nfe_item_id": nfe_item_id,
            "quantidade": quantidade,
            "unidades_atualizadas": unidades_atualizadas,
            "unidades": [
                {
                    "id": unidade["id"],
                    "id_unico": unidade["id_unico"]
                }
                for unidade in unidades
            ]
        }), 200

    except Exception as e:

        if mysql_conn:

            try:
                mysql_conn.rollback()
            except Exception:
                pass

        logger.error(
            f"Erro ao conferir unidades: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao conferir unidades"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


# CONFERENCIA - ALTERA UNIDADES PARA PENDENTE
@app.route("/api/conferencia/desconferir_unidade", methods=["POST"])
@requer_autenticacao
def desconferir_unidade_conferencia(funcionario=None):

    mysql_conn = None
    cursor = None

    try:

        data = request.json or {}

        if not data:
            return jsonify({
                "erro": "Nenhum dado enviado"
            }), 400

        nfe_item_id = data.get("nfe_item_id")
        quantidade = data.get("quantidade", 1)

        try:
            nfe_item_id = int(nfe_item_id)
            quantidade = int(quantidade)

        except (TypeError, ValueError):

            return jsonify({
                "erro": "nfe_item_id e quantidade devem ser números inteiros"
            }), 400

        if nfe_item_id <= 0:

            return jsonify({
                "erro": "nfe_item_id inválido"
            }), 400

        if quantidade <= 0:

            return jsonify({
                "erro": "A quantidade deve ser maior que zero"
            }), 400

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        # Busca unidades já conferidas
        cursor.execute("""
            SELECT
                id,
                id_unico,
                nfe_item_id,
                status
            FROM nfe_item_unidade
            WHERE nfe_item_id = %s
              AND status = 'CONFERIDO'
            ORDER BY id DESC
            LIMIT %s
            FOR UPDATE
        """, (
            nfe_item_id,
            quantidade
        ))

        unidades = cursor.fetchall()

        # ITEM LEGADO
        # Não existe nenhuma unidade CONFERIDO porque a conferência
        # aconteceu antes da implementação do controle individual.
        # Nesse caso NÃO alteramos nenhuma nfe_item_unidade.
        # Apenas informamos ao frontend para continuar a remoção.

        if len(unidades) == 0:

            mysql_conn.rollback()

            return jsonify({
                "status": "sem_unidades_conferidas",
                "nfe_item_id": nfe_item_id,
                "quantidade": quantidade,
                "unidades_atualizadas": 0,
                "legado": True,
                "mensagem": "Nenhuma unidade CONFERIDO encontrada. Item tratado como legado."
            }), 200

        # NÃO HÁ UNIDADES SUFICIENTES
        if len(unidades) < quantidade:

            mysql_conn.rollback()

            return jsonify({
                "erro": "Quantidade de unidades CONFERIDO insuficiente",
                "solicitado": quantidade,
                "disponivel": len(unidades)
            }), 409

        ids_unidades = [
            unidade["id"]
            for unidade in unidades
        ]

        placeholders = ",".join(
            ["%s"] * len(ids_unidades)
        )

        cursor.execute(f"""
            UPDATE nfe_item_unidade
            SET status = 'PENDENTE'
            WHERE id IN ({placeholders})
              AND status = 'CONFERIDO'
        """, ids_unidades)

        unidades_atualizadas = cursor.rowcount

        if unidades_atualizadas != quantidade:

            raise Exception(
                f"Quantidade de unidades desconferidas inesperada. "
                f"Esperado: {quantidade}, "
                f"Atualizado: {unidades_atualizadas}"
            )

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "nfe_item_id": nfe_item_id,
            "quantidade": quantidade,
            "unidades_atualizadas": unidades_atualizadas,
            "legado": False,
            "unidades": [
                {
                    "id": unidade["id"],
                    "id_unico": unidade["id_unico"]
                }
                for unidade in unidades
            ]
        }), 200

    except Exception as e:

        if mysql_conn:

            try:
                mysql_conn.rollback()
            except Exception:
                pass

        logger.error(
            f"Erro ao desconferir unidades: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao desconferir unidades"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


@app.route("/api/conferencia/agrupar", methods=["POST"])
@requer_autenticacao
def agrupar_unidades_conferencia(funcionario=None):

    mysql_conn = None
    cursor = None

    try:
        data = request.json or {}

        if not data:
            return jsonify({
                "erro": "Nenhum dado enviado"
            }), 400

        nfe_item_id = data.get("nfe_item_id")
        quantidade = data.get("quantidade")
        tamanho_grupo = data.get("tamanho_grupo")

        # VALIDAÇÕES BÁSICAS
        try:
            nfe_item_id = int(nfe_item_id)
            quantidade = int(quantidade)
            tamanho_grupo = int(tamanho_grupo)
        except (TypeError, ValueError):
            return jsonify({
                "erro": "nfe_item_id, quantidade e tamanho_grupo devem ser números inteiros"
            }), 400

        if nfe_item_id <= 0:
            return jsonify({
                "erro": "nfe_item_id inválido"
            }), 400

        if quantidade <= 0:
            return jsonify({
                "erro": "A quantidade deve ser maior que zero"
            }), 400

        if tamanho_grupo <= 0:
            return jsonify({
                "erro": "O tamanho do grupo deve ser maior que zero"
            }), 400

        # A QUANTIDADE PRECISA SER DIVISÍVEL PELO TAMANHO DO GRUPO
        if quantidade % tamanho_grupo != 0:
            return jsonify({
                "erro": "A quantidade deve ser dividida igualmente entre os grupos"
            }), 400

        quantidade_grupos = quantidade // tamanho_grupo

        # CONEXÃO
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # BUSCA O NFE_ITEM E BLOQUEIA A LINHA
        cursor.execute("""
            SELECT
                id,
                nfe_id,
                quantidade_comercial,
                qtd_conferida,
                status_item,
                basico,
                descricao,
                cean,
                cod_produto
            FROM nfe_item
            WHERE id = %s
            FOR UPDATE
        """, (nfe_item_id,))

        item = cursor.fetchone()

        if not item:
            mysql_conn.rollback()

            return jsonify({
                "erro": "Item da NF não encontrado"
            }), 404

        # BUSCA AS UNIDADES PENDENTES
        # FOR UPDATE garante que outra operação concorrente não
        # consiga consumir as mesmas unidades durante esta transação.
        cursor.execute("""
            SELECT
                id,
                id_unico,
                nfe_item_id,
                status
            FROM nfe_item_unidade
            WHERE nfe_item_id = %s
              AND status = 'PENDENTE'
            ORDER BY id
            LIMIT %s
            FOR UPDATE
        """, (
            nfe_item_id,
            quantidade
        ))

        unidades = cursor.fetchall()

        # NÃO TEM UNIDADES SUFICIENTES
        if len(unidades) < quantidade:

            mysql_conn.rollback()

            return jsonify({
                "erro": "Quantidade de unidades PENDENTE insuficiente",
                "solicitado": quantidade,
                "disponivel": len(unidades)
            }), 409

        # CRIA OS GRUPOS
        grupos_criados = []

        for indice_grupo in range(quantidade_grupos):

            # GERA ID_GRUPO
            while True:

                caracteres = string.ascii_uppercase + string.digits

                id_grupo = (
                    "GRP" +
                    ''.join(
                        random.choices(caracteres, k=6)
                    )
                )

                cursor.execute("""
                    SELECT id
                    FROM grupo_etiqueta
                    WHERE id_grupo = %s
                    LIMIT 1
                """, (id_grupo,))

                if not cursor.fetchone():
                    break

            # PEGA AS UNIDADES DESTE GRUPO
            inicio = indice_grupo * tamanho_grupo
            fim = inicio + tamanho_grupo

            unidades_grupo = unidades[inicio:fim]

            # CRIA GRUPO
            cursor.execute("""
                INSERT INTO grupo_etiqueta (
                    id_grupo,
                    nfe_item_id
                )
                VALUES (%s, %s)
            """, (
                id_grupo,
                nfe_item_id
            ))

            grupo_id = cursor.lastrowid

            # VINCULA AS UNIDADES
            for unidade in unidades_grupo:

                cursor.execute("""
                    INSERT INTO grupo_etiqueta_unidade (
                        grupo_id,
                        unidade_id
                    )
                    VALUES (%s, %s)
                """, (
                    grupo_id,
                    unidade["id"]
                ))

            grupos_criados.append({
                "id": grupo_id,
                "id_grupo": id_grupo,
                "quantidade": len(unidades_grupo),
                "unidades": [
                    {
                        "id": unidade["id"],
                        "id_unico": unidade["id_unico"]
                    }
                    for unidade in unidades_grupo
                ]
            })

        # ALTERA STATUS DAS UNIDADES
        ids_unidades = [
            unidade["id"]
            for unidade in unidades
        ]

        placeholders = ",".join(
            ["%s"] * len(ids_unidades)
        )

        cursor.execute(f"""
            UPDATE nfe_item_unidade
            SET status = 'CONFERIDO'
            WHERE id IN ({placeholders})
              AND status = 'PENDENTE'   
        """, ids_unidades)

        unidades_atualizadas = cursor.rowcount

        # GARANTE QUE TODAS FORAM ATUALIZADAS
        if unidades_atualizadas != quantidade:

            raise Exception(
                f"Quantidade de unidades atualizadas inesperada. "
                f"Esperado: {quantidade}, "
                f"Atualizado: {unidades_atualizadas}"
            )

        # ATUALIZA QTD_CONFERIDA DO NFE_ITEM
        qtd_conferida_atual = (
            int(item["qtd_conferida"])
            if item["qtd_conferida"] is not None
            else 0
        )

        nova_qtd_conferida = (
            qtd_conferida_atual + quantidade
        )

        if nova_qtd_conferida == 0:
            novo_status_item = "PENDENTE"

        elif nova_qtd_conferida < item["quantidade_comercial"]:
            novo_status_item = "CONFERIDO_PARCIAL"

        else:
            novo_status_item = "ITEM_CONFERIDO"

        cursor.execute("""
            UPDATE nfe_item

            SET
                qtd_conferida = %s,
                status_item = %s
            WHERE id = %s
        """, (
            nova_qtd_conferida,
            novo_status_item,
            nfe_item_id
        ))
        
        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "nfe_item_id": nfe_item_id,
            "quantidade": quantidade,
            "tamanho_grupo": tamanho_grupo,
            "quantidade_grupos": quantidade_grupos,
            "qtd_conferida_anterior": qtd_conferida_atual,
            "qtd_conferida_nova": nova_qtd_conferida,
            "grupos": grupos_criados
        }), 200

    except Exception as e:

        if mysql_conn:
            try:
                mysql_conn.rollback()
            except Exception:
                pass

        logger.error(
            f"Erro ao agrupar unidades da conferência: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao criar agrupamento"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


@app.route('/api/nfe/item/movimentacao/log', methods=['POST'])
def registrar_movimentacao_nfe_item():
    """
    Registra movimentações em NFe e NFe_item
    Espera JSON com os seguintes campos:
    - nfe_item_id: ID do item na tabela nfe_item
    - nota_id: Número ou chave da NF-e
    - usuario: Usuário que realizou a movimentação
    - acao: Tipo de movimentação (ex: 'LOCALIZACAO_ALTERADA', 'STATUS_ALTERADO', etc.)
    - local_anterior: Localização anterior (opcional)
    - local_novo: Nova localização (opcional)
    - status_anterior: Status anterior (opcional)
    - status_novo: Novo status (opcional)
    - cod_produto: Código do produto (opcional)
    - cod_barras: Código de barras/CEAN (opcional)
    - quantidade: Quantidade envolvida (opcional)
    - lote: Número do lote (opcional)
    - quantidade_lote: Quantidade por lote (opcional)
    - caixa: Número da caixa (opcional)
    - quantidade_bipes: Número de bipe/scans (opcional, padrão 0)
    - observacoes: Observações adicionais (opcional)
    """
    try:
        data = request.json or {}

        # Campos obrigatórios
        required_fields = ['nota_id', 'usuario', 'acao']
        for field in required_fields:
            if field not in data:
                return jsonify({"erro": f"Campo obrigatório '{field}' não fornecido"}), 400

        # Preparar dados para inserção
        nfe_item_id = data.get('nfe_item_id')
        nota_id = data['nota_id']
        usuario = data['usuario']
        acao = data['acao']
        local_anterior = data.get('local_anterior')
        local_novo = data.get('local_novo')
        status_anterior = data.get('status_anterior')
        status_novo = data.get('status_novo')
        cod_produto = data.get('cod_produto')
        cod_barras = data.get('cod_barras')
        quantidade = data.get('quantidade')
        lote = data.get('lote')
        quantidade_lote = data.get('quantidade_lote')
        caixa = data.get('caixa')
        quantidade_bipes = data.get('quantidade_bipes', 0)
        observacoes = data.get('observacoes')

        # Validar que o nfe_item_id existe
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("SELECT id FROM nfe WHERE id = %s", (nota_id,))
        if not cursor.fetchone():
            return jsonify({"erro": f"NFe com ID {nota_id} não encontrado"}), 404

        # Inserir o log de movimentação
        cursor.execute("""
            INSERT INTO nfe_item_movimentacao_log (
                nfe_item_id, nota_id, usuario, data_hora, acao,
                local_anterior, local_novo, status_anterior, status_novo,
                cod_produto, cod_barras, quantidade, lote, quantidade_lote,
                caixa, quantidade_bipes, observacoes
            ) VALUES (%s, %s, %s, NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            nfe_item_id, nota_id, usuario, acao,
            local_anterior, local_novo, status_anterior, status_novo,
            cod_produto, cod_barras, quantidade, lote, quantidade_lote,
            caixa, quantidade_bipes, observacoes
        ))

        mysql_conn.commit()
        log_id = cursor.lastrowid

        return jsonify({
            "status": "success",
            "mensagem": "Movimentação registrada com sucesso",
            "log_id": log_id
        }), 201

    except Exception as e:
        logger.error(f"Erro ao registrar movimentação NFe item: {e}", exc_info=True)
        if 'mysql_conn' in locals():
            mysql_conn.rollback()
        return jsonify({"erro": "Erro interno ao registrar movimentação"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route('/api/nfe/item/movimentacao/log', methods=['GET'])
def obter_movimentacao_nfe_item_log():
    """
    Obtém logs de movimentação de NFe e NFe_item com opções de filtragem
    Parâmetros de query string:
    - nfe_item_id: Filtrar por ID do item NFe
    - nota_id: Filtrar por número/chave da NF-e
    - usuario: Filtrar por usuário
    - acao: Filtrar por tipo de ação
    - data_inicio: Filtrar por data inicial (YYYY-MM-DD)
    - data_fim: Filtrar por data final (YYYY-MM-DD)
    - limit: Limite de resultados (padrão 100, máximo 1000)
    - offset: Offset para paginação (padrão 0)
    """
    try:
        # Parâmetros de filtragem
        nfe_item_id = request.args.get('nfe_item_id')
        nota_id = request.args.get('nota_id')
        usuario = request.args.get('usuario')
        acao = request.args.get('acao')
        data_inicio = request.args.get('data_inicio')
        data_fim = request.args.get('data_fim')
        limit = min(int(request.args.get('limit', 5000)), 10000)
        offset = int(request.args.get('offset', 0))

        # Construir query dinamicamente
        where_clauses = []
        params = []

        if nfe_item_id:
            where_clauses.append("nfe_item_id = %s")
            params.append(nfe_item_id)

        if nota_id:
            where_clauses.append("nota_id = %s")
            params.append(nota_id)

        if usuario:
            where_clauses.append("usuario = %s")
            params.append(usuario)

        if acao:
            where_clauses.append("acao = %s")
            params.append(acao)

        if data_inicio:
            where_clauses.append("DATE(data_hora) >= %s")
            params.append(data_inicio)

        if data_fim:
            where_clauses.append("DATE(data_hora) <= %s")
            params.append(data_fim)

        where_clause = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Query para contar total de registros (para paginação)
        count_query = f"""
            SELECT COUNT(*) as total
            FROM nfe_item_movimentacao_log
            {where_clause}
        """
        cursor.execute(count_query, params)
        total_result = cursor.fetchone()
        total = total_result['total'] if total_result else 0

        # Query principal para obter os logs
        query = f"""
            SELECT
                id, nfe_item_id, nota_id, usuario, data_hora, acao,
                local_anterior, local_novo, status_anterior, status_novo,
                cod_produto, cod_barras, quantidade, lote, quantidade_lote,
                caixa, quantidade_bipes, observacoes
            FROM nfe_item_movimentacao_log
            {where_clause}
            ORDER BY data_hora DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])
        cursor.execute(query, params)

        logs = cursor.fetchall()

        # Converter datetime para string ISO para JSON
        for log in logs:
            if log['data_hora']:
                log['data_hora'] = log['data_hora'].isoformat()

        return jsonify({
            "logs": logs,
            "total": total,
            "limit": limit,
            "offset": offset,
            "count": len(logs)
        }), 200

    except Exception as e:
        logger.error(f"Erro ao obter movimentação NFe item log: {e}", exc_info=True)
        return jsonify({"erro": "Erro interno ao obter logs de movimentação"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route('/api/nfe/item/etiqueta/preview/<nfe_id>/<cean>')
def preview_etiqueta(nfe_id, cean):
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT 
            ni.basico,
            ni.nfe_id,
            ni.loc_sistema,
            ni.conferente,
            ni.created_at,
            n.numero,
            n.serie
        FROM nfe_item ni
        JOIN nfe n ON ni.nfe_id = n.id
        WHERE ni.cean = %s AND ni.nfe_id = %s
    """, (cean, nfe_id))

    item = cursor.fetchone()

    if not item:
        return {"erro": "Item não encontrado"}, 404

    url = f"http://192.168.1.185:3000/item/historico/{nfe_id}/{cean}"

    largura = 768
    altura = 283

    img = Image.new('RGB', (largura, altura), '#eeeeee')
    draw = ImageDraw.Draw(img)

    try:
        font_big = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 70)
        font_med = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 45)
        font_small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
        font_xsmall = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 20)
    except:
        font_big = font_med = font_small = font_xsmall = ImageFont.load_default()

    qr = qrcode.make(url)
    qr = qr.resize((240, 240))
    img.paste(qr, (1, 10))

    draw.text((260, 10), f" {item['basico']}", font=font_med, fill="black")
    draw.text((260, 70), f"{item['loc_sistema']}", font=font_big, fill="black")
    draw.text((260, 150), f"{item['conferente']}", font=font_small, fill="black")
    draw.text((260, 200), f"{item.get('numero','')}/{item['serie']}", font=font_xsmall, fill="black")
    draw.text((260, 230), f"{item.get('created_at','')}", font=font_xsmall, fill="black")

    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)

    return send_file(buffer, mimetype='image/png')

def imprimir_argox_raw(comando, printer_name=None):
    if not printer_name:
        printer_name = win32print.GetDefaultPrinter()

    hPrinter = win32print.OpenPrinter(printer_name)

    try:
        hJob = win32print.StartDocPrinter(hPrinter, 1, ("Etiqueta Argox", None, "RAW"))
        win32print.StartPagePrinter(hPrinter)
        win32print.WritePrinter(hPrinter, comando.encode('latin-1', errors='ignore'))
        win32print.EndPagePrinter(hPrinter)
        win32print.EndDocPrinter(hPrinter)
    finally:
        win32print.ClosePrinter(hPrinter)

@app.route('/api/nfe/item/etiqueta/argox/<nfe_id>/<cean>')
def etiqueta_argox(nfe_id, cean):
    preview = request.args.get("preview", "false").lower() == "true"
    printer = request.args.get("printer")

    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT 
            ni.basico,
            ni.nfe_id,
            ni.loc_sistema,
            ni.conferente,
            ni.created_at,
            n.numero,
            n.serie
        FROM nfe_item ni
        JOIN nfe n ON ni.nfe_id = n.id
        WHERE ni.cean = %s AND ni.nfe_id = %s
    """, (cean, nfe_id))

    item = cursor.fetchone()

    if not item:
        return jsonify({"erro": "Item não encontrado"}), 404

    url = f"http://192.168.1.185:3000/item/historico/{nfe_id}/{cean}"

    comando = f"""
N
q272
Q136,24

A120,10,0,2,1,1,N,"{item.get('basico','')[:30]}"
A120,35,0,4,1,1,N,"{item.get('loc_sistema','')}"
A120,75,0,2,1,1,N,"{item.get('conferente','')}"
A120,95,0,2,1,1,N,"{item.get('numero','')}/{item.get('serie','')}"
A120,115,0,2,1,1,N,"{item.get('created_at','')}"

B10,20,0,QR,2,3,M,0,"{url}"

P1
"""

    if preview or not printer:
        return jsonify({
            "modo": "preview",
            "item": item,
            "url": url,
            "comando": comando
        })

    try:
        imprimir_argox_raw(comando, printer)
        return jsonify({
            "modo": "impressao",
            "status": "ok",
            "printer": printer
        })
    except Exception as e:
        return jsonify({
            "status": "erro",
            "mensagem": str(e)
        }), 500

@app.route('/api/guarda/ranking', methods=['GET'])
def ranking_guarda():
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    filtro_log = ""
    filtro_erro = ""
    params_log = []
    params_erro = []

    if data_inicio and data_fim:
        filtro_log = "WHERE DATE(timestamp) BETWEEN %s AND %s"
        filtro_erro = "WHERE DATE(timestamp) BETWEEN %s AND %s"
        params_log = [data_inicio, data_fim]
        params_erro = [data_inicio, data_fim]

    cursor.execute(f"""
        SELECT 
            IFNULL(funcionario, 'SEM NOME') as funcionario,
            COUNT(*) as total_guardado
        FROM guarda_avulsa_log
        {filtro_log}
        GROUP BY funcionario
        ORDER BY total_guardado DESC
    """, params_log)

    ranking_guardado = cursor.fetchall()

    cursor.execute(f"""
        SELECT 
            IFNULL(funcionario, 'SEM NOME') as funcionario,
            COUNT(*) as total_erros
        FROM guarda_avulsa_erro
        {filtro_erro}
        GROUP BY funcionario
        ORDER BY total_erros ASC
    """, params_erro)

    ranking_erros = cursor.fetchall()

    pontos_guardado = {}
    pontos_erro = {}

    for i, item in enumerate(ranking_guardado):
        pontos_guardado[item['funcionario']] = max(10 - i, 1)

    for i, item in enumerate(ranking_erros):
        pontos_erro[item['funcionario']] = max(10 - i, 1)

    resultado = {}
    funcionarios = set(list(pontos_guardado.keys()) + list(pontos_erro.keys()))

    for f in funcionarios:
        resultado[f] = {
            "funcionario": f,
            "guardado": 0,
            "erros": 0,
            "pontos_guardado": pontos_guardado.get(f, 0),
            "pontos_erro": pontos_erro.get(f, 0),
            "total_pontos": 0
        }

    for item in ranking_guardado:
        resultado[item['funcionario']]["guardado"] = item["total_guardado"]

    for item in ranking_erros:
        resultado[item['funcionario']]["erros"] = item["total_erros"]

    for f in resultado:
        resultado[f]["total_pontos"] = (
            resultado[f]["pontos_guardado"] +
            resultado[f]["pontos_erro"]
        )

    ranking_final = sorted(
        resultado.values(),
        key=lambda x: x["total_pontos"],
        reverse=True
    )

    return {
        "ranking": ranking_final
    }, 200

@app.route('/api/guarda/bi', methods=['GET'])
def guarda_bi():
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    filtro_log = ""
    filtro_erro = ""
    params_log = []
    params_erro = []

    if data_inicio and data_fim:
        filtro_log = "WHERE DATE(g.data_guarda) BETWEEN %s AND %s"
        filtro_erro = "AND DATE(g.data_guarda) BETWEEN %s AND %s"
        params_log = [data_inicio, data_fim]
        params_erro = [data_inicio, data_fim]

    cursor.execute(f"""
        SELECT g.funcionario, g.data_guarda
        FROM guarda_avulsa_log g
        {filtro_log}
        ORDER BY g.funcionario, g.data_guarda
    """, params_log)

    logs = cursor.fetchall()

    from collections import defaultdict
    tempos = defaultdict(list)
    ultimo = {}

    for row in logs:
        f = row['funcionario']
        data = row['data_guarda']

        if f in ultimo:
            if data.date() == ultimo[f].date():
                diff = (data - ultimo[f]).total_seconds() / 60
                if 0 < diff <= 10:
                    tempos[f].append(diff)

        ultimo[f] = data

    media_tempo = {}
    for f in tempos:
        media_tempo[f] = round(sum(tempos[f]) / len(tempos[f]), 2) if tempos[f] else None

    cursor.execute(f"""
        SELECT 
            g.funcionario,
            COALESCE(MAX(f.nome), g.funcionario) as nome,
            COUNT(*) as acertos
        FROM guarda_avulsa_log g
        LEFT JOIN funcionarios_guarda f ON f.codigo = g.funcionario
        {filtro_log}
        GROUP BY g.funcionario
    """, params_log)

    acertos = cursor.fetchall()

    cursor.execute(f"""
        SELECT 
            g.funcionario,
            COUNT(*) as erros
        FROM guarda_avulsa_erro g
        WHERE 
            g.tipo = 'validation'
            AND g.mensagem LIKE '%Local incorreto%'
            {filtro_erro}
        GROUP BY g.funcionario
    """, params_erro)

    erros = cursor.fetchall()

    resultado = {}

    for a in acertos:
        resultado[a['funcionario']] = {
            "funcionario": a['funcionario'],
            "nome": a['nome'],
            "acertos": a['acertos'],
            "erros": 0,
            "media_tempo": media_tempo.get(a['funcionario'])
        }

    for e in erros:
        if e['funcionario'] not in resultado:
            resultado[e['funcionario']] = {
                "funcionario": e['funcionario'],
                "nome": e['funcionario'],
                "acertos": 0,
                "erros": e['erros'],
                "media_tempo": media_tempo.get(e['funcionario'])
            }
        else:
            resultado[e['funcionario']]["erros"] = e['erros']

    prod_sorted = sorted(resultado.values(), key=lambda x: x["acertos"], reverse=True)
    total = len(prod_sorted)

    for i, item in enumerate(prod_sorted):
        pontos = int((1 - (i / (total - 1))) * 100) if total > 1 else 100
        resultado[item['funcionario']]["pontos_prod"] = pontos

    erro_sorted = sorted(
        resultado.values(),
        key=lambda x: (x["erros"] / (x["acertos"] + x["erros"] + 1))
    )
    total = len(erro_sorted)

    for i, item in enumerate(erro_sorted):
        pontos = int((1 - (i / (total - 1))) * 100) if total > 1 else 100
        resultado[item['funcionario']]["pontos_erro"] = pontos

    for f in resultado:
        resultado[f]["pontos_tempo"] = 0

    tempo_validos = [x for x in resultado.values() if x["media_tempo"] is not None]
    tempo_sorted = sorted(tempo_validos, key=lambda x: x["media_tempo"])

    for i, item in enumerate(tempo_sorted):
        if i == 0:
            pontos = 3
        elif i == 1:
            pontos = 2
        elif i == 2:
            pontos = 1
        else:
            pontos = 0
        resultado[item['funcionario']]["pontos_tempo"] = pontos

    for f in resultado:
        ac = resultado[f]["acertos"]
        er = resultado[f]["erros"]
        total = ac + er
        taxa = (ac / total) * 100 if total > 0 else 0
        resultado[f]["taxa_acerto"] = round(taxa, 2)
        resultado[f]["pontos_qualidade"] = int(taxa)

    for f in resultado:
        acertos = resultado[f]["acertos"]
        resultado[f]["bonus"] = acertos // 100

    for f in resultado:
        r = resultado[f]
        r["score"] = (
            r["pontos_prod"] +
            r["pontos_erro"] +
            r["pontos_tempo"] +
            r["pontos_qualidade"]
        )
        r["score_total"] = r["score"] + r["bonus"]

    ranking = sorted(
        resultado.values(),
        key=lambda x: (x["score_total"], x["acertos"]),
        reverse=True
    )

    return {
        "ranking": ranking
    }, 200

@app.route('/api/guarda/desempenho', methods=['GET'])
def desempenho_guardadores():
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    filtro = ""
    params = []

    if data_inicio and data_fim:
        filtro = "WHERE DATE(data_guarda) BETWEEN %s AND %s"
        params = [data_inicio, data_fim]

    cursor.execute(f"""
        SELECT 
            IFNULL(funcionario, 'SEM NOME') as funcionario,
            COUNT(*) as acertos
        FROM guarda_avulsa_log
        {filtro}
        GROUP BY funcionario
    """, params)

    acertos = cursor.fetchall()

    cursor.execute(f"""
        SELECT 
            IFNULL(funcionario, 'SEM NOME') as funcionario,
            COUNT(*) as erros
        FROM guarda_avulsa_erro
        {filtro}
        GROUP BY funcionario
    """, params)

    erros = cursor.fetchall()

    resultado = {}

    for item in acertos:
        f = item['funcionario']
        resultado[f] = {
            "funcionario": f,
            "acertos": item['acertos'],
            "erros": 0,
            "total": 0,
            "taxa_acerto": 0,
            "taxa_erro": 0
        }

    for item in erros:
        f = item['funcionario']
        if f not in resultado:
            resultado[f] = {
                "funcionario": f,
                "acertos": 0,
                "erros": item['erros'],
                "total": 0,
                "taxa_acerto": 0,
                "taxa_erro": 0
            }
        else:
            resultado[f]["erros"] = item['erros']

    for f in resultado:
        total = resultado[f]["acertos"] + resultado[f]["erros"]
        resultado[f]["total"] = total
        if total > 0:
            resultado[f]["taxa_acerto"] = round((resultado[f]["acertos"] / total) * 100, 2)
            resultado[f]["taxa_erro"] = round((resultado[f]["erros"] / total) * 100, 2)

    ranking = sorted(
        resultado.values(),
        key=lambda x: (x["taxa_acerto"], x["acertos"]),
        reverse=True
    )

    return {
        "desempenho": ranking
    }, 200


@app.route('/api/guarda/analise_funcionario', methods=['GET'])
def analise_funcionario_guarda():
    mysql_conn = None
    cursor = None

    funcionario = request.args.get('funcionario')
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    if not funcionario or not data_inicio or not data_fim:
        return jsonify({
            "erro": "Informe funcionario, data_inicio e data_fim."
        }), 400

    try:
        inicio = datetime.strptime(data_inicio, "%Y-%m-%d")
        fim = datetime.strptime(data_fim, "%Y-%m-%d")
    except ValueError:
        return jsonify({
            "erro": "Datas inválidas. Utilize YYYY-MM-DD."
        }), 400

    if inicio > fim:
        return jsonify({
            "erro": "A data_inicio não pode ser maior que data_fim."
        }), 400

    # =========================================================
    # HELPERS
    # =========================================================

    def normalizar_local(valor):
        if valor is None:
            return ""

        return re.sub(
            r'\s+',
            '',
            str(valor)
        ).upper()

    def normalizar_barcode(valor):
        if valor is None:
            return None

        barcode = str(valor).strip()

        return barcode if barcode else None

    def normalizar_tipo_ocorrencia(valor):
        return str(valor or "").strip().upper()

    def extrair_texto_erro(mensagem, detalhes):
        texto_mensagem = str(mensagem or "")
        texto_detalhes = ""

        if detalhes:
            try:
                dados = (
                    json.loads(detalhes)
                    if isinstance(detalhes, str)
                    else detalhes
                )

                if isinstance(dados, dict):
                    texto_detalhes = str(
                        dados.get("info", "") or ""
                    )
                else:
                    texto_detalhes = str(dados or "")

            except (json.JSONDecodeError, TypeError):
                texto_detalhes = str(detalhes or "")

        return f"{texto_detalhes} {texto_mensagem}".strip()

    def extrair_barcode(mensagem, detalhes):
        texto = extrair_texto_erro(mensagem, detalhes)

        match = re.search(
            r'barcode\s*:\s*(\d+)',
            texto,
            re.IGNORECASE
        )

        if match:
            return match.group(1)

        match = re.search(
            r'c[oó]digo\s+(\d+)',
            texto,
            re.IGNORECASE
        )

        if match:
            return match.group(1)

        return None

    def extrair_locais(mensagem, detalhes):
        texto = extrair_texto_erro(mensagem, detalhes)

        esperado = None
        lido = None

        # Formato:
        # Esperado: A01, Lido: B02
        match = re.search(
            r'Esperado\s*:\s*(.*?)\s*,\s*Lido\s*:\s*(.*?)(?:$|[,;])',
            texto,
            re.IGNORECASE
        )

        if match:
            esperado = match.group(1).strip()
            lido = match.group(2).strip()

        # Formato alternativo:
        # local do sistema (A01), local informado (B02)
        if not esperado or not lido:
            match = re.search(
                r'local\s+do\s+sistema\s*\((.*?)\).*?'
                r'local\s+informado\s*\((.*?)\)',
                texto,
                re.IGNORECASE
            )

            if match:
                esperado = match.group(1).strip()
                lido = match.group(2).strip()

        if esperado is not None:
            esperado = esperado.strip()

        if lido is not None:
            lido = lido.strip()

        return esperado, lido

    def locais_validos(local_informado, local_sistema):
        informado = normalizar_local(local_informado)
        sistema = normalizar_local(local_sistema)

        if not informado or not sistema:
            return False

        return informado == sistema

    def percentual(numerador, denominador):
        if denominador <= 0:
            return 0

        return round(
            (numerador / denominador) * 100,
            2
        )

    def calcular_mediana(valores):
        if not valores:
            return None

        valores_ordenados = sorted(valores)
        n = len(valores_ordenados)
        meio = n // 2

        if n % 2:
            return round(valores_ordenados[meio], 2)

        return round(
            (
                valores_ordenados[meio - 1]
                + valores_ordenados[meio]
            ) / 2,
            2
        )

    # =========================================================
    # CONSULTAS
    # =========================================================

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # -----------------------------------------------------
        # GUARDAS
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                id,
                codigo_barras,
                descricao,
                quantidade,
                tipo_guarda,
                local_informado,
                local_sistema,
                conferido,
                funcionario,
                observacoes,
                data_guarda
            FROM guarda_avulsa_log
            WHERE funcionario = %s
              AND data_guarda >= %s
              AND data_guarda < DATE_ADD(%s, INTERVAL 1 DAY)
            ORDER BY data_guarda ASC, id ASC
        """, (
            funcionario,
            data_inicio,
            data_fim
        ))

        guardas = cursor.fetchall()

        # -----------------------------------------------------
        # OCORRÊNCIAS
        # -----------------------------------------------------

        cursor.execute("""
            SELECT
                id,
                `timestamp`,
                tipo,
                mensagem,
                detalhes,
                funcionario
            FROM guarda_avulsa_erro
            WHERE funcionario = %s
              AND `timestamp` >= %s
              AND `timestamp` < DATE_ADD(%s, INTERVAL 1 DAY)
            ORDER BY `timestamp` ASC, id ASC
        """, (
            funcionario,
            data_inicio,
            data_fim
        ))

        ocorrencias_db = cursor.fetchall()

    except Exception:
        app.logger.exception(
            "Erro ao consultar análise de guardas do funcionário."
        )

        return jsonify({
            "erro": "Erro ao consultar dados da análise de guardas."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()

    # =========================================================
    # CLASSIFICAÇÃO DAS OCORRÊNCIAS
    # =========================================================

    # Somente DIVERGENCIA_LOCAL é erro operacional.
    erros_operacionais_db = [
        e for e in ocorrencias_db
        if normalizar_tipo_ocorrencia(e["tipo"])
        == "DIVERGENCIA_LOCAL"
    ]

    # Todo tipo diferente de DIVERGENCIA_LOCAL é técnico.
    ocorrencias_tecnicas_db = [
        e for e in ocorrencias_db
        if normalizar_tipo_ocorrencia(e["tipo"])
        != "DIVERGENCIA_LOCAL"
    ]

    ocorrencias_por_tipo = defaultdict(int)

    for e in ocorrencias_db:
        tipo = normalizar_tipo_ocorrencia(e["tipo"])
        ocorrencias_por_tipo[tipo or "TIPO_NAO_IDENTIFICADO"] += 1

    total_ocorrencias_registradas = len(ocorrencias_db)
    total_ocorrencias_tecnicas = len(ocorrencias_tecnicas_db)

    total_barcode_nao_encontrado = sum(
        1
        for e in ocorrencias_tecnicas_db
        if normalizar_tipo_ocorrencia(e["tipo"])
        == "BARCODE_NAO_ENCONTRADO"
    )

    # =========================================================
    # PREPARAÇÃO DAS GUARDAS
    # =========================================================

    guardas_por_barcode = defaultdict(list)

    total_quantidade = 0

    guardas_corretas = 0
    guardas_divergentes = 0
    guardas_sem_conferencia = 0

    guardas_sem_local = 0
    guardas_com_local = 0

    guardas_corretas_conferidas = 0
    guardas_divergentes_conferidas = 0

    guardas_por_dia = defaultdict(lambda: {
        "guardas": 0,
        "quantidade": 0,
        "corretas": 0,
        "divergentes": 0,
        "sem_conferencia": 0,
        "sem_local": 0,
        "erros": 0,
        "erros_corrigidos": 0
    })

    produtos = defaultdict(lambda: {
        "codigo_barras": "",
        "descricao": "",
        "guardas": 0,
        "guardas_corretas": 0,
        "guardas_divergentes": 0,
        "quantidade": 0,
        "erros": 0,
        "erros_corrigidos": 0
    })

    locais = defaultdict(lambda: {
        "local": "",
        "guardas": 0,
        "guardas_corretas": 0,
        "guardas_divergentes": 0,
        "erros": 0,
        "erros_corrigidos": 0
    })

    guardas_formatadas = []

    for g in guardas:
        barcode = normalizar_barcode(g["codigo_barras"])

        local_informado = g["local_informado"]
        local_sistema = g["local_sistema"]

        correta = locais_validos(
            local_informado,
            local_sistema
        )

        local_valido = (
            bool(normalizar_local(local_informado))
            and bool(normalizar_local(local_sistema))
        )

        data = g["data_guarda"]
        dia = data.strftime("%Y-%m-%d")

        qtd = float(g["quantidade"] or 0)
        conferido = bool(g["conferido"])

        total_quantidade += qtd

        if local_valido:
            guardas_com_local += 1
        else:
            guardas_sem_local += 1

        if correta:
            guardas_corretas += 1
        else:
            guardas_divergentes += 1

        if conferido:
            if correta:
                guardas_corretas_conferidas += 1
            else:
                guardas_divergentes_conferidas += 1
        else:
            guardas_sem_conferencia += 1

        guardas_por_dia[dia]["guardas"] += 1
        guardas_por_dia[dia]["quantidade"] += qtd

        if correta:
            guardas_por_dia[dia]["corretas"] += 1
        else:
            guardas_por_dia[dia]["divergentes"] += 1

        if not conferido:
            guardas_por_dia[dia]["sem_conferencia"] += 1

        if not local_valido:
            guardas_por_dia[dia]["sem_local"] += 1

        if barcode:
            produtos[barcode]["codigo_barras"] = barcode
            produtos[barcode]["descricao"] = g["descricao"] or ""
            produtos[barcode]["guardas"] += 1
            produtos[barcode]["quantidade"] += qtd

            if correta:
                produtos[barcode]["guardas_corretas"] += 1
            else:
                produtos[barcode]["guardas_divergentes"] += 1

        local_chave = (
            str(local_informado).strip()
            if local_informado is not None
            and str(local_informado).strip()
            else "LOCAL NÃO INFORMADO"
        )

        locais[local_chave]["local"] = local_chave
        locais[local_chave]["guardas"] += 1

        if correta:
            locais[local_chave]["guardas_corretas"] += 1
        else:
            locais[local_chave]["guardas_divergentes"] += 1

        registro = {
            "id": g["id"],
            "codigo_barras": barcode,
            "descricao": g["descricao"],
            "quantidade": qtd,
            "tipo_guarda": g["tipo_guarda"],
            "local_informado": local_informado,
            "local_sistema": local_sistema,
            "correta": correta,
            "local_valido": local_valido,
            "conferido": conferido,
            "observacoes": g["observacoes"],
            "data_guarda": data.strftime("%Y-%m-%d %H:%M:%S")
        }

        guardas_formatadas.append(registro)

        if barcode:
            guardas_por_barcode[barcode].append({
                **registro,
                "_datetime": data,
                "_utilizada_correcao": False
            })

    # =========================================================
    # PREPARAÇÃO DOS ERROS OPERACIONAIS
    # =========================================================

    erros_formatados = []
    ocorrencias_tecnicas_formatadas = []

    total_erros_corrigidos = 0
    total_erros_sem_correcao = 0
    total_erros_sem_barcode = 0
    total_erros_sem_local_identificado = 0

    tempo_correcao_minutos = []

    erros_por_tipo = defaultdict(int)
    erros_por_barcode = defaultdict(int)
    erros_por_local = defaultdict(int)

    # ---------------------------------------------------------
    # ERROS OPERACIONAIS
    # Somente DIVERGENCIA_LOCAL
    # ---------------------------------------------------------

    for e in erros_operacionais_db:
        timestamp = e["timestamp"]

        barcode = extrair_barcode(
            e["mensagem"],
            e["detalhes"]
        )

        esperado, lido = extrair_locais(
            e["mensagem"],
            e["detalhes"]
        )

        esperado_normalizado = normalizar_local(esperado)

        erro = {
            "id": e["id"],
            "tipo": e["tipo"],
            "mensagem": e["mensagem"],
            "detalhes": e["detalhes"],
            "codigo_barras": barcode,
            "local_esperado": esperado,
            "local_informado": lido,
            "data": timestamp.strftime("%Y-%m-%d"),
            "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "corrigido": False,
            "correcao": None,
            "tempo_correcao_minutos": None,
            "recuperacao_confirmada": False,
            "motivo_sem_recuperacao": None
        }

        tipo = normalizar_tipo_ocorrencia(e["tipo"])
        erros_por_tipo[tipo] += 1

        if barcode:
            erros_por_barcode[barcode] += 1
        else:
            total_erros_sem_barcode += 1

        if lido:
            erros_por_local[lido] += 1

        if not esperado or not lido:
            total_erros_sem_local_identificado += 1

        # -----------------------------------------------------
        # RECUPERAÇÃO CONSERVADORA
        #
        # Confirma somente se:
        # 1. O erro possui barcode
        # 2. O erro possui local esperado
        # 3. Existe guarda posterior do mesmo produto
        # 4. A guarda possui locais preenchidos
        # 5. A guarda está correta
        # 6. A guarda está no local esperado pelo erro
        # 7. A guarda não foi usada em outra recuperação
        # -----------------------------------------------------

        guardas_candidatas = (
            guardas_por_barcode.get(barcode, [])
            if barcode
            else []
        )

        recuperacao_confirmada = False

        for g in guardas_candidatas:
            if g["_utilizada_correcao"]:
                continue

            if g["_datetime"] <= timestamp:
                continue

            if not g["local_valido"]:
                continue

            if not g["correta"]:
                continue

            if not esperado_normalizado:
                continue

            local_informado_correcao = normalizar_local(
                g["local_informado"]
            )

            local_sistema_correcao = normalizar_local(
                g["local_sistema"]
            )

            if (
                local_informado_correcao != esperado_normalizado
                or local_sistema_correcao != esperado_normalizado
            ):
                continue

            g["_utilizada_correcao"] = True

            delta = (
                g["_datetime"] - timestamp
            ).total_seconds() / 60

            erro["corrigido"] = True
            erro["recuperacao_confirmada"] = True

            erro["correcao"] = {
                "guarda_id": g["id"],
                "codigo_barras": g["codigo_barras"],
                "descricao": g["descricao"],
                "local_informado": g["local_informado"],
                "local_sistema": g["local_sistema"],
                "quantidade": g["quantidade"],
                "data_guarda": g["data_guarda"]
            }

            erro["tempo_correcao_minutos"] = round(
                delta,
                2
            )

            total_erros_corrigidos += 1
            tempo_correcao_minutos.append(delta)

            guardas_por_dia[erro["data"]]["erros_corrigidos"] += 1

            if barcode:
                produtos[barcode]["erros_corrigidos"] += 1

            if lido:
                locais[lido]["erros_corrigidos"] += 1

            recuperacao_confirmada = True
            break

        if not recuperacao_confirmada:
            total_erros_sem_correcao += 1

            if not barcode:
                erro["motivo_sem_recuperacao"] = (
                    "Erro sem código de barras identificável."
                )
            elif not esperado_normalizado:
                erro["motivo_sem_recuperacao"] = (
                    "Não foi possível identificar o local esperado "
                    "para confirmar a recuperação."
                )
            else:
                erro["motivo_sem_recuperacao"] = (
                    "Não foi encontrada uma guarda corretiva "
                    "compatível posterior ao erro."
                )

        if barcode:
            produtos[barcode]["codigo_barras"] = barcode
            produtos[barcode]["erros"] += 1

        if lido:
            locais[lido]["local"] = lido
            locais[lido]["erros"] += 1

        guardas_por_dia[erro["data"]]["erros"] += 1

        erros_formatados.append(erro)

    # ---------------------------------------------------------
    # OCORRÊNCIAS TÉCNICAS
    # Não entram nos indicadores de produtividade
    # ---------------------------------------------------------

    for e in ocorrencias_tecnicas_db:
        timestamp = e["timestamp"]

        barcode = extrair_barcode(
            e["mensagem"],
            e["detalhes"]
        )

        esperado, lido = extrair_locais(
            e["mensagem"],
            e["detalhes"]
        )

        ocorrencias_tecnicas_formatadas.append({
            "id": e["id"],
            "tipo": e["tipo"],
            "mensagem": e["mensagem"],
            "detalhes": e["detalhes"],
            "codigo_barras": barcode,
            "local_esperado": esperado,
            "local_informado": lido,
            "data": timestamp.strftime("%Y-%m-%d"),
            "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S")
        })

    # =========================================================
    # INDICADORES GERAIS
    # =========================================================

    total_guardas = len(guardas)

    # Somente divergências de local são erros operacionais.
    total_erros = len(erros_operacionais_db)

    # Não somamos ocorrências técnicas ao total de operações.
    total_operacoes = total_guardas + total_erros

    taxa_acerto = percentual(
        guardas_corretas,
        total_guardas
    )

    taxa_acerto_conferidas = percentual(
        guardas_corretas_conferidas,
        guardas_corretas_conferidas
        + guardas_divergentes_conferidas
    )

    taxa_recuperacao = percentual(
        total_erros_corrigidos,
        total_erros
    )

    taxa_divergencia_guarda = percentual(
        guardas_divergentes,
        total_guardas
    )

    taxa_divergencia_conferidas = percentual(
        guardas_divergentes_conferidas,
        guardas_corretas_conferidas
        + guardas_divergentes_conferidas
    )

    taxa_guardas_sem_conferencia = percentual(
        guardas_sem_conferencia,
        total_guardas
    )

    taxa_guardas_sem_local = percentual(
        guardas_sem_local,
        total_guardas
    )

    taxa_erros_por_guarda = percentual(
        total_erros,
        total_guardas
    )

    tempo_medio_correcao = (
        sum(tempo_correcao_minutos)
        / len(tempo_correcao_minutos)
        if tempo_correcao_minutos
        else None
    )

    tempo_minimo_correcao = (
        min(tempo_correcao_minutos)
        if tempo_correcao_minutos
        else None
    )

    tempo_maximo_correcao = (
        max(tempo_correcao_minutos)
        if tempo_correcao_minutos
        else None
    )

    tempo_mediano_correcao = calcular_mediana(
        tempo_correcao_minutos
    )

    # =========================================================
    # EVOLUÇÃO DIÁRIA
    # =========================================================

    evolucao_diaria = []

    dia_atual = inicio.date()
    fim_dia = fim.date()

    while dia_atual <= fim_dia:
        dia_str = dia_atual.strftime("%Y-%m-%d")

        dados = guardas_por_dia[dia_str]

        qtd_guardas = dados["guardas"]
        qtd_erros = dados["erros"]

        evolucao_diaria.append({
            "data": dia_str,
            "guardas": qtd_guardas,
            "quantidade": round(
                dados["quantidade"],
                2
            ),
            "guardas_corretas": dados["corretas"],
            "guardas_divergentes": dados["divergentes"],
            "guardas_sem_conferencia": dados["sem_conferencia"],
            "guardas_sem_local": dados["sem_local"],
            "erros": qtd_erros,
            "erros_corrigidos": dados["erros_corrigidos"],
            "taxa_acerto": percentual(
                dados["corretas"],
                qtd_guardas
            ),
            "taxa_recuperacao": percentual(
                dados["erros_corrigidos"],
                qtd_erros
            )
        })

        dia_atual += timedelta(days=1)

    # =========================================================
    # PRODUTOS PROBLEMÁTICOS
    # =========================================================

    produtos_problematicos = sorted(
        [
            {
                **p,
                "taxa_erros": percentual(
                    p["erros"],
                    p["guardas"]
                ),
                "taxa_divergencia": percentual(
                    p["guardas_divergentes"],
                    p["guardas"]
                ),
                "taxa_recuperacao": percentual(
                    p["erros_corrigidos"],
                    p["erros"]
                )
            }
            for p in produtos.values()
            if p["erros"] > 0
        ],
        key=lambda x: x["erros"],
        reverse=True
    )

    # =========================================================
    # LOCAIS PROBLEMÁTICOS
    # =========================================================

    locais_problematicos = sorted(
        [
            {
                **l,
                "taxa_erros": percentual(
                    l["erros"],
                    l["guardas"]
                ),
                "taxa_divergencia": percentual(
                    l["guardas_divergentes"],
                    l["guardas"]
                ),
                "taxa_recuperacao": percentual(
                    l["erros_corrigidos"],
                    l["erros"]
                )
            }
            for l in locais.values()
            if l["erros"] > 0
        ],
        key=lambda x: x["erros"],
        reverse=True
    )

    # =========================================================
    # RESUMO
    # =========================================================

    resumo = {
        "total_guardas": total_guardas,
        "total_quantidade": round(total_quantidade, 2),

        # Erros operacionais reais: DIVERGENCIA_LOCAL
        "total_erros": total_erros,
        "total_operacoes": total_operacoes,

        "guardas_corretas": guardas_corretas,
        "guardas_divergentes": guardas_divergentes,
        "guardas_sem_conferencia": guardas_sem_conferencia,

        "taxa_acerto": taxa_acerto,
        "taxa_divergencia_guarda": taxa_divergencia_guarda,

        "erros_corrigidos": total_erros_corrigidos,
        "erros_sem_correcao_identificada": total_erros_sem_correcao,
        "taxa_recuperacao": taxa_recuperacao,

        "tempo_medio_correcao_minutos": (
            round(tempo_medio_correcao, 2)
            if tempo_medio_correcao is not None
            else None
        ),

        "guardas_com_local": guardas_com_local,
        "guardas_sem_local": guardas_sem_local,

        "guardas_corretas_conferidas": guardas_corretas_conferidas,
        "guardas_divergentes_conferidas": guardas_divergentes_conferidas,

        "taxa_acerto_conferidas": taxa_acerto_conferidas,
        "taxa_divergencia_conferidas": taxa_divergencia_conferidas,

        "taxa_guardas_sem_conferencia": taxa_guardas_sem_conferencia,
        "taxa_guardas_sem_local": taxa_guardas_sem_local,

        "taxa_erros_por_guarda": taxa_erros_por_guarda,

        # Contagens técnicas separadas
        "total_ocorrencias_registradas": total_ocorrencias_registradas,
        "total_ocorrencias_tecnicas": total_ocorrencias_tecnicas,
        "total_barcode_nao_encontrado": total_barcode_nao_encontrado,

        # Estas métricas consideram apenas erros operacionais.
        "total_erros_sem_barcode": total_erros_sem_barcode,
        "total_erros_sem_local_identificado": total_erros_sem_local_identificado,

        "tempo_minimo_correcao_minutos": (
            round(tempo_minimo_correcao, 2)
            if tempo_minimo_correcao is not None
            else None
        ),

        "tempo_maximo_correcao_minutos": (
            round(tempo_maximo_correcao, 2)
            if tempo_maximo_correcao is not None
            else None
        ),

        "tempo_mediano_correcao_minutos": tempo_mediano_correcao,

        "total_guardas_analisadas": total_guardas,
        "total_erros_analisados": total_erros
    }

    # =========================================================
    # FINALIZAÇÃO
    # =========================================================

    return jsonify({
        "funcionario": funcionario,
        "periodo": {
            "data_inicio": data_inicio,
            "data_fim": data_fim
        },
        "resumo": resumo,
        "guardas": guardas_formatadas,

        # Somente divergências de local.
        "erros": erros_formatados,

        # Ocorrências técnicas, sem impacto na produtividade.
        "ocorrencias_tecnicas": ocorrencias_tecnicas_formatadas,

        "evolucao_diaria": evolucao_diaria,

        # Tipos de erro operacional.
        "erros_por_tipo": [
            {
                "tipo": k,
                "total": v
            }
            for k, v in sorted(
                erros_por_tipo.items(),
                key=lambda x: x[1],
                reverse=True
            )
        ],

        # Todos os tipos registrados, incluindo técnicos.
        "ocorrencias_por_tipo": [
            {
                "tipo": k,
                "total": v
            }
            for k, v in sorted(
                ocorrencias_por_tipo.items(),
                key=lambda x: x[1],
                reverse=True
            )
        ],

        "produtos_problematicos": produtos_problematicos,
        "locais_problematicos": locais_problematicos
    }), 200


@app.route('/api/nfe/atualizarbarras/<nfe_id>/<id>', methods=['PUT'])
def atualizar_item_id(nfe_id, id):
    request_id = str(uuid.uuid4())[:8]
    mysql_conn = None
    cursor = None

    try:
        logger.info(f"[{request_id}] Atualizando item ID={id} da NFE={nfe_id}")

        data = request.json or {}
        if not data:
            return jsonify({'erro': 'Nenhum dado enviado'}), 400

        if 'cean' not in data:
            return jsonify({'erro': 'Campo cean é obrigatório'}), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        sql = """
            UPDATE nfe_item
            SET cean = %s
            WHERE id = %s AND nfe_id = %s
            AND (cean IS NULL OR cean = 'SEM GTIN')
        """

        cursor.execute(sql, (data['cean'], id, nfe_id))

        if cursor.rowcount == 0:
            return jsonify({'erro': 'Item não encontrado ou já possui CEAN'}), 404

        mysql_conn.commit()

        invalidar_cache_prefix("/api/dashboard")
        invalidar_cache_prefix("/api/notas")
        invalidar_cache_prefix(f"/api/nfe/item/{id}")

        return jsonify({
            'status': 'success',
            'mensagem': 'CEAN atualizado com sucesso'
        }), 200

    except Exception as e:
        logger.error(f"[{request_id}] ERRO: {e}", exc_info=True)
        return jsonify({'erro': 'Erro ao atualizar item'}), 500

    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()

@app.route('/api/nfe/item/<codire>', methods=['GET'])
#@cached(ttl=30)
def obter_item_por_codire(codire):
    request_id = str(uuid.uuid4())[:8]
    mysql_conn = None
    cursor = None
    try:
        #logger.info(f"[{request_id}] Buscando item codire={codire}")

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM nfe_item WHERE codire = %s AND status_item IN ('PENDENTE', 'ITEN_CONFERIDO' , 'CONFERIDO _PARCIAL') ",
            (codire,)
        )

        itens = cursor.fetchall()

        if not itens:
            return jsonify({'erro': 'Item não encontrado'}), 404

        return jsonify({
            'status': 'success',
            'total': len(itens),
            'itens': itens
        }), 200

    except Exception as e:
        logger.error(f"[{request_id}] ERRO: {e}", exc_info=True)
        return jsonify({'erro': 'Erro ao buscar item'}), 500
    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()

@app.route('/condicionais_com_itens', methods=['GET'])
@cached(ttl=30)
def get_condicionais_com_itens():
    connection = None
    cursor = None
    try:
        connection = get_pg_connection()
        cursor = connection.cursor()
        set_pg_timeout(cursor, 10)
        # Query atualizada para incluir p.basico
        query = '''
        SELECT 
            c.descri,
            v.descri AS vended_nome,
            cp.cliente,
            cp.nronff,
            cp.serie,
            cp.hrnota,
            cp.dtnota,
            cp.vended,
            cp.cidade,
            cp.planil,
            p.codigo,
            ce.quanti,
            p.marca,
            p.descr1,
            p.codire,
            p.basico,
            r.localiza,
            es.qtatua,
            px.status AS status_pix,
            px.valor AS valor_pix
        FROM pccmennf cp
        INNER JOIN pccdcli0 c ON c.codigo = cp.cliente
        LEFT JOIN pccdcli0 v ON v.codigo = cp.vended
        INNER JOIN pccmces0 ce ON ce.planil = cp.planil
        INNER JOIN pccdite0 p ON p.codigo = ce.item
        INNER JOIN estoque_saldo_atual es ON es.item = p.codigo AND es.empfil = '0001'
        LEFT JOIN LATERAL (
            SELECT localiza FROM pccdloc0 WHERE item = p.codigo LIMIT 1
        ) r ON true
        LEFT JOIN pccmorc0 o ON o.nronff = cp.nronff AND o.empfil = cp.empfil
        LEFT JOIN pix_payparts px ON px.tipodav = 'C'
            AND px.empfil = cp.empfil
            AND (
                (TRIM(px.nrodocumento) = TRIM(o.pedido) AND TRIM(px.serie) = o.serie_orc::text)
                OR (TRIM(px.nrodocumento) = TRIM(cp.nronff) AND TRIM(px.serie) = TRIM(cp.serie))
            )
        WHERE 
            cp.status = 'A'
            AND cp.serie = 'COND'
            AND cp.empfil = '0001'
            AND UPPER(TRIM(cp.cidade)) IN ('JOINVILLE','ARAQUARI')
            AND cp.dtnota = CURRENT_DATE
        ORDER BY cp.hrnota ASC;
        '''
        cursor.execute(query)
        rows = cursor.fetchall()
        if not rows:
            return jsonify({"message": "Nenhum resultado encontrado"}), 404
        columns = [desc[0] for desc in cursor.description]
        row_dicts = [dict(zip(columns, r)) for r in rows]
        keys = list(set((rd.get("nronff").strip() if rd.get("nronff") else "", str(rd.get("serie")).strip() if rd.get("serie") is not None else "") for rd in row_dicts if rd.get("nronff")))
        
        mysql_statuses = {}
        if keys:
            mysql_conn = None
            mysql_cursor = None
            try:
                mysql_conn = get_mysql_connection()
                mysql_cursor = mysql_conn.cursor()
                where_clause = " OR ".join(["(pedido = %s AND serie = %s)"] * len(keys))
                mysql_query = f"SELECT pedido, serie, status_separacao_conferencia, separador_nome FROM controle_separacao WHERE {where_clause}"
                params = []
                for p, s in keys:
                    params.extend([p, s])
                mysql_cursor.execute(mysql_query, params)
                mysql_rows = mysql_cursor.fetchall()
                for m_row in mysql_rows:
                    p = m_row[0].strip() if m_row[0] else ""
                    s = m_row[1].strip() if m_row[1] else ""
                    mysql_statuses[(p, s)] = {
                        "status": m_row[2],
                        "separador_nome": m_row[3]
                    }
            except Exception as e:
                logger.error(f"Erro ao obter status da separacao no MySQL em guarda: {e}")
            finally:
                if mysql_cursor:
                    mysql_cursor.close()
                if mysql_conn:
                    release_mysql_connection(mysql_conn)

        def convert_time(obj):
            if isinstance(obj, time):
                return obj.strftime('%H:%M:%S')
            return obj
        def to_float(value):
            try:
                return float(value)
            except:
                return 0
        dados = defaultdict(lambda: {
            "descri": "", "cliente": "", "nronff": "", "serie": "",
            "hrnota": "", "dtnota": "", "vended": "", "vended_nome": "",
            "cidade": "", "planil": "", "pagamento_via_pix": "Não",
            "status_pix": None, "valor_pix": None, "status_separacao": 0,
            "separador_nome": None, "itens": []
        })
        for row_dict in row_dicts:
            nota = row_dict.get("nronff")
            if not nota:
                continue

            key = (nota.strip(), str(row_dict.get("serie")).strip() if row_dict.get("serie") is not None else "")
            mysql_data = mysql_statuses.get(key, {})
            status_separacao = mysql_data.get("status", 0)
            separador_nome = mysql_data.get("separador_nome", None)

            if status_separacao == 5:
                continue

            dados[nota]["descri"] = row_dict.get("descri")
            dados[nota]["cliente"] = row_dict.get("cliente")
            dados[nota]["nronff"] = row_dict.get("nronff")
            dados[nota]["serie"] = row_dict.get("serie")
            dados[nota]["hrnota"] = convert_time(row_dict.get("hrnota"))
            dados[nota]["dtnota"] = row_dict.get("dtnota").isoformat() if row_dict.get("dtnota") else None
            dados[nota]["vended"] = row_dict.get("vended")
            dados[nota]["vended_nome"] = row_dict.get("vended_nome")
            dados[nota]["cidade"] = row_dict.get("cidade")
            dados[nota]["planil"] = row_dict.get("planil")
            dados[nota]["pagamento_via_pix"] = "Sim" if row_dict.get("status_pix") is not None else "Não"
            dados[nota]["status_pix"] = row_dict.get("status_pix").strip() if row_dict.get("status_pix") is not None else None
            dados[nota]["valor_pix"] = to_float(row_dict.get("valor_pix")) if row_dict.get("valor_pix") is not None else None
            dados[nota]["status_separacao"] = status_separacao
            dados[nota]["separador_nome"] = separador_nome

            # Adicionado "basico" no dicionário de itens retornado
            dados[nota]["itens"].append({
                "item": row_dict.get("codigo"),
                "quanti": to_float(row_dict.get("quanti")),
                "estoque": to_float(row_dict.get("qtatua")),
                "marca": row_dict.get("marca"),
                "descr1": row_dict.get("descr1"),
                "codire": row_dict.get("codire"),
                "basico": row_dict.get("basico"),
                "localiza": row_dict.get("localiza")
            })
        return jsonify(list(dados.values())), 200
    except Exception as e:
        logger.error(f"Erro condicionais: {e}", exc_info=True)
        return jsonify({"error": "Erro ao obter condicionais com itens"}), 500
    finally:
        if cursor:
            cursor.close()
        if connection:
            release_pg_connection(connection)




@app.route("/api/dashboard/itens_nao_guardados", methods=['GET'])
#@cached(ttl=30)
def itens_nao_guardados():
    try:
        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT                  
                cod_produto, descricao, unidade_comercial AS unidade_medida,
                quantidade_comercial AS quantidade, localizacao, conferente AS conferente_caixa,
                guardador, retirado AS retirado_caixa, status,
                DATE_FORMAT(created_at, '%d-%m-%Y') AS data_importacao,
                cean AS codigo_de_barras, qtd_conferida, qtd_retirada AS qtd_retirada_caixa,
                loc_sistema AS localizacao_sistema
            FROM nfe_item            
            WHERE (status IS NULL OR status != 'GUARDADO')
            ORDER BY created_at DESC
        """)

        itens = mysql_cursor.fetchall()
        return jsonify(itens)
    except Exception as e:
        logger.error(f"Erro itens não guardados: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route('/api/nfe/atualizar_por_nfe/<serie>/<numero>', methods=['POST', 'PUT'])
@requer_correcao_nfe
def atualizar_por_nfe(serie, numero, funcionario=None):

    request_id = str(uuid.uuid4())[:8]
    mysql_conn = None
    cursor = None

    try:
        logger.info(
            f"[{request_id}] Funcionário {funcionario['codigo']} "
            f"atualizando NF-e {serie}/{numero}"
        )

        data = request.json or {}

        campos_update = {}

        if 'localizacao' in data:
            campos_update['ni.pallets'] = data['localizacao']

        if 'observacao' in data:
            campos_update['observacao'] = data['observacao']

        if 'conferente' in data:
            campos_update['ni.conferente'] = data['conferente']

        if 'retirado' in data:
            campos_update['ni.retirado'] = data['retirado']

        if 'status' in data:
            campos_update['ni.status'] = data['status']

        if 'origem' in data:
            campos_update['origem'] = data['origem']

        if 'etiqueta' in data:
            campos_update['etiqueta'] = data['etiqueta']

        if not campos_update:
            return jsonify({
                'erro': 'Nenhum campo para atualizar'
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        set_clause = ", ".join(
            [f"{campo} = %s" for campo in campos_update.keys()]
        )

        valores = list(campos_update.values())

        query = f"""
            UPDATE nfe_item ni
            INNER JOIN nfe n ON ni.nfe_id = n.id
            SET {set_clause}
            WHERE n.serie = %s
              AND n.numero = %s
        """

        valores.extend([serie, numero])

        cursor.execute(query, valores)

        linhas_afetadas = cursor.rowcount

        if data.get('etiqueta') == 'Gravada':
            cursor.execute("""
                UPDATE nfe
                SET data_gravacao = CURRENT_TIMESTAMP
                WHERE serie = %s
                AND numero = %s
            """, (
                serie,
                numero
            ))

        mysql_conn.commit()

        if linhas_afetadas == 0:
            return jsonify({
                'erro': 'NF-e não encontrada'
            }), 404

        invalidar_cache_prefix("/api/notas")
        invalidar_cache_prefix("/api/dashboard")

        return jsonify({
            'status': 'success',
            'mensagem': 'Itens atualizados',
            'linhas_afetadas': linhas_afetadas
        }), 200

    except Exception as e:

        logger.error(
            f"[{request_id}] ERRO: {e}",
            exc_info=True
        )

        if mysql_conn:
            mysql_conn.rollback()

        return jsonify({
            'erro': 'Erro interno'
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


@app.route('/api/nfe/finalizar_nfe/<serie>/<numero>', methods=['POST', 'PUT'])
@requer_finalizar_nfe
def finalizar_nfe(serie, numero, funcionario=None):
    request_id = str(uuid.uuid4())[:8]
    mysql_conn = None
    cursor = None
    try:
        logger.info(
            f"[{request_id}] Funcionário {funcionario['codigo']} "
            f"atualizando NF-e {serie}/{numero}"
        )

        data = request.json or {}
        campos_update = {}

        if 'localizacao' in data:
            campos_update['ni.pallets'] = data['localizacao']

        if 'observacao' in data:
            campos_update['observacao'] = data['observacao']

        if 'conferente' in data:
            campos_update['ni.conferente'] = data['conferente']

        if 'status' in data:
            campos_update['ni.status'] = data['status']

        if data.get('status') == 'CONFERIDA':
            campos_update['n.data_conferencia'] = 'CURRENT_TIMESTAMP'

        if not campos_update:
            return jsonify({
                'erro': 'Nenhum campo para atualizar'
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        set_parts = []
        valores = []

        for campo, valor in campos_update.items():

            if (
                campo == 'n.data_conferencia'
                and valor == 'CURRENT_TIMESTAMP'
            ):
                set_parts.append(
                    f"{campo} = CURRENT_TIMESTAMP"
                )
            else:
                set_parts.append(
                    f"{campo} = %s"
                )
                valores.append(valor)

        set_clause = ", ".join(set_parts)

        query = f"""
            UPDATE nfe_item ni
            INNER JOIN nfe n ON ni.nfe_id = n.id
            SET {set_clause}
            WHERE n.serie = %s
            AND n.numero = %s
        """

        valores.extend([serie, numero])
        cursor.execute(query, valores)

        if cursor.rowcount == 0:
            mysql_conn.rollback()

            return jsonify({
                'erro': 'NF-e não encontrada'
            }), 404

        cursor.execute("""
            SELECT
                id,
                razao_social_emitente
            FROM nfe
            WHERE serie = %s
            AND numero = %s
            LIMIT 1
        """, (
            serie,
            numero
        ))

        nfe = cursor.fetchone()

        if not nfe:
            mysql_conn.rollback()

            return jsonify({
                'erro': 'NF-e não encontrada'
            }), 404

        nfe_id = nfe['id']
        razao_social = nfe['razao_social_emitente'] or 'Fornecedor não identificado'

        recebimento = data.get('recebimento', False)
        recebimento_completo = data.get(
            'recebimento_completo',
            False
        )

        if (
            recebimento
            and data.get('status') == 'PENDENTE'
        ):

            cursor.execute("""
                SELECT
                    id,
                    codigo,
                    nome
                FROM funcionarios_guarda
                WHERE ativo = TRUE
                  AND pode_acessar_painel_gerencial = TRUE
            """)

            responsaveis = cursor.fetchall()

            if recebimento_completo:
                tipo_notificacao = "RECEBIMENTO"
                titulo = "NF recebida"
                mensagem = (
                    f"{funcionario['nome']} recebeu a NF {numero} "
                    f"completa e aguarda atribuição."
                )
            else:
                tipo_notificacao = "RECEBIMENTO_DIVERGENCIA"
                titulo = "NF recebida com divergência"
                mensagem = (
                    f"{funcionario['nome']} recebeu a NF {numero} com divergência. "
                    f"{data.get('observacao', '')}"
                )

            for responsavel in responsaveis:

                criar_notificacao(
                    cursor=cursor,
                    usuario_id=responsavel['id'],
                    tipo=tipo_notificacao,
                    titulo=titulo,
                    mensagem=mensagem,
                    nfe_id=nfe_id
                )

        conferencia = data.get('conferencia', False)

        if (
            conferencia
            and data.get('status') == 'CONFERIDA'
        ):
            cursor.execute("""
                SELECT
                    id,
                    codigo,
                    nome
                FROM funcionarios_guarda
                WHERE ativo = TRUE
                  AND pode_corrigir_nfe = TRUE
            """)

            responsaveis_correcao = cursor.fetchall()
            titulo = "NF pronta para gravação"
            mensagem = (
                f"{funcionario['nome']} finalizou a conferência "
                f"da NF {numero} - {razao_social}."
            )

            for responsavel in responsaveis_correcao:
                criar_notificacao(
                    cursor=cursor,
                    usuario_id=responsavel['id'],
                    tipo="CONFERENCIA_FINALIZADA",
                    titulo=titulo,
                    mensagem=mensagem,
                    nfe_id=nfe_id
                )

        mysql_conn.commit()
        return jsonify({
            'status': 'success',
            'mensagem': 'Itens atualizados',
            'linhas_afetadas': cursor.rowcount
        }), 200

    except Exception as e:
        logger.error(
            f"[{request_id}] ERRO: {e}",
            exc_info=True
        )

        if mysql_conn:
            mysql_conn.rollback()

        return jsonify({
            'erro': 'Erro interno'
        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


@app.route("/api/funcionarios/listar", methods=['GET'])
#@cached(ttl=30)
def listar_funcionarios():
    try:
        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)
        mysql_cursor.execute("""
            SELECT id, codigo, nome, ativo
            FROM funcionarios_guarda
            WHERE ativo = TRUE
            ORDER BY nome
        """)
        funcionarios = mysql_cursor.fetchall()
        return jsonify(funcionarios)
    except Exception as e:
        logger.error(f"Erro listar funcionários: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/funcionarios/incluir", methods=["POST"])
def incluir_funcionario():
    try:
        data = request.get_json()

        codigo = data.get("codigo")
        nome = data.get("nome")
        ativo = data.get("ativo", True)

        if not codigo or not nome:
            return jsonify({"error": "codigo e nome são obrigatórios"}), 400

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor()

        mysql_cursor.execute("""
            INSERT INTO funcionarios_guarda (codigo, nome, ativo)
            VALUES (%s, %s, %s)
        """, (codigo, nome, ativo))

        mysql_conn.commit()

        return jsonify({
            "status": "sucesso",
            "message": "Funcionário incluído com sucesso"
        }), 201

    except Exception as e:
        logger.error(f"Erro incluir funcionário: {e}", exc_info=True)
        return jsonify({"error": str(e)}), 500

    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/notas/listar", methods=['GET'])
# @cached(ttl=30)
def listar_notas():

    try:
        page = int(request.args.get('page', 1))
        per_page = 20
        offset = (page - 1) * per_page
        data_inicio = request.args.get('data_inicio')
        data_fim = request.args.get('data_fim')
        tipo_data = request.args.get('tipo_data', 'emissao')
        status = request.args.get('status')
        numero = request.args.get('numero')
        razao_social_emitente = request.args.get('razao_social_emitente')
        cnpj_emitente = request.args.get('cnpj_emitente')
        id = request.args.get('id')
        etiqueta = request.args.get('etiqueta')
        chave_acesso = request.args.get('chave_acesso')
        usuarios_atribuidos = request.args.get("usuarios_atribuidos")
        atribuicao = request.args.get("atribuicao")
        prioridade = request.args.get("prioridade")
        sort_by = request.args.get('sort_by', 'data_emissao')
        sort_order = request.args.get('sort_order', 'DESC').upper()

        campos_ordenacao = {
            'data_emissao': 'n.data_emissao',
            'data_recebimento': 'n.created_at',
            'data_gravacao': 'n.data_gravacao',
            'data_conferencia': 'n.data_conferencia',
            'fornecedor': 'n.razao_social_emitente',
            'numero': 'n.numero'
        }

        if sort_by not in campos_ordenacao:
            sort_by = 'data_emissao'

        if sort_order not in ['ASC', 'DESC']:
            sort_order = 'DESC'

        campos_data = {
            'emissao': 'n.data_emissao',
            'recebimento': 'n.created_at',
            'gravacao': 'n.data_gravacao',
            'conferencia': 'n.data_conferencia'
        }

        if tipo_data not in campos_data:
            tipo_data = 'emissao'
        campo_data = campos_data[tipo_data]

        where_conditions = [
            "COALESCE(n.status, '') != 'GUARDADO'"
        ]

        params = []

        if numero:
            where_conditions.append("n.numero LIKE %s")
            params.append(f"%{numero}%")

        if razao_social_emitente:
            where_conditions.append(
                "n.razao_social_emitente LIKE %s"
            )

            params.append(f"%{razao_social_emitente}%")

        if cnpj_emitente:
            where_conditions.append("n.cnpj_emitente = %s")
            params.append(cnpj_emitente)

        if id:
            where_conditions.append("n.id = %s")
            params.append(id)

        if etiqueta:
            where_conditions.append("n.etiqueta = %s")
            params.append(etiqueta)

        if chave_acesso:
            where_conditions.append("n.chave_acesso = %s")
            params.append(chave_acesso)

        if usuarios_atribuidos:
            where_conditions.append(
                "JSON_CONTAINS(n.usuarios_atribuidos, %s)"
            )
            params.append(json.dumps(usuarios_atribuidos))

        if atribuicao == "ATRIBUIDAS":

            where_conditions.append(
                "n.usuarios_atribuidos IS NOT NULL "
                "AND JSON_LENGTH(n.usuarios_atribuidos) > 0"
            )

        elif atribuicao == "SEM_ATRIBUICAO":

            where_conditions.append(
                "(n.usuarios_atribuidos IS NULL "
                "OR JSON_LENGTH(n.usuarios_atribuidos) = 0)"
            )

        if prioridade:
            where_conditions.append("n.prioridade = %s")
            params.append(prioridade)

        if data_inicio:
            where_conditions.append(
                f"DATE({campo_data}) >= %s"
            )
            params.append(data_inicio)

        if data_fim:
            where_conditions.append(
                f"DATE({campo_data}) <= %s"
            )
            params.append(data_fim)

        if status:
            status_list = [
                s.strip()
                for s in status.split(',')
                if s.strip()
            ]

            if len(status_list) == 1:
                where_conditions.append(
                    "i.status = %s"
                )
                params.append(status_list[0])

            elif len(status_list) > 1:

                placeholders = ','.join(
                    ['%s'] * len(status_list)
                )
                where_conditions.append(
                    f"i.status IN ({placeholders})"
                )

                params.extend(status_list)

        where_clause = " AND ".join(where_conditions)

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        query_total = f"""

            SELECT COUNT(DISTINCT n.id) AS total
            FROM nfe n
            LEFT JOIN nfe_item i
                ON i.nfe_id = n.id
            WHERE {where_clause}
        """

        cursor.execute(query_total, params)

        total = cursor.fetchone()['total']

        query = f"""
            SELECT
                n.id,
                n.serie,
                n.numero,
                n.xml_completo AS xml,
                n.observacao,
                n.cnpj_emitente,
                n.origem,
                n.etiqueta,
                n.prioridade,
                n.usuarios_atribuidos,
                n.atribuido_por,
                n.data_atribuicao,
                n.razao_social_emitente AS fornecedor,

                COUNT(i.id) AS total_itens,
                MAX(i.pallets) AS pallets,
                MAX(i.conferente) AS conferente,
                MAX(i.guardador) AS guardador,
                MAX(i.retirado) AS retirado,
                MAX(i.caixa) AS caixa,
                MAX(i.status) AS status,

                DATE_FORMAT(
                    n.data_emissao,
                    '%d-%m-%Y'
                ) AS data_emissao,

                DATE_FORMAT(
                    n.created_at,
                    '%d-%m-%Y'
                ) AS data_recebimento,

                DATE_FORMAT(
                    n.data_gravacao,
                    '%d-%m-%Y %H:%i:%S'
                ) AS data_gravacao,

                DATE_FORMAT(
                    n.data_conferencia,
                    '%d-%m-%Y %H:%i:%S'
                ) AS data_conferencia

            FROM nfe n

            LEFT JOIN nfe_item i

                ON i.nfe_id = n.id

            WHERE {where_clause}

            GROUP BY
                n.id,
                n.serie,
                n.numero,
                n.razao_social_emitente,
                n.data_emissao,
                n.created_at,
                n.data_gravacao,
                n.data_conferencia,
                n.observacao,
                n.cnpj_emitente

            ORDER BY
                {campos_ordenacao[sort_by]} {sort_order}
            LIMIT %s OFFSET %s

        """

        params_query = params + [
            per_page,
            offset
        ]

        cursor.execute(
            query,
            params_query
        )

        notas = cursor.fetchall()

        return jsonify({
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": (
                (total + per_page - 1) // per_page

            ),

            "sort_by": sort_by,
            "sort_order": sort_order,
            "status": status,
            "tipo_data": tipo_data,
            "data_inicio": data_inicio,
            "data_fim": data_fim,
            "data": notas
        })

    except Exception as e:
        logger.error(
            f"Erro listar notas: {e}",
            exc_info=True
        )

        return jsonify({
            "error": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/itens_nfe/consulta", methods=["GET"])

def consultar_itens_nfe():

    try:

        data_inicio = request.args.get("data_inicio")

        data_fim = request.args.get("data_fim")



        if not data_inicio or not data_fim:

            return jsonify({

                "erro": "data_inicio e data_fim são obrigatórios"

            }), 400



        page = int(request.args.get("page", 1))

        per_page = 20

        offset = (page - 1) * per_page



        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)


        where = [

            "DATE(i.created_at) BETWEEN %s AND %s"

        ]



        params = [data_inicio, data_fim]


        filtros = {

            "descricao": "i.descricao",

            "loc_sistema": "i.loc_sistema",

            "caixa": "i.caixa",

            "cean": "i.cean",

            "cod_produto": "i.cod_produto",

            "localizacao": "i.localizacao",

            "conferente": "i.conferente",

            "guardador": "i.guardador",

            "retirado": "i.retirado",

            "status": "i.status",

            "cprod": "i.cprod",

            "xProd": "i.xProd",

            "codire": "i.codire",

            "basico": "i.basico"

        }



        for parametro, coluna in filtros.items():

            valor = request.args.get(parametro)



            if valor:

                where.append(f"{coluna} LIKE %s")

                params.append(f"%{valor}%")



        where_clause = " AND ".join(where)



        query_total = f"""

            SELECT COUNT(*) AS total

            FROM nfe_item i

            INNER JOIN nfe n ON n.id = i.nfe_id

            WHERE {where_clause}

        """



        cursor.execute(query_total, params)

        total = cursor.fetchone()["total"]



        query = f"""

            SELECT

                i.id,

                i.nfe_id,

                i.n_item,

                i.cod_produto,

                i.descricao,

                i.ncm,

                i.cfop,

                i.unidade_comercial,

                i.quantidade_comercial,

                i.valor_unitario_comercial,

                i.valor_total_item,

                i.localizacao,

                i.conferente,

                i.guardador,

                i.retirado,

                i.status,

                i.created_at,

                i.cean,

                i.qtd_conferida,

                i.qtd_retirada,

                i.loc_sistema,

                i.cprod,

                i.xProd,

                i.codire,

                i.caixa,

                i.pallets,

                i.observacao_palet,

                i.status_item,

                i.basico,



                n.numero AS nfe_numero,

                n.serie AS nfe_serie,

                n.cnpj_emitente,

                n.razao_social_emitente AS fornecedor,

                n.status AS nfe_status,

                n.observacao AS nfe_observacao,

                n.data_emissao,

                n.created_at AS nfe_created_at



            FROM nfe_item i

            INNER JOIN nfe n ON n.id = i.nfe_id



            WHERE {where_clause}



            ORDER BY i.created_at DESC

            LIMIT %s OFFSET %s

        """



        params_query = params + [per_page, offset]



        cursor.execute(query, params_query)

        itens = cursor.fetchall()



        return jsonify({

            "page": page,

            "per_page": per_page,

            "total": total,

            "total_pages": (total + per_page - 1) // per_page,

            "data_inicio": data_inicio,

            "data_fim": data_fim,

            "filters": {

                k: request.args.get(k)

                for k in filtros.keys()

                if request.args.get(k)

            },

            "items": itens

        })



    except Exception as e:

        logger.error(

            f"Erro consultar_itens_nfe: {e}",

            exc_info=True

        )

        return jsonify({

            "erro": str(e)

        }), 500



    finally:

        if 'cursor' in locals():

            cursor.close()



        if 'mysql_conn' in locals():

            mysql_conn.close()





@app.route("/api/alertas", methods=["GET"])
def listar_alertas():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                n.id,
                n.numero,
                n.serie,
                n.status,
                n.observacao,
                n.data_emissao,
                n.created_at AS data_recebimento,
                n.razao_social_emitente AS fornecedor,

                i.status_item,
                i.loc_sistema,
                i.cfop,
                i.cean

            FROM nfe n

            LEFT JOIN nfe_item i
                ON i.nfe_id = n.id

            ORDER BY n.created_at DESC
        """)

        registros = cursor.fetchall()

        notas = {}

        for row in registros:

            nota_id = row["id"]

            if nota_id not in notas:

                notas[nota_id] = {
                    "nota": {
                        "id": row["id"],
                        "numero": row["numero"],
                        "serie": row["serie"],
                        "status": row["status"],
                        "fornecedor": row["fornecedor"],
                        "observacao": row["observacao"],
                        "data_emissao": row["data_emissao"].strftime("%d-%m-%Y")
                        if row["data_emissao"] else None,
                        "data_recebimento": row["data_recebimento"].strftime("%d-%m-%Y")
                        if row["data_recebimento"] else None
                    },
                    "itens": []
                }

            notas[nota_id]["itens"].append(row)

        CFOP_GARANTIA = ["5949", "6949"]
        CFOP_DEVOLUCAO = ["5662", "6202", "5202"]

        resultado = []

        totais = {
            "conferencia": 0,
            "guarda": 0,
            "garantia": 0,
            "devolucao": 0,
            "sem_gtin": 0
        }

        hoje = datetime.now()

        for nota_data in notas.values():

            nota = nota_data["nota"]
            itens = nota_data["itens"]

            data_recebimento = datetime.strptime(
                nota["data_recebimento"],
                "%d-%m-%Y"
            )

            dias = (hoje - data_recebimento).days

            alertas = []

            # PRIORIDADE

            if dias >= 7:
                prioridade = {
                    "label": "CRÍTICO",
                    "color": "#d32f2f"
                }

            elif dias >= 4:
                prioridade = {
                    "label": "ALTO",
                    "color": "#ed6c02"
                }

            else:
                prioridade = {
                    "label": "MÉDIO",
                    "color": "#0288d1"
                }

            # ATRASO CONFERÊNCIA

            if (
                nota["status"] in ["PENDENTE", "FORNECEDOR_DIRETO"]
                and dias > 2
            ):

                alertas.append({
                    "tipo": "ATRASO_CONFERENCIA",
                    "mensagem": "Nota aguardando conferência"
                })

                totais["conferencia"] += 1

            # GUARDA

            itens_pendentes = [

                item

                for item in itens

                if (
                    item["status_item"] == "ITEM_CONFERIDO"
                    and (item["loc_sistema"] or "").strip()
                    not in ["LOC01", "LOC 01", "CADASTRO"]
                )
            ]

            if dias > 3 and len(itens_pendentes) > 0:

                alertas.append({
                    "tipo": "GUARDA_PENDENTE",
                    "mensagem":
                        f"{len(itens_pendentes)} item(ns) aguardando guarda"
                })

                totais["guarda"] += 1

            # GARANTIA

            garantia = [

                item

                for item in itens

                if item["cfop"]
                and str(item["cfop"]).strip() in CFOP_GARANTIA
            ]

            if garantia:

                alertas.append({
                    "tipo": "CFOP_GARANTIA",
                    "mensagem":
                        f"{len(garantia)} item(ns) com CFOP de garantia"
                })

                totais["garantia"] += 1

            # DEVOLUÇÃO

            devolucao = [

                item

                for item in itens

                if item["cfop"]
                and str(item["cfop"]).strip() in CFOP_DEVOLUCAO
            ]

            if devolucao:

                alertas.append({
                    "tipo": "CFOP_DEVOLUCAO",
                    "mensagem":
                        f"{len(devolucao)} item(ns) com CFOP de devolução"
                })

                totais["devolucao"] += 1

            # SEM GTIN

            sem_gtin = [

                item

                for item in itens

                if (
                    not item["cean"]
                    or item["cean"] == "SEM GTIN"
                    or item["cean"] == "SEMGTIN"
                )
            ]

            if sem_gtin:

                alertas.append({
                    "tipo": "SEM_GTIN",
                    "mensagem":
                        f"{len(sem_gtin)} item(ns) sem GTIN"
                })

                totais["sem_gtin"] += 1

            if alertas:

                resultado.append({

                    "nota": nota,

                    "dias": dias,

                    "quantidadeItens": len(itens),

                    "prioridade": prioridade,

                    "alertas": alertas
                })

        resultado.sort(
            key=lambda x: x["dias"],
            reverse=True
        )

        return jsonify({

            "items": resultado,

            "totais": totais

        })

    except Exception as e:

        logger.error(
            f"Erro listar_alertas: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()

# ATRIBUIR E REMOVER NOTAS PARA OS CONFERENTES
@app.route("/api/notas/atribuir", methods=["POST"])
@requer_acesso_painel_gerencial

def atribuir_nota(funcionario=None):
    mysql_conn = None

    cursor = None

    try:
        data = request.get_json() or {}
        nota_id = data.get("nota_id")
        usuarios = data.get("usuarios")
        prioridade = data.get("prioridade")

        if not nota_id:
            return jsonify({
                "erro": "nota_id obrigatório"
            }), 400

        if not usuarios:

            return jsonify({

                "erro": "usuarios obrigatório"

            }), 400

        if not isinstance(usuarios, list):

            return jsonify({

                "erro": "usuarios deve ser uma lista"

            }), 400

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(

            dictionary=True

        )

        cursor.execute("""
            SELECT
                id,
                numero,
                serie
            FROM nfe
            WHERE id = %s
            LIMIT 1
        """, (
            nota_id,
        ))

        nota = cursor.fetchone()

        if not nota:

            return jsonify({

                "erro": "Nota não encontrada"

            }), 404

        funcionarios = obter_funcionarios_por_codigos(
            cursor,
            usuarios
        )
        if len(funcionarios) != len(
            set(usuarios)
        ):

            encontrados = {
                funcionario["codigo"]
                for funcionario in funcionarios
            }

            nao_encontrados = [
                codigo
                for codigo in usuarios
                if codigo not in encontrados
            ]
            return jsonify({
                "erro": "Um ou mais funcionários não foram encontrados",
                "codigos_nao_encontrados": nao_encontrados
            }), 400

        atribuido_por = funcionario["codigo"]

        cursor.execute("""
            UPDATE nfe
            SET
                usuarios_atribuidos = %s,
                prioridade = %s,
                atribuido_por = %s,
                data_atribuicao = NOW()
            WHERE id = %s
        """, (
            json.dumps(usuarios),
            prioridade,
            atribuido_por,
            nota_id
        ))

        for funcionario_atribuido in funcionarios:

            criar_notificacao(
                cursor=cursor,
                usuario_id=funcionario_atribuido["id"],
                tipo="NF_ATRIBUIDA",
                titulo=f"NF {nota['numero']} atribuída",
                mensagem=(
                    f"{funcionario['nome']} "
                    f"atribuiu a NF {nota['numero']} "
                    f"para você."
                ),
                nfe_id=nota_id
            )

        mysql_conn.commit()

        return jsonify({

            "status": "success",

            "mensagem": "Nota atribuída com sucesso"

        }), 200

    except Exception as e:

        logger.error(

            f"Erro ao atribuir nota: {e}",

            exc_info=True

        )

        if mysql_conn:

            mysql_conn.rollback()

        return jsonify({

            "erro": "Erro interno ao atribuir nota"

        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


@app.route(
    "/api/notas/remover_atribuicao/<int:nota_id>",
    methods=["PUT"]
)
def remover_atribuicao(nota_id):

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        cursor.execute("""
            UPDATE nfe
            SET
                usuarios_atribuidos = NULL,
                prioridade = NULL,
                atribuido_por = NULL,
                data_atribuicao = NULL
            WHERE id = %s
        """, (nota_id,))

        mysql_conn.commit()

        return jsonify({
            "status": "success"
        })

    except Exception as e:

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


# NOTIFICAÇÕES

@app.route("/api/notificacoes", methods=["GET"])
@requer_autenticacao
def listar_notificacoes(funcionario=None):
    mysql_conn = None
    cursor = None
    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                tipo,
                titulo,
                mensagem,
                nfe_id,
                lida,
                data_criacao,
                data_leitura
            FROM notificacoes
            WHERE usuario_id = %s
            ORDER BY data_criacao DESC

        """, (
            funcionario["id"],
        ))

        notificacoes = cursor.fetchall()

        return jsonify({
            "status": "success",
            "notificacoes": notificacoes
        }), 200

    except Exception as e:
        logger.error(
            f"Erro ao listar notificações: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao listar notificações"
        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()
 
@app.route("/api/notificacoes/nao-lidas", methods=["GET"])
@requer_autenticacao
def listar_notificacoes_nao_lidas(funcionario=None):
    mysql_conn = None
    cursor = None

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                tipo,
                titulo,
                mensagem,
                nfe_id,
                lida,
                data_criacao
            FROM notificacoes
            WHERE usuario_id = %s
              AND lida = 0
            ORDER BY data_criacao DESC

        """, (
            funcionario["id"],
        ))

        notificacoes = cursor.fetchall()

        return jsonify({
            "status": "success",
            "quantidade": len(notificacoes),
            "notificacoes": notificacoes
        }), 200

    except Exception as e:
        logger.error(
            f"Erro ao listar notificações não lidas: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": "Erro interno ao listar notificações"
        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close() 
 
@app.route("/api/notificacoes/<int:notificacao_id>/ler", methods=["PUT"])
@requer_autenticacao
def marcar_notificacao_como_lida(
    notificacao_id,
    funcionario=None
):

    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        cursor.execute("""
            UPDATE notificacoes
            SET
                lida = 1,
                data_leitura = NOW()
            WHERE id = %s
              AND usuario_id = %s
              AND lida = 0
        """, (
            notificacao_id,
            funcionario["id"]
        ))

        if cursor.rowcount == 0:
            mysql_conn.rollback()
            return jsonify({
                "erro": (
                    "Notificação não encontrada "
                    "ou já foi lida"
                )
            }), 404

        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "mensagem": "Notificação marcada como lida"
        }), 200

    except Exception as e:
        logger.error(
            f"Erro ao marcar notificação como lida: {e}",
            exc_info=True
        )

        if mysql_conn:
            mysql_conn.rollback()

        return jsonify({
            "erro": "Erro interno ao atualizar notificação"
        }), 500

    finally:
        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()
 
@app.route("/api/notificacoes/ler-todas", methods=["PUT"])
@requer_autenticacao
def marcar_todas_notificacoes_como_lidas(
    funcionario=None
):

    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()
        cursor.execute("""
            UPDATE notificacoes
            SET
                lida = 1,
                data_leitura = NOW()
            WHERE usuario_id = %s
              AND lida = 0
        """, (
            funcionario["id"],
        ))

        quantidade = cursor.rowcount
        mysql_conn.commit()

        return jsonify({
            "status": "success",
            "mensagem": "Notificações marcadas como lidas",
            "quantidade": quantidade
        }), 200

    except Exception as e:
        logger.error(
            f"Erro ao marcar todas as notificações como lidas: {e}",
            exc_info=True
        )

        if mysql_conn:
            mysql_conn.rollback()

        return jsonify({
            "erro": "Erro interno ao atualizar notificações"
        }), 500

    finally:
        if cursor:
            cursor.close()
        if mysql_conn:
            mysql_conn.close()


# IDENTIFICADOR DE TAREFAS PARA CADA COLABORADOR

@app.route("/api/tarefas", methods=["GET"])
#@cached(ttl=15)
@requer_acesso_tarefas
def listar_tarefas(funcionario):

    try:

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT

                t.id,
                t.nome,
                t.cor,
                t.ativa,

                tf.funcionario AS codigo,
                fg.nome AS colaborador,
                tf.inicio

            FROM tarefas t

            LEFT JOIN tarefas_funcionarios tf
                ON tf.tarefa_id = t.id

            LEFT JOIN funcionarios_guarda fg
                ON fg.codigo = tf.funcionario

            WHERE t.ativa = 1

            ORDER BY
                t.nome,
                fg.nome
        """)

        registros = mysql_cursor.fetchall()

        tarefas = {}

        for row in registros:

            tarefa_id = row["id"]

            if tarefa_id not in tarefas:

                tarefas[tarefa_id] = {

                    "id": row["id"],

                    "nome": row["nome"],

                    "cor": row["cor"],

                    "ativa": row["ativa"],

                    "colaboradores": []

                }

            if row["codigo"]:

                tarefas[tarefa_id]["colaboradores"].append({

                    "codigo": row["codigo"],

                    "nome": row["colaborador"],

                    "inicio": row["inicio"]

                })

        return jsonify(list(tarefas.values()))

    except Exception as e:

        logger.error(
            f"Erro listar tarefas: {e}",
            exc_info=True
        )

        return jsonify({
            "success": False,
            "message": "Erro ao listar tarefas.",
            "error": str(e)
        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            

@app.route("/api/tarefas/funcionarios", methods=["GET"])
#@cached(ttl=15)
@requer_acesso_tarefas
def listar_funcionarios_tarefas(funcionario):

    try:

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT

                fg.codigo,
                fg.nome,
                fg.ativo,

                tf.tarefa_id,
                tf.inicio,

                t.nome AS tarefa,
                t.cor

            FROM funcionarios_guarda fg

            LEFT JOIN tarefas_funcionarios tf
                ON tf.funcionario = fg.codigo

            LEFT JOIN tarefas t
                ON t.id = tf.tarefa_id
                AND t.ativa = 1

            WHERE fg.ativo = 1

            ORDER BY
                fg.nome
        """)

        funcionarios = mysql_cursor.fetchall()

        return jsonify(funcionarios)

    except Exception as e:

        logger.error(
            f"Erro listar funcionários das tarefas: {e}",
            exc_info=True
        )

        return jsonify({
            "success": False,
            "message": "Erro ao listar funcionários.",
            "error": str(e)
        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            
            
@app.route("/api/tarefas", methods=["POST"])
@requer_acesso_tarefas
def cadastrar_tarefa(funcionario):

    try:

        body = request.json or {}
        nome = body.get("nome", "").strip().upper()
        usuario = funcionario["codigo"]

        if not nome:

            return jsonify({
                "success": False,
                "message": "Informe o nome da tarefa."
            }), 400

        mysql_conn = get_mysql_connection()
        mysql_conn.start_transaction()

        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT id
            FROM tarefas
            WHERE
                UPPER(nome) = %s
                AND ativa = 1
            LIMIT 1
        """, (nome,))

        if mysql_cursor.fetchone():

            mysql_conn.rollback()

            return jsonify({
                "success": False,
                "message": "Já existe uma tarefa com esse nome."
            }), 400

        mysql_cursor.execute("""
            INSERT INTO tarefas
            (
                nome,
                criada_por
            )
            VALUES
            (
                %s,
                %s
            )
        """,
        (
            nome,
            usuario
        ))

        mysql_conn.commit()

        return jsonify({
            "success": True,
            "message": "Tarefa cadastrada com sucesso."
        })

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro cadastrar tarefa: {e}",
            exc_info=True
        )

        return jsonify({
            "success": False,
            "message": "Erro ao cadastrar tarefa.",
            "error": str(e)
        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            
            
@app.route("/api/tarefas/<int:id>", methods=["PUT"])
@requer_acesso_tarefas
def editar_tarefa(id, funcionario):

    try:

        body = request.json or {}

        nome = body.get("nome", "").strip().upper()

        if not nome:

            return jsonify({
                "success": False,
                "message": "Informe o nome da tarefa."
            }), 400

        mysql_conn = get_mysql_connection()
        mysql_conn.start_transaction()

        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT id
            FROM tarefas
            WHERE
                UPPER(nome) = %s
                AND ativa = 1
                AND id <> %s
            LIMIT 1
        """, (
            nome,
            id
        ))

        if mysql_cursor.fetchone():

            mysql_conn.rollback()

            return jsonify({
                "success": False,
                "message": "Já existe uma tarefa com esse nome."
            }), 400

        mysql_cursor.execute("""
            UPDATE tarefas
            SET nome = %s
            WHERE
                id = %s
                AND ativa = 1
        """, (
            nome,
            id
        ))

        if mysql_cursor.rowcount == 0:

            mysql_conn.rollback()

            return jsonify({
                "success": False,
                "message": "Tarefa não encontrada."
            }), 404

        mysql_conn.commit()

        return jsonify({
            "success": True,
            "message": "Tarefa atualizada com sucesso."
        })

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro editar tarefa: {e}",
            exc_info=True
        )

        return jsonify({
            "success": False,
            "message": "Erro ao editar tarefa.",
            "error": str(e)
        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            

@app.route("/api/tarefas/<int:id>", methods=["DELETE"])
@requer_acesso_tarefas
def excluir_tarefa(id, funcionario):

    try:

        mysql_conn = get_mysql_connection()
        mysql_conn.start_transaction()

        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT
                id,
                ativa
            FROM tarefas
            WHERE id=%s
        """, (id,))

        tarefa = mysql_cursor.fetchone()

        if not tarefa:

            mysql_conn.rollback()

            return jsonify({
                "success": False,
                "message": "Tarefa não encontrada."
            }), 404

        mysql_cursor.execute("""
            SELECT COUNT(*) total
            FROM tarefas_funcionarios
            WHERE tarefa_id=%s
        """, (id,))

        vinculados = mysql_cursor.fetchone()["total"]

        if vinculados > 0:

            mysql_conn.rollback()

            return jsonify({

                "success": False,

                "message": "Existem colaboradores utilizando esta tarefa."

            }), 400

        mysql_cursor.execute("""
            UPDATE tarefas
            SET ativa=0
            WHERE id=%s
        """, (id,))

        mysql_conn.commit()

        return jsonify({

            "success": True,

            "message": "Tarefa desativada com sucesso."

        })

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro excluir tarefa: {e}",
            exc_info=True
        )

        return jsonify({

            "success": False,

            "message": "Erro ao excluir tarefa.",

            "error": str(e)

        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            
            
@app.route("/api/tarefas/atribuir", methods=["POST"])
@requer_acesso_tarefas
def atribuir_tarefa(funcionario):

    try:

        body = request.json or {}

        tarefa_id = body.get("tarefa")
        supervisor = funcionario["codigo"]
        funcionarios = body.get("funcionarios", [])

        if not tarefa_id:

            return jsonify({
                "success": False,
                "message": "Selecione uma tarefa."
            }), 400

        if not funcionarios:

            return jsonify({
                "success": False,
                "message": "Selecione pelo menos um colaborador."
            }), 400

        mysql_conn = get_mysql_connection()
        mysql_conn.start_transaction()

        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT
                id,
                nome
            FROM tarefas
            WHERE
                id = %s
                AND ativa = 1
        """, (tarefa_id,))

        tarefa = mysql_cursor.fetchone()

        if not tarefa:

            mysql_conn.rollback()

            return jsonify({
                "success": False,
                "message": "Tarefa não encontrada."
            }), 404

        atribuidos = []
        ignorados = []

        for codigo in funcionarios:

            mysql_cursor.execute("""
                SELECT
                    fg.codigo,
                    fg.nome,
                    tf.tarefa_id
                FROM funcionarios_guarda fg

                LEFT JOIN tarefas_funcionarios tf
                    ON tf.funcionario = fg.codigo

                WHERE
                    fg.codigo = %s
                    AND fg.ativo = 1
            """, (codigo,))

            funcionario = mysql_cursor.fetchone()

            if not funcionario:
                continue

            mysql_cursor.execute("""
                SELECT 1
                FROM tarefas_competencias
                WHERE
                    funcionario = %s
                    AND tarefa_id = %s
                LIMIT 1
            """, (
                codigo,
                tarefa_id
            ))

            if not mysql_cursor.fetchone():

                ignorados.append({
                    "codigo": funcionario["codigo"],
                    "nome": funcionario["nome"],
                    "motivo": f"Não possui competência para {tarefa['nome']}"
                })

                continue

            tarefa_anterior = funcionario["tarefa_id"]

            if tarefa_anterior == tarefa_id:
                continue

            mysql_cursor.execute("""
                INSERT INTO tarefas_funcionarios
                (
                    funcionario,
                    tarefa_id,
                    atribuido_por,
                    inicio
                )
                VALUES
                (
                    %s,
                    %s,
                    %s,
                    NOW()
                )

                ON DUPLICATE KEY UPDATE

                    tarefa_id = VALUES(tarefa_id),

                    atribuido_por = VALUES(atribuido_por),

                    inicio = NOW()
            """, (
                codigo,
                tarefa_id,
                supervisor
            ))

            mysql_cursor.execute("""
                INSERT INTO tarefas_log
                (
                    funcionario,
                    tarefa_anterior,
                    tarefa_nova,
                    supervisor
                )
                VALUES
                (
                    %s,
                    %s,
                    %s,
                    %s
                )
            """, (
                codigo,
                tarefa_anterior,
                tarefa_id,
                supervisor
            ))

            atribuidos.append({
                "codigo": funcionario["codigo"],
                "nome": funcionario["nome"]
            })

        mysql_conn.commit()

        return jsonify({
            "success": True,
            "message": f"{len(atribuidos)} colaborador(es) atribuído(s).",
            "atribuidos": atribuidos,
            "ignorados": ignorados
        })

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro atribuir tarefa: {e}",
            exc_info=True
        )

        return jsonify({
            "success": False,
            "message": "Erro ao atribuir tarefa.",
            "error": str(e)
        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()

            
@app.route("/api/tarefas/remover/<codigo>", methods=["DELETE"])
@requer_acesso_tarefas
def remover_tarefa_funcionario(codigo, funcionario):

    try:

        supervisor = funcionario["codigo"]

        mysql_conn = get_mysql_connection()
        mysql_conn.start_transaction()

        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT
                tarefa_id
            FROM tarefas_funcionarios
            WHERE funcionario=%s
        """, (codigo,))

        tarefa = mysql_cursor.fetchone()

        if not tarefa:

            mysql_conn.rollback()

            return jsonify({

                "success": False,

                "message": "O colaborador não possui tarefa atribuída."

            }), 404

        mysql_cursor.execute("""
            DELETE
            FROM tarefas_funcionarios
            WHERE funcionario=%s
        """, (codigo,))

        mysql_cursor.execute("""
            INSERT INTO tarefas_log
            (
                funcionario,
                tarefa_anterior,
                tarefa_nova,
                supervisor
            )
            VALUES
            (
                %s,
                %s,
                NULL,
                %s
            )
        """, (
            codigo,
            tarefa["tarefa_id"],
            supervisor
        ))

        mysql_conn.commit()

        return jsonify({

            "success": True,

            "message": "Colaborador removido da tarefa."

        })

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro remover tarefa do colaborador: {e}",
            exc_info=True
        )

        return jsonify({

            "success": False,

            "message": "Erro ao remover colaborador da tarefa.",

            "error": str(e)

        }), 500

    finally:

        if "mysql_cursor" in locals():
            mysql_cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()
            
            
@app.route("/api/tarefas/competencias/<codigo>", methods=["GET"])
@requer_acesso_tarefas
def listar_competencias(codigo, funcionario):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                tc.id,
                tc.tarefa_id,
                t.nome AS tarefa,
                tc.nivel
            FROM tarefas_competencias tc
            INNER JOIN tarefas t
                ON t.id = tc.tarefa_id
            WHERE tc.funcionario = %s
            ORDER BY t.nome
        """, (codigo,))

        competencias = cursor.fetchall()

        cursor.execute("""
            SELECT
                codigo,
                nome
            FROM funcionarios_guarda
            WHERE codigo = %s
        """, (codigo,))

        funcionario = cursor.fetchone()

        cursor.close()
        mysql_conn.close()

        return jsonify({
            "funcionario": funcionario,
            "competencias": competencias
        })

    except Exception as e:

        logging.exception(
            f"Erro listar competências: {e}"
        )

        return jsonify({
            "message": f"Erro listar competências: {str(e)}"
        }), 500


@app.route("/api/tarefas/competencias", methods=["POST"])
@requer_acesso_tarefas
def salvar_competencias(funcionario):

    try:

        dados = request.json

        funcionario = dados.get("funcionario")
        supervisor = dados.get("supervisor")
        competencias = dados.get("competencias", [])

        if not funcionario:
            return jsonify({
                "message": "Funcionário não informado."
            }), 400

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        # Remove todas as competências atuais
        cursor.execute("""
            DELETE
            FROM tarefas_competencias
            WHERE funcionario = %s
        """, (funcionario,))

        # Insere as novas competências
        for competencia in competencias:

            cursor.execute("""
                INSERT INTO tarefas_competencias
                (
                    funcionario,
                    tarefa_id,
                    nivel
                )
                VALUES
                (
                    %s,
                    %s,
                    %s
                )
            """, (
                funcionario,
                competencia["tarefa_id"],
                competencia.get("nivel", "APTO")
            ))

        mysql_conn.commit()

        cursor.close()
        mysql_conn.close()

        return jsonify({
            "message": "Competências atualizadas com sucesso."
        })

    except Exception as e:

        logging.exception(
            f"Erro salvar competências: {e}"
        )

        return jsonify({
            "message": f"Erro salvar competências: {str(e)}"
        }), 500
        
        
@app.route("/api/tarefas/observacoes", methods=["POST"])

@requer_acesso_tarefas

def cadastrar_observacao(funcionario=None):

    try:

        dados = request.json

        codigo_funcionario = dados.get("funcionario")

        tarefa_id = dados.get("tarefa_id")

        tipo = dados.get("tipo")

        descricao = dados.get("descricao")

        if not codigo_funcionario:

            return jsonify({

                "message": "Funcionário não informado."

            }), 400

        if not descricao:

            return jsonify({

                "message": "Descrição obrigatória."

            }), 400

        # Funcionário autenticado que está cadastrando a observação

        supervisor = funcionario["codigo"]

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(

            dictionary=True

        )

        cursor.execute("""
            INSERT INTO tarefas_observacoes
            (
                funcionario,
                tarefa_id,
                supervisor,
                tipo,
                descricao
            )
            VALUES
            (
                %s,
                %s,
                %s,
                %s,
                %s
            )
        """, (
            codigo_funcionario,
            tarefa_id,
            supervisor,
            tipo,
            descricao
        ))

        mysql_conn.commit()
        cursor.close()
        mysql_conn.close()
        return jsonify({
            "message": "Observação registrada com sucesso."
        })

    except Exception as e:
        logging.exception(
            f"Erro cadastrar observação: {e}"
        )
        return jsonify({
            "message": f"Erro cadastrar observação: {str(e)}"
        }), 500  


@app.route("/api/tarefas/observacoes/<codigo>", methods=["GET"])
@requer_acesso_tarefas
def listar_observacoes(codigo, funcionario):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT
                o.id,
                o.funcionario,
                f.nome AS funcionario_nome,
                o.tarefa_id,
                t.nome AS tarefa,
                o.supervisor,
                s.nome AS supervisor_nome,
                o.tipo,
                o.descricao,
                o.impacto_pontos,
                o.criado_em
            FROM tarefas_observacoes o

            INNER JOIN funcionarios_guarda f
                ON f.codigo = o.funcionario

            LEFT JOIN funcionarios_guarda s
                ON s.codigo = o.supervisor

            LEFT JOIN tarefas t
                ON t.id = o.tarefa_id

            WHERE o.funcionario = %s

            ORDER BY o.criado_em DESC
        """, (codigo,))

        observacoes = cursor.fetchall()

        cursor.close()
        mysql_conn.close()

        return jsonify(observacoes)

    except Exception as e:

        logging.exception(
            f"Erro listar observações: {e}"
        )

        return jsonify({
            "message": f"Erro listar observações: {str(e)}"
        }), 500
        
        
@app.route("/api/tarefas/observacoes/<int:id>", methods=["DELETE"])
@requer_acesso_tarefas
def excluir_observacao(id, funcionario):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        #
        # Busca a observação
        #
        cursor.execute("""
            SELECT
                funcionario,
                impacto_pontos
            FROM tarefas_observacoes
            WHERE id = %s
        """, (id,))

        observacao = cursor.fetchone()

        if not observacao:

            return jsonify({
                "message": "Observação não encontrada."
            }), 404

        #
        # Reverte o impacto na pontuação
        #
        if observacao["impacto_pontos"] != 0:

            cursor.execute("""
                UPDATE temporada_ranking
                SET pontosFinais = pontosFinais - %s
                WHERE codigo = %s
                ORDER BY id DESC
                LIMIT 1
            """, (
                observacao["impacto_pontos"],
                observacao["funcionario"]
            ))

        #
        # Exclui a observação
        #
        cursor.execute("""
            DELETE
            FROM tarefas_observacoes
            WHERE id = %s
        """, (id,))

        mysql_conn.commit()

        cursor.close()
        mysql_conn.close()

        return jsonify({
            "message": "Observação excluída com sucesso."
        })

    except Exception as e:

        logging.exception(
            f"Erro excluir observação: {e}"
        )

        return jsonify({
            "message": f"Erro excluir observação: {str(e)}"
        }), 500


@app.route("/api/tarefas/funcionarios/<codigo>",methods=["GET"])
@requer_acesso_tarefas
def detalhes_funcionario(codigo, funcionario=None):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        #
        # Dados do funcionário
        #
        cursor.execute("""
            SELECT
                f.codigo,
                f.nome,
                tf.tarefa_id,
                t.nome AS tarefa
            FROM funcionarios_guarda f

            LEFT JOIN tarefas_funcionarios tf
                ON tf.funcionario = f.codigo

            LEFT JOIN tarefas t
                ON t.id = tf.tarefa_id

            WHERE f.codigo = %s
        """, (codigo,))

        funcionario = cursor.fetchone()

        if not funcionario:

            return jsonify({
                "message": "Funcionário não encontrado."
            }), 404

        #
        # Competências
        #
        cursor.execute("""
            SELECT
                tc.tarefa_id,
                t.nome AS tarefa,
                tc.nivel
            FROM tarefas_competencias tc

            INNER JOIN tarefas t
                ON t.id = tc.tarefa_id

            WHERE tc.funcionario = %s

            ORDER BY t.nome
        """, (codigo,))

        competencias = cursor.fetchall()

        #
        # Últimas observações
        #
        cursor.execute("""
            SELECT
                o.id,
                o.tipo,
                o.descricao,
                o.impacto_pontos,
                o.criado_em,
                t.nome AS tarefa,
                s.nome AS supervisor
            FROM tarefas_observacoes o

            LEFT JOIN tarefas t
                ON t.id = o.tarefa_id

            LEFT JOIN funcionarios_guarda s
                ON s.codigo = o.supervisor

            WHERE o.funcionario = %s

            ORDER BY o.criado_em DESC

            LIMIT 20
        """, (codigo,))

        observacoes = cursor.fetchall()

        #
        # Estatísticas
        #
        cursor.execute("""
            SELECT

                COUNT(*) AS total,

                SUM(
                    CASE
                        WHEN tipo='ELOGIO'
                        THEN 1
                        ELSE 0
                    END
                ) AS elogios,

                SUM(
                    CASE
                        WHEN tipo='ERRO'
                        THEN 1
                        ELSE 0
                    END
                ) AS erros,

                SUM(
                    CASE
                        WHEN tipo='ADVERTENCIA'
                        THEN 1
                        ELSE 0
                    END
                ) AS advertencias,

                COALESCE(
                    SUM(impacto_pontos),
                    0
                ) AS saldo_pontos

            FROM tarefas_observacoes

            WHERE funcionario = %s
        """, (codigo,))

        estatisticas = cursor.fetchone()

        cursor.close()
        mysql_conn.close()

        return jsonify({

            "funcionario": funcionario,

            "competencias": competencias,

            "observacoes": observacoes,

            "estatisticas": estatisticas

        })

    except Exception as e:

        logging.exception(
            f"Erro detalhes funcionário: {e}"
        )

        return jsonify({
            "message": f"Erro detalhes funcionário: {str(e)}"
        }), 500



import re
import unicodedata


def calcular_pontos_item(item):

    desc = (
        item.get("descricao", "")
        .lower()
    )

    desc = unicodedata.normalize(
        "NFD",
        desc
    ).encode(
        "ascii",
        "ignore"
    ).decode(
        "utf-8"
    )

    palavras_leves = [
        "bucha",
        "rolamento",
        "kit amortecedor",
        "kit do amortecedor",
        "reparo",
        "anel",
        "arruela",
        "porca",
        "parafuso",
        "trava",
        "grampos",
        "grampo",
        "vedacao",
        "coifa",
        "tampa reservatorio",
        "tampa radiador",
        "filtro"
    ]

    palavras_medias = [
        "coxim",
        "kit correia"
    ]

    if any(p in desc for p in palavras_leves):
        return 2

    if any(p in desc for p in palavras_medias):
        return 5

    if (
        "balanca" in desc or
        "bandeja" in desc or
        "braco" in desc or
        "semi eixo" in desc or
        "semi-eixo" in desc or
        "deslizante" in desc or
        "comando de valvula" in desc or
        "comando valvula" in desc or
        "amortecedor" in desc or
        "caixa de direcao" in desc or
        "homocinetica completa" in desc or
        "radiador" in desc or
        "embreagem" in desc or
        "carter" in desc or
        "tampa valvula" in desc or
        "disco" in desc
    ):
        return 10

    if (
        "junta homocinetica" in desc or
        "tulipa com trizeta" in desc or
        "pistao" in desc or
        "pastilha" in desc or
        "sapata" in desc or
        "lona" in desc
    ):
        return 7

    if (
        "mangueira" in desc or
        "cilindro" in desc or
        "coxim" in desc or
        "pivo" in desc or
        "cabo" in desc or
        "junta" in desc or
        "bomba" in desc or
        "carcaca" in desc or
        "antichama" in desc or
        "tubo" in desc or
        "reservatorio" in desc or
        "reser" in desc or
        "parafusos cabecote" in desc or
        "terminal" in desc or
        "kit correia" in desc or
        "barra de direcao" in desc or
        "barra axial" in desc or
        "barra" in desc
    ):
        return 5

    return 2


def normalizar_rua(texto=""):

    return (
        str(texto)
        .upper()
        .replace(" ", "")
        .lstrip("0")
    )


def extrair_ruas_loc(loc=""):

    resultado = []

    for parte in str(loc).upper().split("/"):

        match = re.search(r'([A-Z0-9]+)', parte)

        if match:
            resultado.append(match.group(1))

    return resultado


def extrair_ruas_caixa(caixa=""):

    texto = (
        str(caixa)
        .upper()
        .replace("CAIXA", "")
    )

    resultado = []

    for parte in texto.split("/"):

        match = re.search(r'([A-Z0-9]+)', parte)

        if match:
            resultado.append(match.group(1))

    return resultado


def extrair_numero_loc(loc=""):

    match = re.search(
        r'(\d{3})[A-Z]',
        str(loc).upper()
    )

    if not match:
        return None

    return int(match.group(1))


def validar_caixa(item):

    caixa = (
        str(item.get("caixa") or "")
        .upper()
        .strip()
    )

    if not caixa or caixa == "0":

        return (
            False,  # valida
            True    # ignorar
        )

    numero_loc = extrair_numero_loc(
        item.get("loc_em_conferencia")
    )

    # REGRA UNIVERSAL CIMA/BAIXO

    if numero_loc is not None:

        if "CIMA" in caixa:

            return (
                numero_loc >= 30,
                False
            )

        if "BAIXO" in caixa:

            return (
                numero_loc <= 29,
                False
            )

    # REGRA PADRÃO

    ruas_loc = extrair_ruas_loc(
        item.get("loc_em_conferencia")
    )

    ruas_caixa = extrair_ruas_caixa(
        caixa
    )

    valida = any(
        normalizar_rua(loc)
        ==
        normalizar_rua(cx)
        for loc in ruas_loc
        for cx in ruas_caixa
    )

    return (
        valida,
        False
    )


@app.route("/api/produtividade", methods=["GET"])
def produtividade():

    try:

        data_inicio = request.args.get("data_inicio")
        data_fim = request.args.get("data_fim")

        if not data_inicio or not data_fim:
            return jsonify({
                "erro": "data_inicio e data_fim são obrigatórios"
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        query = """
            SELECT
                i.nfe_id,
                i.conferente,
                i.descricao,
                i.basico,
                i.qtd_conferida,
                i.loc_sistema,
                i.loc_em_conferencia,
                i.caixa,
                i.status_item,
                i.created_at,
                i.data_conferencia

            FROM nfe_item i

            WHERE
                DATE(i.data_conferencia) BETWEEN %s AND %s
                AND (
                    i.status_item = 'ITEM_CONFERIDO'
                    OR COALESCE(i.qtd_conferida,0) > 0
                )
        """

        cursor.execute(
            query,
            [data_inicio, data_fim]
        )

        itens = cursor.fetchall()

        # funcionários
        cursor.execute("""
            SELECT codigo, nome
            FROM funcionarios_guarda
        """)

        funcionarios = {
            str(f["codigo"]): f["nome"]
            for f in cursor.fetchall()
        }

        cursor.execute("""
            SELECT
                usuario,
                COUNT(DISTINCT nota_id) AS notasRecebidas
            FROM nfe_item_movimentacao_log
            WHERE
                acao = 'Recebimento confirmado'
                AND DATE(data_hora) BETWEEN %s AND %s
            GROUP BY usuario
        """, [data_inicio, data_fim])

        notas_recebidas = {
            str(r["usuario"]): r["notasRecebidas"]
            for r in cursor.fetchall()
        }

        resultado = {}

        for item in itens:

            conf = (
                item["conferente"]
                or "SEM_CONFERENTE"
            )

            if conf not in resultado:

                resultado[conf] = {
                    "conferente": conf,
                    "nome": funcionarios.get(conf, conf),
                    "notas": set(),
                    "notasRecebidas": notas_recebidas.get(conf, 0),
                    "itens": 0,
                    "pontos": 0,
                    "descontos": 0,
                    "errosCaixa": 0,
                    "pontosPesados": 0,
                    "ultimaConferencia": item["data_conferencia"],
                    "detalhes": []
                }

            qtd = int(
                item["qtd_conferida"] or 1
            )

            pontos = calcular_pontos_item(item)

            valida, ignorar = validar_caixa(item)

            if ignorar:
                continue

            resultado[conf]["notas"].add(
                item["nfe_id"]
            )

            if (
                resultado[conf]["ultimaConferencia"] is None
                or item["data_conferencia"] > resultado[conf]["ultimaConferencia"]
            ):
                resultado[conf]["ultimaConferencia"] = item["data_conferencia"]

            resultado[conf]["itens"] += qtd

            resultado[conf]["pontos"] += (
                pontos * qtd
            )

            if pontos >= 10:
                resultado[conf]["pontosPesados"] += qtd

            pts_total = pontos * qtd

            if not valida:

                resultado[conf]["descontos"] += 30

                resultado[conf]["errosCaixa"] += 1

                resultado[conf]["detalhes"].append({
                    "tipo": item["descricao"],
                    "codigo": item["basico"],
                    "quantidade": qtd,
                    "pontosUnitario": pontos,
                    "pontosTotal": -30,
                    "erro": True,
                    "localizacao": item["loc_em_conferencia"],
                    "caixaItem": item["caixa"],
                    "motivo": f"Caixa incorreta ({item['caixa']})"
                })

            else:

                resultado[conf]["detalhes"].append({
                    "tipo": item["descricao"],
                    "codigo": item["basico"],
                    "quantidade": qtd,
                    "pontosUnitario": pontos,
                    "pontosTotal": pts_total,
                    "erro": False,
                    "localizacao": item["loc_em_conferencia"]
                })

        dados = []

        for r in resultado.values():

            pontos_finais = (
                r["pontos"]
                - r["descontos"]
            )

            produtividade = (
                (pontos_finais / r["pontos"]) * 100
                if r["pontos"] > 0
                else 100
            )

            xp = (
            pontos_finais * 10
            + r["itens"] * 2
            - r["errosCaixa"] * 300
            + r["notasRecebidas"] * 750
            )

            dados.append({

                "conferente":
                    r["conferente"],

                "nome":
                    r["nome"],

                "notas":
                    len(r["notas"]),

                "notasRecebidas":
                    r["notasRecebidas"],

                "itens":
                    r["itens"],

                "pontos":
                    r["pontos"],

                "descontos":
                    r["descontos"],

                "errosCaixa":
                    r["errosCaixa"],

                "pontosPesados":
                    r["pontosPesados"],

                "pontosFinais":
                    pontos_finais,

                "produtividade":
                    round(produtividade, 1),

                "xp":
                    xp,

                "ultimaConferencia":
                    r["ultimaConferencia"],

                "detalhes":
                    r["detalhes"]
            })

        dados.sort(
            key=lambda x: x["xp"],
            reverse=True
        )

        return jsonify({
            "items": dados,
            "total": len(dados)
        })

    except Exception as e:

        logger.error(
            f"Erro produtividade: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/temporadas/atual", methods=["GET"])
def temporada_atual():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                nome,
                data_inicio,
                data_fim,
                ativa
            FROM temporadas
            WHERE ativa = TRUE
            LIMIT 1
        """)

        temporada = cursor.fetchone()

        if not temporada:

            return jsonify({
                "erro": "Nenhuma temporada ativa"
            }), 404

        hoje = datetime.now().date()

        dias_restantes = (
            temporada["data_fim"] - hoje
        ).days

        temporada["dias_restantes"] = max(
            0,
            dias_restantes
        )

        return jsonify(temporada)

    except Exception as e:

        logger.error(
            f"Erro temporada atual: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/temporadas", methods=["GET"])
def listar_temporadas():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                nome,
                data_inicio,
                data_fim,
                ativa
            FROM temporadas
            ORDER BY id DESC
        """)

        temporadas = cursor.fetchall()

        return jsonify({
            "items": temporadas,
            "total": len(temporadas)
        })

    except Exception as e:

        logger.error(
            f"Erro temporadas: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/loja/catalogo", methods=["GET"])
def catalogo_loja():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                nome,
                categoria,
                preco,
                icone,
                descricao,
                raridade,
                colecao_id,
                colecao,
                evento
            FROM loja_itens
            ORDER BY preco ASC
        """)

        itens = cursor.fetchall()

        return jsonify({
            "items": itens,
            "total": len(itens)
        })

    except Exception as e:

        logger.error(
            f"Erro catalogo loja: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/temporadas/ranking", methods=["GET"])
def ranking_temporada():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Busca temporada ativa
        cursor.execute("""
            SELECT
                id,
                nome,
                data_inicio,
                data_fim
            FROM temporadas
            WHERE ativa = TRUE
            LIMIT 1
        """)

        temporada = cursor.fetchone()

        if not temporada:

            return jsonify({
                "erro": "Nenhuma temporada ativa"
            }), 404

        data_inicio = temporada["data_inicio"]
        data_fim = temporada["data_fim"]

        query = """
            SELECT
                i.nfe_id,
                i.conferente,
                i.descricao,
                i.basico,
                i.qtd_conferida,
                i.loc_sistema,
                i.loc_em_conferencia,
                i.caixa,
                i.status_item,
                i.created_at,
                i.data_conferencia

            FROM nfe_item i

            WHERE
                DATE(i.data_conferencia)
                BETWEEN %s AND %s

                AND (
                    i.status_item = 'ITEM_CONFERIDO'
                    OR COALESCE(i.qtd_conferida,0) > 0
                )
        """

        cursor.execute(
            query,
            [data_inicio, data_fim]
        )

        itens = cursor.fetchall()

        # Funcionários
        cursor.execute("""
            SELECT codigo, nome
            FROM funcionarios_guarda
        """)

        funcionarios = {
            str(f["codigo"]): f["nome"]
            for f in cursor.fetchall()
        }

        # Perfis/Cosméticos
        cursor.execute("""
            SELECT
                codigo,
                avatar_id,
                titulo_id,
                moldura_id,
                efeito_id
            FROM usuario_perfil
        """)

        perfis = {
            str(p["codigo"]): p
            for p in cursor.fetchall()
        }

        resultado = {}

        for item in itens:

            conf = (
                item["conferente"]
                or "SEM_CONFERENTE"
            )

            if conf not in resultado:

                resultado[conf] = {
                    "conferente": conf,
                    "nome": funcionarios.get(conf, conf),
                    "notas": set(),
                    "itens": 0,
                    "pontos": 0,
                    "descontos": 0,
                    "errosCaixa": 0,
                    "pontosPesados": 0,
                    "ultimaConferencia": item["data_conferencia"]
                }

            qtd = int(
                item["qtd_conferida"] or 1
            )

            pontos = calcular_pontos_item(item)

            valida, ignorar = validar_caixa(item)

            if ignorar:
                continue

            resultado[conf]["notas"].add(
                item["nfe_id"]
            )

            if (
                resultado[conf]["ultimaConferencia"] is None
                or item["data_conferencia"]
                > resultado[conf]["ultimaConferencia"]
            ):
                resultado[conf]["ultimaConferencia"] = (
                    item["data_conferencia"]
                )

            resultado[conf]["itens"] += qtd

            resultado[conf]["pontos"] += (
                pontos * qtd
            )

            if pontos >= 10:
                resultado[conf]["pontosPesados"] += qtd

            if not valida:

                resultado[conf]["descontos"] += 30

                resultado[conf]["errosCaixa"] += 1

        ranking = []

        for r in resultado.values():

            pontos_finais = (
                r["pontos"]
                - r["descontos"]
            )

            produtividade = (
                (pontos_finais / r["pontos"]) * 100
                if r["pontos"] > 0
                else 100
            )

            xp = (
                pontos_finais * 10
                + r["itens"] * 2
                - r["errosCaixa"] * 20
            )

            perfil = perfis.get(
                str(r["conferente"]),
                {}
            )

            ranking.append({

                "codigo":
                    r["conferente"],

                "nome":
                    r["nome"],

                "notas":
                    len(r["notas"]),

                "itens":
                    r["itens"],

                "pontos":
                    r["pontos"],

                "descontos":
                    r["descontos"],

                "errosCaixa":
                    r["errosCaixa"],

                "pontosPesados":
                    r["pontosPesados"],

                "pontosFinais":
                    pontos_finais,

                "produtividade":
                    round(produtividade, 1),

                "xp":
                    xp,

                "ultimaConferencia":
                    r["ultimaConferencia"],

                # Cosméticos equipados
                "avatar_id":
                    perfil.get("avatar_id"),

                "titulo_id":
                    perfil.get("titulo_id"),

                "moldura_id":
                    perfil.get("moldura_id"),

                "efeito_id":
                    perfil.get("efeito_id")

            })

        ranking.sort(
            key=lambda x: x["xp"],
            reverse=True
        )

        for posicao, jogador in enumerate(
            ranking,
            start=1
        ):
            jogador["posicao"] = posicao

        return jsonify({

            "temporada": {
                "id": temporada["id"],
                "nome": temporada["nome"],
                "inicio": data_inicio,
                "fim": data_fim
            },

            "ranking": ranking,

            "total": len(ranking)

        })

    except Exception as e:

        logger.error(
            f"Erro ranking temporada: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route(
    "/api/temporadas/salvar-ranking",
    methods=["POST"]
)
def salvar_ranking_temporada():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Temporada ativa
        cursor.execute("""
            SELECT
                id,
                nome
            FROM temporadas
            WHERE ativa = TRUE
            LIMIT 1
        """)

        temporada = cursor.fetchone()

        if not temporada:

            return jsonify({
                "erro": "Nenhuma temporada ativa"
            }), 404

        temporada_id = temporada["id"]

        # Apaga snapshot anterior
        cursor.execute("""
            DELETE FROM temporada_ranking
            WHERE temporada_id = %s
        """, (temporada_id,))

        # Buscar dados da produtividade da temporada
        cursor.execute("""
            SELECT
                i.nfe_id,
                i.conferente,
                i.descricao,
                i.basico,
                i.qtd_conferida,
                i.loc_sistema,
                i.loc_em_conferencia,
                i.caixa,
                i.status_item,
                i.data_conferencia

            FROM nfe_item i

            WHERE
                DATE(i.data_conferencia)
                BETWEEN (
                    SELECT data_inicio
                    FROM temporadas
                    WHERE id = %s
                )
                AND (
                    SELECT data_fim
                    FROM temporadas
                    WHERE id = %s
                )

                AND (
                    i.status_item = 'ITEM_CONFERIDO'
                    OR COALESCE(i.qtd_conferida,0) > 0
                )
        """, (
            temporada_id,
            temporada_id
        ))

        itens = cursor.fetchall()

        cursor.execute("""
            SELECT
                codigo,
                nome
            FROM funcionarios_guarda
        """)

        funcionarios = {
            str(f["codigo"]): f["nome"]
            for f in cursor.fetchall()
        }

        # Buscar quantidade de notas recebidas na temporada
        cursor.execute("""
            SELECT
                usuario,
                COUNT(DISTINCT nota_id) AS recebimentos
            FROM nfe_item_movimentacao_log
            WHERE
                acao = 'Recebimento confirmado'
                AND DATE(data_hora) BETWEEN (
                    SELECT data_inicio
                    FROM temporadas
                    WHERE id = %s
                )
                AND (
                    SELECT data_fim
                    FROM temporadas
                    WHERE id = %s
                )
            GROUP BY usuario
        """, (
            temporada_id,
            temporada_id
        ))

        recebimentos = {
            str(r["usuario"]): r["recebimentos"]
            for r in cursor.fetchall()
        }

        # Buscar quantidade de sincronizacoes recebidas na temporada
        cursor.execute("""
            SELECT
                usuario,
                COUNT(DISTINCT nota_id) AS sincronizacoes
            FROM nfe_item_movimentacao_log
            WHERE
                acao = 'Sincronizou nota'
                AND DATE(data_hora) BETWEEN (
                    SELECT data_inicio
                    FROM temporadas
                    WHERE id = %s
                )
                AND (
                    SELECT data_fim
                    FROM temporadas
                    WHERE id = %s
                )
            GROUP BY usuario
        """, (
            temporada_id,
            temporada_id
        ))

        sincronizacoes = {
            str(r["usuario"]): r["sincronizacoes"]
            for r in cursor.fetchall()
        }

        resultado = {}

        for item in itens:

            conf = (
                item["conferente"]
                or "SEM_CONFERENTE"
            )

            if conf not in resultado:

                resultado[conf] = {
                "codigo": conf,
                "nome": funcionarios.get(conf, conf),
                "notas": set(),
                "recebimentos": recebimentos.get(conf, 0),
                "sincronizacoes": sincronizacoes.get(conf, 0),
                "itens": 0,
                "pontos": 0,
                "descontos": 0,
                "errosCaixa": 0
            }   

            valida, ignorar = validar_caixa(item)

            if ignorar:
                continue

            qtd = int(
                item["qtd_conferida"] or 1
            )

            pontos = calcular_pontos_item(item)

            resultado[conf]["notas"].add(
                item["nfe_id"]
            )

            resultado[conf]["itens"] += qtd

            resultado[conf]["pontos"] += (
                pontos * qtd
            )

            if not valida:

                resultado[conf]["descontos"] += 30

                resultado[conf]["errosCaixa"] += 1

        ranking = []

        for r in resultado.values():

            pontos_finais = (
                r["pontos"]
                - r["descontos"]
            )

            produtividade = (
                (pontos_finais / r["pontos"]) * 100
                if r["pontos"] > 0
                else 100
            )

            xp = (
                pontos_finais * 10
                + r["itens"] * 2
                - r["errosCaixa"] * 300
                + r["recebimentos"] * 750
            )

            ranking.append({

            "codigo":
                r["codigo"],

            "nome":
                r["nome"],

            "xp":
                xp,

            "pontos":
                pontos_finais,

            "itens":
                r["itens"],

            "notas":
                len(r["notas"]),

            "recebimentos":
                r["recebimentos"],

            "sincronizacoes":
                r["sincronizacoes"],

            "produtividade":
                round(produtividade, 1)

        })

        ranking.sort(
            key=lambda x: x["xp"],
            reverse=True
        )

        for posicao, jogador in enumerate(
            ranking,
            start=1
        ):

            cursor.execute("""
                INSERT INTO temporada_ranking
                (
                    temporada_id,
                    codigo,
                    nome,
                    xp,
                    pontos,
                    itens,
                    notas,
                    recebimentos,
                    sincronizacoes,
                    produtividade,
                    posicao
                )
                VALUES
                (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                )
            """, (

                temporada_id,

                jogador["codigo"],

                jogador["nome"],

                jogador["xp"],

                jogador["pontos"],

                jogador["itens"],

                jogador["notas"],

                jogador["recebimentos"],

                jogador["sincronizacoes"],

                jogador["produtividade"],

                posicao

            ))

        mysql_conn.commit()

        return jsonify({

            "sucesso": True,

            "temporada": temporada["nome"],

            "participantes": len(ranking),

            "ranking_salvo": len(ranking)

        })

    except Exception as e:

        mysql_conn.rollback()

        logger.error(
            f"Erro salvar ranking: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route(
    "/api/temporadas/<int:temporada_id>/ranking",
    methods=["GET"]
)
def ranking_temporada_historico(
    temporada_id
):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        # ==========================
        # TEMPORADA
        # ==========================

        cursor.execute("""
            SELECT
                id,
                nome,
                data_inicio,
                data_fim,
                ativa
            FROM temporadas
            WHERE id = %s
        """, (temporada_id,))

        temporada = cursor.fetchone()

        if not temporada:

            return jsonify({
                "erro":
                "Temporada não encontrada"
            }), 404

        # ==========================
        # RANKING
        # ==========================

        cursor.execute("""
            SELECT

                tr.posicao,
                tr.codigo,
                tr.nome,
                tr.xp,
                tr.pontos,
                tr.itens,
                tr.notas,
                tr.produtividade,
                tr.recebimentos,
                tr.sincronizacoes,

                up.avatar_id,
                up.titulo_id,
                up.moldura_id,
                up.efeito_id

            FROM temporada_ranking tr

            LEFT JOIN usuario_perfil up
                ON up.codigo = tr.codigo

            WHERE tr.temporada_id = %s

            ORDER BY tr.posicao ASC
        """, (temporada_id,))

        ranking = cursor.fetchall()

        # ==========================
        # CAMPEÃO
        # ==========================

        campeao = (
            ranking[0]
            if ranking
            else None
        )

        # ==========================
        # ESTATÍSTICAS
        # ==========================

        participantes = len(ranking)

        xp_total = sum(
            jogador["xp"] or 0
            for jogador in ranking
        )

        itens_total = sum(
            jogador["itens"] or 0
            for jogador in ranking
        )

        notas_total = sum(
            jogador["notas"] or 0
            for jogador in ranking
        )

        pontos_total = sum(
            jogador["pontos"] or 0
            for jogador in ranking
        )

        recebimentos_total = sum(
            jogador["recebimentos"] or 0
            for jogador in ranking
        )

        sincronizacoes_total = sum(
            jogador["sincronizacoes"] or 0
            for jogador in ranking
        )

        produtividade_media = round(

            sum(
                jogador["produtividade"] or 0
                for jogador in ranking
            ) / participantes,

            1

        ) if participantes > 0 else 0

        # ==========================
        # RETORNO
        # ==========================

        return jsonify({

            "temporada": {

                "id":
                    temporada["id"],

                "nome":
                    temporada["nome"],

                "data_inicio":
                    temporada["data_inicio"],

                "data_fim":
                    temporada["data_fim"],

                "ativa":
                    temporada["ativa"]

            },

            "campeao": campeao,

            "estatisticas": {

                "participantes":
                    participantes,

                "xp_total":
                    xp_total,

                "itens_total":
                    itens_total,

                "notas_total":
                    notas_total,

                "pontos_total":
                    pontos_total,

                "recebimentos_total":
                    recebimentos_total,

                "sincronizacoes_total":
                    sincronizacoes_total,

                "produtividade_media":
                    produtividade_media

            },

            "ranking": ranking,

            "top10": ranking[:10],

            "total":
                participantes

        })

    except Exception as e:

        logger.error(
            f"Erro ranking histórico: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route(
    "/api/loja/comprar",
    methods=["POST"]
)
def comprar_item_loja():

    try:

        dados = request.get_json()

        codigo = dados.get("codigo")
        item_id = dados.get("item_id")

        if not codigo or not item_id:

            return jsonify({
                "erro": "codigo e item_id são obrigatórios"
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(
            dictionary=True
        )

        # Item existe?

        cursor.execute("""
            SELECT
                id,
                nome,
                preco,
                categoria
            FROM loja_itens
            WHERE id = %s
        """, (item_id,))

        item = cursor.fetchone()

        if not item:

            return jsonify({
                "erro": "Item não encontrado"
            }), 404

        # Usuário possui saldo?

        cursor.execute("""
            SELECT saldo
            FROM usuario_sigelcoins
            WHERE codigo = %s
        """, (codigo,))

        saldo_row = cursor.fetchone()

        if not saldo_row:

            cursor.execute("""
                INSERT INTO usuario_sigelcoins
                (
                    codigo,
                    saldo
                )
                VALUES
                (
                    %s,
                    0
                )
            """, (codigo,))

            saldo = 0

        else:

            saldo = saldo_row["saldo"]

        # Já possui item?

        cursor.execute("""
            SELECT id
            FROM usuario_inventario
            WHERE codigo = %s
            AND item_id = %s
        """, (
            codigo,
            item_id
        ))

        possui = cursor.fetchone()

        if possui:

            return jsonify({
                "erro":
                "Você já possui este item"
            }), 400

        # Saldo suficiente?

        if saldo < item["preco"]:

            return jsonify({

                "erro":
                    "Saldo insuficiente",

                "saldo":
                    saldo,

                "preco":
                    item["preco"]

            }), 400

        novo_saldo = (
            saldo -
            item["preco"]
        )

        # Atualiza saldo

        cursor.execute("""
            UPDATE usuario_sigelcoins
            SET saldo = %s
            WHERE codigo = %s
        """, (
            novo_saldo,
            codigo
        ))

        # Adiciona inventário

        cursor.execute("""
            INSERT INTO usuario_inventario
            (
                codigo,
                item_id,
                equipado
            )
            VALUES
            (
                %s,
                %s,
                FALSE
            )
        """, (
            codigo,
            item_id
        ))

        # Histórico compra

        cursor.execute("""
            INSERT INTO loja_compras
            (
                codigo,
                item_id,
                preco
            )
            VALUES
            (
                %s,
                %s,
                %s
            )
        """, (
            codigo,
            item_id,
            item["preco"]
        ))

        # Movimentação SigelCoins
        # Remova este bloco se ainda não criou a tabela

        try:

            cursor.execute("""
                INSERT INTO sigelcoins_movimentacoes
                (
                    codigo,
                    valor,
                    tipo,
                    descricao
                )
                VALUES
                (
                    %s,
                    %s,
                    'COMPRA',
                    %s
                )
            """, (

                codigo,

                -item["preco"],

                f"Compra de {item['nome']}"

            ))

        except:
            pass

        mysql_conn.commit()

        return jsonify({

            "sucesso": True,

            "item": item["nome"],

            "preco": item["preco"],

            "saldo_anterior": saldo,

            "saldo_atual": novo_saldo

        })

    except Exception as e:

        mysql_conn.rollback()

        logger.error(
            f"Erro comprar item: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route(
    "/api/loja/equipar",
    methods=["POST"]
)
def equipar_item():

    try:

        dados = request.get_json()

        codigo = dados.get("codigo")
        item_id = dados.get("item_id")

        if not codigo or not item_id:

            return jsonify({
                "erro": "codigo e item_id são obrigatórios"
            }), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(
            dictionary=True
        )

        # Verifica se usuário possui item

        cursor.execute("""
            SELECT
                ui.id,
                li.id AS item_id,
                li.nome,
                li.categoria
            FROM usuario_inventario ui

            INNER JOIN loja_itens li
                ON li.id = ui.item_id

            WHERE
                ui.codigo = %s
                AND ui.item_id = %s
        """, (
            codigo,
            item_id
        ))

        item = cursor.fetchone()

        if not item:

            return jsonify({
                "erro":
                "Item não encontrado no inventário"
            }), 404

        categoria = item["categoria"]

        campos = {
            "avatar": "avatar_id",
            "titulo": "titulo_id",
            "moldura": "moldura_id",
            "efeito": "efeito_id"
        }

        if categoria not in campos:

            return jsonify({
                "erro":
                f"Categoria inválida: {categoria}"
            }), 400

        campo = campos[categoria]

        # Cria perfil caso não exista

        cursor.execute("""
            SELECT codigo
            FROM usuario_perfil
            WHERE codigo = %s
        """, (codigo,))

        perfil = cursor.fetchone()

        if not perfil:

            cursor.execute("""
                INSERT INTO usuario_perfil
                (
                    codigo
                )
                VALUES
                (
                    %s
                )
            """, (codigo,))

        # Atualiza item equipado

        query = f"""
            UPDATE usuario_perfil
            SET {campo} = %s
            WHERE codigo = %s
        """

        cursor.execute(
            query,
            (
                item_id,
                codigo
            )
        )

        mysql_conn.commit()

        # Retorna perfil atualizado

        cursor.execute("""
            SELECT
                *
            FROM usuario_perfil
            WHERE codigo = %s
        """, (codigo,))

        perfil_atualizado = cursor.fetchone()

        return jsonify({

            "sucesso": True,

            "mensagem":
                f"{item['nome']} equipado com sucesso",

            "categoria":
                categoria,

            "perfil":
                perfil_atualizado

        })

    except Exception as e:

        mysql_conn.rollback()

        logger.error(
            f"Erro equipar item: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if 'cursor' in locals():
            cursor.close()

        if 'mysql_conn' in locals():
            mysql_conn.close()


def calcular_produtividade_periodo(cursor, codigo, data_inicio, data_fim):

    cursor.execute("""
        SELECT
            i.nfe_id,
            i.descricao,
            i.basico,
            i.qtd_conferida,
            i.loc_sistema,
            i.loc_em_conferencia,
            i.caixa,
            i.status_item,
            i.data_conferencia

        FROM nfe_item i

        WHERE

            i.conferente = %s

            AND i.data_conferencia BETWEEN %s AND %s

            AND (

                i.status_item = 'ITEM_CONFERIDO'

                OR COALESCE(i.qtd_conferida,0) > 0

            )
    """, (

        codigo,
        data_inicio,
        data_fim

    ))

    itens = cursor.fetchall()

    notas = set()

    total_itens = 0

    pontos = 0

    descontos = 0

    erros_caixa = 0

    for item in itens:

        qtd = int(
            item["qtd_conferida"] or 1
        )

        pontos_item = calcular_pontos_item(
            item
        )

        valida, ignorar = validar_caixa(
            item
        )

        if ignorar:
            continue

        notas.add(
            item["nfe_id"]
        )

        total_itens += qtd

        pontos += (
            pontos_item * qtd
        )

        if not valida:

            descontos += 30

            erros_caixa += 1

    pontos_finais = (
        pontos - descontos
    )

    xp = (

        pontos_finais * 10

        + total_itens * 2

        - erros_caixa * 20

    )

    produtividade = (

        (pontos_finais / pontos) * 100

        if pontos > 0

        else 100

    )

    return {

        "itens": total_itens,

        "notas": len(notas),

        "xp": xp,

        "pontos": pontos,

        "pontosFinais": pontos_finais,

        "produtividade": round(
            produtividade,
            1
        ),

        "errosCaixa": erros_caixa

    }


def calcular_patente(xp):

    if xp >= 1000000:
        return "TRANSCENDENTAL"

    if xp >= 750000:
        return "LENDÁRIO"

    if xp >= 500000:
        return "MESTRE"

    if xp >= 300000:
        return "ESMERALDA"

    if xp >= 150000:
        return "DIAMANTE"
    
    if xp >= 100000:
        return "PLATINA"

    if xp >= 70000:
        return "OURO"

    if xp >= 30000:
        return "PRATA"

    return "BRONZE"

def buscar_saldo(cursor, codigo):

    cursor.execute("""

        SELECT saldo

        FROM usuario_sigelcoins

        WHERE codigo=%s

    """, (codigo,))

    row = cursor.fetchone()

    if row:

        return row["saldo"]

    return 0

def buscar_item(cursor, item_id):

    if not item_id:
        return None

    cursor.execute("""

        SELECT

            id,

            nome,

            categoria,

            icone,

            descricao,

            raridade

        FROM loja_itens

        WHERE id=%s

    """, (item_id,))

    return cursor.fetchone()

def buscar_equipados(cursor, codigo):

    cursor.execute("""

        SELECT

            avatar_id,

            titulo_id,

            moldura_id,

            efeito_id

        FROM usuario_perfil

        WHERE codigo=%s

    """, (codigo,))

    perfil = cursor.fetchone()

    if not perfil:

        return {

            "avatar": None,

            "titulo": None,

            "moldura": None,

            "efeito": None

        }

    return {

        "avatar": buscar_item(
            cursor,
            perfil["avatar_id"]
        ),

        "titulo": buscar_item(
            cursor,
            perfil["titulo_id"]
        ),

        "moldura": buscar_item(
            cursor,
            perfil["moldura_id"]
        ),

        "efeito": buscar_item(
            cursor,
            perfil["efeito_id"]
        )

    }
    
def buscar_temporada(cursor, codigo):

    cursor.execute("""

        SELECT

            tr.temporada_id,

            tr.xp,

            tr.pontos,

            tr.itens,

            tr.notas,

            tr.produtividade,

            tr.posicao,

            t.nome,

            t.data_inicio,

            t.data_fim

        FROM temporada_ranking tr

        INNER JOIN temporadas t

            ON t.id=tr.temporada_id

        WHERE tr.codigo=%s

        ORDER BY tr.temporada_id DESC

        LIMIT 1

    """, (codigo,))

    row = cursor.fetchone()

    if not row:

        return None

    dias = (

        row["data_fim"] -

        date.today()

    ).days

    return {

        "id": row["temporada_id"],

        "nome": row["nome"],

        "data_inicio": row["data_inicio"],

        "data_fim": row["data_fim"],

        "dias_restantes": dias,

        "xp": row["xp"],

        "pontos": row["pontos"],

        "itens": row["itens"],

        "notas": row["notas"],

        "produtividade": float(
            row["produtividade"]
        ),

        "posicao": row["posicao"]

    }
    
def buscar_perfil(cursor, codigo):

    cursor.execute("""

        SELECT *

        FROM temporada_ranking

        WHERE codigo=%s

        ORDER BY temporada_id DESC

        LIMIT 1

    """, (codigo,))

    row = cursor.fetchone()

    if not row:

        return None

    return {

        "codigo": codigo,

        "xpTotal": row["xp"],

        "rankGeral": row["posicao"],

        "itensConferidos": row["itens"],

        "notasConferidas": row["notas"],

        "recebimentos": row["recebimentos"],

        "sincronizacoes": row["sincronizacoes"],

        "produtividade": float(
            row["produtividade"]
        ),

        "patenteGeral": calcular_patente(
            row["xp"]
        )

    }
    
def buscar_inventario(cursor, codigo):

    cursor.execute("""

        SELECT

            li.id,
            li.nome,
            li.categoria,
            li.icone,
            li.descricao,
            li.raridade,

            ui.equipado,
            ui.data_obtencao

        FROM usuario_inventario ui

        INNER JOIN loja_itens li
            ON li.id = ui.item_id

        WHERE ui.codigo = %s

        ORDER BY

            ui.equipado DESC,

            li.categoria,

            li.nome

    """, (codigo,))

    inventario = cursor.fetchall()

    for item in inventario:

        item["equipado"] = bool(item["equipado"])

    return inventario

def obter_periodo(tipo):

    hoje = date.today()

    if tipo == "DIARIA":

        inicio = datetime.combine(hoje, datetime.min.time())
        fim = datetime.combine(hoje, datetime.max.time())

    elif tipo == "SEMANAL":

        segunda = hoje - timedelta(days=hoje.weekday())
        domingo = segunda + timedelta(days=6)

        inicio = datetime.combine(segunda, datetime.min.time())
        fim = datetime.combine(domingo, datetime.max.time())

    else:

        primeiro = hoje.replace(day=1)

        if hoje.month == 12:
            ultimo = date(hoje.year, 12, 31)
        else:
            ultimo = date(hoje.year, hoje.month + 1, 1) - timedelta(days=1)

        inicio = datetime.combine(primeiro, datetime.min.time())
        fim = datetime.combine(ultimo, datetime.max.time())

    return inicio, fim

def garantir_missoes_periodo(cursor, codigo):

    # Busca todas as missões ativas
    cursor.execute("""
        SELECT
            id,
            tipo
        FROM missoes
        WHERE ativa = 1
        ORDER BY id
    """)

    missoes = cursor.fetchall()

    if not missoes:
        return False

    periodos = {}

    for missao in missoes:

        if missao["tipo"] not in periodos:

            periodos[missao["tipo"]] = obter_periodo(
                missao["tipo"]
            )

    datas_inicio = list({
        periodo[0]
        for periodo in periodos.values()
    })

    placeholders = ",".join(["%s"] * len(datas_inicio))

    cursor.execute(f"""
        SELECT
            missao_id,
            data_inicio
        FROM usuario_missoes
        WHERE codigo=%s
        AND data_inicio IN ({placeholders})
    """, (
        codigo,
        *datas_inicio
    ))

    existentes = {
        (
            linha["missao_id"],
            linha["data_inicio"]
        )
        for linha in cursor.fetchall()
    }

    dados_insert = []

    for missao in missoes:

        inicio, fim = periodos[
            missao["tipo"]
        ]

        if (
            missao["id"],
            inicio
        ) in existentes:
            continue

        dados_insert.append((
            codigo,
            missao["id"],
            inicio,
            fim
        ))

    if not dados_insert:
        return False

    cursor.executemany("""
        INSERT IGNORE INTO usuario_missoes(
            codigo,
            missao_id,
            progresso,
            concluida,
            recompensa_recebida,
            data_inicio,
            data_fim
        )
        VALUES(
            %s,
            %s,
            0,
            0,
            0,
            %s,
            %s
        )
    """, dados_insert)

    return len(dados_insert) > 0
        
def buscar_missoes(cursor, codigo):

    cursor.execute("""

        SELECT

            m.id,

            m.nome,

            m.descricao,

            m.tipo,

            m.objetivo,

            m.quantidade,

            m.recompensa_xp,

            m.recompensa_sigelcoins,

            m.recompensa_item,

            um.progresso,

            um.concluida,

            um.recompensa_recebida
            
        FROM missoes m

        LEFT JOIN usuario_missoes um

            ON um.missao_id = m.id

            AND um.codigo = %s

            AND NOW() BETWEEN um.data_inicio AND um.data_fim

        WHERE

            m.ativa = 1

        ORDER BY

            m.tipo,

            m.ordem,

            m.id

    """, (codigo,))

    dados = cursor.fetchall()

    retorno = {

        "diarias": [],

        "semanais": [],

        "mensais": []

    }

    for row in dados:

        missao = {

            "id": row["id"],

            "nome": row["nome"],

            "descricao": row["descricao"],

            "objetivo": row["objetivo"],

            "meta": row["quantidade"],

            "progresso": row["progresso"] or 0,

            "concluida": bool(
                row["concluida"] or 0
            ),

            "recompensa_recebida": bool(
                row["recompensa_recebida"] or 0
            ),

            "recompensa": {

                "xp": row["recompensa_xp"],

                "sigelcoins": row["recompensa_sigelcoins"],

                "item": row["recompensa_item"]

            }

        }

        if row["tipo"] == "DIARIA":

            retorno["diarias"].append(
                missao
            )

        elif row["tipo"] == "SEMANAL":

            retorno["semanais"].append(
                missao
            )

        else:

            retorno["mensais"].append(
                missao
            )

    return retorno

def atualizar_progresso_missoes(cursor, codigo):

    cursor.execute("""
        SELECT

        um.id,

        um.data_inicio,

        um.data_fim,

        m.objetivo,

        m.quantidade

    FROM usuario_missoes um

    INNER JOIN missoes m
        ON m.id = um.missao_id

    WHERE um.codigo=%s

    AND NOW() BETWEEN um.data_inicio AND um.data_fim
    
    ORDER BY um.id
    """, (codigo,))

    missoes = cursor.fetchall()
    if not missoes:
        return
    
    cache_produtividade = {}

    for missao in missoes:

        chave = (
            missao["data_inicio"],
            missao["data_fim"]
        )

        if chave not in cache_produtividade:

            cache_produtividade[chave] = calcular_produtividade_periodo(
                cursor,
                codigo,
                missao["data_inicio"],
                missao["data_fim"]
            )

        dados = cache_produtividade[chave]
        
        if missao["objetivo"] == "ITENS":
            progresso = dados["itens"]
        elif missao["objetivo"] == "NOTAS":
            progresso = dados["notas"]
        else:
            progresso = dados["xp"]
        concluida = progresso >= missao["quantidade"]

        cursor.execute("""
            UPDATE usuario_missoes
            SET
                progresso=%s,
                concluida=%s
            WHERE id=%s
            AND (
                progresso <> %s
                OR concluida <> %s
            )
        """, (
            progresso,
            concluida,
            missao["id"],
            progresso,
            concluida
        ))



def calcular_produtividade_total(cursor, codigo):

    cursor.execute("""
        SELECT

            COALESCE(SUM(itens), 0) AS itens,

            COALESCE(SUM(notas), 0) AS notas,

            COALESCE(SUM(xp), 0) AS xp,

            COALESCE(SUM(pontos), 0) AS pontos,

            COALESCE(SUM(posicao), 0) AS posicao,
                   
            COALESCE(SUM(produtividade), 0) AS produtividade,
                   
            COALESCE(SUM(recebimentos), 0) AS recebimentos,
            
            COALESCE(SUM(sincronizacoes), 0) AS sincronizacoes

        FROM temporada_ranking

        WHERE codigo=%s
    """, (codigo,))

    dados = cursor.fetchone()

    produtividade = 0

    return {

        "itens": dados["itens"],

        "notas": dados["notas"],

        "xp": dados["xp"],

        "pontos": dados["pontos"],

        "produtividade": dados["produtividade"],

        "recebimentos": dados["recebimentos"],

        "sincronizacoes": dados["sincronizacoes"]

    }

def garantir_conquistas(cursor, codigo):

    cursor.execute("""
        SELECT id
        FROM conquistas
        WHERE ativa=1
    """)

    conquistas = cursor.fetchall()

    if not conquistas:
        return False

    cursor.execute("""
        SELECT conquista_id
        FROM usuario_conquistas
        WHERE codigo=%s
    """, (codigo,))

    existentes = {
        c["conquista_id"]
        for c in cursor.fetchall()
    }

    inserts = []

    for conquista in conquistas:

        if conquista["id"] in existentes:
            continue

        inserts.append((
            codigo,
            conquista["id"]
        ))

    if not inserts:
        return False

    cursor.executemany("""
        INSERT IGNORE INTO usuario_conquistas(

            codigo,

            conquista_id,

            progresso,

            concluida,

            recompensa_recebida

        )
        VALUES(
            %s,
            %s,
            0,
            0,
            0
        )
    """, inserts)

    return True

def atualizar_progresso_conquistas(cursor, codigo):

    cursor.execute("""

        SELECT

            uc.id,

            c.objetivo,

            c.quantidade

        FROM usuario_conquistas uc

        INNER JOIN conquistas c

            ON c.id = uc.conquista_id

        WHERE uc.codigo=%s

    """, (codigo,))

    conquistas = cursor.fetchall()

    if not conquistas:
        return

    dados = calcular_produtividade_total(
        cursor,
        codigo
    )

    for conquista in conquistas:

        if conquista["objetivo"] == "ITENS":
            progresso = dados["itens"]

        elif conquista["objetivo"] == "NOTAS":
            progresso = dados["notas"]

        elif conquista["objetivo"] == "RECEBIMENTOS":
            progresso = dados["recebimentos"]

        elif conquista["objetivo"] == "SINCRONIZACOES":
            progresso = dados["sincronizacoes"]

        elif conquista["objetivo"] == "XP":
            progresso = dados["xp"]

        concluida = progresso >= conquista["quantidade"]

        cursor.execute("""

            UPDATE usuario_conquistas

            SET

                progresso=%s,

                concluida=%s,

                data_desbloqueio=
                    IF(
                        %s=1
                        AND data_desbloqueio IS NULL,
                        NOW(),
                        data_desbloqueio
                    )

            WHERE id=%s

        """, (

            progresso,

            concluida,

            concluida,

            conquista["id"]

        ))

def buscar_conquistas(cursor, codigo):

    cursor.execute("""

        SELECT

            c.id,

            c.nome,

            c.descricao,

            c.icone,

            c.quantidade,

            c.recompensa,
                   
            c.raridade,

            uc.progresso,

            uc.data_desbloqueio

        FROM conquistas c

        LEFT JOIN usuario_conquistas uc

            ON uc.conquista_id = c.id

            AND uc.codigo = %s

        ORDER BY

            c.id DESC

    """, (codigo,))

    lista = cursor.fetchall()

    for conquista in lista:

        conquista["progresso"] = conquista["progresso"] or 0

        conquista["meta"] = conquista["quantidade"]

        conquista["desbloqueada"] = (
            conquista["data_desbloqueio"] is not None
        )

        del conquista["quantidade"]

    return lista

def buscar_colecoes(cursor, codigo):

    cursor.execute("""
        SELECT

            li.colecao_id AS id,

            MAX(li.colecao) AS nome,

            COUNT(*) AS total_itens,

            SUM(
                CASE
                    WHEN ui.item_id IS NOT NULL THEN 1
                    ELSE 0
                END
            ) AS itens_usuario

        FROM loja_itens li

        LEFT JOIN usuario_inventario ui
            ON ui.item_id = li.id
           AND ui.codigo = %s

        WHERE li.colecao_id IS NOT NULL

        GROUP BY li.colecao_id

        ORDER BY li.colecao_id

    """, (codigo,))

    colecoes = cursor.fetchall()

    for colecao in colecoes:

        colecao["progresso"] = int(
            colecao["itens_usuario"] * 100 / colecao["total_itens"]
        )

        colecao["completa"] = (
            colecao["itens_usuario"] == colecao["total_itens"]
        )

    return colecoes

def buscar_historico(cursor, codigo):

    cursor.execute("""
        
        SELECT

            tr.temporada_id,

            t.nome,

            tr.posicao,

            tr.xp,

            tr.pontos,

            tr.itens,

            tr.notas,

            tr.produtividade

        FROM temporada_ranking tr

        INNER JOIN temporadas t

            ON t.id = tr.temporada_id

        WHERE tr.codigo = %s

        ORDER BY tr.temporada_id DESC

    """, (codigo,))

    historico = cursor.fetchall()

    for temporada in historico:

        temporada["produtividade"] = float(
            temporada["produtividade"]
        )

    return historico




def serializar(obj):

    if isinstance(obj, list):

        return [
            serializar(x)
            for x in obj
        ]

    if isinstance(obj, dict):

        return {

            k: serializar(v)

            for k, v in obj.items()

        }

    if isinstance(obj, Decimal):

        return float(obj)

    if isinstance(obj, datetime):

        return obj.strftime("%Y-%m-%d %H:%M:%S")

    if isinstance(obj, date):

        return obj.strftime("%Y-%m-%d")

    return obj
    
@app.route(
    "/api/loja/perfil/<codigo>",
    methods=["GET"]
)
def perfil_loja(codigo):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        garantir_missoes_periodo(
            cursor,
            codigo
        )
        
        mysql_conn.commit()
            
        atualizar_progresso_missoes(
            cursor,
            codigo
        )

        mysql_conn.commit()

        garantir_conquistas(
            cursor,
            codigo
        )

        mysql_conn.commit()

        atualizar_progresso_conquistas(
            cursor,
            codigo
        )

        mysql_conn.commit()

        saldo = buscar_saldo(
            cursor,
            codigo
        )

        equipados = buscar_equipados(
            cursor,
            codigo
        )

        temporada = buscar_temporada(
            cursor,
            codigo
        )

        perfil = buscar_perfil(
            cursor,
            codigo
        )

        inventario = buscar_inventario(
            cursor,
            codigo
        )

        missoes = buscar_missoes(
            cursor,
            codigo
        )

        conquistas = buscar_conquistas(
            cursor,
            codigo
        )

        colecoes = buscar_colecoes(
            cursor,
            codigo
        )

        historico = buscar_historico(
            cursor,
            codigo
        )

        retorno = {

            "codigo": codigo,

            "saldo": saldo,

            "temporada": temporada,

            "perfil": perfil,

            "equipados": equipados,

            "inventario": inventario,

            "missoes": missoes,

            "conquistas": conquistas,

            "colecoes": colecoes,

            "historico": historico

        }

        return jsonify(
            serializar(retorno)
        )

    except Exception as e:

        if "mysql_conn" in locals():
            mysql_conn.rollback()

        logger.error(
            f"Erro perfil loja: {e}",
            exc_info=True
        )

        return jsonify({

            "erro": str(e)

        }), 500

    finally:

        if "cursor" in locals():

            cursor.close()

        if "mysql_conn" in locals():

            mysql_conn.close()

PREMIACAO = {
    1: 10000,
    2: 7000,
    3: 5000,
    4: 3000,
    5: 2000
}

@app.route(
    "/api/missoes/<codigo>/<int:missao_id>/resgatar",
    methods=["POST"]
)
def resgatar_missao(codigo, missao_id):

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT

                um.id,
                um.concluida,
                um.recompensa_recebida,

                m.recompensa_xp,
                m.recompensa_sigelcoins,
                m.recompensa_item

            FROM usuario_missoes um

            INNER JOIN missoes m
                ON m.id = um.missao_id

            WHERE

                um.codigo=%s

                AND um.missao_id=%s

                AND NOW() BETWEEN um.data_inicio AND um.data_fim

            LIMIT 1
        """, (

            codigo,
            missao_id

        ))

        missao = cursor.fetchone()

        if not missao:

            return jsonify({
                "erro": "Missão não encontrada."
            }), 404

        if not missao["concluida"]:

            return jsonify({
                "erro": "Missão ainda não foi concluída."
            }), 400

        if missao["recompensa_recebida"]:

            return jsonify({
                "erro": "Recompensa já resgatada."
            }), 400

        # XP
        if missao["recompensa_xp"] > 0:

            cursor.execute("""
                UPDATE temporada_ranking

                SET xp = xp + %s

                WHERE codigo=%s
            """, (

                missao["recompensa_xp"],
                codigo

            ))

        # SigelCoins
        if missao["recompensa_sigelcoins"] > 0:

            cursor.execute("""
                INSERT INTO usuario_sigelcoins(
                    codigo,
                    saldo
                )

                VALUES(
                    %s,
                    %s
                )

                ON DUPLICATE KEY UPDATE

                    saldo = saldo + VALUES(saldo)
            """, (

                codigo,
                missao["recompensa_sigelcoins"]

            ))

        # Item
        if missao["recompensa_item"]:

            cursor.execute("""
                INSERT IGNORE INTO usuario_inventario(

                    codigo,
                    item_id,
                    equipado,
                    data_obtencao

                )

                VALUES(

                    %s,
                    %s,
                    0,
                    NOW()

                )
            """, (

                codigo,
                missao["recompensa_item"]

            ))

        cursor.execute("""
            UPDATE usuario_missoes

            SET

                recompensa_recebida=1

            WHERE id=%s
        """, (

            missao["id"],

        ))

        mysql_conn.commit()

        return jsonify({

            "sucesso": True,

            "mensagem": "Recompensa resgatada com sucesso."

        })

    except Exception as e:

        mysql_conn.rollback()

        logger.error(
            f"Erro ao resgatar missão: {e}",
            exc_info=True
        )

        return jsonify({

            "erro": str(e)

        }), 500

    finally:

        if "cursor" in locals():
            cursor.close()

        if "mysql_conn" in locals():
            mysql_conn.close()

@app.route(
    "/api/temporadas/distribuir-premiacao",
    methods=["POST"]
)
def distribuir_premiacao():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT id
            FROM temporadas
            WHERE ativa = TRUE
            LIMIT 1
        """)

        temporada = cursor.fetchone()

        if not temporada:
            return jsonify({
                "erro": "Nenhuma temporada ativa"
            }), 404

        cursor.execute("""
            SELECT
                codigo,
                nome,
                posicao
            FROM temporada_ranking
            WHERE temporada_id = %s
            ORDER BY posicao
        """, (temporada["id"],))

        ranking = cursor.fetchall()

        premiados = []

        for jogador in ranking:

            recompensa = PREMIACAO.get(
                jogador["posicao"],
                500
            )

            cursor.execute("""
                INSERT INTO usuario_sigelcoins
                (
                    codigo,
                    saldo
                )
                VALUES
                (
                    %s,
                    %s
                )
                ON DUPLICATE KEY UPDATE
                saldo = saldo + %s
            """, (
                jogador["codigo"],
                recompensa,
                recompensa
            ))

            premiados.append({
                "codigo": jogador["codigo"],
                "nome": jogador["nome"],
                "premio": recompensa
            })

        mysql_conn.commit()

        return jsonify({
            "sucesso": True,
            "premiados": premiados
        })

    except Exception as e:

        mysql_conn.rollback()

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        cursor.close()
        mysql_conn.close()

@app.route(
    "/api/temporadas/finalizar",
    methods=["POST"]
)
def finalizar_temporada():

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT *
            FROM temporadas
            WHERE ativa = TRUE
            LIMIT 1
        """)

        temporada = cursor.fetchone()

        if not temporada:

            return jsonify({
                "erro":
                "Nenhuma temporada ativa"
            }), 404

        temporada_id = temporada["id"]

        # Congela ranking

        salvar_ranking_temporada()

        # Premiação

        PREMIACAO = {
            1: 10000,
            2: 7000,
            3: 5000,
            4: 3000,
            5: 2000
        }

        cursor.execute("""
            SELECT
                codigo,
                posicao
            FROM temporada_ranking
            WHERE temporada_id = %s
        """, (temporada_id,))

        ranking = cursor.fetchall()

        for jogador in ranking:

            premio = PREMIACAO.get(
                jogador["posicao"],
                500
            )

            cursor.execute("""
                INSERT INTO usuario_sigelcoins
                (
                    codigo,
                    saldo
                )
                VALUES
                (
                    %s,
                    %s
                )
                ON DUPLICATE KEY UPDATE
                saldo = saldo + %s
            """, (
                jogador["codigo"],
                premio,
                premio
            ))

        # Desativa temporada

        cursor.execute("""
            UPDATE temporadas
            SET ativa = FALSE
            WHERE id = %s
        """, (temporada_id,))

        # Próximo mês

        hoje = datetime.now()

        inicio = hoje.replace(day=1).date()

        fim = (
            hoje.replace(day=1)
            + relativedelta(months=1)
            - timedelta(days=1)
        ).date()

        nome = f"TEMPORADA {inicio.strftime('%m/%Y')}"

        cursor.execute("""
            INSERT INTO temporadas
            (
                nome,
                data_inicio,
                data_fim,
                ativa
            )
            VALUES
            (
                %s,
                %s,
                %s,
                TRUE
            )
        """, (
            nome,
            inicio,
            fim
        ))

        mysql_conn.commit()

        return jsonify({

            "sucesso": True,

            "temporada_finalizada":
                temporada["nome"],

            "nova_temporada":
                nome

        })

    except Exception as e:

        mysql_conn.rollback()

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        cursor.close()
        mysql_conn.close()


@app.route(
    "/api/loja/compras/<codigo>",
    methods=["GET"]
)
def historico_compras(codigo):

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(
            dictionary=True
        )

        cursor.execute("""
            SELECT

                lc.id,
                lc.preco,
                lc.data_compra,

                li.nome,
                li.categoria,
                li.icone,
                li.raridade

            FROM loja_compras lc

            INNER JOIN loja_itens li
                ON li.id = lc.item_id

            WHERE lc.codigo = %s

            ORDER BY lc.data_compra DESC
        """, (codigo,))

        compras = cursor.fetchall()

        return jsonify({
            "items": compras,
            "total": len(compras)
        })

    except Exception as e:

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        cursor.close()
        mysql_conn.close()


@app.route(
    "/api/loja/desequipar",
    methods=["POST"]
)
def desequipar_item():

    try:

        dados = request.get_json()

        codigo = dados["codigo"]

        categoria = dados["categoria"]

        campos = {

            "avatar":
                "avatar_id",

            "titulo":
                "titulo_id",

            "moldura":
                "moldura_id",

            "efeito":
                "efeito_id"
        }

        if categoria not in campos:

            return jsonify({
                "erro":
                "Categoria inválida"
            }), 400

        campo = campos[categoria]

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        query = f"""
            UPDATE usuario_perfil
            SET {campo} = NULL
            WHERE codigo = %s
        """

        cursor.execute(
            query,
            (codigo,)
        )

        mysql_conn.commit()

        return jsonify({
            "sucesso": True
        })

    except Exception as e:

        mysql_conn.rollback()

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        cursor.close()
        mysql_conn.close()


# Rota para abertura de chamados
# Rota para abertura de chamados
# Rota para abertura de chamados
@app.route("/api/autorizacoes/manual/solicitar", methods=["POST"])
def solicitar_autorizacao_manual():

    funcionario_info = verificar_autenticacao()

    # Se a autenticação falhou, verificar_autenticacao()
    # já retorna a resposta HTTP 401
    if isinstance(funcionario_info, tuple):
        return funcionario_info

    operador_id = funcionario_info.get("id")

    if not operador_id:
        return jsonify({
            "erro": "Funcionário não identificado na sessão"
        }), 401

    data = request.get_json() or {}

    codigo = str(data.get("codigo", "")).strip()
    item_id = data.get("item_id")

    if not codigo:
        return jsonify({
            "erro": "Código do item é obrigatório"
        }), 400

    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Confirma novamente que o funcionário existe e está ativo
        cursor.execute("""
            SELECT id, nome
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = 1
            LIMIT 1
        """, (operador_id,))

        operador = cursor.fetchone()

        if not operador:
            return jsonify({
                "erro": "Funcionário não encontrado ou inativo"
            }), 403

        # Expira automaticamente solicitações antigas desse operador

        cursor.execute("""

            UPDATE solicitacoes_autorizacao_manual

            SET status = 'expirada'

            WHERE operador_id = %s

            AND status IN ('aguardando', 'em_atendimento')

            AND expira_em <= NOW()

        """, (operador_id,))

        # Verifica se já existe uma solicitação realmente ativa

        cursor.execute("""

            SELECT id, status

            FROM solicitacoes_autorizacao_manual

            WHERE operador_id = %s

            AND status IN ('aguardando', 'em_atendimento')

            AND expira_em > NOW()

            ORDER BY id DESC

            LIMIT 1

        """, (operador_id,))

        solicitacao_existente = cursor.fetchone()

        if solicitacao_existente:

            return jsonify({

                "erro": "Já existe uma solicitação de autorização em andamento",

                "solicitacao_id": solicitacao_existente["id"],

                "status": solicitacao_existente["status"]

            }), 409

        # Cria a nova solicitação
        cursor.execute("""
            INSERT INTO solicitacoes_autorizacao_manual (
                operador_id,
                codigo,
                item_id,
                status,
                expira_em
            )
            VALUES (
                %s,
                %s,
                %s,
                'aguardando',
                DATE_ADD(NOW(), INTERVAL 5 MINUTE)
            )
        """, (
            operador_id,
            codigo,
            item_id
        ))

        solicitacao_id = cursor.lastrowid

        mysql_conn.commit()

        logger.info(
            f"Solicitação manual criada: "
            f"id={solicitacao_id}, "
            f"operador={operador['nome']}, "
            f"codigo={codigo}"
        )

        return jsonify({
            "sucesso": True,
            "solicitacao_id": solicitacao_id,
            "status": "aguardando",
            "mensagem": "Solicitação enviada. Aguarde um superior."
        }), 201

    except Exception as e:

        if mysql_conn:
            mysql_conn.rollback()

        logger.error(
            f"Erro ao solicitar autorização manual: {e}"
        )

        return jsonify({
            "erro": "Erro ao criar solicitação de autorização"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


# Lista solicitações de conferencia manual pendentes
@app.route("/api/autorizacoes/manual/pendentes", methods=["GET"])
def listar_solicitacoes_pendentes():

    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):
        return funcionario_info

    funcionario_id = funcionario_info.get("id")

    if not funcionario_id:
        return jsonify({
            "erro": "Funcionário não identificado na sessão"
        }), 401

    mysql_conn = None
    cursor = None

    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # Confirma se o funcionário ainda pode autorizar
        cursor.execute("""
            SELECT
                id,
                nome,
                pode_autorizar_conferencia
            FROM funcionarios_guarda
            WHERE id = %s
              AND ativo = 1
            LIMIT 1
        """, (funcionario_id,))

        funcionario = cursor.fetchone()

        if not funcionario:
            return jsonify({
                "erro": "Funcionário não encontrado ou inativo"
            }), 403

        if not funcionario["pode_autorizar_conferencia"]:
            return jsonify({
                "erro": "Você não possui permissão para autorizar conferências"
            }), 403

        # Busca solicitações aguardando atendimento
        cursor.execute("""
            SELECT
                s.id,
                s.codigo,
                s.item_id,
                s.status,
                s.solicitado_em,
                s.expira_em,
                f.nome AS operador_nome,
                f.codigo AS operador_codigo
            FROM solicitacoes_autorizacao_manual s
            INNER JOIN funcionarios_guarda f
                ON f.id = s.operador_id
            WHERE s.status = 'aguardando'
              AND s.expira_em > NOW()
            ORDER BY s.solicitado_em ASC
        """)

        solicitacoes = cursor.fetchall()

        return jsonify({
            "sucesso": True,
            "solicitacoes": solicitacoes
        })

    except Exception as e:

        logger.error(
            f"Erro ao buscar solicitações pendentes: {e}"
        )

        return jsonify({
            "erro": "Erro ao buscar solicitações pendentes"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()


# Assume chamado da conferência
@app.route(

    "/api/autorizacoes/manual/<int:solicitacao_id>/assumir",

    methods=["POST"]

)

def assumir_solicitacao_manual(solicitacao_id):

    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):

        return funcionario_info

    superior_id = funcionario_info.get("id")

    if not superior_id:

        return jsonify({

            "erro": "Funcionário não identificado na sessão"

        }), 401

    mysql_conn = None

    cursor = None

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        # 1. Verifica se o funcionário pode autorizar conferências
        cursor.execute("""

            SELECT

                id,

                nome,

                pode_autorizar_conferencia

            FROM funcionarios_guarda

            WHERE id = %s

              AND ativo = 1

            LIMIT 1

        """, (superior_id,))

        superior = cursor.fetchone()

        if not superior:

            return jsonify({

                "erro": "Funcionário não encontrado ou inativo"

            }), 403

        if not superior["pode_autorizar_conferencia"]:

            return jsonify({

                "erro": "Você não possui permissão para assumir esta solicitação"

            }), 403

        # 2. Busca a solicitação
        cursor.execute("""

            SELECT

                id,

                operador_id,

                codigo,

                item_id,

                status,

                superior_id,

                solicitado_em,

                assumido_em,

                autorizado_em,

                utilizado_em,

                expira_em

            FROM solicitacoes_autorizacao_manual

            WHERE id = %s

            LIMIT 1

        """, (solicitacao_id,))

        solicitacao = cursor.fetchone()

        if not solicitacao:

            return jsonify({

                "erro": "Solicitação não encontrada"

            }), 404

        # 3. Verifica se já foi assumida
        if solicitacao["status"] == "em_atendimento":

            return jsonify({

                "erro": "Esta solicitação já foi assumida por outro superior",

                "status": "em_atendimento"

            }), 409

        # 4. Verifica se já foi utilizada/autorizada/cancelada
        if solicitacao["status"] != "aguardando":

            return jsonify({

                "erro": "Esta solicitação não está disponível",

                "status": solicitacao["status"]

            }), 409

        # 5. Verifica expiração
        cursor.execute("""

            SELECT

                expira_em <= NOW() AS expirou

            FROM solicitacoes_autorizacao_manual

            WHERE id = %s

            LIMIT 1

        """, (solicitacao_id,))

        expiracao = cursor.fetchone()

        if expiracao and expiracao["expirou"]:

            cursor.execute("""

                UPDATE solicitacoes_autorizacao_manual

                SET status = 'expirada'

                WHERE id = %s

                  AND status = 'aguardando'

            """, (solicitacao_id,))

            mysql_conn.commit()

            return jsonify({

                "erro": "Esta solicitação expirou",

                "status": "expirada"

            }), 409

        # 6. Assume ATOMICAMENTE a solicitação
        cursor.execute("""

            UPDATE solicitacoes_autorizacao_manual

            SET

                status = 'em_atendimento',

                superior_id = %s,

                assumido_em = NOW()

            WHERE id = %s

              AND status = 'aguardando'

              AND expira_em > NOW()

        """, (

            superior_id,

            solicitacao_id

        ))

        # 7. Outro superior pode ter assumido simultaneamente
        if cursor.rowcount == 0:

            mysql_conn.rollback()

            return jsonify({

                "erro": "Esta solicitação já foi assumida por outro superior",

                "status": "em_atendimento"

            }), 409
        
        # 8. Confirma
        mysql_conn.commit()

        logger.info(

            f"Solicitação {solicitacao_id} assumida por "

            f"{superior['nome']} "

            f"(ID {superior_id})"

        )

        return jsonify({

            "sucesso": True,

            "solicitacao_id": solicitacao_id,

            "status": "em_atendimento",

            "superior": superior["nome"],

            "mensagem": "Solicitação assumida com sucesso"

        }), 200

    except Exception as e:

        if mysql_conn:

            mysql_conn.rollback()

        logger.exception(

            f"Erro ao assumir solicitação manual: {e}"

        )

        return jsonify({

            "erro": "Erro ao assumir solicitação"

        }), 500

    finally:

        if cursor:

            cursor.close()

        if mysql_conn:

            mysql_conn.close()


# Consulta solicitações por completo com operador e superior
@app.route(

    "/api/autorizacoes/manual/<int:solicitacao_id>",

    methods=["GET"]

)

def consultar_solicitacao_manual(solicitacao_id):

    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):

        return funcionario_info

    funcionario_id = funcionario_info.get("id")

    if not funcionario_id:

        return jsonify({

            "erro": "Funcionário não identificado na sessão"

        }), 401

    mysql_conn = None

    cursor = None

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""

            SELECT

                s.id,

                s.codigo,

                s.item_id,

                s.status,

                s.solicitado_em,

                s.assumido_em,

                s.autorizado_em,

                s.utilizado_em,

                s.expira_em,

                s.operador_id,

                operador.nome AS operador_nome,

                operador.codigo AS operador_codigo,

                s.superior_id,

                superior.nome AS superior_nome

            FROM solicitacoes_autorizacao_manual s

            INNER JOIN funcionarios_guarda operador

                ON operador.id = s.operador_id

            LEFT JOIN funcionarios_guarda superior

                ON superior.id = s.superior_id

            WHERE s.id = %s

            LIMIT 1

        """, (solicitacao_id,))

        solicitacao = cursor.fetchone()

        if not solicitacao:

            return jsonify({

                "erro": "Solicitação não encontrada"

            }), 404

        # Permite acesso somente ao operador ou ao superior responsável
        eh_operador = (

            solicitacao["operador_id"] == funcionario_id

        )

        eh_superior = (

            solicitacao["superior_id"] == funcionario_id

        )

        # Superior com permissão também pode visualizar
        cursor.execute("""

            SELECT pode_autorizar_conferencia

            FROM funcionarios_guarda

            WHERE id = %s

              AND ativo = 1

            LIMIT 1

        """, (funcionario_id,))

        permissao = cursor.fetchone()

        eh_superior_autorizador = (

            permissao

            and permissao["pode_autorizar_conferencia"] == 1

        )

        if not (

            eh_operador

            or eh_superior

            or eh_superior_autorizador

        ):

            return jsonify({

                "erro": "Você não possui acesso a esta solicitação"

            }), 403

        # Retorno
        return jsonify({

            "sucesso": True,

            "solicitacao": solicitacao

        }), 200

    except Exception as e:

        logger.exception(

            f"Erro ao consultar solicitação "

            f"{solicitacao_id}: {e}"

        )

        return jsonify({

            "erro": "Erro ao consultar solicitação"

        }), 500

    finally:

        if cursor:

            cursor.close()

        if mysql_conn:

            mysql_conn.close()


# Autoriza conferência manual presencialmente através do
# crachá + PIN do superior que assumiu a solicitação
@app.route(
    "/api/autorizacoes/manual/<int:solicitacao_id>/autorizar",
    methods=["POST"]
)
def autorizar_solicitacao_manual(solicitacao_id):

    # A sessão continua obrigatória, mas representa o OPERADOR
    # autenticado na máquina, e não o superior presencial.
    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):
        return funcionario_info

    operador_sessao_id = funcionario_info.get("id")

    if not operador_sessao_id:
        return jsonify({
            "erro": "Funcionário não identificado na sessão"
        }), 401

    data = request.get_json() or {}

    codigo_cracha = str(
        data.get("codigo_cracha", "")
    ).strip()

    pin = str(
        data.get("pin", "")
    ).strip()

    if not codigo_cracha:
        return jsonify({
            "erro": "Código do crachá é obrigatório"
        }), 400

    if not pin:
        return jsonify({
            "erro": "PIN é obrigatório"
        }), 400

    mysql_conn = None
    cursor = None

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        # 1. Busca a solicitação primeiro.
        # A solicitação define quem é o superior autorizado a concluir
        # esta autorização presencial.
        cursor.execute("""
            SELECT
                id,
                operador_id,
                codigo,
                item_id,
                status,
                superior_id,
                solicitado_em,
                assumido_em,
                autorizado_em,
                utilizado_em,
                expira_em
            FROM solicitacoes_autorizacao_manual
            WHERE id = %s
            LIMIT 1
        """, (
            solicitacao_id,
        ))

        solicitacao = cursor.fetchone()

        if not solicitacao:
            return jsonify({
                "erro": "Solicitação não encontrada"
            }), 404

        # 2. A máquina deve estar autenticada como o operador
        # que originou esta solicitação.
        if solicitacao["operador_id"] != operador_sessao_id:
            return jsonify({
                "erro": (
                    "Esta solicitação não pertence ao operador "
                    "autenticado nesta máquina"
                )
            }), 403

        # 3. Solicitação precisa estar em atendimento.
        if solicitacao["status"] != "em_atendimento":
            return jsonify({
                "erro": "Esta solicitação não está aguardando autorização",
                "status": solicitacao["status"]
            }), 409

        # 4. Deve existir um superior que assumiu a solicitação.
        superior_id = solicitacao["superior_id"]

        if not superior_id:
            return jsonify({
                "erro": (
                    "Nenhum superior responsável foi definido "
                    "para esta solicitação"
                )
            }), 409

        # 5. Verifica se expirou e atualiza o status de forma consistente.
        if solicitacao["expira_em"]:

            cursor.execute("""
                UPDATE solicitacoes_autorizacao_manual
                SET status = 'expirada'
                WHERE id = %s
                  AND status = 'em_atendimento'
                  AND expira_em <= NOW()
            """, (
                solicitacao_id,
            ))

            if cursor.rowcount > 0:
                mysql_conn.commit()

                return jsonify({
                    "erro": "Esta solicitação expirou",
                    "status": "expirada"
                }), 409

        # 6. Busca EXATAMENTE o superior que assumiu.
        #
        # Não buscamos pelo crachá informado.
        # A solicitação define quem pode autorizar.
        # O crachá apenas comprova que a pessoa presente é esse superior.
        cursor.execute("""
            SELECT
                id,
                nome,
                codigo,
                ativo,
                pode_autorizar_conferencia,
                pin_hash
            FROM funcionarios_guarda
            WHERE id = %s
            LIMIT 1
        """, (
            superior_id,
        ))

        superior = cursor.fetchone()

        if not superior:
            return jsonify({
                "erro": (
                    "O superior responsável por esta solicitação "
                    "não foi encontrado"
                )
            }), 404

        # 7. O crachá informado precisa pertencer EXATAMENTE
        # ao superior que assumiu a solicitação.
        if str(superior["codigo"]).strip() != codigo_cracha:
            logger.warning(
                f"Tentativa de autorização da solicitação "
                f"{solicitacao_id} com crachá incompatível. "
                f"Superior responsável ID: {superior_id}"
            )

            return jsonify({
                "erro": (
                    "O crachá informado não pertence ao superior "
                    "responsável por esta solicitação"
                )
            }), 403

        # 8. Valida se o superior responsável continua ativo.
        if not superior["ativo"]:
            return jsonify({
                "erro": "O superior responsável está inativo"
            }), 403

        # 9. Valida se ele continua possuindo a permissão.
        if not superior["pode_autorizar_conferencia"]:
            return jsonify({
                "erro": (
                    "O superior responsável não possui permissão "
                    "para autorizar conferências"
                )
            }), 403

        # 10. O superior precisa possuir PIN cadastrado.
        if not superior["pin_hash"]:
            return jsonify({
                "erro": "O superior responsável não possui PIN cadastrado"
            }), 403

        # 11. Valida o PIN presencialmente.
        try:

            pin_valido = bcrypt.checkpw(
                pin.encode("utf-8"),
                superior["pin_hash"].encode("utf-8")
            )

        except Exception as e:

            logger.exception(
                f"Erro ao validar PIN do superior "
                f"{superior_id}: {e}"
            )

            return jsonify({
                "erro": "Erro ao validar PIN"
            }), 500

        if not pin_valido:

            logger.warning(
                f"PIN inválido na solicitação "
                f"{solicitacao_id} para o superior responsável "
                f"{superior_id}"
            )

            return jsonify({
                "erro": "PIN inválido"
            }), 401

        # 12. Autoriza atomicamente.
        #
        # Todas as condições importantes são repetidas no UPDATE
        # para impedir corrida entre a validação acima e a gravação.
        cursor.execute("""
            UPDATE solicitacoes_autorizacao_manual
            SET
                status = 'autorizada',
                autorizado_em = NOW()
            WHERE id = %s
              AND operador_id = %s
              AND status = 'em_atendimento'
              AND superior_id = %s
              AND expira_em > NOW()
        """, (
            solicitacao_id,
            operador_sessao_id,
            superior_id
        ))

        if cursor.rowcount == 0:

            mysql_conn.rollback()

            # Verifica o estado atual para retornar uma resposta
            # mais coerente caso tenha ocorrido alteração concorrente.
            cursor.execute("""
                SELECT status
                FROM solicitacoes_autorizacao_manual
                WHERE id = %s
                LIMIT 1
            """, (
                solicitacao_id,
            ))

            solicitacao_atual = cursor.fetchone()

            if (
                solicitacao_atual
                and solicitacao_atual["status"] == "expirada"
            ):
                return jsonify({
                    "erro": "Esta solicitação expirou",
                    "status": "expirada"
                }), 409

            return jsonify({
                "erro": (
                    "A solicitação não está mais disponível "
                    "para autorização"
                )
            }), 409

        mysql_conn.commit()

        logger.info(
            f"Solicitação manual {solicitacao_id} "
            f"autorizada presencialmente por "
            f"{superior['nome']} "
            f"(ID {superior_id})"
        )

        return jsonify({
            "sucesso": True,
            "solicitacao_id": solicitacao_id,
            "status": "autorizada",
            "codigo": solicitacao["codigo"],
            "mensagem": "Conferência manual autorizada"
        }), 200

    except Exception as e:

        if mysql_conn:
            mysql_conn.rollback()

        logger.exception(
            f"Erro ao autorizar solicitação manual "
            f"{solicitacao_id}: {e}"
        )

        return jsonify({
            "erro": "Erro ao autorizar solicitação"
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()
            

# Utiliza a autorização de conferência manual
@app.route(

    "/api/autorizacoes/manual/<int:solicitacao_id>/utilizar",

    methods=["POST"]

)

def utilizar_solicitacao_manual(solicitacao_id):

    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):

        return funcionario_info

    operador_id = funcionario_info.get("id")

    if not operador_id:

        return jsonify({

            "erro": "Funcionário não identificado na sessão"

        }), 401

    mysql_conn = None

    cursor = None

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        # 1. Busca a solicitação
        cursor.execute("""

            SELECT

                id,

                operador_id,

                codigo,

                item_id,

                status,

                superior_id,

                solicitado_em,

                assumido_em,

                autorizado_em,

                utilizado_em,

                expira_em

            FROM solicitacoes_autorizacao_manual

            WHERE id = %s

            LIMIT 1

        """, (

            solicitacao_id,

        ))

        solicitacao = cursor.fetchone()

        if not solicitacao:

            return jsonify({

                "erro": "Solicitação não encontrada"

            }), 404

        # 2. Somente o operador original pode utilizar
        if solicitacao["operador_id"] != operador_id:

            return jsonify({

                "erro": "Esta autorização pertence a outro operador"

            }), 403

        # 3. Precisa estar autorizada
        if solicitacao["status"] != "autorizada":

            return jsonify({

                "erro": "Esta solicitação ainda não está autorizada",

                "status": solicitacao["status"]

            }), 409

        # 4. Verifica expiração
        cursor.execute("""

            SELECT

                expira_em <= NOW() AS expirou

            FROM solicitacoes_autorizacao_manual

            WHERE id = %s

            LIMIT 1

        """, (

            solicitacao_id,

        ))

        expiracao = cursor.fetchone()

        if expiracao and expiracao["expirou"]:

            cursor.execute("""

                UPDATE solicitacoes_autorizacao_manual

                SET status = 'expirada'

                WHERE id = %s

                  AND status = 'autorizada'

            """, (

                solicitacao_id,

            ))

            mysql_conn.commit()

            return jsonify({

                "erro": "Esta autorização expirou",

                "status": "expirada"

            }), 409
        
        # 5. Consome atomicamente
        cursor.execute("""

            UPDATE solicitacoes_autorizacao_manual

            SET

                status = 'utilizada',

                utilizado_em = NOW()

            WHERE id = %s

              AND operador_id = %s

              AND status = 'autorizada'

              AND expira_em > NOW()

        """, (

            solicitacao_id,

            operador_id

        ))

        if cursor.rowcount == 0:

            mysql_conn.rollback()

            return jsonify({

                "erro": "Esta autorização não está mais disponível"

            }), 409

        mysql_conn.commit()

        logger.info(

            f"Autorização manual {solicitacao_id} "

            f"utilizada pelo operador {operador_id} "

            f"para o código {solicitacao['codigo']}"

        )

        return jsonify({

            "sucesso": True,

            "solicitacao_id": solicitacao_id,

            "status": "utilizada",

            "codigo": solicitacao["codigo"],

            "item_id": solicitacao["item_id"],

            "mensagem": "Autorização utilizada com sucesso"

        }), 200

    except Exception as e:

        if mysql_conn:

            mysql_conn.rollback()

        logger.exception(

            f"Erro ao utilizar solicitação manual "

            f"{solicitacao_id}: {e}"

        )

        return jsonify({

            "erro": "Erro ao utilizar autorização"

        }), 500

    finally:

        if cursor:

            cursor.close()

        if mysql_conn:

            mysql_conn.close()


# Cancela uma solicitação de conferência manual
@app.route(

    "/api/autorizacoes/manual/<int:solicitacao_id>/cancelar",

    methods=["POST"]

)

def cancelar_solicitacao_manual(solicitacao_id):

    funcionario_info = verificar_autenticacao()

    if isinstance(funcionario_info, tuple):

        return funcionario_info

    funcionario_id = funcionario_info.get("id")

    if not funcionario_id:

        return jsonify({

            "erro": "Funcionário não identificado na sessão"

        }), 401

    mysql_conn = None

    cursor = None

    try:

        mysql_conn = get_mysql_connection()

        cursor = mysql_conn.cursor(dictionary=True)

        # 1. Busca a solicitação
        cursor.execute("""

            SELECT

                id,

                operador_id,

                superior_id,

                codigo,

                status

            FROM solicitacoes_autorizacao_manual

            WHERE id = %s

            LIMIT 1

        """, (

            solicitacao_id,

        ))

        solicitacao = cursor.fetchone()

        if not solicitacao:

            return jsonify({

                "erro": "Solicitação não encontrada"

            }), 404
        
        # 2. Verifica quem pode cancelar: Operador original OU Superior que assumiu
        eh_operador = (

            solicitacao["operador_id"] == funcionario_id

        )

        eh_superior = (

            solicitacao["superior_id"] == funcionario_id

        )

        if not (eh_operador or eh_superior):

            return jsonify({

                "erro": "Você não possui acesso a esta solicitação"

            }), 403

        # 3. Só pode cancelar solicitações ativas
        if solicitacao["status"] not in (

            "aguardando",

            "em_atendimento"

        ):

            return jsonify({

                "erro": "Esta solicitação não pode mais ser cancelada",

                "status": solicitacao["status"]

            }), 409

        # 4. Cancela
        cursor.execute("""

            UPDATE solicitacoes_autorizacao_manual

            SET status = 'cancelada'

            WHERE id = %s

              AND status IN ('aguardando', 'em_atendimento')

        """, (

            solicitacao_id,

        ))

        if cursor.rowcount == 0:

            mysql_conn.rollback()

            return jsonify({

                "erro": "A solicitação já foi alterada"

            }), 409

        mysql_conn.commit()

        logger.info(

            f"Solicitação manual {solicitacao_id} "

            f"cancelada pelo funcionário {funcionario_id}"

        )

        return jsonify({

            "sucesso": True,

            "solicitacao_id": solicitacao_id,

            "status": "cancelada",

            "mensagem": "Solicitação cancelada"

        }), 200

    except Exception as e:

        if mysql_conn:

            mysql_conn.rollback()

        logger.exception(

            f"Erro ao cancelar solicitação "

            f"{solicitacao_id}: {e}"

        )

        return jsonify({

            "erro": "Erro ao cancelar solicitação"

        }), 500

    finally:

        if cursor:

            cursor.close()

        if mysql_conn:

            mysql_conn.close()




@app.route("/api/caixas_para_guarda/listar", methods=["GET"])
def listar_caixa():
    try:
        conn = mysql.connector.connect(**MYSQL_CONFIG)
        cursor = conn.cursor(dictionary=True)

        query = """
            SELECT 
                nfe_id, n_item, cod_produto, descricao, ncm, cfop,
                unidade_comercial, quantidade_comercial, valor_unitario_comercial,
                valor_total_item, unidade_tributavel, quantidade_tributavel,
                valor_unitario_tributavel, ind_total, pedido_cliente, item_pedido,
                localizacao, conferente, guardador, retirado, status,
                created_at, cean, qtd_conferida, qtd_retirada,
                loc_sistema, cprod, xProd, codire,
                caixa, pallets
            FROM nfe_item
            WHERE status_item = 'ITEM_CONFERIDO'
            ORDER BY caixa ASC
        """

        cursor.execute(query)
        rows = cursor.fetchall()

        caixas = defaultdict(list)

        for item in rows:
            nome_caixa = item["caixa"] if item["caixa"] else "SEM_CAIXA"
            caixas[nome_caixa].append(item)

        resultado = []
        for caixa, itens in caixas.items():
            resultado.append({
                "caixa": caixa,
                "total_itens": len(itens),
                "itens": itens
            })

        cursor.close()
        conn.close()

        return jsonify({
            "total_caixas": len(resultado),
            "caixas": resultado
        })

    except Exception as e:
        print(f" Erro em listar_caixa: {str(e)}")
        return jsonify({
            "error": str(e)
        }), 500

@app.route("/api/item/s_barra", methods=["GET"])
def listar_s_barra():
    try:
        conn = mysql.connector.connect(**MYSQL_CONFIG)
        cursor = conn.cursor(dictionary=True)

        query = """
            SELECT 
                id,nfe_id, n_item, cod_produto, descricao, ncm, cfop,
                unidade_comercial, quantidade_comercial, valor_unitario_comercial,
                valor_total_item, unidade_tributavel, quantidade_tributavel,
                valor_unitario_tributavel, ind_total, pedido_cliente, item_pedido,
                localizacao, conferente, guardador, retirado, status,
                created_at, cean, qtd_conferida, qtd_retirada,
                loc_sistema, cprod, xProd, codire,
                caixa, pallets
            FROM nfe_item
            WHERE cean = 'SEM GTIN' 
            ORDER BY caixa ASC
        """

        cursor.execute(query)
        rows = cursor.fetchall()

        caixas = defaultdict(list)

        for item in rows:
            nome_caixa = item["caixa"] if item["caixa"] else "SEM_CAIXA"
            caixas[nome_caixa].append(item)

        resultado = []
        for caixa, itens in caixas.items():
            resultado.append({
                "caixa": caixa,
                "total_itens": len(itens),
                "itens": itens
            })

        cursor.close()
        conn.close()

        return jsonify({
            "total_caixas": len(resultado),
            "caixas": resultado
        })

    except Exception as e:
        print(f" Erro em listar_caixa: {str(e)}")
        return jsonify({
            "error": str(e)
        }), 500

@app.route("/api/mobile/caixas", methods=["GET"])
def listar_caixas_mobile():
    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                caixa AS id,
                COUNT(*) AS itemCount
            FROM nfe_item
            WHERE status_item = 'ITEM_CONFERIDO'              
              AND caixa IS NOT NULL
              AND caixa != '0'
            GROUP BY caixa
            ORDER BY caixa
        """)
        caixas = cursor.fetchall()
        return jsonify({"caixas": caixas})
    except Exception as e:
        logger.error(f"Erro ao listar caixas: {e}", exc_info=True)
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/mobile/itens_por_caixa/<caixa>", methods=["GET"])
def itens_por_caixa_mobile(caixa):
    try:      
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                id,
                descricao,
                loc_sistema,
                caixa,
                cean,
                cod_produto,
                ncm,
                cfop,
                quantidade_comercial,
                unidade_comercial
            FROM nfe_item
            WHERE caixa = %s
              AND status_item = 'ITEM_CONFERIDO'              
            ORDER BY id
        """, (caixa,))
        itens = cursor.fetchall()
        return jsonify({"items": itens})
    except Exception as e:
        logger.error(f"Erro ao listar itens da caixa {caixa}: {e}", exc_info=True)
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/itens_nfe/<nfe_id>", methods=["GET"])
def itens_por_nfe(nfe_id):
    try:      
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                id,
                nfe_id,       
                descricao,
                loc_sistema,
                caixa,
                cean,
                cod_produto,
                ncm,
                cfop,
                conferente,
                status_item,
                status AS status_nota,                              
                quantidade_comercial,
                qtd_conferida,
                basico,      
                loc_em_conferencia,      
                data_conferencia,      
                observacao_palet,
                unidade_comercial
            FROM nfe_item
            WHERE nfe_id = %s
              AND status IN ('PENDENTE','FORNECEDOR_DIRETO', 'CONFERIDA', 'EM_TRANSITO', 'EM_CONFERENCIA', 'FINALIZADO_VIA_BANCO' )              
            ORDER BY id
        """, (nfe_id,))
        itens = cursor.fetchall()
        return jsonify({"items": itens})
    except Exception as e:
        logger.error(f"Erro ao listar itens da caixa {nfe_id}: {e}", exc_info=True)
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

            


@app.route('/api/guarda/logs/funcionario', methods=['GET'])
def logs_guarda_por_funcionario():

    funcionario = request.args.get('funcionario')
    if not funcionario:
        return jsonify({'erro': 'funcionario obrigatório'}), 400

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        params = [funcionario]
        filtro_data = ""
        if data_inicio and data_fim:
            filtro_data = " AND DATE(data_guarda) BETWEEN %s AND %s"
            params.extend([data_inicio, data_fim])

        query = f"""
            SELECT *
            FROM guarda_avulsa_log
            WHERE funcionario = %s {filtro_data}
            ORDER BY data_guarda DESC
        """
        cursor.execute(query, params)
        logs = cursor.fetchall()
        return jsonify({'logs': logs}), 200
    except Exception as e:
        logger.error(f"Erro logs funcionário: {e}", exc_info=True)
        return jsonify({'erro': str(e)}), 500
    finally:
        cursor.close()
        mysql_conn.close()

@app.route('/api/guarda/erros/funcionario', methods=['GET'])
def erros_guarda_por_funcionario():
    

    funcionario = request.args.get('funcionario')
    if not funcionario:
        return jsonify({'erro': 'funcionario obrigatório'}), 400

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        params = [funcionario]
        filtro_data = ""
        if data_inicio and data_fim:
            filtro_data = " AND DATE(timestamp) BETWEEN %s AND %s"
            params.extend([data_inicio, data_fim])

        query = f"""
            SELECT *
            FROM guarda_avulsa_erro
            WHERE funcionario = %s {filtro_data}
            ORDER BY timestamp DESC
        """
        cursor.execute(query, params)
        erros = cursor.fetchall()
        return jsonify({'erros': erros}), 200
    except Exception as e:
        logger.error(f"Erro erros funcionário: {e}", exc_info=True)
        return jsonify({'erro': str(e)}), 500
    finally:
        cursor.close()
        mysql_conn.close()


@app.route('/api/avulso/logs/por_produto', methods=['GET'])
def logs_avulsos_por_produto():
    """
    Retorna registros de guarda_avulsa_log filtrados por código de barras (cean)
    ou pelo campo 'basico' do produto (via join com nfe_item).
    Parâmetros query:
      - codigo_barras (opcional): código de barras exato (cean)
      - basico (opcional): texto para busca parcial no campo nfe_item.basico
      - data_inicio (opcional): YYYY-MM-DD
      - data_fim (opcional): YYYY-MM-DD
      - limit (opcional): padrão 100
    """
    

    codigo_barras = request.args.get('codigo_barras')
    basico = request.args.get('basico')
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')
    limit = min(int(request.args.get('limit', 100)), 10000)

    if not codigo_barras and not basico:
       return jsonify({
        'erro': 'Forneça codigo_barras ou basico',
        'exemplos': [
            '/api/avulso/logs/por_produto?codigo_barras=7891234567890',
            '/api/avulso/logs/por_produto?basico=ARROZ',
            '/api/avulso/logs/por_produto?basico=ARROZ&data_inicio=2026-05-01&data_fim=2026-05-22',
            '/api/avulso/logs/por_produto?codigo_barras=7891234567890&limit=50'
        ]
    }), 400
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        # Subconsulta para obter códigos de barras (cean) que correspondem ao basico (busca LIKE)
        subquery = ""
        params = []
        if basico:
            subquery = """
                AND l.codigo_barras IN (
                    SELECT cean FROM nfe_item WHERE basico LIKE %s
                )
            """
            params.append(f"%{basico}%")
        if codigo_barras:
            if basico:
                subquery += " AND l.codigo_barras = %s"
            else:
                subquery = " AND l.codigo_barras = %s"
            params.append(codigo_barras)

        filtro_data = ""
        if data_inicio and data_fim:
            filtro_data = " AND DATE(l.data_guarda) BETWEEN %s AND %s"
            params.extend([data_inicio, data_fim])

        query = f"""
            SELECT l.*
            FROM guarda_avulsa_log l
            WHERE 1=1 {subquery} {filtro_data}
            ORDER BY l.data_guarda DESC
            LIMIT %s
        """
        params.append(limit)

        cursor.execute(query, params)
        logs = cursor.fetchall()

        # Adiciona informações do produto (basico, descricao) para cada log
        for log in logs:
            cean = log.get('codigo_barras')
            if cean:
                cursor.execute(
                    "SELECT basico, descricao FROM nfe_item WHERE cean = %s LIMIT 1",
                    (cean,)
                )
                produto = cursor.fetchone()
                if produto:
                    log['basico'] = produto['basico']
                    log['descricao_produto'] = produto['descricao']

        return jsonify({'logs': logs, 'total': len(logs)}), 200

    except Exception as e:
        logger.error(f"Erro logs por produto: {e}", exc_info=True)
        return jsonify({'erro': str(e)}), 500
    finally:
        cursor.close()
        mysql_conn.close()




@app.route('/api/avulso/erros/por_produto', methods=['GET'])
def erros_avulsos_por_produto():
    """
    Retorna registros de guarda_avulsa_erro filtrados por código de barras
    ou campo 'basico' (via associação com a tabela de logs).
    Como a tabela de erros não armazena código de barras diretamente, fazemos
    um join com guarda_avulsa_log usando o campo mensagem (que pode conter o código).
    """
    
    codigo_barras = request.args.get('codigo_barras')
    basico = request.args.get('basico')
    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')
    limit = min(int(request.args.get('limit', 100)), 10000)

    if not codigo_barras and not basico:
        return jsonify({'erro': 'Forneça codigo_barras ou basico'}), 400

    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        # Primeiro, obter os códigos de barras que correspondem ao basico (se informado)
        ceans = []
        if basico:
            cursor.execute(
                "SELECT cean FROM nfe_item WHERE basico LIKE %s",
                (f"%{basico}%",)
            )
            rows = cursor.fetchall()
            ceans = [r['cean'] for r in rows if r['cean']]
        if codigo_barras:
            if codigo_barras not in ceans:
                ceans.append(codigo_barras)

        if not ceans:
            return jsonify({'erros': [], 'mensagem': 'Nenhum produto encontrado'}), 200

        # Buscar erros cuja mensagem contenha algum dos códigos de barras
        # Isso depende de como os erros são registrados; adapte conforme seus logs.
        # Exemplo: a mensagem pode conter "Código X não encontrado"
        placeholders = ','.join(['%s'] * len(ceans))
        filtro_data = ""
        params = []
        if data_inicio and data_fim:
            filtro_data = " AND DATE(timestamp) BETWEEN %s AND %s"
            params.extend([data_inicio, data_fim])

        query = f"""
            SELECT e.*
            FROM guarda_avulsa_erro e
            WHERE (
                {' OR '.join(['e.mensagem LIKE %s' for _ in ceans])}
            ) {filtro_data}
            ORDER BY e.timestamp DESC
            LIMIT %s
        """
        # Parâmetros: para cada cean, adiciona '%cean%'
        for cean in ceans:
            params.append(f"%{cean}%")
        params.append(limit)

        cursor.execute(query, params)
        erros = cursor.fetchall()

        # Enriquece cada erro com o basico correspondente (se possível)
        for erro in erros:
            # tenta extrair o código de barras da mensagem (exemplo simples)
            # melhor seria se você tivesse um campo 'codigo_barras' na tabela de erro
            msg = erro.get('mensagem', '')
            for cean in ceans:
                if cean in msg:
                    erro['codigo_barras'] = cean
                    # busca basico
                    cursor.execute(
                        "SELECT basico FROM nfe_item WHERE cean = %s LIMIT 1",
                        (cean,)
                    )
                    prod = cursor.fetchone()
                    if prod:
                        erro['basico'] = prod['basico']
                    break

        return jsonify({'erros': erros, 'total': len(erros)}), 200

    except Exception as e:
        logger.error(f"Erro erros por produto: {e}", exc_info=True)
        return jsonify({'erro': str(e)}), 500
    finally:
        cursor.close()
        mysql_conn.close()




@app.route("/api/palet_nfe/<nfe_id>", methods=["GET"])
def palet_nfe(nfe_id):
    try:      
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
          SELECT                 
               nfe_id,                
              observacao_palet               
              FROM nfe_item  
           WHERE nfe_id = %s
              AND status IN ('PENDENTE','FORNECEDOR_DIRETO')     
         GROUP BY nfe_id, observacao_palet                    
           """, (nfe_id,))
        itens = cursor.fetchall()
        return jsonify({"items": itens})
    except Exception as e:
        logger.error(f"Erro ao listar itens da caixa {nfe_id}: {e}", exc_info=True)
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/avulso/guardar_lote", methods=["POST"])
def guardar_lote_avulso():
    try:
        data = request.json
        logs = data.get("logs", [])
        if not logs:
            return jsonify({"erro": "Nenhum log enviado"}), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        sucessos = []
        falhas = []

        for idx, log in enumerate(logs):
            try:
                codigo_barras = log.get("codigo_barras")
                quantidade = log.get("quantidade", 1)
                tipo_guarda = log.get("tipo_guarda", "UNIDADE")
                local_informado = log.get("local_informado")
                local_sistema = log.get("local_sistema")
                conferido = log.get("conferido", 1)
                funcionario = log.get("funcionario")
                data_guarda_str = log.get("data_guarda")
                descricao = log.get("descricao")
                observacoes = log.get("observacoes")

                if not codigo_barras or not local_informado or not local_sistema or not funcionario:
                    raise ValueError("Campos obrigatórios ausentes")

                try:
                    if data_guarda_str:
                        data_guarda = datetime.fromisoformat(data_guarda_str.replace('Z', '+00:00'))
                    else:
                        data_guarda = get_brasil_time()
                except:
                    data_guarda = get_brasil_time()

                cursor.execute("""
                    INSERT INTO guarda_avulsa_log
                    (codigo_barras, quantidade, tipo_guarda, local_informado,
                     local_sistema, conferido, funcionario, data_guarda,
                     descricao, observacoes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (codigo_barras, quantidade, tipo_guarda, local_informado,
                      local_sistema, conferido, funcionario, data_guarda,
                      descricao, observacoes))

                sucessos.append({"index": idx, "id": cursor.lastrowid})
            except Exception as e:
                falhas.append({
                    "index": idx,
                    "log": log,
                    "erro": str(e)
                })

        mysql_conn.commit()
        invalidar_cache_prefix("/api/dashboard")
        return jsonify({
            "status": "parcial" if falhas else "OK",
            "inseridos": len(sucessos),
            "total": len(logs),
            "sucessos": sucessos,
            "falhas": falhas
        })
    except Exception as e:
        logger.error(f"Erro ao guardar lote avulso: {e}", exc_info=True)
        if 'mysql_conn' in locals():
            mysql_conn.rollback()
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/avulso/registrar_erros_lote", methods=["POST"])
def registrar_erros_lote():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result

        data = request.json
        erros = data.get("erros", [])

        if not erros:
            return jsonify({"erro": "Nenhum erro enviado"}), 400

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        valores = []

        for erro in erros:
            timestamp = erro.get("timestamp")
            if timestamp:
                try:
                    timestamp = datetime.fromisoformat(
                        timestamp.replace("Z", "+00:00")
                    ).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    timestamp = None

            detalhes = erro.get("details")
            try:
                detalhes_json = json.dumps(detalhes) if detalhes else None
            except Exception:
                detalhes_json = None

            valores.append((
                timestamp,
                erro.get("type"),
                erro.get("message"),
                detalhes_json,
                erro.get("user")
            ))

        cursor.executemany("""
            INSERT INTO guarda_avulsa_erro
            (timestamp, tipo, mensagem, detalhes, funcionario)
            VALUES (%s, %s, %s, %s, %s)
        """, valores)

        mysql_conn.commit()

        return jsonify({
            "status": "OK",
            "inseridos": cursor.rowcount,
            "total_recebido": len(erros)
        })

    except Exception as e:
        logger.error(f"Erro ao registrar erros em lote: {e}", exc_info=True)

        if 'mysql_conn' in locals():
            mysql_conn.rollback()

        return jsonify({
            "erro": "Erro interno ao registrar erros"
        }), 500

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/avulso/localizacoes", methods=["GET"])
def listar_localizacoes():
    try:
        page = int(request.args.get("page", 1))
        limit = int(request.args.get("limit", 2000))
        offset = (page - 1) * limit

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("SELECT COUNT(*) as total FROM local_sistema")
        total = cursor.fetchone()["total"]

        cursor.execute("""
            SELECT TRIM(cod_barras) as barcode,
                   TRIM(localizacao) as location
            FROM local_sistema
            ORDER BY cod_barras
            LIMIT %s OFFSET %s
        """, (limit, offset))
        rows = cursor.fetchall()

        return jsonify({
            "data": rows,
            "page": page,
            "limit": limit,
            "total": total,
            "pages": (total + limit - 1) // limit
        }), 200
    except Exception as e:
        logger.error(f"Erro listar localizações: {e}")
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        cursor.close()
        mysql_conn.close()

@app.route("/api/avulso/guardar", methods=["POST"])
def guardar_avulso():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result
        funcionario_info = auth_result

        data = request.json
        if not data:
            return jsonify({"erro": "Nenhum dado enviado"}), 400

        required = ["codigo_barras", "quantidade", "local_informado", "local_sistema"]
        for field in required:
            if field not in data:
                return jsonify({"erro": f"Campo '{field}' obrigatório"}), 400

        quantidade = float(data.get("quantidade", 1.0))
        codigo_barras = data["codigo_barras"].strip()
        local_informado = data["local_informado"].strip().upper()
        local_sistema = data["local_sistema"].strip().upper()
        descricao = data.get("descricao", "").strip() or None
        conferido = data.get("conferido", local_informado == local_sistema)
        observacoes = data.get("observacoes", "").strip() or None
        funcionario = funcionario_info.get("codigo") or funcionario_info.get("nome")
        data_guarda = get_brasil_time()

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()

        cursor.execute("""
            INSERT INTO guarda_avulsa_log
            (codigo_barras, descricao, quantidade, local_informado, local_sistema,
             conferido, funcionario, observacoes, data_guarda)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            codigo_barras, descricao, quantidade, local_informado, local_sistema,
            conferido, funcionario, observacoes, data_guarda
        ))

        mysql_conn.commit()
        log_id = cursor.lastrowid

        invalidar_cache_prefix("/api/dashboard")

        return jsonify({
            "status": "OK",
            "mensagem": "Guarda registrada com sucesso",
            "log_id": log_id
        }), 200

    except Exception as e:
        logger.error(f"Erro ao registrar guarda avulsa: {e}", exc_info=True)
        if 'mysql_conn' in locals():
            mysql_conn.rollback()
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route('/api/movimentacao', methods=['POST'])
def registrar_movimentacao_api():
    data = request.json or {}

    id_unico = data.get("id_unico")
    tipo = data.get("tipo_movimentacao")

    if not id_unico or not tipo:
        return jsonify({"erro": "id_unico e tipo_movimentacao obrigatórios"}), 400

    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT status, localizacao
            FROM nfe_item_unidade
            WHERE id_unico = %s
        """, (id_unico,))
        unidade = cursor.fetchone()

        if not unidade:
            return jsonify({"erro": "Unidade não encontrada"}), 404

        if unidade.get("status") == "VENDIDO":
            return jsonify({"erro": "Item já vendido"}), 400

        status_anterior = unidade.get("status")
        local_origem = unidade.get("localizacao")

        status_novo = data.get("status_novo")
        local_destino = data.get("local_destino")

        if not local_destino:
            return jsonify({"erro": "local_destino obrigatório"}), 400

        cursor.execute("""
            INSERT INTO movimentacao_unidade (
                id_unico, tipo_movimentacao,
                status_anterior, status_novo,
                local_origem, local_destino,
                usuario, data_hora, observacao
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,NOW(),%s)
        """, (
            id_unico,
            tipo,
            status_anterior,
            status_novo,
            local_origem,
            local_destino,
            data.get("usuario"),
            data.get("observacao")
        ))

        cursor.execute("""
            UPDATE nfe_item_unidade
            SET status = %s,
                localizacao = %s
            WHERE id_unico = %s
        """, (status_novo, local_destino, id_unico))

        conn.commit()

        return jsonify({"status": "ok"})

    except Exception as e:
        conn.rollback()
        return jsonify({"erro": str(e)}), 500

    finally:
        cursor.close()
        conn.close()

@app.route('/api/movimentacao/<id_unico>', methods=['GET'])
def consultar_movimentacao(id_unico):
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT 
                id_unico,
                tipo_movimentacao,
                status_anterior,
                status_novo,
                local_origem,
                local_destino,
                usuario,
                data_hora,
                nfe_numero,
                nfe_serie,
                observacao
            FROM movimentacao_unidade
            WHERE id_unico = %s
            ORDER BY data_hora ASC
        """, (id_unico,))

        historico = cursor.fetchall()

        if not historico:
            return jsonify({
                "mensagem": "Nenhuma movimentação encontrada",
                "id_unico": id_unico
            }), 404

        return jsonify({
            "id_unico": id_unico,
            "total": len(historico),
            "historico": historico
        })

    except Exception as e:
        return jsonify({"erro": str(e)}), 500

    finally:
        cursor.close()
        mysql_conn.close()

@app.route('/api/unidade/<id_unico>', methods=['GET'])
def obter_unidade(id_unico):
    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT 
                u.id_unico,
                u.nfe_item_id,
                ni.descricao,
                ni.loc_sistema,
                ni.cean,
                ni.codire
            FROM nfe_item_unidade u
            JOIN nfe_item ni ON ni.id = u.nfe_item_id
            WHERE u.id_unico = %s
        """, (id_unico,))

        unidade = cursor.fetchone()

        if not unidade:
            return jsonify({"erro": "Unidade não encontrada"}), 404

        return jsonify(unidade)

    finally:
        cursor.close()
        conn.close()

@app.route("/api/avulso/registrar_erro", methods=["POST"])
def registrar_erro():
    try:       
        conn = get_mysql_connection()
        cursor = conn.cursor()
        data = request.json
        erro = {
            "timestamp": data.get("timestamp"),
            "tipo": data.get("type"),
            "mensagem": data.get("message"),
            "detalhes": json.dumps(data.get("details")),
            "funcionario": data.get("user"),
        }

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()
        cursor.execute("""
            INSERT INTO guarda_avulsa_erro
            (timestamp, tipo, mensagem, detalhes, funcionario)
            VALUES (%s, %s, %s, %s, %s)
        """, (erro["timestamp"], erro["tipo"], erro["mensagem"],
              erro["detalhes"], erro["funcionario"]))
        mysql_conn.commit()
        return jsonify({"status": "OK"})
    except Exception as e:
        logger.error(f"Erro ao registrar erro: {e}")
        return jsonify({"erro": "Erro interno"}), 500
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()

@app.route("/api/mobile/caixas", methods=["GET"])
def listar_caixas():
    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT caixa as id, COUNT(*) as itemCount
        FROM nfe_item
        WHERE status = 'PENDENTE'
        AND caixa IS NOT NULL
        GROUP BY caixa
    """)

    caixas = cursor.fetchall()
    return {"caixas": caixas}

@app.route("/api/mobile/itens_por_caixa/<caixa>", methods=["GET"])
def itens_caixa(caixa):
    conn = get_mysql_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id, descricao, loc_sistema, caixa, cean, cod_produto, quantidade_comercial
        FROM nfe_item
        WHERE caixa = %s AND status = 'PENDENTE'
    """, (caixa,))

    return {"items": cursor.fetchall()}

@app.route("/api/mobile/guardar_lote2", methods=["POST"])
def guardar_lote2():
    data = request.json
    updates = data.get("updates", [])

    conn = get_mysql_connection()
    cursor = conn.cursor()

    for item in updates:
        cursor.execute("""
            UPDATE nfe_item
            SET 
                guardador = %s,
                data_guarda = %s,
                status = 'GUARDADO'
            WHERE id = %s
        """, (
            item.get("guardador"),
            item.get("data_guarda"),
            item.get("itemId")
        ))

    conn.commit()
    return {"status": "ok"}

@app.route('/api/solicitacoes', methods=['GET'])
#@cached(ttl=30)
def listar_solicitacoes():
    status = request.args.get('status', 'ABERTO')
    fornecedor = request.args.get('fornecedor')
    nronff = request.args.get('nronff')
    
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        query = "SELECT * FROM solicitacoes_fornecedor WHERE 1=1"
        params = []
        if status:
            query += " AND status = %s"
            params.append(status)
        if fornecedor:
            query += " AND fornecedor = %s"
            params.append(fornecedor)
        if nronff:
            query += " AND nronff = %s"
            params.append(nronff)
        
        query += " ORDER BY created_at DESC"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        return jsonify(rows), 200
        
    except Exception as e:
        logger.error(f"Erro ao listar solicitações: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)

@app.route('/api/solicitacoes/<int:solicitacao_id>', methods=['PUT'])
def atualizar_solicitacao(solicitacao_id):
    data = request.get_json()
    novo_status = data.get('status')
    if not novo_status or novo_status not in ['ABERTO', 'ENTREGUE']:
        return jsonify({"error": "Status inválido. Use 'ABERTO' ou 'ENTREGUE'"}), 400
    
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE solicitacoes_fornecedor SET status = %s WHERE id = %s",
            (novo_status, solicitacao_id)
        )
        if cursor.rowcount == 0:
            return jsonify({"error": "Solicitação não encontrada"}), 404
        conn.commit()
        
        invalidar_cache_prefix("/api/solicitacoes")
        
        return jsonify({"id": solicitacao_id, "status": novo_status}), 200
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao atualizar solicitação {solicitacao_id}: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)

@app.route('/api/solicitacoes/<int:solicitacao_id>', methods=['DELETE'])
def deletar_solicitacao(solicitacao_id):
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM solicitacoes_fornecedor WHERE id = %s", (solicitacao_id,))
        if cursor.rowcount == 0:
            return jsonify({"error": "Solicitação não encontrada"}), 404
        conn.commit()
        invalidar_cache_prefix("/api/solicitacoes")
        return jsonify({"message": "Solicitação removida"}), 200
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao deletar solicitação {solicitacao_id}: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)
            



@app.route('/api/solicitacoes_encomendas', methods=['GET'])
@cached(ttl=30)
def listar_solicitacoes_encomendas():
    status = request.args.get('status', 'ABERTO')
    fornecedor = request.args.get('fornecedor')
    nronff = request.args.get('nronff')
    
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)
        
        query = "SELECT * FROM solicitacoes_encomenda WHERE 1=1"
        params = []
        if status:
            query += " AND status = %s"
            params.append(status)
        if fornecedor:
            query += " AND fornecedor = %s"
            params.append(fornecedor)
        if nronff:
            query += " AND nronff = %s"
            params.append(nronff)
        
        query += " ORDER BY created_at DESC"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        return jsonify(rows), 200
        
    except Exception as e:
        logger.error(f"Erro ao listar solicitações de encomendas: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)

@app.route('/api/solicitacoes_encomendas/<int:solicitacao_id>', methods=['PUT'])
def atualizar_solicitacao_encomenda(solicitacao_id):
    data = request.get_json()
    novo_status = data.get('status')
    if not novo_status or novo_status not in ['ABERTO', 'ENTREGUE']:
        return jsonify({"error": "Status inválido. Use 'ABERTO' ou 'ENTREGUE'"}), 400
    
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE solicitacoes_encomenda SET status = %s WHERE id = %s",
            (novo_status, solicitacao_id)
        )
        if cursor.rowcount == 0:
            return jsonify({"error": "Solicitação de encomenda não encontrada"}), 404
        conn.commit()
        
        invalidar_cache_prefix("/api/solicitacoes_encomendas")
        
        return jsonify({"id": solicitacao_id, "status": novo_status}), 200
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao atualizar solicitação de encomenda {solicitacao_id}: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)

@app.route('/api/solicitacoes_encomendas/<int:solicitacao_id>', methods=['DELETE'])
def deletar_solicitacao_encomenda(solicitacao_id):
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM solicitacoes_encomenda WHERE id = %s", (solicitacao_id,))
        if cursor.rowcount == 0:
            return jsonify({"error": "Solicitação de encomenda não encontrada"}), 404
        conn.commit()
        invalidar_cache_prefix("/api/solicitacoes_encomendas")
        return jsonify({"message": "Solicitação de encomenda removida"}), 200
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao deletar solicitação de encomenda {solicitacao_id}: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)
            
            
            
            
            
            
            
            

FORNECEDORES = [
    {"codigo": "01", "nome": "01 COBRA ROLAMENTOS"},
    {"codigo": "02", "nome": "02 GLOBO RENAULT"},
    {"codigo": "03", "nome": "03 METRONORTE"},
    {"codigo": "04", "nome": "04 DISFIX"},
    {"codigo": "05", "nome": "05 EMBREPAR"},
    {"codigo": "06", "nome": "06 FLORENCA"},
    {"codigo": "07", "nome": "07 GRINGO"},
    {"codigo": "08", "nome": "08 JC"},
    {"codigo": "09", "nome": "09 PEGASUS"},
    {"codigo": "10", "nome": "10 MERIDIONAL"},
    {"codigo": "11", "nome": "11 ROLEMAR"},
    {"codigo": "12", "nome": "12 SCHERER"},
    {"codigo": "13", "nome": "13 TOLI"},
    {"codigo": "14", "nome": "14 VOX"},
    {"codigo": "15", "nome": "15 GOOP"},
    {"codigo": "16", "nome": "16 CENTRAL DA INJECAO"},
    {"codigo": "17", "nome": "17 UNIVERSO DAS MANGUEIRAS"},
    {"codigo": "18", "nome": "18 JUNIOR AUTO PECAS"},
    {"codigo": "19", "nome": "19 DOIS IRMAOS SC"},
    {"codigo": "20", "nome": "20 DEVIGILI"},
    {"codigo": "21", "nome": "21 MOTORS IMPORTS"},
    {"codigo": "22", "nome": "22 FASA"},
    {"codigo": "23", "nome": "23 PEUGEOT/CITROEN  LA FONTAINE"},
    {"codigo": "24", "nome": "24 ANCORA"},
    {"codigo": "25", "nome": "25 PACCINI"},
    {"codigo": "26", "nome": "26 GIROS"},
    {"codigo": "27", "nome": "27 VORTEX"},
    {"codigo": "28", "nome": "28 GERAL PARTS"},
    {"codigo": "29", "nome": "29 FORTLUB"},
    {"codigo": "30", "nome": "30 DISAUTO"},
    {"codigo": "31", "nome": "31 FORPARTS"},
    {"codigo": "32", "nome": "32 CASA DA VENTUINHA / TECFAN"},
    {"codigo": "33", "nome": "33 ELETROPAR"},
    {"codigo": "34", "nome": "34 ELPER"},
    {"codigo": "35", "nome": "35 ISAPA"},
    {"codigo": "36", "nome": "36 BINO AUTO PECAS"},
    {"codigo": "37", "nome": "37 FR DISTRIBUIDORA"},
    {"codigo": "38", "nome": "38 IPS"},
    {"codigo": "39", "nome": "39 JJ GUANABARA"},
    {"codigo": "40", "nome": "40 BAVARIA / BAVAUTO"},
    {"codigo": "41", "nome": "41 EURO BMW"},
    {"codigo": "42", "nome": "42 IMPAVE"},
    {"codigo": "43", "nome": "43 REAL MOTO PECAS"},
    {"codigo": "44", "nome": "44 FILIAL"},
    {"codigo": "45", "nome": "45 FIAT BARIGUI"},
    {"codigo": "46", "nome": "46 HONDA GABIVEL"},
    {"codigo": "47", "nome": "47 LUAUTO SANTA CECILIA"},
    {"codigo": "48", "nome": "48 DELTA VOLKSWAGEM"},
    {"codigo": "49", "nome": "49 PELLEGRINO"},
    {"codigo": "50", "nome": "50 A2S"},
    {"codigo": "51", "nome": "51 BUSCAR AMOSTRA URGENTE"},
    {"codigo": "52", "nome": "52 SCHRADER"},
    {"codigo": "53", "nome": "53 HYUNDAI BARIGUI"},
    {"codigo": "54", "nome": "54 RENOMAX"},
    {"codigo": "55", "nome": "55 ATRIA LUBRICANTES"},
    {"codigo": "56", "nome": "56 ZENO AUTOPECAS"},
    {"codigo": "57", "nome": "57 ROLES"},
    {"codigo": "58", "nome": "58 CASA DO AUTOELETRICO"},
    {"codigo": "59", "nome": "59 BACURITY"},
    {"codigo": "60", "nome": "60 AUTO PEÇAS JOINVILLE"},
    {"codigo": "61", "nome": "61 ECOSUL"},
    {"codigo": "62", "nome": "62 DOIS IRMAOS IRIRIU"},
    {"codigo": "63", "nome": "63 JUQUINHA"},
    {"codigo": "64", "nome": "64 OLEGÁRIO"},
    {"codigo": "65", "nome": "65 BGS  /  DSR"},
    {"codigo": "66", "nome": "66 BRH PARTS"},
    {"codigo": "67", "nome": "67 JG AUTOPEÇAS"},
    {"codigo": "68", "nome": "68 PECA NO RECEBIMENTO"},
    {"codigo": "69", "nome": "69 NISSAN"},
    {"codigo": "70", "nome": "70 TOYOVILLE"},
    {"codigo": "71", "nome": "71 BENJAMIN"},
    {"codigo": "72", "nome": "72 MGA GUANABARA"},
    {"codigo": "73", "nome": "73 AUTO PRATENSE"},
    {"codigo": "74", "nome": "74 MOTORFORT"},
    {"codigo": "75", "nome": "75 TDS"},
    {"codigo": "77", "nome": "77 AUTO PRATENSE ENCOMENDA"},
    {"codigo": "97", "nome": "97 VENDA PRA FORA"},
    {"codigo": "98", "nome": "98 BUSCAR PEÇA PARA TROCA A VISTA"},
    {"codigo": "76", "nome": "APS ENCOMENDA"},
    {"codigo": "99", "nome": "COLETA DEVOLUCAO"},
]




from flask import jsonify
from datetime import date, datetime, timedelta
from dateutil.relativedelta import relativedelta

def converter_para_serializavel(obj):
    """Converte datetime/date para string ISO."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    raise TypeError(f"Tipo {type(obj)} não serializável")

@app.route('/api/guarda/ranking_completo', methods=['GET'])
def guarda_ranking_completo():
    mysql_conn = get_mysql_connection()
    cursor = mysql_conn.cursor(dictionary=True)

    data_inicio = request.args.get('data_inicio')
    data_fim = request.args.get('data_fim')

    condicao = ""
    params = []
    if data_inicio and data_fim:
        condicao = "WHERE DATE(g.data_guarda) BETWEEN %s AND %s"
        params = [data_inicio, data_fim]

    # 1. Logs (acertos)
    cursor.execute(f"""
        SELECT g.funcionario, g.data_guarda, g.codigo_barras, g.descricao,
               g.quantidade, g.local_informado, g.local_sistema, g.conferido, g.observacoes
        FROM guarda_avulsa_log g
        {condicao}
        ORDER BY g.funcionario, g.data_guarda
    """, params)
    logs = cursor.fetchall()

    # 2. Erros (validation + local incorreto)
    cond_erro = ""
    params_erro = []
    if data_inicio and data_fim:
        cond_erro = "AND DATE(g.data_guarda) BETWEEN %s AND %s"
        params_erro = [data_inicio, data_fim]

    cursor.execute(f"""
        SELECT g.funcionario, g.timestamp, g.tipo, g.mensagem, g.detalhes
        FROM guarda_avulsa_erro g
        WHERE g.tipo = 'validation' AND g.mensagem LIKE '%Local incorreto%'
        {cond_erro}
        ORDER BY g.funcionario, g.timestamp
    """, params_erro)
    erros = cursor.fetchall()

    # Processar tempos entre guardas consecutivas (no mesmo dia, até 10 min)
    from collections import defaultdict
    tempos = defaultdict(list)
    ultimo = {}

    for row in logs:
        f = row['funcionario']
        data = row['data_guarda']  # datetime
        if f in ultimo:
            if data.date() == ultimo[f].date():
                diff = (data - ultimo[f]).total_seconds() / 60
                if 0 < diff <= 10:
                    tempos[f].append(diff)
        ultimo[f] = data

    media_tempo = {f: round(sum(tempos[f])/len(tempos[f]), 2) for f in tempos if tempos[f]}

    # Agrupar dados por funcionário
    dados_func = defaultdict(lambda: {
        'funcionario': '',
        'nome': '',
        'acertos': 0,
        'erros': 0,
        'media_tempo': None,
        'logs': [],
        'erros_detalhes': []
    })

    # Obter nomes
    cursor.execute("SELECT codigo, nome FROM funcionarios_guarda")
    nomes = {row['codigo']: row['nome'] for row in cursor.fetchall()}

    for log in logs:
        f = log['funcionario']
        dados_func[f]['funcionario'] = f
        dados_func[f]['nome'] = nomes.get(f, f)
        dados_func[f]['acertos'] += 1
        # Guarda até 10 logs recentes (já vêm ordenados por data)
        if len(dados_func[f]['logs']) < 10:
            # Converte datetime para string ISO
            log_copy = dict(log)
            log_copy['data_guarda'] = log['data_guarda'].isoformat() if log['data_guarda'] else None
            dados_func[f]['logs'].append(log_copy)

    for err in erros:
        f = err['funcionario']
        dados_func[f]['erros'] += 1
        if len(dados_func[f]['erros_detalhes']) < 10:
            err_copy = dict(err)
            err_copy['timestamp'] = err['timestamp'].isoformat() if err['timestamp'] else None
            dados_func[f]['erros_detalhes'].append(err_copy)

    # Aplica média de tempo
    for f in dados_func:
        dados_func[f]['media_tempo'] = media_tempo.get(f)

    funcionarios = list(dados_func.values())

    # Cálculo das pontuações (produção, erro, tempo, qualidade, bônus)
    # Pontos produção (baseado em acertos)
    prod_sorted = sorted(funcionarios, key=lambda x: x['acertos'], reverse=True)
    total = len(prod_sorted)
    for i, f in enumerate(prod_sorted):
        pontos = int((1 - (i / (total - 1))) * 100) if total > 1 else 100
        f['pontos_prod'] = pontos

    # Pontos erro (menor taxa de erro)
    erro_sorted = sorted(funcionarios, key=lambda x: (x['erros'] / (x['acertos'] + x['erros'] + 1)))
    for i, f in enumerate(erro_sorted):
        pontos = int((1 - (i / (total - 1))) * 100) if total > 1 else 100
        f['pontos_erro'] = pontos

    # Pontos tempo (top 3 mais rápidos)
    tempo_validos = [f for f in funcionarios if f['media_tempo'] is not None]
    tempo_sorted = sorted(tempo_validos, key=lambda x: x['media_tempo'])
    for i, f in enumerate(tempo_sorted):
        if i == 0:
            pontos = 3
        elif i == 1:
            pontos = 2
        elif i == 2:
            pontos = 1
        else:
            pontos = 0
        f['pontos_tempo'] = pontos
    for f in funcionarios:
        if 'pontos_tempo' not in f:
            f['pontos_tempo'] = 0

    # Pontos qualidade = taxa de acerto (arredondada)
    for f in funcionarios:
        total_ops = f['acertos'] + f['erros']
        taxa = (f['acertos'] / total_ops * 100) if total_ops > 0 else 0
        f['taxa_acerto'] = round(taxa, 2)
        f['pontos_qualidade'] = int(taxa)

    # Bônus a cada 100 acertos
    for f in funcionarios:
        f['bonus'] = f['acertos'] // 100

    # Score final
    for f in funcionarios:
        f['score'] = f['pontos_prod'] + f['pontos_erro'] + f['pontos_tempo'] + f['pontos_qualidade']
        f['score_total'] = f['score'] + f['bonus']

    ranking = sorted(funcionarios, key=lambda x: (x['score_total'], x['acertos']), reverse=True)

    total_acertos = sum(f['acertos'] for f in funcionarios)
    total_erros = sum(f['erros'] for f in funcionarios)
    taxa_geral = round((total_acertos / (total_acertos + total_erros) * 100) if (total_acertos + total_erros) > 0 else 0, 1)

    return jsonify({
        "ranking": ranking,
        "total_acertos": total_acertos,
        "total_erros": total_erros,
        "taxa_geral": taxa_geral
    })



@app.route('/api/fornecedores', methods=['GET'])
def listar_fornecedores():
    return jsonify(FORNECEDORES)


@app.route('/api/solicitacoes', methods=['POST'])
def criar_solicitacao():
    conn = None
    cursor = None
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Nenhum dado enviado"}), 400

        if not isinstance(data, list):
            data = [data]

        conn = get_mysql_connection()
        cursor = conn.cursor()
        criado_por = request.headers.get('X-Usuario', 'anônimo')
        inserted_ids = []

        for sol in data:
            nronff = sol.get('nronff')
            serie = sol.get('serie')
            cliente = sol.get('cliente')
            item_codire = sol.get('item_codire')
            item_descricao = sol.get('item_descricao')
            quantidade_original = sol.get('quantidade_original')
            quantidade_solicitada = sol.get('quantidade_solicitada')
            fornecedor = sol.get('fornecedor', '').strip()
            observacao = sol.get('observacao', '')
            modo_entrega = sol.get('modo_entrega')  # NOVO: pode ser None, 1, 2 ou 3
            fornecedor_codigo = sol.get('fornecedor_codigo')
            cod_fabricante = sol.get('cod_fabricante')
            descri = sol.get('descri')
            marca = sol.get('marca')

            if quantidade_solicitada is None or not fornecedor:
                return jsonify({"error": "quantidade_solicitada e fornecedor são obrigatórios"}), 400

            try:
                quantidade_solicitada = float(quantidade_solicitada)
                if quantidade_original is not None:
                    quantidade_original = float(quantidade_original)
            except ValueError:
                return jsonify({"error": "Quantidade deve ser numérica"}), 400

            if not nronff:
                nronff = None
            if not serie:
                serie = None

            sql = """
                INSERT INTO solicitacoes_fornecedor 
                (nronff, serie, cliente, item_codire, item_descricao, quantidade_original, 
                 quantidade_solicitada, fornecedor, observacao, criado_por, cod_fabricante,
                 fornecedor_codigo, modo_entrega, descri, marca)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (nronff, serie, cliente, item_codire, item_descricao, quantidade_original, 
                                 quantidade_solicitada, fornecedor, observacao, criado_por, cod_fabricante,
                                 fornecedor_codigo, modo_entrega, descri, marca))
            inserted_ids.append(cursor.lastrowid)

        conn.commit()
        invalidar_cache_prefix("/api/solicitacoes")
        return jsonify({"message": f"{len(inserted_ids)} solicitação(ões) criada(s)", "ids": inserted_ids}), 201

    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao criar solicitação: {str(e)}\n{traceback.format_exc()}")
        return jsonify({"error": f"Erro interno: {str(e)}"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)



@app.route('/api/solicitacoes_encomendas', methods=['POST'])
def criar_solicitacao_encomenda():
    conn = None
    cursor = None
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Nenhum dado enviado"}), 400

        if not isinstance(data, list):
            data = [data]

        conn = get_mysql_connection()
        cursor = conn.cursor()
        criado_por = request.headers.get('X-Usuario', 'anônimo')
        inserted_ids = []

        for sol in data:
            nronff = sol.get('nronff')
            serie = sol.get('serie')
            cliente = sol.get('cliente')
            item_codire = sol.get('item_codire')
            item_descricao = sol.get('item_descricao')
            cod_fabricante = sol.get('cod_fabricante')
            fornecedor_codigo = sol.get('fornecedor_codigo')
            modo_entrega = sol.get('modo_entrega')
            quantidade_original = sol.get('quantidade_original')
            quantidade_solicitada = sol.get('quantidade_solicitada')
            fornecedor = sol.get('fornecedor', '').strip()
            observacao = sol.get('observacao', '')
            descri = sol.get('descri')
            marca = sol.get('marca')

            if quantidade_solicitada is None or not fornecedor:
                return jsonify({"error": "quantidade_solicitada e fornecedor são obrigatórios"}), 400

            try:
                quantidade_solicitada = float(quantidade_solicitada)
                if quantidade_original is not None:
                    quantidade_original = float(quantidade_original)
            except ValueError:
                return jsonify({"error": "Quantidade deve ser numérica"}), 400

            if not nronff:
                nronff = None
            if not serie:
                serie = None

            sql = """
                INSERT INTO solicitacoes_encomenda 
                (nronff, serie, cliente, item_codire, item_descricao, quantidade_original, 
                 quantidade_solicitada, fornecedor, observacao, criado_por, cod_fabricante,
                 fornecedor_codigo, modo_entrega, descri, marca)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (nronff, serie, cliente, item_codire, item_descricao,
                                 quantidade_original, quantidade_solicitada,
                                 fornecedor, observacao, criado_por, cod_fabricante,
                                 fornecedor_codigo, modo_entrega, descri, marca))
            inserted_ids.append(cursor.lastrowid)

        conn.commit()
        invalidar_cache_prefix("/api/solicitacoes_encomendas")
        return jsonify({"message": f"{len(inserted_ids)} solicitação(ões) de encomenda criada(s)", "ids": inserted_ids}), 201

    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao criar solicitação de encomenda: {str(e)}\n{traceback.format_exc()}")
        return jsonify({"error": f"Erro interno: {str(e)}"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)
            




@app.route('/api/relatorio_similares', methods=['POST'])
def salvar_relatorio_similar():
    conn = None
    cursor = None
    try:
        req_data = request.get_json()
        if not req_data:
            return jsonify({"error": "Nenhum dado enviado"}), 400
            
        itens = req_data if isinstance(req_data, list) else [req_data]
        if len(itens) == 0:
            return jsonify({"error": "Lista vazia"}), 400

        conn = get_mysql_connection()
        cursor = conn.cursor()

        # Garantir colunas se não existirem
        colunas_relatorio = [
            ("produto_original_marca", "VARCHAR(150) NULL"),
            ("produto_original_estoque", "VARCHAR(50) NULL"),
            ("produto_similar_marca", "VARCHAR(150) NULL"),
            ("produto_similar_estoque", "VARCHAR(50) NULL"),
            ("observacao", "TEXT NULL"),
            ("nronff", "VARCHAR(50) NULL"),
            ("serie", "VARCHAR(20) NULL"),
            ("fornecedor", "VARCHAR(150) NULL"),
            ("quantidade_solicitada", "DECIMAL(10,3) NULL")
        ]
        for col_name, col_type in colunas_relatorio:
            try:
                cursor.execute(f"ALTER TABLE relatorio_similares ADD COLUMN {col_name} {col_type}")
            except Exception:
                pass

        total_processados = len(itens)
        total_inseridos = 0
        total_atualizados = 0
        solicitacoes_para_invalidar = set()

        for data in itens:
            vendedor = data.get('vendedor') or 'Não informado'
            cliente = data.get('cliente')
            solicitacao_id = data.get('solicitacao_id')
            nronff = data.get('nronff')
            serie = data.get('serie')
            fornecedor = data.get('fornecedor')
            quantidade_solicitada = data.get('quantidade_solicitada')

            produto_original_cod = data.get('produto_original_cod')
            produto_original_descr = data.get('produto_original_descr') or ''
            produto_original_marca = data.get('produto_original_marca') or data.get('marca_item_negativo') or data.get('marca') or ''
            produto_original_estoque = data.get('produto_original_estoque') or data.get('estoque_original') or data.get('estoque_negativo') or ''

            produto_similar_cod = data.get('produto_similar_cod')
            produto_similar_descr = data.get('produto_similar_descr') or ''
            produto_similar_marca = data.get('produto_similar_marca') or data.get('marca_similar') or ''
            produto_similar_estoque = data.get('produto_similar_estoque') or data.get('estoque_similar') or ''

            observacao = data.get('observacao', '')
            marcar_status = data.get('marcar_status', 'MANTER')

            if not produto_original_cod or not produto_similar_cod:
                continue

            # 🛡️ VERIFICAÇÃO DE DUPLICIDADE
            existente_id = None
            if solicitacao_id:
                cursor.execute("""
                    SELECT id FROM relatorio_similares 
                    WHERE solicitacao_id = %s AND produto_similar_cod = %s
                    LIMIT 1
                """, (solicitacao_id, str(produto_similar_cod)))
                row = cursor.fetchone()
                if row:
                    existente_id = row[0]
            else:
                cursor.execute("""
                    SELECT id FROM relatorio_similares 
                    WHERE COALESCE(nronff, '') = %s AND COALESCE(serie, '') = %s 
                      AND produto_original_cod = %s AND produto_similar_cod = %s
                    LIMIT 1
                """, (str(nronff or ''), str(serie or ''), str(produto_original_cod), str(produto_similar_cod)))
                row = cursor.fetchone()
                if row:
                    existente_id = row[0]

            if existente_id:
                # Atualiza campos se já existir (sem duplicar)
                cursor.execute("""
                    UPDATE relatorio_similares SET
                        vendedor = COALESCE(NULLIF(%s, 'Não informado'), vendedor),
                        cliente = COALESCE(NULLIF(%s, ''), cliente),
                        produto_original_marca = COALESCE(NULLIF(%s, ''), produto_original_marca),
                        produto_original_estoque = COALESCE(NULLIF(%s, ''), produto_original_estoque),
                        produto_similar_marca = COALESCE(NULLIF(%s, ''), produto_similar_marca),
                        produto_similar_estoque = COALESCE(NULLIF(%s, ''), produto_similar_estoque),
                        observacao = CASE WHEN %s != '' AND %s != 'Auto-gravado pelo ME09' THEN %s ELSE observacao END
                    WHERE id = %s
                """, (
                    vendedor, cliente, produto_original_marca, produto_original_estoque,
                    produto_similar_marca, produto_similar_estoque,
                    observacao, observacao, observacao,
                    existente_id
                ))
                total_atualizados += 1
            else:
                # Inserção de novo registro
                sql = """
                    INSERT INTO relatorio_similares 
                    (solicitacao_id, vendedor, cliente, nronff, serie, fornecedor, quantidade_solicitada,
                     produto_original_cod, produto_original_descr, produto_original_marca, produto_original_estoque,
                     produto_similar_cod, produto_similar_descr, produto_similar_marca, produto_similar_estoque,
                     observacao)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                cursor.execute(sql, (
                    solicitacao_id, vendedor, cliente, nronff, serie, fornecedor, quantidade_solicitada,
                    produto_original_cod, produto_original_descr, produto_original_marca, produto_original_estoque,
                    produto_similar_cod, produto_similar_descr, produto_similar_marca, produto_similar_estoque,
                    observacao
                ))
                total_inseridos += 1

            if solicitacao_id:
                solicitacoes_para_invalidar.add(solicitacao_id)
                if marcar_status and marcar_status != 'MANTER':
                    cursor.execute("UPDATE solicitacoes_fornecedor SET status = %s WHERE id = %s", (marcar_status, solicitacao_id))
                    if cursor.rowcount == 0:
                        cursor.execute("UPDATE solicitacoes_encomenda SET status = %s WHERE id = %s", (marcar_status, solicitacao_id))
            
        conn.commit()
        
        if solicitacoes_para_invalidar:
            invalidar_cache_prefix("/api/solicitacoes")
            
        return jsonify({
            "message": "Registros de auditoria processados com sucesso!",
            "total_processados": total_processados,
            "total_inseridos": total_inseridos,
            "total_atualizados": total_atualizados
        }), 201
        
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Erro ao salvar relatório de similar: {str(e)}")
        return jsonify({"error": f"Erro interno: {str(e)}"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)






@app.route('/api/relatorio_similares', methods=['GET'])
def listar_relatorio_similares():
    conn = None
    cursor = None
    try:
        conn = get_mysql_connection()
        cursor = conn.cursor(dictionary=True)

        # Garantir colunas se não existirem
        colunas_relatorio = [
            ("produto_original_marca", "VARCHAR(150) NULL"),
            ("produto_original_estoque", "VARCHAR(50) NULL"),
            ("produto_similar_marca", "VARCHAR(150) NULL"),
            ("produto_similar_estoque", "VARCHAR(50) NULL"),
            ("observacao", "TEXT NULL"),
            ("nronff", "VARCHAR(50) NULL"),
            ("serie", "VARCHAR(20) NULL"),
            ("fornecedor", "VARCHAR(150) NULL"),
            ("quantidade_solicitada", "DECIMAL(10,3) NULL")
        ]
        for col_name, col_type in colunas_relatorio:
            try:
                cursor.execute(f"ALTER TABLE relatorio_similares ADD COLUMN {col_name} {col_type}")
            except Exception:
                pass

        data_inicio = request.args.get('data_inicio')
        data_fim = request.args.get('data_fim')
        vendedor = request.args.get('vendedor')
        cliente = request.args.get('cliente')
        marca = request.args.get('marca')
        produto = request.args.get('produto')

        conditions = []
        params = []

        if data_inicio:
            conditions.append("DATE(r.data_registro) >= %s")
            params.append(data_inicio)
        if data_fim:
            conditions.append("DATE(r.data_registro) <= %s")
            params.append(data_fim)
        if vendedor:
            conditions.append("r.vendedor LIKE %s")
            params.append(f"%{vendedor}%")
        if cliente:
            conditions.append("r.cliente LIKE %s")
            params.append(f"%{cliente}%")
        if marca:
            conditions.append("(r.produto_original_marca LIKE %s OR r.produto_similar_marca LIKE %s OR s.marca LIKE %s OR se.marca LIKE %s)")
            params.extend([f"%{marca}%", f"%{marca}%", f"%{marca}%", f"%{marca}%"])
        if produto:
            conditions.append("(r.produto_original_cod LIKE %s OR r.produto_original_descr LIKE %s OR r.produto_similar_cod LIKE %s OR r.produto_similar_descr LIKE %s)")
            params.extend([f"%{produto}%", f"%{produto}%", f"%{produto}%", f"%{produto}%"])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        query = f"""
            SELECT 
                r.*,
                COALESCE(NULLIF(r.produto_original_marca, ''), NULLIF(s.marca, ''), NULLIF(se.marca, ''), '') AS produto_original_marca,
                COALESCE(NULLIF(r.produto_original_marca, ''), NULLIF(s.marca, ''), NULLIF(se.marca, ''), '') AS marca_item_negativo,
                COALESCE(NULLIF(r.produto_original_marca, ''), NULLIF(s.marca, ''), NULLIF(se.marca, ''), '') AS marca
            FROM relatorio_similares r
            LEFT JOIN solicitacoes_fornecedor s ON r.solicitacao_id = s.id
            LEFT JOIN solicitacoes_encomenda se ON r.solicitacao_id = se.id
            {where_clause}
            ORDER BY r.data_registro DESC
        """
        cursor.execute(query, tuple(params) if params else None)
        rows = cursor.fetchall()
        return jsonify(rows), 200
    except Exception as e:
        logger.error(f"Erro ao listar relatórios de similares: {str(e)}")
        return jsonify({"error": "Erro interno"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            release_mysql_connection(conn)











            

@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({
        "status": "healthy",
        "timestamp": format_brasil_datetime(),
        "service": "guarda-API",
        "version": "3.0.0",
        "sessoes_ativas": len(SESSOES),
        "brasil_time": format_brasil_datetime(),
        "cache": "enabled" if CACHE_ENABLED else "disabled"
    })









# ======================================
# SINCRONIZAÇÃO LOCAL_SISTEMA (SSPlus → MySQL)
# ======================================

def sincronizar_local_sistema():
    """
    Busca todos os itens com código de barras e localização no SSPlus
    e insere/atualiza na tabela local_sistema (MySQL).
    Retorna um dicionário com estatísticas.
    """
    pg_conn = None
    mysql_conn = None
    stats = {
        'total_processados': 0,
        'inseridos': 0,
        'atualizados': 0,
        'erros': 0
    }
    try:
        pg_conn = get_pg_connection()
        mysql_conn = get_mysql_connection()
        pg_cursor = pg_conn.cursor()
        mysql_cursor = mysql_conn.cursor()

        #  AJUSTE A QUERY CONFORME SUAS TABELAS REAIS NO SSPLUS
        # Exemplo: junção de pccdite0 (código de barras) com pccdloc0 (localização)
        query = """
            SELECT DISTINCT
                i.codire,
                l.localiza,
                i.basico
            FROM pccdite0 i
            LEFT JOIN pccdloc0 l ON l.item = i.codigo
            WHERE i.codire IS NOT NULL 
              AND i.codire != ''
              AND l.localiza IS NOT NULL 
              AND l.localiza != ''
              AND l.empfil='0001'
        """
        pg_cursor.execute(query)
        rows = pg_cursor.fetchall()

        if not rows:
            logger.info("Nenhum registro de localização encontrado no SSPlus.")
            return stats

        # Prepara INSERT/UPDATE com ON DUPLICATE KEY UPDATE
        sql = """
            INSERT INTO local_sistema (cod_barras, localizacao, basico)
            VALUES (%s, %s,%s)
            ON DUPLICATE KEY UPDATE 
                localizacao = VALUES(localizacao),
                ultima_atualizacao = CURRENT_TIMESTAMP
        """
        mysql_cursor.executemany(sql, rows)
        mysql_conn.commit()

        stats['total_processados'] = len(rows)
        # Como ON DUPLICATE KEY UPDATE não distingue insert/update,
        # podemos apenas informar o total processado.
        stats['inseridos'] = len(rows)  
        logger.info(f"Sincronização concluída: {len(rows)} registros processados.")

    except Exception as e:
        logger.error(f"Erro na sincronização local_sistema: {e}", exc_info=True)
        stats['erros'] = 1
        if mysql_conn:
            mysql_conn.rollback()
    finally:
        if pg_conn:
            release_pg_connection(pg_conn)
        if mysql_conn:
            mysql_conn.close()

    return stats


@app.route('/api/sync/local_sistema', methods=['POST'])
def sync_local_sistema():
    """
    Dispara a sincronização manual da tabela local_sistema.
    Retorna estatísticas.
    """
    try:
        # Limpa a tabela
        deleta_nfe_item_pendentes()

        # Sincroniza novamente
        stats = sincronizar_local_sistema()

        return jsonify({
            "status": "success",
            "mensagem": "Sincronização concluída",
            "estatisticas": stats
        }), 200

    except Exception as e:
        logger.error(f"Erro na rota de sincronização: {e}", exc_info=True)
        return jsonify({
            "status": "error",
            "erro": str(e)
        }), 500


# ======================================
# TAREFA PERIÓDICA DE SINCRONIZAÇÃO (OPCIONAL)
# ======================================

def scheduler_local_sistema():
    """
    Executa a sincronização a cada intervalo definido (padrão: 1 hora).
    """
    while True:
        try:
            sincronizar_local_sistema()
        except Exception as e:
            logger.error(f"Erro no scheduler: {e}", exc_info=True)
        time.sleep(3600)  








# ============================================================
# SINCRONIZAÇÃO: local_sistema → nfe_item (loc_sistema e basico)
# ============================================================

def deleta_nfe_item_pendentes():
    """
    Atualiza os campos loc_sistema e basico na tabela nfe_item
    a partir da tabela local_sistema, usando cean = cod_barras.
    Apenas para registros que estão com loc_sistema ou basico vazios.
    Retorna o número de linhas afetadas.
    """
    mysql_conn = None
    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()


        sql = """
            DELETE FROM guarda_sistema.local_sistema
        """
       
        cursor.execute(sql)
        mysql_conn.commit()
        rows_updated = cursor.rowcount

        logger.info(f"Sincronização nfe_item pendentes: {rows_updated} registros atualizados.")
        return rows_updated

    except Exception as e:
        logger.error(f"Erro na sincronização nfe_item pendentes: {e}", exc_info=True)
        if mysql_conn:
            mysql_conn.rollback()
        raise
    finally:
        if mysql_conn:
            mysql_conn.close()



def sincronizar_nfe_item_pendentes():
    """
    Atualiza os campos loc_sistema e basico na tabela nfe_item
    a partir da tabela local_sistema, usando cean = cod_barras.
    Apenas para registros que estão com loc_sistema ou basico vazios.
    Retorna o número de linhas afetadas.
    """
    mysql_conn = None
    try:
        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor()


        sql = """
            DELETE FROM guarda_sistema.local_sistema
        """

        # Query de atualização com JOIN
        sql = """
            UPDATE nfe_item ni
            INNER JOIN local_sistema ls ON ls.cod_barras = ni.cean
            SET 
                ni.loc_sistema = ls.localizacao,
                ni.basico = ls.basico
          
        """
        cursor.execute(sql)
        mysql_conn.commit()
        rows_updated = cursor.rowcount

        logger.info(f"Sincronização nfe_item pendentes: {rows_updated} registros atualizados.")
        return rows_updated

    except Exception as e:
        logger.error(f"Erro na sincronização nfe_item pendentes: {e}", exc_info=True)
        if mysql_conn:
            mysql_conn.rollback()
        raise
    finally:
        if mysql_conn:
            mysql_conn.close()


@app.route('/api/sync/nfe_item_x_local_sistema', methods=['POST'])
def sync_nfe_item_from_local_sistema():
    """
    Sincroniza os campos loc_sistema e basico da tabela nfe_item
    a partir da tabela local_sistema, apenas para registros pendentes.
    """
    try:
        rows = sincronizar_nfe_item_pendentes()
        return jsonify({
            "status": "success",
            "mensagem": "Sincronização concluída",
            "registros_atualizados": rows
        }), 200
    except Exception as e:
        logger.error(f"Erro na rota sync_nfe_item_from_local_sistema: {e}", exc_info=True)
        return jsonify({"erro": str(e)}), 500

@app.route("/api/reimpressao/buscar", methods=["GET"])
def buscar_reimpressao():

    mysql_conn = None
    cursor = None

    try:

        termo = request.args.get("termo", "").strip()

        if not termo:
            return jsonify([])

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        like = f"%{termo}%"

        cursor.execute("""
            SELECT

                n.id                         AS nota_id,
                n.numero,
                n.serie,
                n.razao_social_emitente      AS fornecedor,
                n.data_emissao,

                ni.id                        AS item_id,
                ni.basico,
                ni.descricao,
                ni.loc_sistema,
                ni.cean,
                ni.cod_produto,

                (
                    SELECT COUNT(*)
                    FROM nfe_item_unidade u
                    WHERE
                        u.nfe_item_id = ni.id
                        AND (
                            u.impressa_primeira_vez = FALSE
                            OR u.impressa_primeira_vez IS NULL
                        )
                ) AS etiquetas_disponiveis

            FROM nfe_item ni

            INNER JOIN nfe n
                ON n.id = ni.nfe_id

            WHERE

                COALESCE(n.status,'') <> 'GUARDADO'

                AND ni.status IN (

                    'PENDENTE',
                    'FORNECEDOR_DIRETO',
                    'CONFERIDA',
                    'EM_TRANSITO',
                    'EM_CONFERENCIA',
                    'FINALIZADO_VIA_BANCO'

                )

                AND (

                    ni.basico LIKE %s
                    OR ni.descricao LIKE %s
                    OR ni.cean LIKE %s
                    OR ni.cod_produto LIKE %s

                )

            ORDER BY
                n.data_emissao DESC,
                n.numero DESC,
                ni.basico

            LIMIT 300

        """, (
            like,
            like,
            like,
            like
        ))

        registros = cursor.fetchall()

        notas = {}

        for row in registros:

            nota_id = row["nota_id"]

            if nota_id not in notas:

                notas[nota_id] = {
                    "id": nota_id,
                    "numero": row["numero"],
                    "serie": row["serie"],
                    "fornecedor": row["fornecedor"],
                    "itens": []
                }

            notas[nota_id]["itens"].append({

                "id": row["item_id"],

                "basico": row["basico"],

                "descricao": row["descricao"],

                "loc_sistema": row["loc_sistema"],

                "cean": row["cean"],

                "cod_produto": row["cod_produto"],

                "etiquetas_disponiveis": row["etiquetas_disponiveis"]

            })

        return jsonify(list(notas.values()))

    except Exception as e:

        logger.error(
            f"Erro ao buscar reimpressão: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()

@app.route("/api/reimpressao/unidades/<int:item_id>", methods=["GET"])
def listar_unidades_reimpressao(item_id):

    mysql_conn = None
    cursor = None

    try:

        mysql_conn = get_mysql_connection()
        cursor = mysql_conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT

                u.id_unico,
                u.localizacao,
                u.status,

                ni.basico,
                ni.descricao,
                ni.loc_sistema,
                ni.cean,
                ni.cod_produto,

                n.numero,
                n.serie

            FROM nfe_item_unidade u

            INNER JOIN nfe_item ni
                ON ni.id = u.nfe_item_id

            INNER JOIN nfe n
                ON n.id = ni.nfe_id

            WHERE

                u.nfe_item_id = %s

                AND (
                    u.impressa_primeira_vez = FALSE
                    OR u.impressa_primeira_vez IS NULL
                )

            ORDER BY u.id

        """, (item_id,))

        unidades = cursor.fetchall()

        return jsonify({
            "unidades": unidades
        })

    except Exception as e:

        logger.error(
            f"Erro ao listar unidades para reimpressão: {e}",
            exc_info=True
        )

        return jsonify({
            "erro": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if mysql_conn:
            mysql_conn.close()

@app.route('/api/vendas/imprimir_volumes', methods=['POST'])
def api_imprimir_volumes():
    try:
        data = request.json or {}
        nronff = data.get('nronff')
        serie = data.get('serie')
        cliente_nome = data.get('cliente_nome', 'Cliente não informado')
        quantidade = int(data.get('quantidade', 1))
        printer = data.get('printer')
        preview = data.get('preview', False)
        formato = data.get('formato', 'argox') # 'argox' ou 'png'
        vendedor = data.get('vendedor', '')
        
        if not nronff or not serie:
            return jsonify({"erro": "nronff e serie são obrigatórios"}), 400
            
        data_atual = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        qr_content = f"{nronff}{serie}"
        
        if preview or formato == 'png':
            # Proporção exata para 10,5cm x 7,4cm (1.4189)
            largura, altura = 1050, 740
            images_base64 = []
            
            try:
                font_title = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 52)
                font_volume = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 75)
                font_info = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 36)
                font_date = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 30)
                font_client_label = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 32)
                font_client_val = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 42)
            except:
                font_title = font_volume = font_info = font_date = font_client_label = font_client_val = ImageFont.load_default()
                
            for i in range(1, quantidade + 1):
                img = Image.new('RGB', (largura, altura), '#ffffff')
                draw = ImageDraw.Draw(img)
                
                # 1. Cabeçalho centralizado
                try:
                    # Tenta obter a largura do texto de forma moderna
                    left, top, right, bottom = draw.textbbox((0, 0), "CONTROLE DE VOLUMES", font=font_title)
                    title_width = right - left
                except AttributeError:
                    try:
                        title_width, _ = draw.textsize("CONTROLE DE VOLUMES", font=font_title)
                    except AttributeError:
                        title_width = len("CONTROLE DE VOLUMES") * 24
                        
                title_x = (largura - title_width) // 2
                draw.text((title_x, 40), "CONTROLE DE VOLUMES", font=font_title, fill="black")
                
                # Linha abaixo do cabeçalho
                draw.line([(40, 110), (largura - 40, 110)], fill="black", width=3)
                
                # 2. QR Code
                qr = qrcode.make(qr_content)
                qr = qr.resize((280, 280))
                img.paste(qr, (50, 140))
                
                # 3. Informações no lado direito
                draw.text((380, 150), f"Volume: {i} / {quantidade}", font=font_volume, fill="black")
                draw.text((380, 250), f"N. validador: {nronff}{serie}", font=font_info, fill="black")
                if vendedor:
                    vend_text = f"Vendedor: {vendedor}"
                    if len(vend_text) > 35:
                        vend_text = vend_text[:32] + "..."
                    draw.text((380, 310), vend_text, font=font_date, fill="black")
                draw.text((380, 370), f"Data: {data_atual}", font=font_date, fill="black")
                
                # Linha acima do cliente
                draw.line([(40, 460), (largura - 40, 460)], fill="black", width=3)
                
                # 4. Informações do Cliente na parte inferior (com quebra de linha)
                draw.text((50, 480), "CLIENTE:", font=font_client_label, fill="black")
                
                import textwrap
                client_lines = textwrap.wrap(cliente_nome, width=38)
                y_offset = 530
                for line in client_lines[:2]: # No máximo 2 linhas para caber com folga
                    draw.text((50, y_offset), line, font=font_client_val, fill="black")
                    y_offset += 55
                    
                # Borda externa
                draw.rectangle([(0, 0), (largura - 1, altura - 1)], outline="black", width=4)
                
                buffer = BytesIO()
                img.save(buffer, format="PNG")
                buffer.seek(0)
                import base64
                img_str = base64.b64encode(buffer.getvalue()).decode('utf-8')
                images_base64.append(img_str)
                
            return jsonify({
                "status": "ok",
                "modo": "preview",
                "images": images_base64
            })
            
        else:
            if not printer:
                printer = win32print.GetDefaultPrinter()
                
            hPrinter = win32print.OpenPrinter(printer)
            try:
                for i in range(1, quantidade + 1):
                    client_trunc = cliente_nome[:30]
                    comando_raw = f"""
N
q272
Q136,24

A250,10,0,3,1,1,N,"CONTROLE DE VOLUMES"
A250,45,0,4,1,1,N,"Volume: {i}/{quantidade}"
A250,95,0,2,1,1,N,"NF: {nronff} - Ser: {serie}"
A250,115,0,2,1,1,N,"{client_trunc}"
A250,135,0,1,1,1,N,"{data_atual}"

B20,20,0,QR,2,3,M,0,"{qr_content}"

P1
"""
                    win32print.StartDocPrinter(hPrinter, 1, (f"Volume {i}", None, "RAW"))
                    win32print.StartPagePrinter(hPrinter)
                    win32print.WritePrinter(hPrinter, comando_raw.encode('latin-1', errors='ignore'))
                    win32print.EndPagePrinter(hPrinter)
                    win32print.EndDocPrinter(hPrinter)
            finally:
                win32print.ClosePrinter(hPrinter)
                
            return jsonify({
                "status": "ok",
                "modo": "impressao",
                "printer": printer
            })
            
    except Exception as e:
        logger.error(f"Erro ao imprimir volumes: {str(e)}\n{traceback.format_exc()}")
        return jsonify({"erro": str(e)}), 500


# ======================================
# ROTAS MOBILE (INVENTÁRIO / GUARDA)
# ======================================

@app.route("/api/mobile/pendentes", methods=["GET"])
def get_mobile_pendentes():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        mysql_cursor.execute("""
            SELECT 
                nronff, 
                serie, 
                clifor, 
                codigo, 
                cod_barras, 
                cod_fornecedor, 
                CAST(quanti AS SIGNED) AS quanti, 
                CAST(quanti AS SIGNED) AS quantidade_restante, 
                localiza AS local_correto, 
                descr1 AS descricao_item 
            FROM guarda_itens 
            WHERE guardado = FALSE OR guardado IS NULL
        """)

        itens = mysql_cursor.fetchall()
        return jsonify(itens), 200

    except Exception as e:
        logger.error(f"Erro ao buscar pendentes mobile: {e}", exc_info=True)
        return jsonify({"erro": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/mobile/verificar_item", methods=["POST"])
def post_mobile_verificar_item():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result

        data = request.json or {}
        codigo = data.get("codigo", "").strip()

        if not codigo:
            return jsonify({"erro": "Código é obrigatório"}), 400

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        # Busca pelo codigo ou codigo de barras na lista de guarda
        mysql_cursor.execute("""
            SELECT descr1 AS descricao, cod_fornecedor, localiza AS local_correto 
            FROM guarda_itens 
            WHERE codigo = %s OR cod_barras = %s 
            LIMIT 1
        """, (codigo, codigo))

        item = mysql_cursor.fetchone()

        if item:
            return jsonify({
                "descricao": item.get("descricao"),
                "cod_fornecedor": item.get("cod_fornecedor"),
                "local_correto": item.get("local_correto"),
                "erro": None
            }), 200
        else:
            return jsonify({
                "descricao": None,
                "cod_fornecedor": None,
                "local_correto": None,
                "erro": "Item não encontrado"
            }), 200

    except Exception as e:
        logger.error(f"Erro ao verificar item mobile: {e}", exc_info=True)
        return jsonify({"erro": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/mobile/guardar_item", methods=["POST"])
def post_mobile_guardar_item():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result
        
        funcionario_nome = auth_result.get("nome") or auth_result.get("codigo")

        data = request.json or {}
        nronff = data.get("nronff")
        serie = data.get("serie")
        clifor = data.get("clifor")
        codigo = data.get("codigo")
        local_informado = data.get("local_informado", "").strip().upper()
        quantidade_atual = int(data.get("quantidade_atual", 1))

        if not all([nronff, serie, clifor, codigo, local_informado]):
            return jsonify({"erro": "Campos obrigatórios ausentes"}), 400

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor(dictionary=True)

        # Buscar item
        mysql_cursor.execute("""
            SELECT localiza, quanti, cod_fornecedor 
            FROM guarda_itens 
            WHERE nronff = %s AND serie = %s AND clifor = %s AND codigo = %s 
            LIMIT 1
        """, (nronff, serie, clifor, codigo))

        item = mysql_cursor.fetchone()

        if not item:
            return jsonify({
                "status": "ERRO",
                "success": False,
                "erro": "Item não encontrado na lista de guarda"
            }), 200

        local_correto = (item.get("localiza") or "").strip().upper()

        if local_informado != local_correto:
            # Local incorreto
            return jsonify({
                "status": "ERRO",
                "success": False,
                "local_correto": local_correto,
                "local_informado": local_informado,
                "quantidade_restante": int(item.get("quanti") or 0),
                "cod_fornecedor": item.get("cod_fornecedor"),
                "erro": f"Local incorreto! Correto: {local_correto}"
            }), 200

        # Local correto -> decrementa e atualiza
        quanti_atual = int(item.get("quanti") or 0)
        nova_quanti = max(0, quanti_atual - quantidade_atual)
        guardado = (nova_quanti <= 0)

        data_guarda = get_brasil_time()

        mysql_cursor.execute("""
            UPDATE guarda_itens 
            SET quanti = %s, 
                guardado = %s, 
                status = %s,
                usuario_guarda = %s, 
                data_guarda = %s,
                data_hora_guarda_brasil = %s,
                hora_guarda = %s
            WHERE nronff = %s AND serie = %s AND clifor = %s AND codigo = %s
        """, (
            nova_quanti, 
            guardado, 
            "GUARDADO" if guardado else "GUARDADO_PARCIAL",
            funcionario_nome, 
            data_guarda, 
            data_guarda,
            data_guarda.strftime("%H:%M:%S"),
            nronff, serie, clifor, codigo
        ))

        # Também registrar na tabela guarda_avulsa_log para fins de rastreabilidade
        mysql_cursor.execute("""
            INSERT INTO guarda_avulsa_log
            (codigo_barras, descricao, quantidade, local_informado, local_sistema,
             conferido, funcionario, observacoes, data_guarda)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            codigo, f"Guarda NF {nronff} Ser {serie}", float(quantidade_atual), 
            local_informado, local_correto, True, funcionario_nome, 
            "Via aplicativo móvel (HubMobile)", data_guarda
        ))

        mysql_conn.commit()

        return jsonify({
            "status": "OK",
            "success": True,
            "quantidade_restante": nova_quanti,
            "local_correto": local_correto,
            "local_informado": local_informado,
            "cod_fornecedor": item.get("cod_fornecedor"),
            "erro": None
        }), 200

    except Exception as e:
        logger.error(f"Erro ao guardar item mobile: {e}", exc_info=True)
        return jsonify({"erro": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()


@app.route("/api/mobile/confirmar_local", methods=["POST"])
def post_mobile_confirmar_local():
    try:
        auth_result = verificar_autenticacao()
        if isinstance(auth_result, tuple):
            return auth_result

        data = request.json or {}
        codigo = data.get("codigo")
        local = data.get("local", "").strip().upper()

        if not codigo or not local:
            return jsonify({"erro": "Código e local são obrigatórios"}), 400

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor()

        # Atualiza a localização correta do produto no banco guarda_itens
        mysql_cursor.execute("""
            UPDATE guarda_itens 
            SET localiza = %s 
            WHERE codigo = %s OR cod_barras = %s
        """, (local, codigo, codigo))

        mysql_conn.commit()

        if mysql_cursor.rowcount > 0:
            return jsonify({
                "status": "OK",
                "success": True,
                "erro": None
            }), 200
        else:
            return jsonify({
                "status": "ERRO",
                "success": False,
                "erro": "Item não encontrado para atualização de local"
            }), 200

    except Exception as e:
        logger.error(f"Erro ao confirmar local mobile: {e}", exc_info=True)
        return jsonify({"erro": str(e)}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()



@app.route("/api/mobile/log_operador", methods=["POST"])
def post_mobile_log_operador():
    try:
        data = request.json or {}
        timestamp = data.get("timestamp")
        operator_codigo = data.get("operatorCodigo")
        operator_nome = data.get("operatorNome")
        reason = data.get("reason", "")

        if not operator_codigo:
            return jsonify({"erro": "operatorCodigo é obrigatório", "success": False}), 400

        mysql_conn = get_mysql_connection()
        mysql_cursor = mysql_conn.cursor()

        mysql_cursor.execute("""
            INSERT INTO operador_status_logs (timestamp, operator_codigo, operator_nome, reason)
            VALUES (%s, %s, %s, %s)
        """, (timestamp, operator_codigo.upper(), operator_nome, reason))

        mysql_conn.commit()

        return jsonify({
            "status": "OK",
            "success": True,
            "erro": None
        }), 200

    except Exception as e:
        logger.error(f"Erro ao salvar log do operador: {e}", exc_info=True)
        return jsonify({"erro": str(e), "success": False}), 500
    finally:
        if 'mysql_cursor' in locals():
            mysql_cursor.close()
        if 'mysql_conn' in locals():
            mysql_conn.close()




@app.route('/api/mobile/separacao/iniciar', methods=['POST'])
def iniciar_separacao():
    try:
        data = request.get_json() or {}
        nronff = data.get('nronff')
        serie = data.get('serie')
        separador_codigo = data.get('separador_codigo')
        separador_nome = data.get('separador_nome')
        if not nronff or not serie:
            return jsonify({"error": "nronff e serie sao obrigatorios", "success": False}), 400
        
        connection = get_mysql_connection()
        cursor = connection.cursor()

        # Verifica se ja esta sendo separada por outro separador
        cursor.execute("""
            SELECT status_separacao_conferencia, separador_codigo, separador_nome 
            FROM controle_separacao 
            WHERE pedido = %s AND serie = %s
        """, (nronff, serie))
        row = cursor.fetchone()
        if row:
            status = row[0]
            existing_codigo = row[1]
            existing_nome = row[2]
            if status == 2 and existing_codigo and existing_codigo != separador_codigo:
                return jsonify({
                    "success": False,
                    "error": f"Esta condicional já está sendo separada por {existing_nome or 'outro separador'}."
                }), 400
        
        query = """
            INSERT INTO controle_separacao (pedido, serie, status_separacao_conferencia, separador_codigo, separador_nome)
            VALUES (%s, %s, 2, %s, %s)
            ON DUPLICATE KEY UPDATE 
                status_separacao_conferencia = 2,
                separador_codigo = VALUES(separador_codigo),
                separador_nome = VALUES(separador_nome)
        """
        cursor.execute(query, (nronff, serie, separador_codigo, separador_nome))
        
        # Log de histórico
        query_history = """
            INSERT INTO historico_separacao (pedido, serie, separador_codigo, separador_nome, acao)
            VALUES (%s, %s, %s, %s, 'INICIADO')
        """
        cursor.execute(query_history, (nronff, serie, separador_codigo or 'DESCONHECIDO', separador_nome or 'DESCONHECIDO'))
        
        connection.commit()
        return jsonify({"success": True, "message": "Separacao iniciada"}), 200
    except Exception as e:
        logger.error(f"Erro ao iniciar separacao: {e}", exc_info=True)
        return jsonify({"error": str(e), "success": False}), 500
    finally:
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'connection' in locals() and connection:
            connection.close()


@app.route('/api/mobile/separacao/finalizar', methods=['POST'])
def finalizar_separacao():
    try:
        data = request.get_json() or {}
        nronff = data.get('nronff')
        serie = data.get('serie')
        separador_codigo = data.get('separador_codigo')
        separador_nome = data.get('separador_nome')
        if not nronff or not serie:
            return jsonify({"error": "nronff e serie sao obrigatorios", "success": False}), 400
        
        connection = get_mysql_connection()
        cursor = connection.cursor()
        query = """
            INSERT INTO controle_separacao (pedido, serie, status_separacao_conferencia, separador_codigo, separador_nome)
            VALUES (%s, %s, 5, %s, %s)
            ON DUPLICATE KEY UPDATE 
                status_separacao_conferencia = 5,
                separador_codigo = VALUES(separador_codigo),
                separador_nome = VALUES(separador_nome)
        """
        cursor.execute(query, (nronff, serie, separador_codigo, separador_nome))
        
        # Log de histórico
        query_history = """
            INSERT INTO historico_separacao (pedido, serie, separador_codigo, separador_nome, acao)
            VALUES (%s, %s, %s, %s, 'FINALIZADO')
        """
        cursor.execute(query_history, (nronff, serie, separador_codigo or 'DESCONHECIDO', separador_nome or 'DESCONHECIDO'))
        
        connection.commit()
        return jsonify({"success": True, "message": "Separacao finalizada"}), 200
    except Exception as e:
        logger.error(f"Erro ao finalizar separacao: {e}", exc_info=True)
        return jsonify({"error": str(e), "success": False}), 500
    finally:
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'connection' in locals() and connection:
            connection.close()


@app.route('/api/mobile/separacao/tentativa_errada', methods=['POST'])
def registrar_tentativa_errada():
    try:
        data = request.get_json() or {}
        nronff = data.get('nronff')
        serie = data.get('serie')
        separador_codigo = data.get('separador_codigo')
        separador_nome = data.get('separador_nome')
        codigo_barras = data.get('barcode')
        erro = data.get('erro')
        
        if not nronff or not serie or not separador_codigo or not codigo_barras or not erro:
            return jsonify({"error": "Campos obrigatorios faltando", "success": False}), 400
            
        connection = get_mysql_connection()
        cursor = connection.cursor()
        query = """
            INSERT INTO separacao_tentativas_erradas (pedido, serie, separador_codigo, separador_nome, codigo_barras, erro)
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        cursor.execute(query, (nronff, serie, separador_codigo, separador_nome, codigo_barras, erro))
        connection.commit()
        return jsonify({"success": True, "message": "Tentativa errada registrada"}), 200
    except Exception as e:
        logger.error(f"Erro ao registrar tentativa errada: {e}", exc_info=True)
        return jsonify({"error": str(e), "success": False}), 500
    finally:
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'connection' in locals() and connection:
            connection.close()




@app.route('/api/mobile/separacao/item_nao_encontrado', methods=['POST'])
def registrar_item_nao_encontrado():
    try:
        data = request.get_json() or {}
        nronff = data.get('nronff')
        serie = data.get('serie')
        separador_codigo = data.get('separador_codigo')
        separador_nome = data.get('separador_nome')
        codigo_item = data.get('codigo_item')
        descricao_item = data.get('descricao_item')
        quantidade_solicitada = data.get('quantidade_solicitada')
        quantidade_atendida = data.get('quantidade_atendida')
        motivo = data.get('motivo')

        if not all([nronff, serie, separador_codigo, codigo_item, motivo]):
            return jsonify({"error": "Campos obrigatorios faltando", "success": False}), 400

        connection = get_mysql_connection()
        cursor = connection.cursor()
        query = """
            INSERT INTO separacao_itens_nao_encontrados (
                pedido, serie, separador_codigo, separador_nome, 
                codigo_item, descricao_item, quantidade_solicitada, quantidade_atendida, motivo
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        cursor.execute(query, (
            nronff, serie, separador_codigo, separador_nome, 
            codigo_item, descricao_item, quantidade_solicitada, quantidade_atendida, motivo
        ))
        connection.commit()
        return jsonify({"success": True, "message": "Log de item nao encontrado registrado"}), 200
    except Exception as e:
        logger.error(f"Erro ao registrar item nao encontrado: {e}", exc_info=True)
        return jsonify({"error": str(e), "success": False}), 500
    finally:
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'connection' in locals() and connection:
            connection.close()


# INTEGRAÇÃO COM SIGEL CHAT
configurar_chat(
    get_mysql_connection,
    logger,
    verificar_autenticacao
)

app.register_blueprint(chat_bp)

# INTEGRAÇÃO COM SIGEL KANBAN
configurar_kanban(
    get_mysql_connection=get_mysql_connection,
    logger=logger,
    verificar_autenticacao=verificar_autenticacao,
    criar_notificacao_func=criar_notificacao,
)

app.register_blueprint(kanban_bp)

# INTEGRAÇÃO COM WISELOG
configurar_wiselog(
    get_mysql_connection=get_mysql_connection,
    logger=logger,
    verificar_autenticacao=verificar_autenticacao,
)

app.register_blueprint(wiselog_bp)

# INTEGRAÇÃO COM SIGEL CHAMADOS
configurar_chamados(
    get_mysql_connection=get_mysql_connection,
    logger=logger,
    verificar_autenticacao=verificar_autenticacao,
    criar_notificacao_func=criar_notificacao,
)

app.register_blueprint(chamados_bp)

# INTEGRAÇÃO COM SIGEL CERTIFICADOS
configurar_certificados(
    get_mysql_connection=get_mysql_connection,
    logger=logger,
    verificar_autenticacao=verificar_autenticacao,
    criar_notificacao_func=criar_notificacao,
)

app.register_blueprint(certificados_bp)

# INTEGRAÇÃO COM SIGEL ECOMMERCE
configurar_ecommerce_full(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
    )

app.register_blueprint(ecommerce_full_bp)

# ======================================
# INICIALIZAÇÃO
# ======================================
if __name__ == '__main__':
    init_pools()

    create_tables_if_not_exists()
    create_chat_tables_if_not_exists()
    create_kanban_tables_if_not_exists()
    create_wiselog_tables_if_not_exists()
    create_chamados_tables_if_not_exists()
    create_certificados_tables_if_not_exists()
    create_ecommerce_full_tables_if_not_exists()

    ensure_xml_processed_table()
    start_xml_scanner() 
    

    print("=" * 60)
    print(" Servidor Flask da Guarda de Mercadorias - VERSÃO 3.0")
    print("=" * 60)
    print(f" URL: http://0.0.0.0:8077")
    print(f" Health Check: http://0.0.0.0:8077/health")
    print(f" Sistema multi-usuário ativo")
    print(f" Sistema de importação/guarda completo")
    print(f" Cache Redis {'ATIVO' if CACHE_ENABLED else 'INATIVO'}")
    print(f" Pools de conexão ativos")
    print(f" Horário Brasil: {format_brasil_datetime()}")
    print("=" * 60)

    app.run(host="0.0.0.0", port=8077, debug=False)