
"""
SIGEL Certificados
==================

Gerenciamento de certificados digitais A1 das empresas do SIGEL.

Integração:
    from sigel_certificados import (
        certificados_bp,
        configurar_certificados,
        create_certificados_tables_if_not_exists,
    )

    configurar_certificados(
        get_mysql_connection=get_mysql_connection,
        logger=logger,
        verificar_autenticacao=verificar_autenticacao,
        criar_notificacao_func=criar_notificacao,
    )

    app.register_blueprint(certificados_bp)

Inicialização:
    create_certificados_tables_if_not_exists()

SEGURANÇA:
    - Arquivos PFX/P12 processados em memória.
    - Senhas nunca armazenadas.
    - Chaves privadas nunca armazenadas.
    - Nenhum conteúdo do certificado registrado em logs.
    - Permissão consultada diretamente no banco.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re

from datetime import date, datetime, timedelta
from io import BytesIO

from flask import Blueprint, jsonify, request

from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography import x509
from cryptography.hazmat.primitives import hashes


# DEPENDÊNCIAS INJETADAS
_get_mysql_connection = None
_logger = None
_verificar_autenticacao = None
_criar_notificacao_func = None


def configurar_certificados(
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


# CONFIGURAÇÕES

certificados_bp = Blueprint(
    "certificados_bp",
    __name__,
    url_prefix="/api/certificados",
)

TAMANHO_MAXIMO_UPLOAD = 450 * 1024

MARCOS_VENCIMENTO = (30, 15, 7, 3, 1)

EMPRESAS_INICIAIS = (
    (
        "CANI & OLIVEIRA LTDA",
        "48.356.475/0001-41",
    ),
    (
        "CANI AUTO PEÇAS LTDA",
        "18.396.402/0001-12",
    ),
    (
        "CANIPARTS LTDA",
        "48.376.780/0001-03",
    ),
    (
        "DANG - COMERCIAL IMPORTADORA E EXPORTADORA LTDA",
        "09.482.237/0001-20",
    ),
    (
        "DISTRIBUIDORA DE AUTO PEÇAS NOVA GERAÇÃO LTDA",
        "03.978.085/0001-75",
    ),
    (
        "DISTRIBUIDORA DE AUTO PEÇAS NOVA GERAÇÃO LTDA - FILIAL 0002",
        "03.978.085/0002-56",
    ),
    (
        "DISTRIBUIDORA DE AUTO PEÇAS NOVA GERAÇÃO LTDA - FILIAL 0003",
        "03.978.085/0003-37",
    ),
    (
        "M. OLIVEIRA PARTICIPAÇÕES LTDA",
        "42.958.953/0001-07",
    ),
    (
        "UNIKHA AUTOMOTIVA LTDA",
        "43.623.531/0001-43",
    ),
)


# HELPERS GERAIS
def _log(level, message, *args):
    try:
        logger = _logger or logging.getLogger(
            "sigel_certificados"
        )

        method = getattr(logger, level, None)

        if callable(method):
            method(message, *args)

    except Exception:
        pass


def _obter_conexao():
    if _get_mysql_connection is None:
        raise RuntimeError(
            "SIGEL Certificados não foi configurado."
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


def _normalizar_documento(valor):
    """Normaliza CPF (11) ou CNPJ (14), mantendo somente dígitos."""
    if valor is None:
        return None

    numeros = re.sub(r"\D", "", str(valor))

    if len(numeros) not in (11, 14):
        return None

    return numeros


def _normalizar_cnpj(valor):
    documento = _normalizar_documento(valor)
    return documento if documento and len(documento) == 14 else None


def _validar_cpf(valor):
    cpf = re.sub(r"\D", "", str(valor or ""))

    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False

    soma = sum(int(cpf[i]) * (10 - i) for i in range(9))
    digito1 = (soma * 10) % 11
    if digito1 == 10:
        digito1 = 0

    soma = sum(int(cpf[i]) * (11 - i) for i in range(10))
    digito2 = (soma * 10) % 11
    if digito2 == 10:
        digito2 = 0

    return cpf[-2:] == f"{digito1}{digito2}"


def _validar_cnpj(valor):
    cnpj = re.sub(r"\D", "", str(valor or ""))

    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False

    def calcular_digito(base, pesos):
        soma = sum(int(numero) * peso for numero, peso in zip(base, pesos))
        resto = soma % 11
        return "0" if resto < 2 else str(11 - resto)

    primeiro = calcular_digito(
        cnpj[:12],
        (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2),
    )
    segundo = calcular_digito(
        cnpj[:12] + primeiro,
        (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2),
    )

    return cnpj[-2:] == primeiro + segundo


def _tipo_documento(valor):
    documento = _normalizar_documento(valor)
    if not documento:
        return None
    return "CPF" if len(documento) == 11 else "CNPJ"


def _formatar_documento(valor):
    documento = _normalizar_documento(valor)
    if not documento:
        return valor

    if len(documento) == 11:
        return (
            f"{documento[:3]}."
            f"{documento[3:6]}."
            f"{documento[6:9]}-"
            f"{documento[9:]}"
        )

    return (
        f"{documento[:2]}."
        f"{documento[2:5]}."
        f"{documento[5:8]}/"
        f"{documento[8:12]}-"
        f"{documento[12:]}"
    )


def _formatar_cnpj(valor):
    cnpj = _normalizar_cnpj(valor)
    return _formatar_documento(cnpj) if cnpj else valor


# AUTENTICAÇÃO E PERMISSÕES
def _autenticar():
    if _verificar_autenticacao is None:
        return None

    try:
        resultado = _verificar_autenticacao()

        if isinstance(resultado, tuple):
            resultado = (
                resultado[0]
                if resultado
                else None
            )

        return (
            resultado
            if isinstance(resultado, dict)
            else None
        )

    except Exception:
        _log(
            "warning",
            "Falha na autenticação do SIGEL Certificados.",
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


def _obter_usuario_autorizado(cursor):
    """
    Autentica e consulta a permissão diretamente no banco.

    Não utiliza permissões armazenadas no localStorage.
    """

    info = _autenticar()

    if not info:
        return None, _erro(
            "Usuário não autenticado.",
            401,
        )

    codigo = _obter_codigo(info)

    if not codigo:
        return None, _erro(
            "Não foi possível identificar o funcionário.",
            401,
        )

    cursor.execute(
        """
        SELECT
            id,
            codigo,
            nome,
            ativo,
            pode_acessar_alertas
        FROM funcionarios_guarda
        WHERE CAST(codigo AS CHAR) = %s
        LIMIT 1
        """,
        (codigo,),
    )

    usuario = cursor.fetchone()

    if not usuario:
        return None, _erro(
            "Funcionário não encontrado.",
            403,
        )

    if int(usuario.get("ativo") or 0) != 1:
        return None, _erro(
            "Funcionário inativo.",
            403,
        )

    if int(
        usuario.get("pode_acessar_alertas") or 0
    ) != 1:
        return None, _erro(
            "Você não possui permissão para acessar os certificados.",
            403,
        )

    return usuario, None


# HISTÓRICO
def _registrar_historico(
    cursor,
    acao,
    resultado,
    detalhes,
    empresa_id=None,
    certificado_id=None,
    funcionario_id=None,
):
    """
    Registra uma operação sem armazenar:
    - Senha do PFX/P12.
    - Arquivo do certificado.
    - Chave privada.
    """

    detalhes_json = json.dumps(
        detalhes or {},
        ensure_ascii=False,
        default=str,
    )

    cursor.execute(
        """
        INSERT INTO sigel_certificados_historico (
            empresa_id,
            certificado_id,
            funcionario_id,
            acao,
            resultado,
            detalhes
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            empresa_id,
            certificado_id,
            funcionario_id,
            acao,
            resultado,
            detalhes_json,
        ),
    )


