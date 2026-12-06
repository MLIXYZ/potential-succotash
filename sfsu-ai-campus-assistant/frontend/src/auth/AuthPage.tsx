import { useState } from "react";
import type { FormEvent } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Paper from "@mui/material/Paper";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { AuthError, MOCK_AUTH } from "../api";
import { useAuth } from "./AuthContext";
import Turnstile from "./Turnstile";
import { radius } from "../theme";

const TURNSTILE_SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY;

// Sign in only. There is deliberately no "create account": the project team
// creates every account by hand, so the page has nothing to offer a stranger.
export default function AuthPage() {
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  const [turnstileRound, setTurnstileRound] = useState(0);
  const needsToken = Boolean(TURNSTILE_SITE_KEY) && !MOCK_AUTH;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      await signIn({
        email: email.trim(),
        password,
        ...(needsToken && turnstileToken ? { turnstile_token: turnstileToken } : {}),
      });
      // On success the route guard forwards to /chat, so there is nothing more to do here.
    } catch (err) {
      setError(err instanceof AuthError ? err.message : "Unexpected error. Please try again.");
      setBusy(false);
      if (needsToken) {
        setTurnstileToken(null);
        setTurnstileRound((n) => n + 1);
      }
    }
  }

  return (
    <Box component="main" sx={{ minHeight: "100dvh", display: "grid", placeItems: "center", p: 3 }}>
      <Box
        sx={{ width: "100%", maxWidth: 400, display: "flex", flexDirection: "column", gap: 3.5 }}
      >
        <Box sx={{ textAlign: "center" }}>
          {/* Gold accent bar, always paired with purple per the brand rule. */}
          <Box
            aria-hidden
            sx={{
              width: 56,
              height: 5,
              mx: "auto",
              mb: 1,
              borderRadius: "3px",
              bgcolor: "secondary.main",
            }}
          />
          <Typography variant="h1" color="primary" gutterBottom>
            Campus Assistant
          </Typography>
          <Typography color="text.secondary">
            Ask anything about SFSU. Sign in to get started.
          </Typography>
        </Box>

        <Paper
          component="form"
          variant="outlined"
          onSubmit={onSubmit}
          sx={{
            p: 4,
            borderRadius: `${radius.card}px`,
            display: "flex",
            flexDirection: "column",
            gap: 2.25,
          }}
        >
          {MOCK_AUTH && (
            <Alert severity="info" variant="outlined">
              Development mode: any email and password will work.
            </Alert>
          )}

          <TextField
            id="email"
            name="email"
            label="Email"
            type="email"
            placeholder="you@sfsu.edu"
            // "username" is what password managers key on to pair the email
            // with the password field below.
            autoComplete="username"
            required
            fullWidth
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            slotProps={{ htmlInput: { spellCheck: false, maxLength: 254 } }}
          />
          <TextField
            id="password"
            name="password"
            label="Password"
            type="password"
            autoComplete="current-password"
            required
            fullWidth
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 72 } }}
          />

          {error && (
            <Alert severity="error" variant="outlined">
              {error}
            </Alert>
          )}

          {needsToken && TURNSTILE_SITE_KEY && (
            <Turnstile
              key={turnstileRound}
              siteKey={TURNSTILE_SITE_KEY}
              onToken={setTurnstileToken}
            />
          )}

          <Button
            type="submit"
            variant="contained"
            size="large"
            fullWidth
            disabled={busy || (needsToken && !turnstileToken)}
          >
            {busy ? "Signing in..." : "Sign in"}
          </Button>
        </Paper>
      </Box>
    </Box>
  );
}
