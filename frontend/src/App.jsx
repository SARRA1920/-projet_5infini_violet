import { lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import AppShell from "./components/AppShell.jsx";
import GuestRoute from "./components/GuestRoute.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";
import ActuarialLayout from "./pages/actuariat/ActuarialLayout.jsx";
import IaLayout from "./pages/ia/IaLayout.jsx";
import AdminLayout from "./pages/admin/AdminLayout.jsx";
import {
  AdminAudit,
  AdminDashboard,
  AdminFormation,
  AdminMarkets,
  AdminModels,
  AdminResults,
  AdminScenarios,
  AdminSettings,
  AdminUsers,
} from "./pages/admin/AdminPages.jsx";
import AnalysisPage from "./pages/AnalysisPage.jsx";
import FundamentalAnalysisPage from "./pages/FundamentalAnalysisPage.jsx";
import ClassementPage from "./pages/ClassementPage.jsx";
import RoomPage from "./pages/RoomPage.jsx";
import ArcadePage from "./pages/ArcadePage.jsx";
import EventRunPage from "./pages/EventRunPage.jsx";
import AiRunPage from "./pages/AiRunPage.jsx";
import MultiplayerLobbyPage from "./pages/MultiplayerLobbyPage.jsx";
import MultiplayerRoomPage from "./pages/MultiplayerRoomPage.jsx";
import StrategyRoomsPage from "./pages/StrategyRoomsPage.jsx";
import StrategyRunPage from "./pages/StrategyRunPage.jsx";
import RoomsPage from "./pages/RoomsPage.jsx";
import ThematicFormationPage from "./pages/ThematicFormationPage.jsx";
import PlacementPage from "./pages/PlacementPage.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";
import ForgotPasswordPage from "./pages/ForgotPasswordPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import MarketsPage from "./pages/MarketsPage.jsx";
import ModulePage from "./pages/ModulePage.jsx";
import PortfolioPage from "./pages/PortfolioPage.jsx";
import RegisterPage from "./pages/RegisterPage.jsx";
import StressPage from "./pages/StressPage.jsx";
import TradingPage from "./pages/TradingPage.jsx";

// Module Actuariat chargé à la demande : recharts n'alourdit pas les autres écrans.
// Le Suspense est dans ActuarialLayout.
const ActuarialDashboard = lazy(() => import("./pages/actuariat/ActuarialDashboard.jsx"));
const RiskAnalyticsPage = lazy(() => import("./pages/actuariat/RiskAnalyticsPage.jsx"));
const StochasticPage = lazy(() => import("./pages/actuariat/StochasticPage.jsx"));
const FixedIncomePage = lazy(() => import("./pages/actuariat/FixedIncomePage.jsx"));
const OptimizationPage = lazy(() => import("./pages/actuariat/OptimizationPage.jsx"));
const LossModelingPage = lazy(() => import("./pages/actuariat/LossModelingPage.jsx"));
const ModelLabPage = lazy(() => import("./pages/actuariat/ModelLabPage.jsx"));

// Module IA chargé à la demande (recharts sur la page prédiction).
const IaDashboard = lazy(() => import("./pages/ia/IaDashboard.jsx"));
const PredictionPage = lazy(() => import("./pages/ia/PredictionPage.jsx"));
const SentimentPage = lazy(() => import("./pages/ia/SentimentPage.jsx"));
const AgentPage = lazy(() => import("./pages/ia/AgentPage.jsx"));
const BacktestPage = lazy(() => import("./pages/ia/BacktestPage.jsx"));

function PrivateShell() {
  return (
    <ProtectedRoute>
      <AppShell />
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <GuestRoute>
            <LoginPage />
          </GuestRoute>
        }
      />
      <Route
        path="/register"
        element={
          <GuestRoute>
            <RegisterPage />
          </GuestRoute>
        }
      />
      <Route
        path="/mot-de-passe-oublie"
        element={
          <GuestRoute>
            <ForgotPasswordPage />
          </GuestRoute>
        }
      />
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route
        path="/formation/niveau"
        element={
          <ProtectedRoute>
            <PlacementPage />
          </ProtectedRoute>
        }
      />
      <Route element={<PrivateShell />}>
        <Route path="/accueil" element={<DashboardPage />} />
        <Route path="/marches" element={<MarketsPage />} />
        <Route path="/trading" element={<TradingPage />} />
        <Route path="/portefeuille" element={<PortfolioPage />} />
        <Route path="/analyse" element={<AnalysisPage />} />
        <Route path="/analyse-fondamentale" element={<FundamentalAnalysisPage />} />
        <Route path="/ia" element={<IaLayout />}>
          <Route index element={<IaDashboard />} />
          <Route path="prediction" element={<PredictionPage />} />
          <Route path="sentiment" element={<SentimentPage />} />
          <Route path="agent" element={<AgentPage />} />
          <Route path="backtest" element={<BacktestPage />} />
        </Route>
        <Route path="/stress-testing" element={<StressPage />} />
        <Route path="/actuariat" element={<ActuarialLayout />}>
          <Route index element={<ActuarialDashboard />} />
          <Route path="risque" element={<RiskAnalyticsPage />} />
          <Route path="stochastique" element={<StochasticPage />} />
          <Route path="obligations" element={<FixedIncomePage />} />
          <Route path="optimisation" element={<OptimizationPage />} />
          <Route path="pertes" element={<LossModelingPage />} />
          <Route path="laboratoire" element={<ModelLabPage />} />
        </Route>
        <Route path="/formation" element={<RoomsPage />} />
        <Route path="/formation/salle/:runId" element={<RoomPage />} />
        <Route path="/formation/theme/:theme" element={<ThematicFormationPage />} />
        <Route path="/salles-de-jeu" element={<ArcadePage />} />
        <Route path="/salles-de-jeu/strategie" element={<StrategyRoomsPage />} />
        <Route path="/salles-de-jeu/strategie/:runId" element={<StrategyRunPage />} />
        <Route path="/salles-de-jeu/evenement/:runId" element={<EventRunPage />} />
        <Route path="/salles-de-jeu/ia/:runId" element={<AiRunPage />} />
        <Route path="/salles-de-jeu/temps-reel" element={<MultiplayerLobbyPage />} />
        <Route path="/salles-de-jeu/temps-reel/:roomId" element={<MultiplayerRoomPage />} />
        <Route path="/classement" element={<ClassementPage />} />
        <Route path="/administration" element={<AdminLayout />}>
          <Route index element={<AdminDashboard />} />
          <Route path="utilisateurs" element={<AdminUsers />} />
          <Route path="marches" element={<AdminMarkets />} />
          <Route path="formation" element={<AdminFormation />} />
          <Route path="scenarios" element={<AdminScenarios />} />
          <Route path="parametres" element={<AdminSettings />} />
          <Route path="modeles" element={<AdminModels />} />
          <Route path="resultats" element={<AdminResults />} />
          <Route path="audit" element={<AdminAudit />} />
        </Route>
      </Route>
    </Routes>
  );
}