# BANCO DE DADOS
def create_certificados_tables_if_not_exists():
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor()

        # ----------------------------------------------------
        # EMPRESAS
        # ----------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_certificados_empresas (
                id INT AUTO_INCREMENT PRIMARY KEY,

                razao_social VARCHAR(180) NOT NULL,
                cnpj CHAR(14) NOT NULL,

                ativo TINYINT(1) NOT NULL DEFAULT 1,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                atualizado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP,

                UNIQUE KEY uq_cert_empresa_cnpj (cnpj)
            ) ENGINE=InnoDB
            DEFAULT CHARSET=utf8mb4
            COLLATE=utf8mb4_unicode_ci
            """
        )

        # ----------------------------------------------------
        # CERTIFICADOS
        # ----------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_certificados (
                id INT AUTO_INCREMENT PRIMARY KEY,

                empresa_id INT NOT NULL,

                titular VARCHAR(255) NOT NULL,
                cnpj_certificado VARCHAR(14) NOT NULL,
                tipo_documento VARCHAR(4) NOT NULL DEFAULT 'CNPJ',

                emissor VARCHAR(255) NULL,
                numero_serie VARCHAR(150) NOT NULL,

                fingerprint_sha256 CHAR(64) NOT NULL,

                tipo VARCHAR(10) NOT NULL DEFAULT 'A1',

                valido_de DATETIME NOT NULL,
                valido_ate DATETIME NOT NULL,

                status ENUM(
                    'ATUAL',
                    'ANTERIOR'
                ) NOT NULL DEFAULT 'ATUAL',

                cadastrado_por INT NOT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uq_cert_fingerprint (
                    fingerprint_sha256
                ),

                INDEX idx_cert_empresa (
                    empresa_id
                ),

                INDEX idx_cert_validade (
                    valido_ate
                ),

                INDEX idx_cert_status (
                    status
                ),

                CONSTRAINT fk_cert_empresa
                    FOREIGN KEY (empresa_id)
                    REFERENCES sigel_certificados_empresas(id)
                    ON DELETE RESTRICT,

                CONSTRAINT fk_cert_funcionario
                    FOREIGN KEY (cadastrado_por)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE RESTRICT
            ) ENGINE=InnoDB
            DEFAULT CHARSET=utf8mb4
            COLLATE=utf8mb4_unicode_ci
            """
        )

        # ----------------------------------------------------
        # MIGRAÇÃO DE DOCUMENTO DO TITULAR (CPF OU CNPJ)
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COLUMN_NAME
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = 'sigel_certificados'
              AND COLUMN_NAME = 'tipo_documento'
            LIMIT 1
            """
        )

        if not cursor.fetchone():
            cursor.execute(
                """
                ALTER TABLE sigel_certificados
                ADD COLUMN tipo_documento VARCHAR(4)
                    NOT NULL DEFAULT 'CNPJ'
                    AFTER cnpj_certificado
                """
            )

        cursor.execute(
            """
            SELECT DATA_TYPE, CHARACTER_MAXIMUM_LENGTH
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = 'sigel_certificados'
              AND COLUMN_NAME = 'cnpj_certificado'
            LIMIT 1
            """
        )
        definicao_documento = cursor.fetchone()

        if definicao_documento:
            tipo_coluna = str(definicao_documento[0]).lower()
            tamanho_coluna = int(definicao_documento[1] or 0)

            if tipo_coluna != "varchar" or tamanho_coluna != 14:
                cursor.execute(
                    """
                    ALTER TABLE sigel_certificados
                    MODIFY COLUMN cnpj_certificado VARCHAR(14) NOT NULL
                    """
                )

        # ----------------------------------------------------
        # HISTÓRICO
        # ----------------------------------------------------

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sigel_certificados_historico (
                id INT AUTO_INCREMENT PRIMARY KEY,

                empresa_id INT NULL,
                certificado_id INT NULL,
                funcionario_id INT NULL,

                acao VARCHAR(60) NOT NULL,

                resultado ENUM(
                    'SUCESSO',
                    'ERRO',
                    'INFO'
                ) NOT NULL DEFAULT 'INFO',

                detalhes TEXT NULL,

                criado_em DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_cert_hist_empresa (
                    empresa_id
                ),

                INDEX idx_cert_hist_certificado (
                    certificado_id
                ),

                INDEX idx_cert_hist_funcionario (
                    funcionario_id
                ),

                INDEX idx_cert_hist_data (
                    criado_em
                ),

                CONSTRAINT fk_cert_hist_empresa
                    FOREIGN KEY (empresa_id)
                    REFERENCES sigel_certificados_empresas(id)
                    ON DELETE SET NULL,

                CONSTRAINT fk_cert_hist_certificado
                    FOREIGN KEY (certificado_id)
                    REFERENCES sigel_certificados(id)
                    ON DELETE SET NULL,

                CONSTRAINT fk_cert_hist_funcionario
                    FOREIGN KEY (funcionario_id)
                    REFERENCES funcionarios_guarda(id)
                    ON DELETE SET NULL
            ) ENGINE=InnoDB
            DEFAULT CHARSET=utf8mb4
            COLLATE=utf8mb4_unicode_ci
            """
        )

        # ----------------------------------------------------
        # CADASTRO INICIAL DAS NOVE EMPRESAS
        # ----------------------------------------------------

        for razao_social, cnpj_formatado in EMPRESAS_INICIAIS:
            cnpj = _normalizar_cnpj(cnpj_formatado)

            cursor.execute(
                """
                INSERT INTO sigel_certificados_empresas (
                    razao_social,
                    cnpj
                )
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE
                    razao_social = VALUES(razao_social)
                """,
                (
                    razao_social,
                    cnpj,
                ),
            )

        conexao.commit()

        _log(
            "info",
            "Tabelas do SIGEL Certificados verificadas/criadas.",
        )

    except Exception:
        _rollback(conexao)

        _log(
            "exception",
            "Erro ao inicializar SIGEL Certificados.",
        )

        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# VALIDAÇÃO DO CERTIFICADO A1

