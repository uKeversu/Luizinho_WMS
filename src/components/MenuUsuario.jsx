// src/components/MenuUsuario.jsx

import { useState, useContext } from "react";
import { redirect, useNavigate } from "react-router-dom";

import {
    Box,
    Button,
    Typography,
    Tooltip,
    Menu,
    MenuItem
} from "@mui/material";

import PersonIcon from "@mui/icons-material/Person";
import LogoutIcon from "@mui/icons-material/Logout";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";

import PersonAddIcon from "@mui/icons-material/PersonAdd";
import WarningIcon from "@mui/icons-material/Warning";
import AssignmentTurnedInIcon from "@mui/icons-material/AssignmentTurnedIn";
import AssignmentIcon from "@mui/icons-material/Assignment";
import LeaderboardIcon from "@mui/icons-material/Leaderboard";
import SportsEsportsIcon from "@mui/icons-material/SportsEsports";
import BorderColorIcon from "@mui/icons-material/BorderColor";
import LocalShippingIcon from "@mui/icons-material/LocalShipping";
import ViewKanbanIcon from '@mui/icons-material/ViewKanban';
import ChatIcon from '@mui/icons-material/Chat';
import TaskIcon from '@mui/icons-material/Task';
import AttachMoneyIcon from '@mui/icons-material/AttachMoney';
import SupportAgentIcon from '@mui/icons-material/SupportAgent';
import StorefrontIcon from '@mui/icons-material/Storefront';
import SecurityIcon from '@mui/icons-material/Security';
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import InventoryIcon from '@mui/icons-material/Inventory';
import FactCheckIcon from '@mui/icons-material/FactCheck';

import LightModeIcon from "@mui/icons-material/LightMode";
import DarkModeIcon from "@mui/icons-material/DarkMode";

import { ThemeContext } from "../context/ThemeContext";

