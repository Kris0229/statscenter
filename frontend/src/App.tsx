import { Navigate, Route, Routes } from "react-router-dom";

import { AppLayout } from "./components/AppLayout";
import { RequireAuth } from "./components/RequireAuth";
import { RequireDesktop } from "./components/RequireDesktop";
import { RequireRole } from "./components/RequireRole";
import { LeaguesPage } from "./pages/admin/LeaguesPage";
import { BoxscorePage } from "./pages/BoxscorePage";
import { GamesListPage } from "./pages/GamesListPage";
import { LeaderboardsPage } from "./pages/LeaderboardsPage";
import { LoginPage } from "./pages/LoginPage";
import { NewGamePage } from "./pages/NewGamePage";
import { PlayerPage } from "./pages/PlayerPage";
import { ReportPage } from "./pages/ReportPage";
import { SchedulePage } from "./pages/SchedulePage";
import { ScoreEntryPage } from "./pages/ScoreEntryPage";
import { StandingsPage } from "./pages/StandingsPage";
import { TeamRosterPage } from "./pages/TeamRosterPage";
import { TeamsPage } from "./pages/TeamsPage";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/games" element={<GamesListPage />} />
        <Route
          path="/games/new"
          element={
            <RequireDesktop>
              <NewGamePage />
            </RequireDesktop>
          }
        />
        <Route
          path="/games/:gameId/score-entry"
          element={
            <RequireDesktop>
              <ScoreEntryPage />
            </RequireDesktop>
          }
        />
        <Route path="/games/:gameId/boxscore" element={<BoxscorePage />} />
        <Route path="/reports/:reportId" element={<ReportPage />} />
        <Route path="/leaderboards" element={<LeaderboardsPage />} />
        <Route path="/standings" element={<StandingsPage />} />
        <Route path="/players/:playerId" element={<PlayerPage />} />
        <Route path="/teams" element={<TeamsPage />} />
        <Route path="/teams/:teamId" element={<TeamRosterPage />} />
        <Route path="/schedule" element={<SchedulePage />} />
        <Route
          path="/admin/leagues"
          element={
            <RequireRole roles={["super_admin"]}>
              <LeaguesPage />
            </RequireRole>
          }
        />
        <Route path="/" element={<Navigate to="/games" replace />} />
      </Route>
    </Routes>
  );
}