def _extrair_documento_certificado(certificado, cnpj_esperado=None):
    """
    Identifica o documento do TITULAR do certificado.

    A identificação não considera CNPJs/CPFs encontrados indiscriminadamente
    em OUs ou dados da cadeia emissora. O tipo é obtido pelas indicações
    RFB e-CPF/e-CNPJ e o número pelo CN do titular (formato Nome:Documento).
    """
    from cryptography.x509.oid import NameOID

    atributos_ou = certificado.subject.get_attributes_for_oid(
        NameOID.ORGANIZATIONAL_UNIT_NAME
    )
    unidades = [str(item.value).strip().upper() for item in atributos_ou]

    marcadores_cpf = ("E-CPF", "ECPF")
    marcadores_cnpj = ("E-CNPJ", "ECNPJ")

    indica_cpf = any(
        any(marcador in unidade for marcador in marcadores_cpf)
        for unidade in unidades
    )
    indica_cnpj = any(
        any(marcador in unidade for marcador in marcadores_cnpj)
        for unidade in unidades
    )

    if indica_cpf and indica_cnpj:
        raise ValueError(
            "O certificado contém indicações conflitantes de e-CPF e e-CNPJ."
        )

    nomes_comuns = certificado.subject.get_attributes_for_oid(
        NameOID.COMMON_NAME
    )
    if not nomes_comuns:
        return None

    # No padrão ICP-Brasil, o CN do titular normalmente termina com :CPF
    # ou :CNPJ. Não varremos os demais atributos para evitar capturar dados
    # da Autoridade de Registro/Certificadora.
    texto_cn = str(nomes_comuns[0].value).strip()
    encontrados = re.findall(r"(?<!\d)(\d{11}|\d{14})(?!\d)", texto_cn)

    if not encontrados:
        # Aceita CN composto apenas pelo documento, caso de alguns emissores.
        somente_digitos = re.sub(r"\D", "", texto_cn)
        if len(somente_digitos) in (11, 14):
            encontrados = [somente_digitos]

    if not encontrados:
        return None

    documento = encontrados[-1]
    tipo_detectado = _tipo_documento(documento)

    if indica_cpf and tipo_detectado != "CPF":
        raise ValueError(
            "O certificado está identificado como e-CPF, mas o documento "
            "do titular não é um CPF válido."
        )

    if indica_cnpj and tipo_detectado != "CNPJ":
        raise ValueError(
            "O certificado está identificado como e-CNPJ, mas o documento "
            "do titular não é um CNPJ válido."
        )

    # Se o emissor não publicou o marcador nas OUs, o comprimento do
    # documento no CN determina o tipo. A validação matemática é obrigatória.
    if tipo_detectado == "CPF":
        if not _validar_cpf(documento):
            raise ValueError("O CPF identificado no certificado é inválido.")
    elif tipo_detectado == "CNPJ":
        if not _validar_cnpj(documento):
            raise ValueError("O CNPJ identificado no certificado é inválido.")

    return {
        "documento": documento,
        "tipo_documento": tipo_detectado,
    }


