import { useEffect, useRef, useState } from "react";
import Alert from "@mui/material/Alert";
import AppBar from "@mui/material/AppBar";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import CircularProgress from "@mui/material/CircularProgress";
import Container from "@mui/material/Container";
import Paper from "@mui/material/Paper";
import Stack from "@mui/material/Stack";
import Toolbar from "@mui/material/Toolbar";
import Typography from "@mui/material/Typography";
import { keyframes } from "@mui/material/styles";
import CheckCircleRounded from "@mui/icons-material/CheckCircleRounded";
import LogoutRounded from "@mui/icons-material/LogoutRounded";
import ManageSearchRounded from "@mui/icons-material/ManageSearchRounded";
import { sendMessage, ChatError, isAbort } from "./api";
import { useAuth } from "./auth/AuthContext";
import Message from "./components/Message";
import Composer from "./components/Composer";
import { iconBadge, lookupIcon } from "./components/lookupIcons";
import StartScreen from "./components/StartScreen";
import type { ChatMessage } from "./types";
import { useStickToBottom } from "./useStickToBottom";
import { radius } from "./theme";

// Same corners as an answer bubble: the tail points at the assistant.
const answerCorners = `${radius.card}px ${radius.card}px ${radius.card}px ${radius.tail}px`;

const pulse = keyframes`
  0%, 80%, 100% { opacity: 0.3; }
  40% { opacity: 1; }
`;

// Three pulsing dots while waiting for the answer.
function TypingIndicator() {
  return (
    <Paper
      variant="outlined"
      role="status"
      aria-label="Assistant is typing"
      sx={{
        alignSelf: "flex-start",
        display: "inline-flex",
        gap: "5px",
        p: 2,
        borderRadius: answerCorners,
      }}
    >
      {[0, 0.15, 0.3].map((delay) => (
        <Box
          key={delay}
          sx={{
            width: 8,
            height: 8,
            borderRadius: "50%",
            bgcolor: "divider",
            animation: `${pulse} 1.2s infinite ease-in-out`,
            animationDelay: `${delay}s`,
            "@media (prefers-reduced-motion: reduce)": { animation: "none", opacity: 0.6 },
          }}
        />
      ))}
    </Paper>
  );
}

const shimmer = keyframes`
  0% { background-position: 100% 0; }
  100% { background-position: -100% 0; }
`;

// Lookups in progress, like the dots but saying what is happening: each
// step gets an icon for its kind, finished ones a check, the current one a
// spinner and a moving highlight. As wide as an answer, so labels fit.
function Steps({ steps }: { steps: string[] }) {
  return (
    <Paper
      variant="outlined"
      role="status"
      aria-label="Assistant is looking something up"
      sx={{
        alignSelf: "flex-start",
        width: "100%",
        maxWidth: { sm: "90%" },
        px: 2,
        py: 1.5,
        borderRadius: answerCorners,
      }}
    >
      <Stack direction="row" spacing={1} sx={{ alignItems: "center", mb: 1 }}>
        <ManageSearchRounded fontSize="small" color="primary" />
        <Typography variant="body2" sx={{ fontWeight: 600, color: "text.primary" }}>
          Looking things up
        </Typography>
      </Stack>
      <Stack spacing={1}>
        {steps.map((step, i) => {
          const current = i === steps.length - 1;
          return (
            <Stack key={i} direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
              <Box sx={iconBadge}>{lookupIcon(step)}</Box>
              <Typography
                variant="body2"
                sx={{
                  flex: "1 1 auto",
                  overflowWrap: "anywhere",
                  color: "text.secondary",
                  ...(current && {
                    backgroundImage: (theme) =>
                      `linear-gradient(90deg, ${theme.palette.text.secondary} 40%, ${theme.palette.text.disabled} 50%, ${theme.palette.text.secondary} 60%)`,
                    backgroundSize: "200% 100%",
                    backgroundClip: "text",
                    WebkitBackgroundClip: "text",
                    color: "transparent",
                    animation: `${shimmer} 1.8s linear infinite`,
                    "@media (prefers-reduced-motion: reduce)": {
                      animation: "none",
                      backgroundImage: "none",
                      color: "text.secondary",
                    },
                  }),
                }}
              >
                {step}
              </Typography>
              <Box sx={{ width: 20, display: "flex", justifyContent: "center", flexShrink: 0 }}>
                {current ? (
                  <CircularProgress size={16} thickness={5} aria-label="In progress" />
                ) : (
                  <CheckCircleRounded fontSize="small" color="success" aria-label="Done" />
                )}
              </Box>
            </Stack>
          );
        })}
      </Stack>
    </Paper>
  );
}

