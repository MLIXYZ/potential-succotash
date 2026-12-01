import { useState } from "react";
import type { FormEvent } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { AuthError, MOCK_AUTH } from "../api";
import { useAuth } from "./AuthContext";

type Mode = "signin" | "signup";

const COPY = {
  signin: {
    subtitle: "Ask anything about SFSU. Sign in to get started.",
    submit: "Sign in",
    busy: "Signing in...",
    switchPrompt: "New here?",
    switchAction: "Create an account",
  },
  signup: {
    subtitle: "Create an account to start asking questions.",
    submit: "Create account",
    busy: "Creating account...",
    switchPrompt: "Already have an account?",
    switchAction: "Sign in",
  },
} as const;

export default function AuthPage() {
  const { signIn, signUp } = useAuth();
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const copy = COPY[mode];

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      const creds = { email: email.trim(), password };
      await (mode === "signin" ? signIn(creds) : signUp(creds));
      // On success the AuthGate swaps this page for the app, so there is
      // nothing more to do here.
    } catch (err) {
      setError(err instanceof AuthError ? err.message : "Unexpected error. Please try again.");
      setBusy(false);
    }
  }

  function switchMode() {
    // Clear the error so a "wrong password" message doesn't follow the user
    // onto the other form, but keep what they typed.
    setMode(mode === "signin" ? "signup" : "signin");
    setError("");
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
          <Typography color="text.secondary">{copy.subtitle}</Typography>
        </Box>

        <Paper
          component="form"
          variant="outlined"
          onSubmit={onSubmit}
          sx={{ p: 4, borderRadius: "16px", display: "flex", flexDirection: "column", gap: 2.25 }}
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
            // The two modes need different hints: "current-password" offers a
            // saved login, "new-password" offers to generate and save one.
            autoComplete={mode === "signin" ? "current-password" : "new-password"}
            required
            fullWidth
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            helperText={mode === "signup" ? "8 to 72 characters." : undefined}
            slotProps={{
              htmlInput: { minLength: mode === "signup" ? 8 : undefined, maxLength: 72 },
            }}
          />

          {error && (
            <Alert severity="error" variant="outlined">
              {error}
            </Alert>
          )}

          <Button type="submit" variant="contained" size="large" fullWidth disabled={busy}>
            {busy ? copy.busy : copy.submit}
          </Button>

          <Typography variant="body2" color="text.secondary" sx={{ textAlign: "center" }}>
            {copy.switchPrompt} {/* type="button" so toggling the mode never submits the form. */}
            <Link component="button" type="button" onClick={switchMode} sx={{ fontWeight: 500 }}>
              {copy.switchAction}
            </Link>
          </Typography>
        </Paper>
      </Box>
    </Box>
  );
}