def _extrair_nome_certificado(certificado):
    from cryptography.x509.oid import NameOID

    nomes = certificado.subject.get_attributes_for_oid(
        NameOID.COMMON_NAME
    )

    if nomes:
        return str(nomes[0].value)[:255]

    return certificado.subject.rfc4514_string()[:255]


def _extrair_emissor(certificado):
    from cryptography.x509.oid import NameOID

    nomes = certificado.issuer.get_attributes_for_oid(
        NameOID.COMMON_NAME
    )

    if nomes:
        return str(nomes[0].value)[:255]

    return certificado.issuer.rfc4514_string()[:255]


def _data_certificado(valor):
    """
    Normaliza datas do cryptography para datetime sem timezone,
    compatível com MySQL DATETIME.

    Os horários originais dos certificados X.509 são UTC.
    """

    if valor.tzinfo is not None:
        valor = valor.replace(tzinfo=None)

    return valor


def _validar_pfx(arquivo_bytes, senha, cnpj_esperado=None):
    """
    Carrega o PKCS#12 exclusivamente em memória.

    Não retorna nem persiste a chave privada.
    """

    if not arquivo_bytes:
        raise ValueError("Arquivo de certificado vazio.")

    if not senha:
        raise ValueError("Informe a senha do certificado.")

    try:
        chave_privada, certificado, cadeia = (
            pkcs12.load_key_and_certificates(
                arquivo_bytes,
                senha.encode("utf-8"),
            )
        )

    except Exception:
        raise ValueError(
            "Não foi possível abrir o certificado. "
            "Verifique o arquivo e a senha."
        )

    if certificado is None:
        raise ValueError(
            "O arquivo não contém um certificado válido."
        )

    if chave_privada is None:
        raise ValueError(
            "O arquivo não contém a chave privada."
        )

    # Confirma que a chave privada corresponde ao certificado.
    try:
        chave_publica_privada = (
            chave_privada.public_key().public_numbers()
        )

        chave_publica_certificado = (
            certificado.public_key().public_numbers()
        )

        if (
            chave_publica_privada
            != chave_publica_certificado
        ):
            raise ValueError(
                "A chave privada não corresponde ao certificado."
            )

    except ValueError:
        raise

    except Exception:
        raise ValueError(
            "Não foi possível validar a correspondência da chave privada."
        )

    agora = datetime.utcnow()

    valido_de = _data_certificado(
        certificado.not_valid_before
    )

    valido_ate = _data_certificado(
        certificado.not_valid_after
    )

    if agora < valido_de:
        raise ValueError(
            "O certificado ainda não entrou em seu período de validade."
        )

    if agora > valido_ate:
        raise ValueError(
            "O certificado está vencido."
        )

    documento_certificado = _extrair_documento_certificado(
        certificado,
        cnpj_esperado=cnpj_esperado,
    )

    if not documento_certificado:
        raise ValueError(
            "Não foi possível identificar CPF ou CNPJ no certificado."
        )

    documento = documento_certificado["documento"]
    tipo_documento = documento_certificado["tipo_documento"]

    fingerprint = certificado.fingerprint(
        hashes.SHA256()
    ).hex()

    return {
        "titular": _extrair_nome_certificado(certificado),
        "cnpj": documento,
        "tipo_documento": tipo_documento,
        "emissor": _extrair_emissor(certificado),
        "numero_serie": format(
            certificado.serial_number,
            "x",
        ),
        "fingerprint_sha256": fingerprint,
        "valido_de": valido_de,
        "valido_ate": valido_ate,
        "tipo": "A1",
    }


