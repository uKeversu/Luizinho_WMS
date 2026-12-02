// src\App.jsx

import { BrowserRouter as Router, Routes, Route } from "react-router-dom";
import { ThemeProvider } from "./context/ThemeContext";

import Recebimentos from './pages/Recebimentos';
import Dashboard from "./pages/Dashboard";
import Conferencia from "./pages/Conferencia";
import CadastrarFuncionario from "./pages/CadastrarFuncionario";
import Alertas from "./pages/Alertas";
import Rastreio from "./pages/Rastreio";
import AtualizarCean from "./pages/AtualizarCean";
import ConsultaGeral from "./pages/ConsultaGeral";
import PainelReimpressao from "./pages/PainelReimpressao";
import Produtividade from "./pages/Produtividade";
import ConsultaGuarda from "./pages/ConsultaGuarda";
import EfetividadeGuarda from "./pages/EfetividadeGuarda";
import HistoricoLogs from "./pages/HistoricoLogs";
import ReimprimirSenhas from "./pages/ReimprimirSenhas";
import NotasEmTransito from "./pages/NotasEmTransito";
import PainelGerencial from './pages/PainelGerencial';
import RetiradaParaVenda from "./pages/RetiradaParaVenda";
import Temporadas from "./pages/Temporadas";
import Loja from "./pages/Loja";
import PainelGames from "./pages/PainelGames";
import PerfilJogador from "./pages/PerfilJogador";
import Tarefas from "./pages/Tarefas";
import Chat from "./sigel-chat/pages/Chat";
import Kanban from "./sigel-kanban/pages/Kanban"
import NotasGravadas from "./pages/NotasGravadas"
import Chamados from "./sigel-chamados/pages/Chamados"
import AlertaEstoque from "./sigel-ecommerce/pages/AlertasEstoque"
import Certificados from "./pages/Certificados"

import AlertaAutorizacaoManual from "./components/autorizacao/AlertaAutorizacaoManual";
import ProtectedRoute from "./components/ProtectedRoute";

import './index.css';

function App() {

  const token = localStorage.getItem("nfe_token");

  const user = localStorage.getItem("user_info");

  const userInfo = user
    ? JSON.parse(user)
    : null;

  return (
    <ThemeProvider>

      <Router>

        <Routes>

          <Route path="/" element={<Dashboard />} />

          <Route
            path="/recebimento"
            element={
              <ProtectedRoute permissao="pode_finalizar_nfe">
                <Recebimentos />
              </ProtectedRoute>
            }
          />

          <Route
            path="/conferencia"
            element={<Conferencia />}
          />

          <Route
            path="/cadastros/funcionario"
            element={
              <ProtectedRoute permissao="pode_acessar_cadastrar_funcionario">
                <CadastrarFuncionario />
              </ProtectedRoute>
            }
          />

          <Route
            path="/certificados"
            element={
              <ProtectedRoute permissao="pode_acessar_alertas">
                <Certificados />
              </ProtectedRoute>
            }
          />

          <Route
            path="/alertas"
            element={
              <ProtectedRoute permissao="pode_acessar_alertas">
                <Alertas />
              </ProtectedRoute>
            }
          />

          <Route
            path="/transito"
            element={<Dashboard tipo="transito" />}
          />

          <Route
            path="/recebidas"
            element={<Dashboard tipo="recebidas" />}
          />

          <Route
            path="/conferidas"
            element={<Dashboard tipo="conferidas" />}
          />

          <Route
            path="/Rastreio/grupo/:codigo"
            element={<Rastreio tipo="grupo" />}
          />

          <Route
            path="/Rastreio/:codigo"
            element={<Rastreio />}
          />

          <Route
            path="/notas/corrigir"
            element={
              <ProtectedRoute permissao="pode_corrigir_nfe">
                <AtualizarCean />
              </ProtectedRoute>
            }
          />

          <Route
            path="/consulta/geral"
            element={<ConsultaGeral />}
          />

          <Route
            path="/reimpressao/etiquetas"
            element={<PainelReimpressao />}
          />

          <Route
            path="/produtividade"
            element={<Produtividade />}
          />

          <Route
            path="/consulta/guarda"
            element={<ConsultaGuarda />}
          />

          <Route
            path="/consulta/guarda/efetividade"
            element={<EfetividadeGuarda />}
          />

          <Route
            path="/notas/logs/:notaId"
            element={<HistoricoLogs />}
          />

          <Route
            path="/reimpressao/permissoes"
            element={
              <ProtectedRoute permissao="pode_acessar_reimprimir_senhas">
                <ReimprimirSenhas />
              </ProtectedRoute>
            }
          />

          <Route
            path="/NotasEmTransito"
            element={
              <ProtectedRoute permissao="pode_finalizar_nfe">
                <NotasEmTransito />
              </ProtectedRoute>
            }
          />

          <Route
            path="/notas/atribuir"
            element={
              <ProtectedRoute permissao="pode_acessar_painel_gerencial">
                <PainelGerencial />
              </ProtectedRoute>
            }
          />

          <Route
            path="/RetiradaParaVenda"
            element={<RetiradaParaVenda />}
          />

          <Route
            path="/temporadas"
            element={<Temporadas />}
          />

          <Route
            path="/loja"
            element={<Loja />}
          />

          <Route
            path="/games/painel"
            element={
              <ProtectedRoute permissao="pode_acessar_painel_games">
                <PainelGames />
              </ProtectedRoute>
            }
          />

          <Route
            path="/games/perfil/:codigo"
            element={<PerfilJogador />}
          />

          <Route
            path="/chat"
            element={<Chat />}
          />

          <Route
            path="/kanban"
            element={<Kanban />}
          />

          <Route
            path="/desk"
            element={<Chamados />}
          />

          <Route
            path="/ecommerce/dashboard"
            element={<AlertaEstoque />}
          />

          <Route
            path="/notas/gravadas"
            element={
              <ProtectedRoute
                permissao={[
                  "pode_acessar_painel_gerencial",
                  "pode_corrigir_nfe"
                ]}
              >
                <NotasGravadas />
              </ProtectedRoute>
            }
          />

          <Route
            path="/tarefas"
            element={
              <ProtectedRoute permissao="pode_acessar_tarefas">
                <Tarefas />
              </ProtectedRoute>
            }
          />

        </Routes>

        <AlertaAutorizacaoManual
          userInfo={userInfo}
          token={token}
        />

      </Router>

    </ThemeProvider>
  );
}

export default App;