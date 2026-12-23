import { Outlet, Route, Routes } from "react-router-dom";

import { AppLayout } from "./components/AppLayout";
import { RequireAuth } from "./components/RequireAuth";
import { RequireDesktop } from "./components/RequireDesktop";
import { HomeRedirect, RedirectSuperAdmin, RequireLeagueForSuperAdmin, RequireRole } from "./components/RequireRole";
import { LeaguesPage } from "./pages/admin/LeaguesPage";
import { AcceptInvitePage } from "./pages/AcceptInvitePage";
import { BoxscorePage } from "./pages/BoxscorePage";
import { ChangePasswordPage } from "./pages/ChangePasswordPage";
import { GamesListPage } from "./pages/GamesListPage";
import { LifeCardPage } from "./pages/life/LifeCardPage";
import { LifeChallengePage } from "./pages/life/LifeChallengePage";
import { LifeCollectionPage } from "./pages/life/LifeCollectionPage";
import { LifeCreatePage } from "./pages/life/LifeCreatePage";
import { LifeHomePage } from "./pages/life/LifeHomePage";
import { LifeReportPage } from "./pages/life/LifeReportPage";
import { LifeSeasonCardPage, LifeSeasonCollectionPage, LifeSeasonsPage } from "./pages/life/LifeSeasonPages";
import { LeaderboardsPage } from "./pages/LeaderboardsPage";
import { LoginPage } from "./pages/LoginPage";
import { MyTeamPage } from "./pages/MyTeamPage";
import { NewGamePage } from "./pages/NewGamePage";
import { PlayerPage } from "./pages/PlayerPage";
import { PublicLayout } from "./pages/public/PublicLayout";
import { PublicLeaguePage } from "./pages/public/PublicLeaguePage";
import { PublicReportPage } from "./pages/public/PublicReportPage";
import { PublicReportsPage } from "./pages/public/PublicReportsPage";
import { ReportPage } from "./pages/ReportPage";
import { SchedulePage } from "./pages/SchedulePage";
import { ScoreEntryPage } from "./pages/ScoreEntryPage";
import { StandingsPage } from "./pages/StandingsPage";
import { TeamRosterPage } from "./pages/TeamRosterPage";
import { TeamsPage } from "./pages/TeamsPage";
import { LifeAdminPage } from "./pages/life/admin/LifeAdminPage";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/invite/:token" element={<AcceptInvitePage />} />
      <Route path="/p/:slug" element={<PublicLayout />}>
        <Route index element={<PublicLeaguePage />} />
        <Route path="reports" element={<PublicReportsPage />} />
        <Route path="reports/:reportId" element={<PublicReportPage />} />
      </Route>
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/" element={<HomeRedirect />} />
        <Route
          element={
            <RequireLeagueForSuperAdmin>
              <Outlet />
            </RequireLeagueForSuperAdmin>
          }
        >
          <Route path="/games" element={<GamesListPage />} />
          <Route
            path="/games/new"
            element={
              <RedirectSuperAdmin>
                <RequireRole roles={["admin"]}>
                  <RequireDesktop>
                    <NewGamePage />
                  </RequireDesktop>
                </RequireRole>
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/games/:gameId/score-entry"
            element={
              <RedirectSuperAdmin>
                <RequireRole roles={["admin"]}>
                  <RequireDesktop>
                    <ScoreEntryPage />
                  </RequireDesktop>
                </RequireRole>
              </RedirectSuperAdmin>
            }
          />
          <Route path="/games/:gameId/boxscore" element={<BoxscorePage />} />
          <Route path="/reports/:reportId" element={<ReportPage />} />
          <Route path="/leaderboards" element={<LeaderboardsPage />} />
          <Route path="/standings" element={<StandingsPage />} />
          <Route path="/players/:playerId" element={<PlayerPage />} />
          <Route
            path="/life"
            element={
              <RedirectSuperAdmin>
                <LifeHomePage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/games/:gameId"
            element={
              <RedirectSuperAdmin>
                <LifeCardPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/challenge"
            element={
              <RedirectSuperAdmin>
                <LifeChallengePage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/collection"
            element={
              <RedirectSuperAdmin>
                <LifeCollectionPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/seasons"
            element={
              <RedirectSuperAdmin>
                <LifeSeasonsPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/seasons/:characterId"
            element={
              <RedirectSuperAdmin>
                <LifeSeasonCollectionPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/seasons/:characterId/games/:gameId"
            element={
              <RedirectSuperAdmin>
                <LifeSeasonCardPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/seasons/:characterId/report"
            element={
              <RedirectSuperAdmin>
                <LifeReportPage />
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/life/create"
            element={
              <RedirectSuperAdmin>
                <LifeCreatePage />
              </RedirectSuperAdmin>
            }
          />
          <Route path="/teams" element={<TeamsPage />} />
          <Route path="/teams/:teamId" element={<TeamRosterPage />} />
          <Route
            path="/my-team"
            element={
              <RedirectSuperAdmin>
                <RequireRole roles={["power"]}>
                  <MyTeamPage />
                </RequireRole>
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/schedule"
            element={
              <RedirectSuperAdmin>
                <RequireRole roles={["admin"]}>
                  <SchedulePage />
                </RequireRole>
              </RedirectSuperAdmin>
            }
          />
          <Route
            path="/admin/life"
            element={
              <RequireRole roles={["admin"]}>
                <LifeAdminPage />
              </RequireRole>
            }
          />
        </Route>
        <Route path="/account/password" element={<ChangePasswordPage />} />
        <Route
          path="/admin/leagues"
          element={
            <RequireRole roles={["super_admin"]}>
              <LeaguesPage />
            </RequireRole>
          }
        />
        <Route path="*" element={<HomeRedirect />} />
      </Route>
    </Routes>
  );
}
