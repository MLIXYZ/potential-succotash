import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import Box from "@mui/material/Box";
import CircularProgress from "@mui/material/CircularProgress";
import { useAuth } from "./AuthContext";

function Loading() {
  return (
    <Box sx={{ minHeight: "100dvh", display: "grid", placeItems: "center" }}>
      <CircularProgress aria-label="Loading" />
    </Box>
  );
}

// Wraps a page that needs a login. Anyone signed out is sent to the home page,
// which is the sign-in page. `replace` swaps the history entry instead of adding
// one, so the Back button doesn't bounce them straight back into the redirect.
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  return user ? children : <Navigate to="/" replace />;
}

// The mirror image for the sign-in page: someone who is already signed in has
// no reason to see it, so they go straight to the chat. This is also what moves
// a user to /chat right after a successful sign in, since signing in is just
// "user becomes non-null" and this guard reacts to that.
export function GuestOnly({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  return user ? <Navigate to="/chat" replace /> : children;
}