function MenuUsuario({ userInfo, onLogout }) {

    const navigate = useNavigate();

    const { dark, toggleTheme } = useContext(ThemeContext);

    const [anchorPaginas, setAnchorPaginas] = useState(null);

    const [produtividadeExpandida, setProdutividadeExpandida] = useState(false);

    const paginas = [
        {
            nome: "Alertas",
            rota: "/alertas",
            permissao: "pode_acessar_alertas",
            icone: <WarningIcon fontSize="small" />
        },
        {
            nome: "Atribuir Notas",
            rota: "/notas/atribuir",
            permissao: "pode_acessar_painel_gerencial",
            icone: <AssignmentTurnedInIcon fontSize="small" />
        },
        {
            nome: "Cadastrar Funcionário",
            rota: "/cadastros/funcionario",
            permissao: "pode_acessar_cadastrar_funcionario",
            icone: <PersonAddIcon fontSize="small" />
        },
        {
            nome: "Certificados",
            rota: "/certificados",
            permissao: "pode_acessar_alertas",
            icone: <SecurityIcon fontSize="small" />
        },
        {
            nome: "Chat",
            rota: "/chat",
            permissao: null,
            icone: <ChatIcon fontSize="small" />
        },
        {
            nome: "Correção de Notas",
            rota: "/notas/corrigir",
            permissao: "pode_corrigir_nfe",
            icone: <BorderColorIcon fontSize="small" />
        },
        {
            nome: "Desk",
            rota: "/desk",
            permissao: null,
            icone: <SupportAgentIcon fontSize="small" />
        },
        {
            nome: "Ecommerce",
            rota: "/ecommerce/dashboard",
            permissao: null,
            icone: <StorefrontIcon fontSize="small" />
        },
        {
            nome: "Gamificação",
            rota: "/games/painel",
            permissao: "pode_acessar_painel_games",
            icone: <SportsEsportsIcon fontSize="small" />
        },
        {
            nome: "Kanban",
            rota: "/kanban",
            permissao: null,
            icone: <ViewKanbanIcon fontSize="small" />
        },
        {
            nome: "Notas Gravadas",
            rota: "/notas/gravadas",
            permissao: [
                "pode_acessar_painel_gerencial",
                "pode_corrigir_nfe"
            ],
            icone: <TaskIcon fontSize="small" />
        },
        {
            nome: "Produtividade",
            rota: "/produtividade",
            permissao: null,
            icone: <LeaderboardIcon fontSize="small" />
        },
        {
            nome: "Recebimento",
            rota: "/recebimento",
            permissao: "pode_finalizar_nfe",
            icone: <LocalShippingIcon fontSize="small" />
        },
        {
            nome: "Tarefas",
            rota: "/tarefas",
            permissao: "pode_acessar_tarefas",
            icone: <AssignmentIcon fontSize="small" />
        }
    ];

    const paginasPermitidas = paginas.filter((pagina) => {

        // Páginas sem permissão são liberadas para todos
        if (!pagina.permissao) {
            return true;
        }

        // Quando houver várias permissões, basta possuir uma delas
        if (Array.isArray(pagina.permissao)) {
            return pagina.permissao.some(
                (permissao) => userInfo?.[permissao] === true
            );
        }

        // Compatibilidade com páginas que possuem apenas uma permissão
        return userInfo?.[pagina.permissao] === true;
    });

    const abrirMenu = (event) => {
        setAnchorPaginas(event.currentTarget);
    };

    const fecharMenu = () => {
        setAnchorPaginas(null);
    };

    const navegar = (rota) => {
        fecharMenu();
        navigate(rota);
    };

    return (
        <>
            <Box
                sx={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "right"
                }}
            >

                {/* Botão do dropdown */}

                <Button
                    onClick={abrirMenu}
                    sx={{
                        color: "background.paper",
                        display: "flex",
                        gap: 0.5,
                        fontSize: "0.75rem",
                        minWidth: "auto",
                        padding: "4px 8px",
                        whiteSpace: "nowrap"
                    }}
                >
                    <ArrowDropDownIcon fontSize="small" />
                </Button>

                {/* Usuário */}

                <PersonIcon
                    sx={{
                        color: "var(--branco)",
                        paddingRight: "1vh"
                    }}
                />

                <Typography
                    sx={{
                        color: "var(--branco)",
                        fontSize: "0.9rem",
                        display: "flex",
                        alignItems: "center"
                    }}
                >
                    {userInfo?.nome}
                </Typography>

                {/* Logout */}

                <Tooltip title="Sair">

                    <Button
                        size="small"
                        onClick={onLogout}
                        sx={{
                            color: "background.paper",
                            display: "flex",
                            gap: 1
                        }}
                    >
                        <LogoutIcon />
                    </Button>

                </Tooltip>

            </Box>

            {/* Dropdown */}

            <Menu
                anchorEl={anchorPaginas}
                open={Boolean(anchorPaginas)}
                onClose={fecharMenu}
                PaperProps={{
                    sx: {
                        bgcolor: "background.card",
                        color: "text.primary",
                        minWidth: 220
                    }
                }}
            >

                {paginasPermitidas.map((pagina) => {

                    if (pagina.nome === "Produtividade") {
                        return (
                            <Box key={pagina.nome}>
                                <MenuItem
                                    onClick={() =>
                                        setProdutividadeExpandida((anterior) => !anterior)
                                    }
                                    sx={{
                                        display: "flex",
                                        alignItems: "center",
                                        gap: 1.2,
                                        color: "text.primary"
                                    }}
                                >
                                    {pagina.icone}

                                    <Typography sx={{ fontSize: "0.85rem", flexGrow: 1 }}>
                                        {pagina.nome}
                                    </Typography>

                                    {produtividadeExpandida ? (
                                        <ExpandMoreIcon fontSize="small" />
                                    ) : (
                                        <ChevronRightIcon fontSize="small" />
                                    )}
                                </MenuItem>

                                {produtividadeExpandida && (
                                    <Box>
                                        <MenuItem
                                            onClick={() => navegar("/produtividade")}
                                            sx={{
                                                pl: 5,
                                                display: "flex",
                                                alignItems: "center",
                                                gap: 1.2,
                                                color: "text.primary"
                                            }}
                                        >
                                            <FactCheckIcon fontSize="small" />

                                            <Typography sx={{ fontSize: "0.82rem" }}>
                                                Conferência
                                            </Typography>
                                        </MenuItem>

                                        <MenuItem
                                            onClick={() =>
                                                navegar("/consulta/guarda/efetividade")
                                            }
                                            sx={{
                                                pl: 5,
                                                display: "flex",
                                                alignItems: "center",
                                                gap: 1.2,
                                                color: "text.primary"
                                            }}
                                        >
                                            <InventoryIcon fontSize="small" />

                                            <Typography sx={{ fontSize: "0.82rem" }}>
                                                Guarda
                                            </Typography>
                                        </MenuItem>
                                    </Box>
                                )}
                            </Box>
                        );
                    }

                    return (
                        <MenuItem
                            key={pagina.rota}
                            onClick={() => navegar(pagina.rota)}
                            sx={{
                                display: "flex",
                                alignItems: "center",
                                gap: 1.2,
                                color: "text.primary"
                            }}
                        >
                            {pagina.icone}

                            <Typography sx={{ fontSize: "0.85rem" }}>
                                {pagina.nome}
                            </Typography>
                        </MenuItem>
                    );
                })}

                {/* HubPay */}

                <MenuItem
                    onClick={() => window.open("http://192.168.1.185:3001/", "_blank")}
                    sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 1.2,
                        color: "text.primary"
                    }}
                >
                    <AttachMoneyIcon fontSize="small" />

                    <Typography
                        sx={{
                            fontSize: "0.85rem"
                        }}
                    >
                        HubPay
                    </Typography>
                </MenuItem>

                {/* Tema */}

                <MenuItem
                    onClick={toggleTheme}
                    sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 1.2,
                        color: "text.primary"
                    }}
                >

                    {dark ? (
                        <LightModeIcon fontSize="small" />
                    ) : (
                        <DarkModeIcon fontSize="small" />
                    )}

                    <Typography
                        sx={{
                            fontSize: "0.85rem"
                        }}
                    >
                        {dark ? "Tema claro" : "Tema escuro"}
                    </Typography>

                </MenuItem>

            </Menu>
        </>
    );
}

export default MenuUsuario;