// Read by screen readers, not drawn on screen.
const visuallyHidden = {
  position: "absolute",
  width: "1px",
  height: "1px",
  overflow: "hidden",
  clip: "rect(0 0 0 0)",
  whiteSpace: "nowrap",
} as const;

export default function App() {
  const { user, signOut } = useAuth();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  // What the assistant is looking up for the current question, oldest first.
  const [steps, setSteps] = useState<string[]>([]);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  // Smooth scrolling can't keep up with text arriving many times a second.
  // The finished answer, read out by screen readers (the visible text streams
  // in piece by piece, which would be noisy to announce).
  const [announcement, setAnnouncement] = useState("");
  const { contentRef, scrollToBottom } = useStickToBottom<HTMLDivElement>(!streaming);

  // Cancel any in-flight request if the page unmounts.
  useEffect(() => () => abortRef.current?.abort(), []);

  async function handleSend(text: string) {
    // Sending always brings the conversation back to the bottom, even if the
    // reader had scrolled up.
    scrollToBottom();
    setError("");
    setAnnouncement("");
    setMessages((m) => [...m, { role: "user", text }]);
    setLoading(true);

    abortRef.current = new AbortController();
    // The answer's slot in the list, once its first words arrive: later text
    // and the final sources and map replace that same message.
    const index = messages.length + 1;
    let started = false;
    const show = (reply: ChatMessage) => {
      started = true;
      setMessages((m) => [...m.slice(0, index), reply]);
    };
    try {
      const data = await sendMessage(
        text,
        messages,
        abortRef.current.signal,
        (partial) => {
          // Empty means the assistant paused to read a page: back to the dots.
          setStreaming(partial !== "");
          if (partial) show({ role: "assistant", text: partial });
          else setMessages((m) => m.slice(0, index));
        },
        (status) => setSteps((s) => [...s, status]),
      );
      show({
        role: "assistant",
        text: data.answer,
        sources: data.sources ?? [],
        location: data.location,
        steps: data.steps,
      });
      setAnnouncement(`Answer: ${data.answer}`);
    } catch (err) {
      if (isAbort(err)) return;
      // Half an answer is worse than none: drop it and show the error.
      if (started) setMessages((m) => m.slice(0, index));
      setError(err instanceof ChatError ? err.message : "Unexpected error. Please try again.");
    } finally {
      setLoading(false);
      setStreaming(false);
      setSteps([]);
    }
  }

  return (
    <Box sx={{ minHeight: "100dvh", display: "flex", flexDirection: "column" }}>
      <AppBar position="sticky" sx={{ borderBottom: 4, borderColor: "secondary.main" }}>
        <Toolbar>
          <Typography component="span" sx={{ fontSize: 18, fontWeight: 600, flexGrow: 1 }}>
            Campus Assistant
          </Typography>
          {user && (
            <>
              <Typography component="span" sx={{ mr: 2, display: { xs: "none", sm: "block" } }}>
                {user.email}
              </Typography>
              <Button color="inherit" startIcon={<LogoutRounded />} onClick={() => void signOut()}>
                Sign out
              </Button>
            </>
          )}
        </Toolbar>
      </AppBar>

      {/* A new chat starts with the question box in the middle of the page;
          after the first question it moves to the bottom, as usual. */}
      {messages.length === 0 && !loading && !error ? (
        <Container
          component="main"
          maxWidth="md"
          sx={{ flex: "1 1 auto", display: "flex", px: { xs: 2, sm: 3 } }}
        >
          <StartScreen onSend={handleSend} disabled={loading} />
        </Container>
      ) : (
        <>
          <Container
            component="main"
            maxWidth="md"
            sx={{ flex: "1 1 auto", py: { xs: 2.5, sm: 4 }, px: { xs: 2, sm: 3 } }}
          >
            <Typography component="h1" sx={visuallyHidden}>
              Conversation
            </Typography>
            <Stack ref={contentRef} spacing={3.5}>
              {messages.map((m, i) => (
                <Message key={i} message={m} />
              ))}

              {loading &&
                !streaming &&
                (steps.length ? <Steps steps={steps} /> : <TypingIndicator />)}

              {error && (
                <Alert severity="error" variant="outlined" sx={{ alignSelf: "flex-start" }}>
                  {error}
                </Alert>
              )}
            </Stack>
          </Container>

          {/* Mounts as the start screen leaves, so the cursor stays in a
              question box instead of falling back to the top of the page. */}
          <Composer onSend={handleSend} disabled={loading} autoFocus />
        </>
      )}
      <Box aria-live="polite" sx={visuallyHidden}>
        {announcement}
      </Box>
    </Box>
  );
}
