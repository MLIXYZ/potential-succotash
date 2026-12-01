import { Navigate, Route, Routes } from "react-router-dom";
import App from "./App";
import AuthPage from "./auth/AuthPage";
import { GuestOnly, RequireAuth } from "./auth/RouteGuards";

// The whole URL map in one place:
//   /      sign-in page (signed-in users are forwarded to /chat)
//   /chat  the assistant (signed-out users are forwarded to /)
// It lives apart from main.tsx so tests can mount it inside a MemoryRouter.
export default function AppRoutes() {
  return (
    <Routes>
      <Route
        path="/"
        element={
          <GuestOnly>
            <AuthPage />
          </GuestOnly>
        }
      />
      <Route
        path="/chat"
        element={
          <RequireAuth>
            <App />
          </RequireAuth>
        }
      />
      {/* Unknown URLs land on the home page instead of a blank screen. */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