# EMPRESAS
@certificados_bp.get("/empresas")
def listar_empresas():
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        cursor.execute(
            """
            SELECT
                e.id,
                e.razao_social,
                e.cnpj,
                e.ativo,

                c.id AS certificado_atual_id,
                c.titular AS certificado_titular,
                c.emissor AS certificado_emissor,
                c.valido_de,
                c.valido_ate,
                c.status AS certificado_status

            FROM sigel_certificados_empresas e

            LEFT JOIN sigel_certificados c
                ON c.empresa_id = e.id
                AND c.status = 'ATUAL'

            WHERE e.ativo = 1

            ORDER BY e.razao_social ASC
            """
        )

        empresas = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        for empresa in empresas:
            empresa["cnpj"] = _formatar_cnpj(
                empresa["cnpj"]
            )

        return _sucesso({
            "empresas": empresas,
        })

    except Exception:
        _log(
            "exception",
            "Erro ao listar empresas dos certificados.",
        )

        return _erro(
            "Erro interno ao listar empresas.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# LISTAGEM DE CERTIFICADOS
@certificados_bp.get("/")
def listar_certificados():
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        empresa_id = request.args.get("empresa_id")
        status = request.args.get("status")

        sql = """
            SELECT
                c.id,
                c.empresa_id,

                e.razao_social,
                e.cnpj AS cnpj_empresa,

                c.titular,
                c.cnpj_certificado,
                c.tipo_documento,
                c.emissor,
                c.numero_serie,
                c.fingerprint_sha256,
                c.tipo,

                c.valido_de,
                c.valido_ate,
                c.status,

                c.cadastrado_por,
                f.nome AS cadastrado_por_nome,

                c.criado_em,

                DATEDIFF(
                    DATE(c.valido_ate),
                    CURDATE()
                ) AS dias_restantes

            FROM sigel_certificados c

            INNER JOIN sigel_certificados_empresas e
                ON e.id = c.empresa_id

            LEFT JOIN funcionarios_guarda f
                ON f.id = c.cadastrado_por

            WHERE 1 = 1
        """

        valores = []

        if empresa_id:
            try:
                empresa_id = int(empresa_id)
            except (TypeError, ValueError):
                return _erro("Empresa inválida.")

            sql += " AND c.empresa_id = %s"
            valores.append(empresa_id)

        if status:
            status = status.strip().upper()

            if status not in ("ATUAL", "ANTERIOR"):
                return _erro("Status inválido.")

            sql += " AND c.status = %s"
            valores.append(status)

        sql += """
            ORDER BY
                c.status = 'ATUAL' DESC,
                c.valido_ate DESC
        """

        cursor.execute(sql, tuple(valores))

        certificados = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        for certificado in certificados:
            certificado["cnpj_empresa"] = _formatar_cnpj(
                certificado["cnpj_empresa"]
            )

            certificado["cnpj_certificado"] = _formatar_documento(
                certificado["cnpj_certificado"]
            )

        return _sucesso({
            "certificados": certificados,
        })

    except Exception:
        _log(
            "exception",
            "Erro ao listar certificados.",
        )

        return _erro(
            "Erro interno ao listar certificados.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# UPLOAD E CADASTRO DE CERTIFICADO
@certificados_bp.post("/upload")
def enviar_certificado():
    conexao = None
    cursor = None

    empresa_id = None
    usuario = None

    # Verificação antes de acessar request.files.
    # Mantém o corpo abaixo do limite de spool em disco
    # padrão do Werkzeug (500 KB).
    if (
        request.content_length is not None
        and request.content_length > TAMANHO_MAXIMO_UPLOAD
    ):
        return _erro(
            "O arquivo excede o limite de 450 KB.",
            413,
        )

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        empresa_id = request.form.get("empresa_id")

        try:
            empresa_id = int(empresa_id)
        except (TypeError, ValueError):
            return _erro("Selecione uma empresa válida.")

        senha = request.form.get("senha")

        arquivo = request.files.get("arquivo")

        if not arquivo:
            return _erro(
                "Selecione um arquivo PFX ou P12."
            )

        nome_arquivo = (
            arquivo.filename or ""
        ).strip().lower()

        if not nome_arquivo.endswith((".pfx", ".p12")):
            return _erro(
                "Formato inválido. Envie um arquivo PFX ou P12."
            )

        cursor.execute(
            """
            SELECT id, razao_social, cnpj
            FROM sigel_certificados_empresas
            WHERE id = %s
              AND ativo = 1
            LIMIT 1
            """,
            (empresa_id,),
        )

        empresa = cursor.fetchone()

        if not empresa:
            return _erro(
                "Empresa não encontrada ou inativa.",
                404,
            )

        # O arquivo é lido em memória.
        arquivo_bytes = arquivo.read(
            TAMANHO_MAXIMO_UPLOAD + 1
        )

        if len(arquivo_bytes) > TAMANHO_MAXIMO_UPLOAD:
            return _erro(
                "O arquivo excede o limite de 450 KB.",
                413,
            )

        try:
            dados_certificado = _validar_pfx(
                arquivo_bytes,
                senha,
                cnpj_esperado=empresa["cnpj"],
            )

        except ValueError as exc:
            _registrar_historico(
                cursor=cursor,
                acao="VALIDACAO_CERTIFICADO",
                resultado="ERRO",
                detalhes={
                    "motivo": str(exc),
                    "empresa": empresa["razao_social"],
                },
                empresa_id=empresa_id,
                funcionario_id=usuario["id"],
            )

            conexao.commit()

            return _erro(str(exc), 422)

        finally:
            # Remove referências aos bytes e à senha.
            arquivo_bytes = None
            senha = None

        cnpj_empresa = _normalizar_cnpj(
            empresa["cnpj"]
        )

        if (
            dados_certificado["tipo_documento"] == "CNPJ"
            and dados_certificado["cnpj"] != cnpj_empresa
        ):
            _registrar_historico(
                cursor=cursor,
                acao="VALIDACAO_CERTIFICADO",
                resultado="ERRO",
                detalhes={
                    "motivo": "CNPJ divergente.",
                    "cnpj_empresa": cnpj_empresa,
                    "documento_certificado": dados_certificado["cnpj"],
                    "tipo_documento": dados_certificado["tipo_documento"],
                },
                empresa_id=empresa_id,
                funcionario_id=usuario["id"],
            )

            conexao.commit()

            return _erro(
                "O e-CNPJ do certificado não corresponde ao CNPJ da empresa selecionada.",
                422,
            )

        # Impede cadastrar o mesmo certificado duas vezes.
        cursor.execute(
            """
            SELECT id
            FROM sigel_certificados
            WHERE fingerprint_sha256 = %s
            LIMIT 1
            """,
            (
                dados_certificado["fingerprint_sha256"],
            ),
        )

        existente = cursor.fetchone()

        if existente:
            _registrar_historico(
                cursor=cursor,
                acao="VALIDACAO_CERTIFICADO",
                resultado="ERRO",
                detalhes={
                    "motivo": "Certificado já cadastrado.",
                    "certificado_existente_id": existente["id"],
                },
                empresa_id=empresa_id,
                funcionario_id=usuario["id"],
            )

            conexao.commit()

            return _erro(
                "Este certificado já está cadastrado no SIGEL.",
                409,
            )

        # A renovação mantém o registro anterior.
        cursor.execute(
            """
            UPDATE sigel_certificados
            SET status = 'ANTERIOR'
            WHERE empresa_id = %s
              AND status = 'ATUAL'
            """,
            (empresa_id,),
        )

        cursor.execute(
            """
            INSERT INTO sigel_certificados (
                empresa_id,
                titular,
                cnpj_certificado,
                tipo_documento,
                emissor,
                numero_serie,
                fingerprint_sha256,
                tipo,
                valido_de,
                valido_ate,
                status,
                cadastrado_por
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, 'ATUAL', %s
            )
            """,
            (
                empresa_id,
                dados_certificado["titular"],
                dados_certificado["cnpj"],
                dados_certificado["tipo_documento"],
                dados_certificado["emissor"],
                dados_certificado["numero_serie"],
                dados_certificado["fingerprint_sha256"],
                dados_certificado["tipo"],
                dados_certificado["valido_de"],
                dados_certificado["valido_ate"],
                usuario["id"],
            ),
        )

        certificado_id = cursor.lastrowid

        _registrar_historico(
            cursor=cursor,
            acao="RENOVACAO_CERTIFICADO",
            resultado="SUCESSO",
            detalhes={
                "titular": dados_certificado["titular"],
                "documento": dados_certificado["cnpj"],
                "tipo_documento": dados_certificado["tipo_documento"],
                "emissor": dados_certificado["emissor"],
                "numero_serie": dados_certificado["numero_serie"],
                "valido_de": dados_certificado["valido_de"].isoformat(),
                "valido_ate": dados_certificado["valido_ate"].isoformat(),
                "tipo": "A1",
            },
            empresa_id=empresa_id,
            certificado_id=certificado_id,
            funcionario_id=usuario["id"],
        )

        conexao.commit()

        _log(
            "info",
            "Certificado #%s cadastrado para empresa #%s.",
            certificado_id,
            empresa_id,
        )

        return _sucesso({
            "mensagem": "Certificado validado e cadastrado com sucesso.",
            "certificado_id": certificado_id,
            "certificado": {
                "titular": dados_certificado["titular"],
                "documento": _formatar_documento(
                    dados_certificado["cnpj"]
                ),
                "tipo_documento": dados_certificado["tipo_documento"],
                "emissor": dados_certificado["emissor"],
                "numero_serie": dados_certificado["numero_serie"],
                "valido_de": dados_certificado["valido_de"].isoformat(),
                "valido_ate": dados_certificado["valido_ate"].isoformat(),
                "tipo": "A1",
            },
        }, 201)

    except Exception:
        _rollback(conexao)

        _log(
            "exception",
            "Erro ao cadastrar certificado digital.",
        )

        return _erro(
            "Erro interno ao processar o certificado.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# HISTÓRICO
@certificados_bp.get("/historico")
def listar_historico():
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        empresa_id = request.args.get("empresa_id")
        certificado_id = request.args.get("certificado_id")

        sql = """
            SELECT
                h.id,
                h.empresa_id,
                e.razao_social,

                h.certificado_id,
                h.funcionario_id,
                f.nome AS funcionario_nome,

                h.acao,
                h.resultado,
                h.detalhes,
                h.criado_em

            FROM sigel_certificados_historico h

            LEFT JOIN sigel_certificados_empresas e
                ON e.id = h.empresa_id

            LEFT JOIN funcionarios_guarda f
                ON f.id = h.funcionario_id

            WHERE 1 = 1
        """

        valores = []

        if empresa_id:
            try:
                empresa_id = int(empresa_id)
            except (TypeError, ValueError):
                return _erro("Empresa inválida.")

            sql += " AND h.empresa_id = %s"
            valores.append(empresa_id)

        if certificado_id:
            try:
                certificado_id = int(certificado_id)
            except (TypeError, ValueError):
                return _erro("Certificado inválido.")

            sql += " AND h.certificado_id = %s"
            valores.append(certificado_id)

        sql += """
            ORDER BY h.criado_em DESC
            LIMIT 500
        """

        cursor.execute(sql, tuple(valores))

        historico = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        for item in historico:
            if item.get("detalhes"):
                try:
                    item["detalhes"] = json.loads(
                        item["detalhes"]
                    )
                except (TypeError, ValueError):
                    pass

        return _sucesso({
            "historico": historico,
        })

    except Exception:
        _log(
            "exception",
            "Erro ao consultar histórico dos certificados.",
        )

        return _erro(
            "Erro interno ao consultar histórico.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


@certificados_bp.get("/<int:certificado_id>/historico")
def historico_certificado(certificado_id):
    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        cursor.execute(
            """
            SELECT
                h.id,
                h.empresa_id,
                h.certificado_id,
                h.funcionario_id,
                f.nome AS funcionario_nome,
                h.acao,
                h.resultado,
                h.detalhes,
                h.criado_em

            FROM sigel_certificados_historico h

            LEFT JOIN funcionarios_guarda f
                ON f.id = h.funcionario_id

            WHERE h.certificado_id = %s

            ORDER BY h.criado_em DESC
            LIMIT 200
            """,
            (certificado_id,),
        )

        historico = _linhas_lista(
            cursor,
            cursor.fetchall(),
        )

        for item in historico:
            if item.get("detalhes"):
                try:
                    item["detalhes"] = json.loads(
                        item["detalhes"]
                    )
                except (TypeError, ValueError):
                    pass

        return _sucesso({
            "historico": historico,
        })

    except Exception:
        _log(
            "exception",
            "Erro ao consultar histórico do certificado #%s.",
            certificado_id,
        )

        return _erro(
            "Erro interno ao consultar histórico.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# NOTIFICAÇÕES DE VENCIMENTO
def processar_alertas_vencimento():
    """
    Processa os alertas de vencimento.

    Deve ser executada diariamente por um agendador externo.

    Destinatários:
        Todos os funcionários ativos com
        pode_acessar_alertas = 1.

    Duplicidade:
        Controlada pela combinação:
        usuario_id + tipo + titulo.

    Não utiliza tabela adicional.
    """

    if _criar_notificacao_func is None:
        raise RuntimeError(
            "Função de notificações não configurada."
        )

    conexao = None
    cursor = None

    enviados = 0

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                c.id,
                c.empresa_id,
                c.valido_ate,
                e.razao_social,

                DATEDIFF(
                    DATE(c.valido_ate),
                    CURDATE()
                ) AS dias_restantes

            FROM sigel_certificados c

            INNER JOIN sigel_certificados_empresas e
                ON e.id = c.empresa_id

            WHERE c.status = 'ATUAL'
              AND e.ativo = 1
              AND DATEDIFF(
                    DATE(c.valido_ate),
                    CURDATE()
                  ) IN (30, 15, 7, 3, 1)
            """
        )

        certificados = cursor.fetchall() or []

        cursor.execute(
            """
            SELECT id
            FROM funcionarios_guarda
            WHERE ativo = 1
              AND pode_acessar_alertas = 1
            """
        )

        funcionarios = cursor.fetchall() or []

        for certificado in certificados:
            dias = int(certificado["dias_restantes"])

            if dias not in MARCOS_VENCIMENTO:
                continue

            tipo = f"CERT_VENC_{dias}D"

            titulo = (
                f"Certificado #{certificado['id']} "
                f"vence em {dias} dias"
            )

            mensagem = (
                f"O certificado da empresa "
                f"{certificado['razao_social']} "
                f"vence em {dias} dias. "
                f"Data de vencimento: "
                f"{certificado['valido_ate'].strftime('%d/%m/%Y')}. "
                f"Acesse o SIGEL Certificados para verificar."
            )

            enviados_certificado = 0            

            for funcionario in funcionarios:
                funcionario_id = funcionario["id"]

                # Verifica se este funcionário já recebeu
                # este marco para este certificado.
                cursor.execute(
                    """
                    SELECT id
                    FROM notificacoes
                    WHERE usuario_id = %s
                      AND tipo = %s
                      AND titulo = %s
                    LIMIT 1
                    """,
                    (
                        funcionario_id,
                        tipo,
                        titulo,
                    ),
                )

                if cursor.fetchone():
                    continue

                _criar_notificacao_func(
                    cursor=cursor,
                    usuario_id=funcionario_id,
                    tipo=tipo,
                    titulo=titulo,
                    mensagem=mensagem,
                    nfe_id=None,
                )

                enviados += 1

                enviados_certificado += 1

            if enviados_certificado > 0:
                _registrar_historico(
                    cursor=cursor,
                    acao=tipo,
                    resultado="INFO",
                    detalhes={
                        "certificado_id": certificado["id"],
                        "empresa": certificado["razao_social"],
                        "dias_restantes": dias,
                        "destinatarios": enviados_certificado,
                    },
                    empresa_id=certificado["empresa_id"],
                    certificado_id=certificado["id"],
                )

        conexao.commit()

        _log(
            "info",
            "Processamento de alertas concluído. Notificações geradas: %s",
            enviados,
        )

        return {
            "sucesso": True,
            "notificacoes_enviadas": enviados,
            "certificados_verificados": len(certificados),
            "funcionarios_destinatarios": len(funcionarios),
        }

    except Exception:
        _rollback(conexao)

        _log(
            "exception",
            "Erro ao processar alertas de vencimento.",
        )

        raise

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)


# ROTA ADMINISTRATIVA PARA TESTE DO PROCESSAMENTO
@certificados_bp.post("/alertas/processar")
def executar_processamento_alertas():
    """
    Permite testar manualmente a rotina.

    A rotina de produção deverá ser executada pelo agendador.
    """

    conexao = None
    cursor = None

    try:
        conexao = _obter_conexao()
        cursor = conexao.cursor(dictionary=True)

        usuario, erro = _obter_usuario_autorizado(cursor)

        if erro:
            return erro

        fechar_cursor(cursor)
        cursor = None

        _fechar_conexao(conexao)
        conexao = None

        resultado = processar_alertas_vencimento()

        return _sucesso(resultado)

    except Exception:
        _log(
            "exception",
            "Erro na execução manual dos alertas.",
        )

        return _erro(
            "Erro ao processar os alertas.",
            500,
        )

    finally:
        _fechar_cursor(cursor)
        _fechar_conexao(conexao)
