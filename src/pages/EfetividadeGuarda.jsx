// src/pages/EfetividadeGuarda.jsx

import { useState, useEffect, useMemo, useRef } from "react";
import { useNavigate } from "react-router-dom";

import {
    Container,
    Typography,
    Card,
    CardContent,
    TextField,
    Button,
    Box,
    CircularProgress,
    Tab,
    Tabs,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableRow,
    Tooltip,
    Chip,
    Grid,
    Paper,
    Divider,
    Alert,
    Accordion,
    AccordionSummary,
    AccordionDetails,
    FormControl,
    InputLabel,
    Select,
    MenuItem,
    LinearProgress,
} from "@mui/material";

import SearchIcon from "@mui/icons-material/Search";
import Inventory2Icon from "@mui/icons-material/Inventory2";
import WarehouseIcon from "@mui/icons-material/Warehouse";
import PersonIcon from "@mui/icons-material/Person";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import CalendarMonthIcon from "@mui/icons-material/CalendarMonth";
import LocationOnIcon from "@mui/icons-material/LocationOn";
import ErrorOutlineIcon from "@mui/icons-material/ErrorOutline";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import SpeedIcon from "@mui/icons-material/Speed";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import AccessTimeIcon from "@mui/icons-material/AccessTime";
import RestartAltIcon from "@mui/icons-material/RestartAlt";
import AnalyticsIcon from "@mui/icons-material/Analytics";
import InventoryIcon from "@mui/icons-material/Inventory";
import InsightsIcon from "@mui/icons-material/Insights";
import CloseIcon from "@mui/icons-material/Close";

import MenuUsuario from "../components/MenuUsuario";
import LoginFuncionario from "../components/LoginFuncionario";
import NotificacoesMenu from "../components/Notificacoes";

import "../style/App.css";

// =====================================================
// COMPONENTES EXTERNOS
// =====================================================

const CORES_INDICADORES = {
    primary: "#1976d2",
    success: "#2e7d32",
    warning: "#ed6c02",
    error: "#d32f2f",
    info: "#0288d1",
    secondary: "#757575",
};

/**
 * Card de indicador com dimensões consistentes.
 */
function CardIndicador({
    titulo,
    valor,
    descricao,
    icon,
    cor = "primary",
    percentual,
}) {
    const corIndicador = CORES_INDICADORES[cor] || CORES_INDICADORES.primary;

    return (
        <Card
            sx={{
                height: "100%",
                minHeight: 158,
                display: "flex",
                borderRadius: 2,
                bgcolor: "background.alerta",
                border: "1px solid rgba(0,0,0,0.05)",
                transition: "transform 0.2s, box-shadow 0.2s",
                "&:hover": {
                    transform: "translateY(-2px)",
                    boxShadow: 3,
                },
            }}
        >
            <CardContent
                sx={{
                    width: "100%",
                    display: "flex",
                    flexDirection: "column",
                    p: 2,
                    "&:last-child": {
                        pb: 2,
                    },
                }}
            >
                <Box
                    sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 1.5,
                        minWidth: 0,
                    }}
                >
                    <Box
                        sx={{
                            width: 44,
                            height: 44,
                            minWidth: 44,
                            borderRadius: 2,
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            bgcolor: `${corIndicador}15`,
                            color: corIndicador,
                        }}
                    >
                        {icon}
                    </Box>

                    <Box sx={{ minWidth: 0, flex: 1 }}>
                        <Typography
                            variant="h5"
                            fontWeight="bold"
                            sx={{
                                lineHeight: 1.2,
                                wordBreak: "break-word",
                            }}
                        >
                            {valor}
                        </Typography>

                        <Typography variant="body2" color="text.secondary">
                            {titulo}
                        </Typography>
                    </Box>
                </Box>

                <Box sx={{ flexGrow: 1 }} />

                {descricao && (
                    <Typography
                        variant="caption"
                        color="text.secondary"
                        sx={{
                            display: "block",
                            mt: 1.5,
                            minHeight: 32,
                        }}
                    >
                        {descricao}
                    </Typography>
                )}

                {percentual !== undefined && (
                    <Box sx={{ mt: 1 }}>
                        <LinearProgress
                            variant="determinate"
                            value={Math.min(
                                100,
                                Math.max(0, Number(percentual) || 0)
                            )}
                            color={cor}
                            sx={{
                                height: 6,
                                borderRadius: 10,
                            }}
                        />
                    </Box>
                )}
            </CardContent>
        </Card>
    );
}

/**
 * Barra de distribuição.
 */
function BarraIndicador({
    label,
    quantidade,
    maximo,
    cor = "primary",
    secundario,
}) {
    const percentual =
        maximo > 0
            ? Math.max(0, Math.min(100, (quantidade / maximo) * 100))
            : 0;

    return (
        <Box sx={{ mb: 2 }}>
            <Box
                sx={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 1,
                    mb: 0.5,
                }}
            >
                <Typography variant="body2" fontWeight={600}>
                    {label}
                </Typography>

                <Typography
                    variant="body2"
                    fontWeight="bold"
                    sx={{ whiteSpace: "nowrap" }}
                >
                    {Number(quantidade || 0).toLocaleString("pt-BR")}
                </Typography>
            </Box>

            <LinearProgress
                variant="determinate"
                value={percentual}
                color={cor}
                sx={{
                    height: 8,
                    borderRadius: 10,
                }}
            />

            {secundario && (
                <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ mt: 0.3, display: "block" }}
                >
                    {secundario}
                </Typography>
            )}
        </Box>
    );
}

/**
 * Cabeçalho de seção.
 */
function TituloSecao({ titulo, subtitulo, icon }) {
    return (
        <Box
            sx={{
                p: 2,
                display: "flex",
                alignItems: "center",
                gap: 1.5,
                minWidth: 0,
            }}
        >
            {icon}

            <Box sx={{ minWidth: 0 }}>
                <Typography variant="h6" fontWeight="bold">
                    {titulo}
                </Typography>

                {subtitulo && (
                    <Typography variant="body2" color="text.secondary">
                        {subtitulo}
                    </Typography>
                )}
            </Box>
        </Box>
    );
}

function AccordionSobDemanda({
    titulo,
    subtitulo,
    icon,
    children,
    sx = {},
}) {
    const [expandido, setExpandido] = useState(false);

    return (
        <Accordion
            expanded={expandido}
            onChange={(_, novoEstado) => setExpandido(novoEstado)}
            disableGutters
            elevation={0}
            sx={{
                mb: 3,
                borderRadius: "2vh !important",
                overflow: "hidden",
                bgcolor: "background.alerta",
                border: "1px solid rgba(0,0,0,0.08)",
                "&:before": {
                    display: "none",
                },
                ...sx,
                zoom: 0.9
            }}
        >
            <AccordionSummary
                expandIcon={<ExpandMoreIcon />}
                sx={{
                    minHeight: 72,
                    "& .MuiAccordionSummary-content": {
                        my: 1.5,
                    },
                }}
            >
                <TituloSecao
                    titulo={titulo}
                    subtitulo={subtitulo}
                    icon={icon}
                />
            </AccordionSummary>

            {expandido && (
                <AccordionDetails sx={{ p: 0 }}>
                    {children}
                </AccordionDetails>
            )}
        </Accordion>
    );
}

// =====================================================
// PÁGINA
// =====================================================

function EfetividadeGuarda() {
    const navigate = useNavigate();

    const API = "http://192.168.1.185:8077";

    const funcionarioRef = useRef(null);
    const dataInicioRef = useRef(null);
    const dataFimRef = useRef(null);

    // =================================================
    // LOGIN
    // =================================================

    const [userInfo, setUserInfo] = useState(() => {
        const user = localStorage.getItem("user_info");

        try {
            return user ? JSON.parse(user) : null;
        } catch {
            return null;
        }
    });

    const [token, setToken] = useState(
        () => localStorage.getItem("nfe_token") || ""
    );

    const logout = () => {
        setToken("");
        setUserInfo(null);

        localStorage.removeItem("nfe_token");
        localStorage.removeItem("user_info");
    };

    // =================================================
    // DATAS
    // =================================================

    const formatarDataInput = (date) => {
        const ano = date.getFullYear();
        const mes = String(date.getMonth() + 1).padStart(2, "0");
        const dia = String(date.getDate()).padStart(2, "0");

        return `${ano}-${mes}-${dia}`;
    };

    const hoje = new Date();
    const dataFimPadrao = formatarDataInput(hoje);

    const dataInicioObj = new Date();
    dataInicioObj.setDate(dataInicioObj.getDate() - 30);

    const dataInicioPadrao = formatarDataInput(dataInicioObj);

    const [dataInicio, setDataInicio] = useState(dataInicioPadrao);
    const [dataFim, setDataFim] = useState(dataFimPadrao);

    // =================================================
    // FUNCIONÁRIOS
    // =================================================

    const [funcionarios, setFuncionarios] = useState([]);
    const [mapaFuncionarios, setMapaFuncionarios] = useState({});
    const [funcionarioSelecionado, setFuncionarioSelecionado] = useState("");

    const carregarFuncionarios = async () => {
        try {
            const response = await fetch(`${API}/api/funcionarios/listar`);

            if (!response.ok) {
                throw new Error("Erro ao carregar funcionários");
            }

            const data = await response.json();
            const lista = Array.isArray(data) ? data : [];

            setFuncionarios(lista);

            const mapa = {};

            lista.forEach((func) => {
                mapa[func.codigo] = func.nome;
            });

            setMapaFuncionarios(mapa);
        } catch (err) {
            console.error("Erro ao carregar funcionários:", err);
        }
    };

    useEffect(() => {
        carregarFuncionarios();
    }, []);

    // =================================================
    // DADOS DA ANÁLISE
    // =================================================

    const [loading, setLoading] = useState(false);
    const [pesquisou, setPesquisou] = useState(false);
    const [erroApi, setErroApi] = useState("");
    const [dados, setDados] = useState(null);

    const [guardas, setGuardas] = useState([]);
    const [erros, setErros] = useState([]);
    const [evolucaoDiaria, setEvolucaoDiaria] = useState([]);
    const [errosPorTipo, setErrosPorTipo] = useState([]);
    const [produtosProblematicos, setProdutosProblematicos] = useState([]);
    const [locaisProblematicos, setLocaisProblematicos] = useState([]);
    const [abaPontosCriticos, setAbaPontosCriticos] = useState(0);

    // =================================================
    // HELPERS
    // =================================================

    /**
     * Formata datas sem deslocar horários de DATETIME
     * que não possuem timezone.
     */
    const formatarData = (data) => {
        if (!data) return "-";

        const valor = String(data).trim();

        // Formato DATE: YYYY-MM-DD
        if (/^\d{4}-\d{2}-\d{2}$/.test(valor)) {
            const [ano, mes, dia] = valor.split("-");
            return `${dia}/${mes}/${ano}`;
        }

        // Formato SQL DATETIME: YYYY-MM-DD HH:mm:ss
        // Mantém o horário original, sem conversão de fuso.
        const matchSQL = valor.match(
            /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/
        );

        if (matchSQL) {
            const [, ano, mes, dia, hora, minuto, segundo = "00"] = matchSQL;

            return `${dia}/${mes}/${ano} ${hora}:${minuto}:${segundo}`;
        }

        // Outros formatos
        const dataObj = new Date(valor);

        if (isNaN(dataObj.getTime())) {
            return valor;
        }

        return dataObj.toLocaleString("pt-BR", {
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
        });
    };

    const formatarDataCurta = (data) => {
        if (!data) return "-";

        const valor = String(data).substring(0, 10);
        const partes = valor.split("-");

        if (partes.length !== 3) return valor;

        return `${partes[2]}/${partes[1]}/${partes[0]}`;
    };

    const formatarNumero = (valor, casas = 0) => {
        const numero = Number(valor || 0);

        if (!Number.isFinite(numero)) return "0";

        return numero.toLocaleString("pt-BR", {
            minimumFractionDigits: casas,
            maximumFractionDigits: casas,
        });
    };

    /**
     * Converte minutos em um formato legível.
     * Exemplo: 153,1 -> 2h 33min.
     */
    const formatarTempo = (valor) => {
        const numero = Number(valor);

        if (!Number.isFinite(numero) || numero <= 0) {
            return "0min";
        }

        const minutosTotais = Math.round(numero);

        const horas = Math.floor(minutosTotais / 60);
        const minutos = minutosTotais % 60;

        if (horas > 0 && minutos > 0) {
            return `${horas}h ${minutos}min`;
        }

        if (horas > 0) {
            return `${horas}h`;
        }

        return `${minutos}min`;
    };

    const formatarPercentual = (valor) => {
        if (valor === null || valor === undefined || valor === "") {
            return "0%";
        }

        const numero = Number(valor);

        if (!Number.isFinite(numero)) {
            return "0%";
        }

        return `${formatarNumero(numero, 2)}%`;
    };

    const getNomeFuncionario = (codigo) => {
        if (!codigo) return "-";
        return mapaFuncionarios[codigo] || codigo;
    };

    /**
     * Normaliza locais para comparação.
     * Não retorna "-" para evitar considerar
     * ausência de informação como valor válido.
     */
    const normalizarLocal = (local) => {
        if (local === null || local === undefined) return "";

        return String(local).trim().toUpperCase();
    };

    /**
     * Verifica se os dois locais estão disponíveis.
     */
    const guardaPossuiComparacao = (guarda) => {
        return Boolean(
            normalizarLocal(guarda?.local_informado) &&
            normalizarLocal(guarda?.local_sistema)
        );
    };

    /**
     * Retorna:
     * true  = correta
     * false = divergente
     * null  = não conferida / dados insuficientes
     */
    const guardaEstaCorreta = (guarda) => {
        if (!guardaPossuiComparacao(guarda)) {
            return null;
        }

        return (
            normalizarLocal(guarda.local_informado) ===
            normalizarLocal(guarda.local_sistema)
        );
    };

    /**
     * Reconhece diferentes formatos booleanos
     * retornados pela API.
     */
    const booleanoPositivo = (valor) => {
        return (
            valor === true ||
            valor === 1 ||
            valor === "1" ||
            valor === "true" ||
            valor === "TRUE"
        );
    };

    const getValor = (obj, chaves, padrao = 0) => {
        if (!obj) return padrao;

        for (const chave of chaves) {
            if (obj[chave] !== undefined && obj[chave] !== null) {
                return obj[chave];
            }
        }

        return padrao;
    };

    const getArray = (obj, chaves) => {
        if (!obj) return [];

        for (const chave of chaves) {
            if (Array.isArray(obj[chave])) {
                return obj[chave];
            }
        }

        return [];
    };

    const getTipoGuardaChip = (tipo) => {
        switch (tipo) {
            case "UNIDADE":
                return "primary";
            case "CAIXA":
                return "warning";
            default:
                return "default";
        }
    };

    const getChipStatusErro = (erro) => {
        if (booleanoPositivo(erro?.corrigido)) {
            return {
                label: "Corrigido",
                color: "success",
                icon: <CheckCircleIcon fontSize="small" />,
            };
        }

        return {
            label: "Não recuperado",
            color: "error",
            icon: <ErrorOutlineIcon fontSize="small" />,
        };
    };

    const getTipoErroLabel = (tipo) => {
        if (!tipo) return "ERRO";

        switch (tipo) {
            case "DIVERGENCIA_LOCAL":
                return "Divergência de local";
            case "BARCODE_NAO_ENCONTRADO":
                return "Código não encontrado";
            default:
                return String(tipo).replaceAll("_", " ");
        }
    };

    // =================================================
    // BUSCAR EFETIVIDADE
    // =================================================

    const buscarEfetividade = async () => {
        if (!funcionarioSelecionado) {
            setErroApi("Selecione um funcionário para realizar a análise.");
            return;
        }

        if (!dataInicio || !dataFim) {
            setErroApi("Informe o período da análise.");
            return;
        }

        if (dataInicio > dataFim) {
            setErroApi("A data inicial não pode ser maior que a data final.");
            return;
        }

        setLoading(true);
        setErroApi("");
        setPesquisou(true);

        try {
            const params = new URLSearchParams();

            params.append("funcionario", funcionarioSelecionado);
            params.append("data_inicio", dataInicio);
            params.append("data_fim", dataFim);

            const response = await fetch(
                `${API}/api/guarda/analise_funcionario?${params.toString()}`,
                {
                    headers: {
                        "X-Auth-Token": token,
                    },
                }
            );

            if (!response.ok) {
                const textoErro = await response.text();
                throw new Error(textoErro || `Erro HTTP ${response.status}`);
            }

            const data = await response.json();

            setDados(data);

            setGuardas(getArray(data, ["guardas", "logs", "registros"]));
            setErros(getArray(data, ["erros"]));
            setEvolucaoDiaria(getArray(data, ["evolucao_diaria", "evolucao"]));
            setErrosPorTipo(getArray(data, ["erros_por_tipo"]));
            setProdutosProblematicos(getArray(data, ["produtos_problematicos"]));
            setLocaisProblematicos(getArray(data, ["locais_problematicos"]));
        } catch (err) {
            console.error("Erro ao consultar efetividade:", err);

            setErroApi(
                err.message ||
                "Não foi possível consultar a efetividade do funcionário."
            );

            setDados(null);
            setGuardas([]);
            setErros([]);
            setEvolucaoDiaria([]);
            setErrosPorTipo([]);
            setProdutosProblematicos([]);
            setLocaisProblematicos([]);
        } finally {
            setLoading(false);
        }
    };

    const limparConsulta = () => {
        setFuncionarioSelecionado("");
        setDados(null);
        setGuardas([]);
        setErros([]);
        setEvolucaoDiaria([]);
        setErrosPorTipo([]);
        setProdutosProblematicos([]);
        setLocaisProblematicos([]);
        setPesquisou(false);
        setErroApi("");
    };

    // =================================================
    // TECLADO
    // =================================================

    const navegarCampos = (e, proximoRef, anteriorRef, acaoEnter) => {
        switch (e.key) {
            case "ArrowRight":
            case "ArrowDown":
                e.preventDefault();
                proximoRef?.current?.focus();
                break;

            case "ArrowLeft":
            case "ArrowUp":
                e.preventDefault();
                anteriorRef?.current?.focus();
                break;

            case "Enter":
                e.preventDefault();

                if (acaoEnter) {
                    acaoEnter();
                } else {
                    proximoRef?.current?.focus();
                }
                break;

            default:
                break;
        }
    };

    // =================================================
    // RESUMO
    // =================================================

    const resumo = dados?.resumo || {};

    /**
     * Classificação local das guardas.
     * Usada como fallback caso o resumo do backend
     * não forneça os totais de classificação.
     */
    const guardasClassificadas = useMemo(() => {
        return guardas.reduce(
            (acc, guarda) => {
                const status = guardaEstaCorreta(guarda);

                if (status === true) {
                    acc.corretas++;
                } else if (status === false) {
                    acc.divergentes++;
                } else {
                    acc.naoConferidas++;
                }

                return acc;
            },
            {
                corretas: 0,
                divergentes: 0,
                naoConferidas: 0,
            }
        );
    }, [guardas]);

    const totalGuardas = Math.max(
        0,
        Number(
            getValor(
                resumo,
                ["total_operacoes"],
                guardas.length
            )
        ) || 0
    );

    const totalQuantidade = Math.max(
        0,
        Number(
            getValor(
                resumo,
                [
                    "quantidade_total",
                    "total_quantidade",
                    "quantidade",
                    "total_unidades",
                ],
                0
            )
        ) || 0
    );

    const totalErros = Math.max(
        0,
        Number(
            getValor(
                resumo,
                ["total_erros", "erros", "quantidade_erros"],
                erros.length
            )
        ) || 0
    );

    const guardasCorretas = Math.max(
        0,
        Number(
            getValor(
                resumo,
                [
                    "guardas_corretas",
                    "acertos",
                    "total_acertos",
                    "guardas_validas",
                ],
                guardasClassificadas.corretas
            )
        ) || 0
    );

    const totalOperacoes = Number(
        getValor(resumo, ["total_operacoes"], 0)
    ) || 0;

    const taxaAcerto = totalOperacoes > 0
        ? Math.min(
            100,
            Math.max(
                0,
                ((totalOperacoes - totalErros) / totalOperacoes) * 100
            )
        )
        : 0;

    const tempoMedioCorrecao = Math.max(
        0,
        Number(
            getValor(
                resumo,
                [
                    "tempo_medio_correcao_minutos",
                    "tempo_medio_correcao",
                    "media_tempo_correcao",
                ],
                0
            )
        ) || 0
    );

    const errosCorrigidos = Math.max(
        0,
        Number(
            getValor(
                resumo,
                ["erros_corrigidos", "total_corrigidos", "recuperados"],
                erros.filter((e) => booleanoPositivo(e.corrigido)).length
            )
        ) || 0
    );

    const errosNaoCorrigidos = Math.max(
        0,
        Number(
            getValor(
                resumo,
                ["erros_nao_corrigidos", "nao_recuperados", "pendentes"],
                totalErros - errosCorrigidos
            )
        ) || 0
    );

    const taxaCorrecaoCalculada =
        totalErros > 0
            ? Math.min(
                100,
                Math.max(0, (errosCorrigidos / totalErros) * 100)
            )
            : 0;

    // =================================================
    // VALORES MÁXIMOS DAS BARRAS
    // =================================================

    const maiorDia = useMemo(() => {
        return Math.max(
            1,
            ...evolucaoDiaria.map((d) =>
                Number(
                    getValor(d, ["guardas", "total_guardas", "quantidade"], 0)
                ) || 0
            )
        );
    }, [evolucaoDiaria]);

    const maiorTipoErro = useMemo(() => {
        return Math.max(
            1,
            ...errosPorTipo.map((e) =>
                Number(getValor(e, ["quantidade", "total", "count"], 0)) || 0
            )
        );
    }, [errosPorTipo]);

    const maiorProduto = useMemo(() => {
        return Math.max(
            1,
            ...produtosProblematicos.map((p) =>
                Number(
                    getValor(
                        p,
                        ["erros", "quantidade_erros", "total_erros", "total"],
                        0
                    )
                ) || 0
            )
        );
    }, [produtosProblematicos]);

    const maiorLocal = useMemo(() => {
        return Math.max(
            1,
            ...locaisProblematicos.map((l) =>
                Number(
                    getValor(
                        l,
                        ["erros", "quantidade_erros", "total_erros", "total"],
                        0
                    )
                ) || 0
            )
        );
    }, [locaisProblematicos]);

    // =================================================
    // LOGIN
    // =================================================

    if (!token) {
        return (
            <LoginFuncionario
                onLogin={(data) => {
                    localStorage.setItem("nfe_token", data.token);

                    const user = {
                        id: data.id,
                        nome: data.nome,
                        codigo: data.codigo,
                        tipo: data.tipo,
                        pode_autorizar_conferencia:
                            data.pode_autorizar_conferencia,
                        pode_corrigir_nfe: data.pode_corrigir_nfe,
                        pode_finalizar_nfe: data.pode_finalizar_nfe,
                        pode_acessar_alertas: data.pode_acessar_alertas,
                        pode_acessar_cadastrar_funcionario:
                            data.pode_acessar_cadastrar_funcionario,
                        pode_acessar_painel_games:
                            data.pode_acessar_painel_games,
                        pode_acessar_painel_gerencial:
                            data.pode_acessar_painel_gerencial,
                        pode_acessar_reimprimir_senhas:
                            data.pode_acessar_reimprimir_senhas,
                        pode_acessar_tarefas: data.pode_acessar_tarefas,
                    };

                    localStorage.setItem("user_info", JSON.stringify(user));

                    setUserInfo(user);
                    setToken(data.token);
                }}
            />
        );
    }

    // =================================================
    // RENDER
    // =================================================

    return (
        <Container
            maxWidth="100%"
            sx={{
                mt: 4,
                pb: 4,
                bgcolor: "background.default"
            }}
        >
            {/* HEADER */}

            <Box
                sx={{
                    display: 'flex',
                    flexDirection: {
                        xs: 'column',
                        md: 'row'
                    },
                    justifyContent: 'space-between',
                    alignItems: {
                        xs: 'flex-start',
                        md: 'center'
                    },
                    gap: 2,
                    p: 2,
                    bgcolor: 'var(--azul)',
                    mb: 4,
                    borderRadius: '2vh',
                    zoom: '0.9'
                }}
            >
                <Box>
                    <Typography
                        variant="h5"
                        fontWeight={800}
                        sx={{
                            lineHeight: 1.1,
                            whiteSpace: "nowrap",
                            color: 'primary.branco'
                        }}
                    >
                        Efetividade de Guardas
                    </Typography>

                    <Typography
                        variant="caption"
                        sx={{
                            opacity: 0.75,
                            color: 'primary.branco'
                        }}
                    >
                        Análise individual de acertividade e correção de erros
                    </Typography>

                </Box>

                <Box>
                    <Box
                        sx={{
                            display: "flex",
                            flexDirection: "row",
                            justifyContent: {
                                xs: "flex-start",
                                md: "flex-end",
                            },
                        }}
                    >
                        <NotificacoesMenu
                            apiBase={API}
                            token={token}
                            userInfo={userInfo}
                        />

                        <MenuUsuario userInfo={userInfo} onLogout={logout} />
                    </Box>

                    <Box
                        sx={{
                            display: "flex",
                            justifyContent: {
                                xs: "flex-start",
                                md: "flex-end",
                            },
                            mr: 1,
                        }}
                    >
                        <Tooltip title="Retornar à consulta por item">
                            <Button
                                onClick={() => navigate("/consulta/guarda")}
                                sx={{
                                    color: "background.paper",
                                    display: "flex",
                                    gap: 0.5,
                                    fontSize: "0.75rem",
                                    minWidth: "auto",
                                    padding: "4px 8px",
                                    whiteSpace: "nowrap",
                                }}
                            >
                                Voltar
                                <ArrowBackIcon />
                            </Button>
                        </Tooltip>
                    </Box>
                </Box>
            </Box>

            {/* FILTROS */}

            <Paper
                elevation={0}
                sx={{
                    p: { xs: 2, md: 3 },
                    mb: 3,
                    borderRadius: 2,
                    bgcolor: "background.alerta",
                    border: "1px solid rgba(0,0,0,0.08)",
                    zoom: 0.9
                }}
            >
                <Grid container spacing={2} alignItems="center">
                    <Grid item xs={12} md={5}>
                        <FormControl fullWidth size="small" sx={{ minWidth: 200 }}>
                            <InputLabel>Funcionário</InputLabel>

                            <Select
                                inputRef={funcionarioRef}
                                value={funcionarioSelecionado}
                                label="Funcionário"
                                onChange={(e) =>
                                    setFuncionarioSelecionado(e.target.value)
                                }
                                onKeyDown={(e) =>
                                    navegarCampos(e, dataInicioRef, null)
                                }
                                MenuProps={{
                                    PaperProps: {
                                        sx: {
                                            bgcolor: "background.default",
                                            color: "text.primary",
                                            maxHeight: 400,

                                            overflowY: "auto",
                                            pb: 1,

                                            overflowX: "hidden",
                                            "&::-webkit-scrollbar": {
                                                width: "6px"
                                            },
                                            "&::-webkit-scrollbar-thumb": {
                                                bgcolor: "rgba(255,255,255,0.15)",
                                                borderRadius: "4px",
                                            },
                                            "&::-webkit-scrollbar-track": {
                                                bgcolor: "transparent",
                                            },
                                        },
                                    },
                                }}
                            >
                                <MenuItem value="">
                                    <em>Selecione um funcionário</em>
                                </MenuItem>

                                {funcionarios.map((func) => (
                                    <MenuItem
                                        key={func.codigo}
                                        value={String(func.codigo)}
                                    >
                                        {func.nome} ({func.codigo})
                                    </MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                    </Grid>

                    <Grid item xs={12} sm={6} md={2}>
                        <TextField
                            fullWidth
                            type="date"
                            size="small"
                            label="Data inicial"
                            InputLabelProps={{ shrink: true }}
                            inputRef={dataInicioRef}
                            value={dataInicio}
                            onChange={(e) => setDataInicio(e.target.value)}
                            onKeyDown={(e) =>
                                navegarCampos(e, dataFimRef, funcionarioRef)
                            }
                        />
                    </Grid>

                    <Grid item xs={12} sm={6} md={2}>
                        <TextField
                            fullWidth
                            type="date"
                            size="small"
                            label="Data final"
                            InputLabelProps={{ shrink: true }}
                            inputRef={dataFimRef}
                            value={dataFim}
                            onChange={(e) => setDataFim(e.target.value)}
                            onKeyDown={(e) =>
                                navegarCampos(
                                    e,
                                    null,
                                    dataInicioRef,
                                    buscarEfetividade
                                )
                            }
                        />
                    </Grid>

                    <Grid item xs={12} md={3}>
                        <Box
                            sx={{
                                display: "flex",
                                gap: 1,
                                width: "100%",
                            }}
                        >
                            <Button
                                fullWidth
                                variant="contained"
                                size="large"
                                startIcon={<SearchIcon />}
                                onClick={buscarEfetividade}
                                disabled={loading}
                                sx={{ height: 40 }}
                            >
                                Analisar
                            </Button>

                            <Tooltip title="Limpar análise">
                                <Button
                                    variant="outlined"
                                    onClick={limparConsulta}
                                    sx={{
                                        height: 40,
                                        minWidth: 40,
                                    }}
                                >
                                    <CloseIcon />
                                </Button>
                            </Tooltip>
                        </Box>
                    </Grid>
                </Grid>
            </Paper>

            {/* ERRO */}

            {erroApi && (
                <Alert
                    severity="error"
                    sx={{
                        mb: 3,
                        borderRadius: 2,
                    }}
                >
                    {erroApi}
                </Alert>
            )}

            {/* LOADING */}

            {loading && (
                <Box
                    sx={{
                        display: "flex",
                        flexDirection: "column",
                        alignItems: "center",
                        justifyContent: "center",
                        mt: 8,
                        mb: 8,
                        gap: 2,
                    }}
                >
                    <CircularProgress size={50} />

                    <Typography color="text.secondary">
                        Analisando histórico do funcionário...
                    </Typography>
                </Box>
            )}

            {/* ESTADO INICIAL */}

            {!loading && !pesquisou && (
                <Paper
                    elevation={0}
                    sx={{
                        py: 8,
                        px: 2,
                        textAlign: "center",
                        borderRadius: 2,
                        bgcolor: "background.alerta",
                    }}
                >
                    <AnalyticsIcon
                        sx={{
                            fontSize: 70,
                            opacity: 0.3,
                            mb: 2,
                        }}
                    />

                    <Typography variant="h5" fontWeight="bold">
                        Análise de Efetividade
                    </Typography>

                    <Typography color="text.secondary" sx={{ mt: 1 }}>
                        Selecione um funcionário e um período para visualizar sua
                        análise.
                    </Typography>
                </Paper>
            )}

            {/* SEM RESULTADOS */}

            {!loading &&
                pesquisou &&
                dados &&
                guardas.length === 0 &&
                erros.length === 0 && (
                    <Paper
                        elevation={0}
                        sx={{
                            py: 8,
                            textAlign: "center",
                            borderRadius: 2,
                            bgcolor: "background.alerta",
                            mb: 3,
                        }}
                    >
                        <WarehouseIcon
                            sx={{
                                fontSize: 60,
                                opacity: 0.3,
                                mb: 2,
                            }}
                        />

                        <Typography variant="h6">
                            Nenhum registro encontrado
                        </Typography>

                        <Typography variant="body2" color="text.secondary">
                            Não existem guardas ou erros para este funcionário no
                            período.
                        </Typography>
                    </Paper>
                )}

            {/* CONTEÚDO */}

            {!loading && dados && (
                <Box>
                    {/* IDENTIFICAÇÃO */}

                    <Paper
                        elevation={0}
                        sx={{
                            p: 2,
                            mb: 3,
                            borderRadius: 2,
                            bgcolor: "background.alerta",
                            border: "1px solid rgba(0,0,0,0.08)",
                            zoom: 0.9
                        }}
                    >
                        <Box
                            sx={{
                                display: "flex",
                                flexDirection: { xs: "column", md: "row" },
                                justifyContent: "space-between",
                                alignItems: {
                                    xs: "flex-start",
                                    md: "center",
                                },
                                gap: 2,
                            }}
                        >
                            <Box
                                sx={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: 2,
                                }}
                            >
                                <PersonIcon
                                    sx={{
                                        fontSize: 40,
                                        color: "primary.main",
                                    }}
                                />

                                <Box>
                                    <Typography variant="h5" fontWeight="bold">
                                        {getNomeFuncionario(
                                            funcionarioSelecionado
                                        )}
                                    </Typography>

                                    <Typography
                                        variant="body2"
                                        color="text.secondary"
                                    >
                                        {funcionarioSelecionado}
                                    </Typography>
                                </Box>
                            </Box>

                            <Box
                                sx={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: 1,
                                }}
                            >
                                <CalendarMonthIcon color="action" />

                                <Typography variant="body2">
                                    {formatarDataCurta(dataInicio)} até{" "}
                                    {formatarDataCurta(dataFim)}
                                </Typography>
                            </Box>
                        </Box>
                    </Paper>

                    {/* INDICADORES */}

                    <Grid
                        container
                        spacing={2}
                        sx={{
                            mb: 3,
                            alignItems: "stretch",
                        }}
                    >
                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Guardas"
                                valor={formatarNumero(totalGuardas)}
                                descricao={`${formatarNumero(totalGuardas)} guardas encontradas`}
                                icon={<Inventory2Icon />}
                                cor="primary"
                            />
                        </Grid>

                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Guardas corretas"
                                valor={formatarNumero(guardasCorretas)}
                                descricao="Registros sem divergência"
                                icon={<CheckCircleIcon />}
                                cor="success"
                            />
                        </Grid>

                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Erros de guarda"
                                valor={formatarNumero(totalErros)}
                                descricao={`${formatarNumero(errosNaoCorrigidos)} não recuperados`}
                                icon={<ErrorOutlineIcon />}
                                cor="error"
                            />
                        </Grid>

                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Erros recuperados"
                                valor={formatarNumero(errosCorrigidos)}
                                descricao={`${formatarPercentual(
                                    resumo.taxa_recuperacao ??
                                    taxaCorrecaoCalculada
                                )} de recuperação`}
                                icon={<RestartAltIcon />}
                                cor="warning"
                                percentual={
                                    resumo.taxa_recuperacao ??
                                    taxaCorrecaoCalculada
                                }
                            />
                        </Grid>

                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Tempo médio de correção"
                                valor={formatarTempo(tempoMedioCorrecao)}
                                descricao="Tempo entre erro e guarda correta"
                                icon={<SpeedIcon />}
                                cor="info"
                            />
                        </Grid>

                        <Grid item xs={12} sm={6} md={3} sx={{ display: "flex" }}>
                            <CardIndicador
                                titulo="Taxa de acerto"
                                valor={formatarPercentual(taxaAcerto)}
                                descricao="Indicador de qualidade das guardas"
                                icon={<TrendingUpIcon />}
                                cor="success"
                                percentual={taxaAcerto}
                            />
                        </Grid>
                    </Grid>

                    {/* EVOLUÇÃO DIÁRIA */}
                    <AccordionSobDemanda
                        titulo="Evolução diária"
                        subtitulo="Produção e erros por dia. Clique para carregar."
                        icon={<TrendingUpIcon color="primary" />}
                    >
                        {evolucaoDiaria.length === 0 ? (
                            <Box sx={{ p: 3, textAlign: "center" }}>
                                <Typography color="text.secondary">
                                    Não há dados de evolução diária para o período.
                                </Typography>
                            </Box>
                        ) : (
                            <Box sx={{ p: 2 }}>
                                <Box
                                    sx={{
                                        display: "flex",
                                        gap: 2,
                                        flexWrap: "wrap",
                                        mb: 2,
                                    }}
                                >
                                    <Chip
                                        icon={<WarehouseIcon />}
                                        label="Guardas"
                                        color="primary"
                                        variant="contained"
                                        sx={{ p: 2 }}
                                    />

                                    <Chip
                                        icon={<ErrorOutlineIcon />}
                                        label="Erros"
                                        color="error"
                                        variant="contained"
                                        sx={{ p: 2 }}
                                    />
                                </Box>


                                <Box
                                    sx={{
                                        width: "100%",
                                        overflowX: "auto",
                                        pb: 1,

                                        overflowY: "hidden",
                                        "&::-webkit-scrollbar": {
                                            height: "6px",
                                        },
                                        "&::-webkit-scrollbar-thumb": {
                                            bgcolor: "rgba(255,255,255,0.15)",
                                            borderRadius: "4px",
                                        },
                                        "&::-webkit-scrollbar-track": {
                                            bgcolor: "transparent",
                                        },
                                    }}
                                >
                                    {(() => {
                                        const larguraPonto = 70;
                                        const larguraGrafico = Math.max(
                                            600,
                                            evolucaoDiaria.length * larguraPonto
                                        );

                                        const alturaGrafico = 220;
                                        const margem = {
                                            top: 20,
                                            right: 20,
                                            bottom: 35,
                                            left: 35,
                                        };

                                        const areaLargura =
                                            larguraGrafico - margem.left - margem.right;

                                        const areaAltura =
                                            alturaGrafico - margem.top - margem.bottom;

                                        const dados = evolucaoDiaria.map((dia) => ({
                                            data: dia.data || dia.dia || dia.date,
                                            guardas: Number(
                                                getValor(
                                                    dia,
                                                    ["guardas", "total_guardas", "quantidade"],
                                                    0
                                                )
                                            ),
                                            erros: Number(
                                                getValor(
                                                    dia,
                                                    ["erros", "total_erros", "quantidade_erros"],
                                                    0
                                                )
                                            ),
                                        }));

                                        const maximo = Math.max(
                                            ...dados.map((dia =>
                                                Math.max(dia.guardas, dia.erros)
                                            )),
                                            1
                                        );

                                        const calcularX = (index) =>
                                            margem.left +
                                            (dados.length === 1
                                                ? areaLargura / 2
                                                : (index / (dados.length - 1)) * areaLargura);

                                        const calcularY = (valor) =>
                                            margem.top +
                                            areaAltura -
                                            (valor / maximo) * areaAltura;

                                        const pontosGuardas = dados
                                            .map((dia, index) =>
                                                `${calcularX(index)},${calcularY(dia.guardas)}`
                                            )
                                            .join(" ");

                                        const pontosErros = dados
                                            .map((dia, index) =>
                                                `${calcularX(index)},${calcularY(dia.erros)}`
                                            )
                                            .join(" ");

                                        return (
                                            <svg
                                                width={larguraGrafico}
                                                height={alturaGrafico}
                                                viewBox={`0 0 ${larguraGrafico} ${alturaGrafico}`}
                                                style={{
                                                    display: "block",
                                                    maxWidth: "none",
                                                }}
                                            >
                                                {/* Linhas horizontais de referência */}
                                                {[0, 0.25, 0.5, 0.75, 1].map((proporcao) => {
                                                    const valor = Math.round(maximo * proporcao);
                                                    const y = calcularY(valor);

                                                    return (
                                                        <g key={proporcao}>
                                                            <line
                                                                x1={margem.left}
                                                                y1={y}
                                                                x2={larguraGrafico - margem.right}
                                                                y2={y}
                                                                stroke="currentColor"
                                                                opacity={0.12}
                                                                strokeDasharray="4 4"
                                                            />

                                                            <text
                                                                x={margem.left - 8}
                                                                y={y + 4}
                                                                textAnchor="end"
                                                                fontSize="11"
                                                                fill="currentColor"
                                                                opacity={0.65}
                                                            >
                                                                {valor}
                                                            </text>
                                                        </g>
                                                    );
                                                })}

                                                {/* Linha de guardas */}
                                                <polyline
                                                    points={pontosGuardas}
                                                    fill="none"
                                                    stroke="#1976d2"
                                                    strokeWidth="3"
                                                    strokeLinecap="round"
                                                    strokeLinejoin="round"
                                                />

                                                {/* Linha de erros */}
                                                <polyline
                                                    points={pontosErros}
                                                    fill="none"
                                                    stroke="#d32f2f"
                                                    strokeWidth="3"
                                                    strokeLinecap="round"
                                                    strokeLinejoin="round"
                                                />

                                                {/* Pontos e informações de cada dia */}
                                                {dados.map((dia, index) => {
                                                    const x = calcularX(index);
                                                    const yGuarda = calcularY(dia.guardas);
                                                    const yErro = calcularY(dia.erros);

                                                    return (
                                                        <g key={`${dia.data}-${index}`}>
                                                            <Tooltip
                                                                title={`${formatarDataCurta(dia.data)}: ${dia.guardas} guardas, ${dia.erros} erros`}
                                                            >
                                                                <circle
                                                                    cx={x}
                                                                    cy={yGuarda}
                                                                    r="5"
                                                                    fill="#1976d2"
                                                                    stroke="white"
                                                                    strokeWidth="1.5"
                                                                />
                                                            </Tooltip>

                                                            <Tooltip
                                                                title={`${formatarDataCurta(dia.data)}: ${dia.erros} erros`}
                                                            >
                                                                <circle
                                                                    cx={x}
                                                                    cy={yErro}
                                                                    r="5"
                                                                    fill="#d32f2f"
                                                                    stroke="white"
                                                                    strokeWidth="1.5"
                                                                />
                                                            </Tooltip>

                                                            <text
                                                                x={x}
                                                                y={alturaGrafico - 12}
                                                                textAnchor="middle"
                                                                fontSize="10"
                                                                fill="currentColor"
                                                                opacity={0.75}
                                                            >
                                                                {formatarDataCurta(dia.data)}
                                                            </text>
                                                        </g>
                                                    );
                                                })}
                                            </svg>
                                        );
                                    })()}
                                </Box>

                            </Box>
                        )}
                    </AccordionSobDemanda>

                    {/* HISTÓRICO DE GUARDAS */}
                    <AccordionSobDemanda
                        titulo="Histórico de guardas corretas"
                        subtitulo={`${guardas.length} registros encontrados. Clique para carregar a tabela.`}
                        icon={<WarehouseIcon color="success" />}
                    >
                        {guardas.length === 0 ? (
                            <Box sx={{ p: 4, textAlign: "center" }}>
                                <Typography color="text.secondary">
                                    Nenhuma guarda encontrada.
                                </Typography>
                            </Box>
                        ) : (
                            <Box sx={{ overflowX: "auto" }}>
                                <Table
                                    sx={{
                                        tableLayout: "auto",
                                        minWidth: 1000,
                                    }}
                                >
                                    <TableHead>
                                        <TableRow>
                                            <TableCell>Código de barras</TableCell>
                                            <TableCell>Local informado</TableCell>
                                            <TableCell>Local sistema</TableCell>
                                            <TableCell>Quantidade</TableCell>
                                            <TableCell>Tipo</TableCell>
                                            <TableCell>Data/Hora</TableCell>
                                            <TableCell>Status</TableCell>
                                        </TableRow>
                                    </TableHead>

                                    <TableBody>
                                        {guardas.map((guarda, index) => {
                                            const statusGuarda = guardaEstaCorreta(guarda);

                                            const correto = statusGuarda === true;
                                            const naoConferida = statusGuarda === null;

                                            return (
                                                <TableRow
                                                    key={guarda.id ?? index}
                                                    hover
                                                >
                                                    <TableCell sx={{ minWidth: 150 }}>
                                                        {guarda.codigo_barras || "-"}
                                                    </TableCell>

                                                    <TableCell>
                                                        <Typography
                                                            fontWeight="bold"
                                                            color={
                                                                naoConferida
                                                                    ? "text.secondary"
                                                                    : correto
                                                                        ? "success.main"
                                                                        : "warning.main"
                                                            }
                                                        >
                                                            {guarda.local_informado || "-"}
                                                        </Typography>
                                                    </TableCell>

                                                    <TableCell>
                                                        {guarda.local_sistema || "-"}
                                                    </TableCell>

                                                    <TableCell>
                                                        <Chip
                                                            label={formatarNumero(
                                                                guarda.quantidade,
                                                                2
                                                            )}
                                                            color="primary"
                                                            size="small"
                                                        />
                                                    </TableCell>

                                                    <TableCell>
                                                        <Chip
                                                            label={guarda.tipo_guarda || "-"}
                                                            color={getTipoGuardaChip(
                                                                guarda.tipo_guarda
                                                            )}
                                                            size="small"
                                                        />
                                                    </TableCell>

                                                    <TableCell sx={{ minWidth: 160 }}>
                                                        <Box
                                                            sx={{
                                                                display: "flex",
                                                                alignItems: "center",
                                                                gap: 1,
                                                            }}
                                                        >
                                                            <CalendarMonthIcon
                                                                fontSize="small"
                                                                color="action"
                                                            />

                                                            {formatarData(guarda.data_guarda)}
                                                        </Box>
                                                    </TableCell>

                                                    <TableCell>
                                                        {naoConferida ? (
                                                            <Chip
                                                                label="Não conferida"
                                                                color="info"
                                                                size="small"
                                                                sx={{ color: 'primary.branco' }}
                                                            />
                                                        ) : correto ? (
                                                            <Chip
                                                                label="Correta"
                                                                color="success"
                                                                size="small"
                                                                sx={{ color: 'primary.branco' }}
                                                                icon={<CheckCircleIcon />}
                                                            />
                                                        ) : (
                                                            <Chip
                                                                label="Divergente"
                                                                color="warning"
                                                                size="small"
                                                                sx={{ color: 'primary.branco' }}
                                                                icon={<WarningAmberIcon />}
                                                            />
                                                        )}
                                                    </TableCell>
                                                </TableRow>
                                            );
                                        })}
                                    </TableBody>
                                </Table>
                            </Box>
                        )}
                    </AccordionSobDemanda>

                    {/* HISTÓRICO DE ERROS */}

                    <AccordionSobDemanda
                        titulo="Histórico detalhado de erros"
                        subtitulo={`${erros.length} ocorrências, incluindo tentativas de correção. Clique para carregar.`}
                        icon={<ErrorOutlineIcon color="error" />}
                    >
                        {erros.length === 0 ? (
                            <Box sx={{ p: 4, textAlign: "center" }}>
                                <CheckCircleIcon
                                    color="success"
                                    sx={{ fontSize: 50, mb: 1 }}
                                />

                                <Typography variant="h6">
                                    Nenhum erro registrado
                                </Typography>

                                <Typography variant="body2" color="text.secondary">
                                    Este funcionário não possui erros registrados no período.
                                </Typography>
                            </Box>
                        ) : (
                            <Box sx={{ p: 2 }}>
                                {erros.map((erro, index) => {
                                    const status = getChipStatusErro(erro);
                                    const erroCorrigido = booleanoPositivo(erro.corrigido);

                                    return (
                                        <Accordion
                                            key={erro.id ?? index}
                                            disableGutters
                                            elevation={0}
                                            sx={{
                                                mb: 1,
                                                border: "1px solid rgba(0,0,0,0.08)",
                                                borderRadius: "1.5vh !important",
                                                overflow: "hidden",
                                                "&:before": {
                                                    display: "none",
                                                },
                                                bgcolor: "background.default",
                                            }}
                                        >
                                            <AccordionSummary
                                                expandIcon={<ExpandMoreIcon />}
                                                sx={{
                                                    bgcolor: "background.default",
                                                }}
                                            >
                                                <Box
                                                    sx={{
                                                        display: "flex",
                                                        flexDirection: {
                                                            xs: "column",
                                                            md: "row",
                                                        },
                                                        alignItems: {
                                                            xs: "flex-start",
                                                            md: "center",
                                                        },
                                                        justifyContent: "space-between",
                                                        gap: 1,
                                                        width: "100%",
                                                        pr: 1,
                                                    }}
                                                >
                                                    <Box
                                                        sx={{
                                                            display: "flex",
                                                            flexDirection: "column",
                                                            gap: 0.5,
                                                            minWidth: 0,
                                                        }}
                                                    >
                                                        <Typography
                                                            fontWeight="bold"
                                                            sx={{ wordBreak: "break-word" }}
                                                        >
                                                            {erro.mensagem || "Erro sem mensagem"}
                                                        </Typography>

                                                        <Typography
                                                            variant="caption"
                                                            color="text.secondary"
                                                        >
                                                            {formatarData(erro.timestamp)}
                                                            {erro.codigo_barras
                                                                ? ` | Barcode: ${erro.codigo_barras}`
                                                                : ""}
                                                        </Typography>
                                                    </Box>

                                                    <Box
                                                        sx={{
                                                            display: "flex",
                                                            alignItems: "center",
                                                            gap: 1,
                                                            flexWrap: "wrap",
                                                        }}
                                                    >
                                                        <Chip
                                                            label={status.label}
                                                            color={status.color}
                                                            size="small"
                                                            icon={status.icon}
                                                            sx={{ color: 'primary.branco' }}
                                                        />
                                                    </Box>
                                                </Box>
                                            </AccordionSummary>

                                            <AccordionDetails>
                                                <Grid container spacing={2}>
                                                    {/* INFORMAÇÕES DO ERRO */}

                                                    <Grid item xs={12} md={6}>
                                                        <Paper
                                                            elevation={0}
                                                            sx={{
                                                                p: 2,
                                                                borderRadius: 2,
                                                                bgcolor: "background.default",
                                                                height: "100%",
                                                            }}
                                                        >
                                                            <Typography
                                                                fontWeight="bold"
                                                                sx={{ mb: 1 }}
                                                            >
                                                                Detalhes do erro
                                                            </Typography>

                                                            <Typography variant="body2" sx={{ mb: 1 }}>
                                                                <strong>Tipo:</strong>{" "}
                                                                {getTipoErroLabel(erro.tipo)}
                                                            </Typography>

                                                            <Typography variant="body2" sx={{ mb: 1 }}>
                                                                <strong>Barcode:</strong>{" "}
                                                                {erro.codigo_barras || "-"}
                                                            </Typography>

                                                            <Typography variant="body2" sx={{ mb: 1 }}>
                                                                <strong>Local esperado:</strong>{" "}
                                                                {erro.local_esperado || "-"}
                                                            </Typography>

                                                            <Typography variant="body2" sx={{ mb: 1 }}>
                                                                <strong>Local informado:</strong>{" "}
                                                                {erro.local_informado || "-"}
                                                            </Typography>

                                                            <Typography variant="body2" sx={{ mb: 1 }}>
                                                                <strong>Mensagem:</strong>{" "}
                                                                {erro.mensagem || "-"}
                                                            </Typography>

                                                            {erro.detalhes && (
                                                                <>
                                                                    <Divider sx={{ my: 1.5 }} />

                                                                    <Typography
                                                                        variant="caption"
                                                                        color="text.secondary"
                                                                        sx={{
                                                                            display: "block",
                                                                            mb: 0.5,
                                                                        }}
                                                                    >
                                                                        Detalhes técnicos
                                                                    </Typography>

                                                                    <Typography
                                                                        variant="body2"
                                                                        sx={{
                                                                            wordBreak: "break-word",
                                                                            whiteSpace: "pre-wrap",
                                                                        }}
                                                                    >
                                                                        {typeof erro.detalhes ===
                                                                            "string"
                                                                            ? erro.detalhes
                                                                            : JSON.stringify(
                                                                                erro.detalhes,
                                                                                null,
                                                                                2
                                                                            )}
                                                                    </Typography>
                                                                </>
                                                            )}
                                                        </Paper>
                                                    </Grid>

                                                    {/* RASTREAMENTO DE CORREÇÃO */}

                                                    <Grid item xs={12} md={6}>
                                                        <Paper
                                                            elevation={0}
                                                            sx={{
                                                                p: 2,
                                                                borderRadius: 2,
                                                                bgcolor: "background.default",
                                                                height: "100%",
                                                                border: `1px solid ${erroCorrigido
                                                                    ? "rgba(46,125,50,0.3)"
                                                                    : "rgba(211,47,47,0.2)"
                                                                    }`,
                                                            }}
                                                        >
                                                            <Typography
                                                                fontWeight="bold"
                                                                sx={{ mb: 1 }}
                                                            >
                                                                <RestartAltIcon
                                                                    fontSize="small"
                                                                    sx={{
                                                                        verticalAlign: "middle",
                                                                        mr: 0.5,
                                                                    }}
                                                                />
                                                                Rastreamento de correção
                                                            </Typography>

                                                            {erroCorrigido ? (
                                                                <>
                                                                    <Alert
                                                                        severity="success"
                                                                        sx={{ mb: 2 }}
                                                                    >
                                                                        Erro corrigido posteriormente
                                                                    </Alert>

                                                                    {erro.correcao && (
                                                                        <>
                                                                            <Typography
                                                                                variant="body2"
                                                                                sx={{ mb: 1 }}
                                                                            >
                                                                                <strong>
                                                                                    Guarda de
                                                                                    correção:
                                                                                </strong>{" "}
                                                                                {erro.correcao.id ??
                                                                                    "-"}
                                                                            </Typography>

                                                                            <Typography
                                                                                variant="body2"
                                                                                sx={{ mb: 1 }}
                                                                            >
                                                                                <strong>
                                                                                    Local corrigido:
                                                                                </strong>{" "}
                                                                                {erro.correcao
                                                                                    .local_informado ||
                                                                                    "-"}
                                                                            </Typography>

                                                                            <Typography
                                                                                variant="body2"
                                                                                sx={{ mb: 1 }}
                                                                            >
                                                                                <strong>
                                                                                    Local sistema:
                                                                                </strong>{" "}
                                                                                {erro.correcao
                                                                                    .local_sistema ||
                                                                                    "-"}
                                                                            </Typography>

                                                                            <Typography
                                                                                variant="body2"
                                                                                sx={{ mb: 1 }}
                                                                            >
                                                                                <strong>
                                                                                    Data da correção:
                                                                                </strong>{" "}
                                                                                {formatarData(
                                                                                    erro.correcao
                                                                                        .data_guarda
                                                                                )}
                                                                            </Typography>
                                                                        </>
                                                                    )}

                                                                    {erro.tempo_correcao_minutos !==
                                                                        undefined && (
                                                                            <Chip
                                                                                icon={<AccessTimeIcon />}
                                                                                label={`Corrigido em ${formatarTempo(
                                                                                    erro.tempo_correcao_minutos
                                                                                )}`}
                                                                                color="success"
                                                                                variant="contained"
                                                                                sx={{ color: 'primary.branco' }}
                                                                            />
                                                                        )}
                                                                </>
                                                            ) : (
                                                                <Alert
                                                                    severity="error"
                                                                    sx={{ mb: 1 }}
                                                                >
                                                                    Não foi identificada uma guarda
                                                                    posterior que confirme a correção
                                                                    deste erro.
                                                                </Alert>
                                                            )}

                                                            {erro.correcao && !erroCorrigido && (
                                                                <Typography
                                                                    variant="body2"
                                                                    color="text.secondary"
                                                                >
                                                                    Existe uma guarda associada, mas
                                                                    ela não foi classificada como
                                                                    correção.
                                                                </Typography>
                                                            )}
                                                        </Paper>
                                                    </Grid>
                                                </Grid>
                                            </AccordionDetails>
                                        </Accordion>
                                    );
                                })}
                            </Box>
                        )}
                    </AccordionSobDemanda>

                    {/* PONTOS CRÍTICOS */}
                    <AccordionSobDemanda
                        titulo="Pontos críticos"
                        subtitulo="Produtos e locais com maior incidência de erros. Clique para carregar."
                        icon={<InventoryIcon color="warning" />}
                    >
                        <Box sx={{ p: { xs: 1, sm: 2 } }}>
                            {/* ABAS */}
                            <Tabs
                                value={abaPontosCriticos}
                                onChange={(_, novoValor) => setAbaPontosCriticos(novoValor)}
                                variant="fullWidth"
                                sx={{
                                    mb: 2,
                                    borderBottom: 1,
                                    borderColor: "divider",

                                    "& .MuiTab-root": {
                                        minHeight: 48,
                                        textTransform: "none",
                                        fontWeight: 600,
                                        fontSize: { xs: 12, sm: 14 },
                                    },

                                    "& .MuiTabs-indicator": {
                                        height: 3,
                                        borderRadius: "3px 3px 0 0",
                                    },
                                }}
                            >
                                <Tab
                                    icon={<InventoryIcon fontSize="small" />}
                                    iconPosition="start"
                                    label={`Produtos`}
                                />

                                <Tab
                                    icon={<LocationOnIcon fontSize="small" />}
                                    iconPosition="start"
                                    label={`Locais`}
                                />
                            </Tabs>

                            {/* ABA PRODUTOS */}

                            {abaPontosCriticos === 0 && (
                                <>
                                    {produtosProblematicos.length === 0 ? (
                                        <Box sx={{ p: 2, textAlign: "center" }}>
                                            <Typography variant="body2" color="text.secondary">
                                                Nenhum produto com ocorrência.
                                            </Typography>
                                        </Box>
                                    ) : (
                                        <Box>
                                            <Box
                                                sx={{
                                                    display: "flex",
                                                    justifyContent: "space-between",
                                                    alignItems: "center",
                                                    mb: 1.5,
                                                }}
                                            >
                                                <Typography variant="caption" color="text.secondary">
                                                    Top 10 produtos guardados errados
                                                </Typography>

                                                <Chip
                                                    label={`${produtosProblematicos.length} itens`}
                                                    size="small"
                                                    color="warning"
                                                    variant="contained"
                                                    sx={{ color: 'primary.branco' }}
                                                />
                                            </Box>

                                            <Box
                                                sx={{
                                                    display: "flex",
                                                    flexDirection: "column",
                                                    gap: 0.75,
                                                }}
                                            >
                                                {produtosProblematicos.slice(0, 10).map((produto, index) => {
                                                    const quantidade = Math.max(
                                                        0,
                                                        Number(
                                                            getValor(
                                                                produto,
                                                                ["erros", "quantidade_erros", "total_erros", "total"],
                                                                0
                                                            )
                                                        ) || 0
                                                    );

                                                    const nome = getValor(
                                                        produto,
                                                        ["descricao", "produto", "nome"],
                                                        "Produto sem descrição"
                                                    );

                                                    const barcode = getValor(
                                                        produto,
                                                        ["codigo_barras", "barcode"],
                                                        ""
                                                    );

                                                    return (
                                                        <Paper
                                                            key={`${barcode || nome}-${index}`}
                                                            elevation={0}
                                                            sx={{
                                                                px: 1.25,
                                                                py: 1,
                                                                borderRadius: 1.5,
                                                                border: "1px solid",
                                                                borderColor: "divider",
                                                                bgcolor: "background.default",
                                                                transition: "border-color 0.2s",

                                                                "&:hover": {
                                                                    borderColor: "warning.main",
                                                                },
                                                            }}
                                                        >
                                                            <Box
                                                                sx={{
                                                                    display: "flex",
                                                                    alignItems: "center",
                                                                    gap: 1,
                                                                }}
                                                            >
                                                                <Typography
                                                                    variant="caption"
                                                                    color="text.disabled"
                                                                    sx={{
                                                                        width: 18,
                                                                        flexShrink: 0,
                                                                        textAlign: "center",
                                                                        fontWeight: 600,
                                                                    }}
                                                                >
                                                                    {index + 1}
                                                                </Typography>

                                                                <Box sx={{ flex: 1, minWidth: 0 }}>
                                                                    <Typography
                                                                        variant="body2"
                                                                        fontWeight={600}
                                                                        sx={{
                                                                            fontSize: 12.5,
                                                                            lineHeight: 1.35,
                                                                            overflowWrap: "anywhere",
                                                                        }}
                                                                    >
                                                                        {nome}
                                                                    </Typography>

                                                                    {barcode && (
                                                                        <Typography
                                                                            variant="caption"
                                                                            color="text.secondary"
                                                                            sx={{
                                                                                fontSize: 10.5,
                                                                                lineHeight: 1.2,
                                                                                display: "block",
                                                                            }}
                                                                        >
                                                                            {barcode}
                                                                        </Typography>
                                                                    )}
                                                                </Box>

                                                                <Chip
                                                                    label={quantidade}
                                                                    color="warning"
                                                                    size="small"
                                                                    sx={{
                                                                        height: 22,
                                                                        minWidth: 32,
                                                                        fontSize: 11,
                                                                        fontWeight: 700,
                                                                        "& .MuiChip-label": {
                                                                            px: 0.75,
                                                                        },
                                                                        color: 'primary.branco',
                                                                        px: 1
                                                                    }}
                                                                />
                                                            </Box>

                                                            <Box sx={{ pl: "27px", mt: 0.75 }}>
                                                                <LinearProgress
                                                                    variant="determinate"
                                                                    value={Math.min(
                                                                        100,
                                                                        Math.max(
                                                                            0,
                                                                            (quantidade /
                                                                                Math.max(Number(maiorProduto) || 0, 1)) *
                                                                            100
                                                                        )
                                                                    )}
                                                                    color="warning"
                                                                    sx={{
                                                                        height: 4,
                                                                        borderRadius: 5,
                                                                        bgcolor: "action.disabledBackground",
                                                                    }}
                                                                />
                                                            </Box>
                                                        </Paper>
                                                    );
                                                })}
                                            </Box>
                                        </Box>
                                    )}
                                </>
                            )}


                            {/* ABA LOCAIS */}
                            {abaPontosCriticos === 1 && (
                                <>
                                    {locaisProblematicos.length === 0 ? (
                                        <Box sx={{ p: 3, textAlign: "center" }}>
                                            <LocationOnIcon
                                                sx={{
                                                    fontSize: 32,
                                                    color: "text.disabled",
                                                    mb: 1,
                                                }}
                                            />

                                            <Typography
                                                color="text.secondary"
                                                fontWeight={500}
                                            >
                                                Nenhum local problemático identificado.
                                            </Typography>
                                        </Box>
                                    ) : (
                                        <Box>
                                            <Box
                                                sx={{
                                                    display: "flex",
                                                    alignItems: "center",
                                                    justifyContent: "space-between",
                                                    gap: 1,
                                                    mb: 2,
                                                }}
                                            >
                                                <Typography
                                                    variant="body2"
                                                    color="text.secondary"
                                                >
                                                    Locais com mais divergências
                                                </Typography>

                                                <Chip
                                                    label={`${locaisProblematicos.length} locais`}
                                                    size="small"
                                                    color="warning"
                                                    variant="contained"
                                                    sx={{ color: 'primary.branco' }}
                                                />
                                            </Box>

                                            <Grid container spacing={1.5}>
                                                {locaisProblematicos
                                                    .slice(0, 10)
                                                    .map((local, index) => {
                                                        const nomeLocal = getValor(
                                                            local,
                                                            [
                                                                "local",
                                                                "local_informado",
                                                                "endereco",
                                                            ],
                                                            "-"
                                                        );

                                                        const quantidade = Math.max(
                                                            0,
                                                            Number(
                                                                getValor(
                                                                    local,
                                                                    [
                                                                        "erros",
                                                                        "quantidade_erros",
                                                                        "total_erros",
                                                                        "total",
                                                                    ],
                                                                    0
                                                                )
                                                            ) || 0
                                                        );

                                                        const maximo = Math.max(
                                                            Number(maiorLocal) || 0,
                                                            1
                                                        );

                                                        const percentual = Math.min(
                                                            100,
                                                            Math.max(
                                                                0,
                                                                (quantidade / maximo) * 100
                                                            )
                                                        );

                                                        return (
                                                            <Grid
                                                                item
                                                                xs={12}
                                                                sm={6}
                                                                md={4}
                                                                key={`${nomeLocal}-${index}`}
                                                            >

                                                                <Paper
                                                                    elevation={0}
                                                                    sx={{
                                                                        p: 1.5,
                                                                        height: "100%",
                                                                        borderRadius: 1.5,
                                                                        border: "1px solid",
                                                                        borderColor: "divider",
                                                                        bgcolor: "background.default",
                                                                        transition: "border-color 0.2s",

                                                                        "&:hover": {
                                                                            borderColor: "warning.main",
                                                                        },
                                                                    }}
                                                                >
                                                                    <Box
                                                                        sx={{
                                                                            display: "flex",
                                                                            alignItems: "center",
                                                                            gap: 1,
                                                                        }}
                                                                    >
                                                                        <LocationOnIcon
                                                                            sx={{
                                                                                fontSize: 18,
                                                                                color: "warning.main",
                                                                                flexShrink: 0,
                                                                            }}
                                                                        />

                                                                        <Typography
                                                                            variant="body2"
                                                                            fontWeight={600}
                                                                            sx={{
                                                                                flex: 1,
                                                                                minWidth: 0,
                                                                                fontSize: 12.5,
                                                                                lineHeight: 1.4,
                                                                                overflowWrap: "anywhere",
                                                                            }}
                                                                        >
                                                                            {normalizarLocal(nomeLocal) || "-"}
                                                                        </Typography>

                                                                        <Chip
                                                                            label={quantidade}
                                                                            color="warning"
                                                                            size="small"
                                                                            sx={{
                                                                                height: 22,
                                                                                fontSize: 11,
                                                                                fontWeight: 700,
                                                                                "& .MuiChip-label": {
                                                                                    px: 0.75,
                                                                                },
                                                                                color: 'primary.branco',
                                                                                px: 1
                                                                            }}
                                                                        />
                                                                    </Box>

                                                                    <Box sx={{ mt: 1 }}>
                                                                        <LinearProgress
                                                                            variant="determinate"
                                                                            value={percentual}
                                                                            color="warning"
                                                                            sx={{
                                                                                height: 4,
                                                                                borderRadius: 5,
                                                                                bgcolor: "action.disabledBackground",
                                                                            }}
                                                                        />
                                                                    </Box>
                                                                </Paper>

                                                            </Grid>
                                                        );
                                                    })}
                                            </Grid>
                                        </Box>
                                    )}
                                </>
                            )}
                        </Box>
                    </AccordionSobDemanda>

                    {/* RODAPÉ */}

                    <Paper
                        elevation={0}
                        sx={{
                            p: 2,
                            borderRadius: 2,
                            bgcolor: "background.alerta",
                            border: "1px solid rgba(0,0,0,0.08)",
                        }}
                    >
                        <Typography
                            variant="subtitle2"
                            fontWeight="bold"
                            sx={{ mb: 1 }}
                        >
                            Sobre os indicadores
                        </Typography>

                        <Typography variant="body2" color="text.secondary">
                            A análise considera os registros de guarda e erros retornados pelo sistema
                            para o funcionário e período selecionados. A recuperação de um erro
                            representa uma guarda posterior identificada pelo tempo entre uma e outra como correção.
                            É contabilizado como erro apenas as guardas com local divergente, guardas com código não encontrado
                            não entram para a soma dos erros e nem são consideradas no processo da analise do colaborador.
                        </Typography>
                    </Paper>
                </Box>
            )}
        </Container>
    );
}

export default EfetividadeGuarda;