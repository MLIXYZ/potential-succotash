import { useState, type KeyboardEvent, type ReactNode } from "react";
import Box from "@mui/material/Box";
import IconButton from "@mui/material/IconButton";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import ArrowUpwardRounded from "@mui/icons-material/ArrowUpwardRounded";

const MAX = 2000; // matches ChatRequest.max_length on the backend

// A slim pill: one line of text beside a round send button. The text's
// padding makes a line exactly as tall as the button, so with the inset the
// box is SEND_SIZE + 2 * COMPOSER_INSET tall and its radius is half that.
const SEND_SIZE = 40;
// Space between the box's edge and the send button.
const COMPOSER_INSET = 6;
const LINE_HEIGHT = 24;
// The outlined box's border sits outside the inset, so it counts too.
const BORDER = 1;

export interface ComposerProps {
  onSend: (text: string) => void;
  disabled: boolean;
  /** "center" is the start screen: in the page flow, not stuck to the bottom. */
  placement?: "bottom" | "center";
  autoFocus?: boolean;
  /** Shown between the box and the fine print, like suggested questions. */
  children?: ReactNode;
}

export default function Composer({
  onSend,
  disabled,
  placement = "bottom",
  autoFocus = false,
  children,
}: ComposerProps) {
  const [text, setText] = useState("");

  function submit() {
    const value = text.trim();
    if (!value || disabled) return;
    onSend(value);
    setText("");
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    // Enter sends, Shift+Enter adds a line. isComposing skips the Enter that
    // only confirms an IME candidate (Japanese, Chinese, Korean input), which
    // would otherwise send half-typed text.
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <Box
      component={placement === "bottom" ? "footer" : "div"}
      sx={
        placement === "bottom"
          ? {
              position: "sticky",
              bottom: 0,
              // Above anything that scrolls under it (map cards, chips).
              zIndex: 1,
              bgcolor: "background.paper",
              px: { xs: 2, sm: 3 },
              pt: { xs: 1.5, sm: 2 },
              pb: { xs: 2, sm: 3 },
            }
          : { width: "100%" }
      }
    >
      <Paper
        component="form"
        variant="outlined"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        sx={{
          maxWidth: 760,
          mx: "auto",
          p: `${COMPOSER_INSET}px`,
          display: "flex",
          alignItems: "center",
          gap: 1,
          // Outer radius = the round button's radius + the gap around it.
          borderRadius: `${SEND_SIZE / 2 + COMPOSER_INSET + BORDER}px`,
          borderColor: "primary.light",
          "&:focus-within": {
            outline: "2px solid",
            outlineColor: "primary.main",
            outlineOffset: 1,
          },
        }}
      >
        <TextField
          name="q"
          multiline
          fullWidth
          autoFocus={autoFocus}
          minRows={1}
          maxRows={10}
          variant="standard"
          placeholder="Ask about deadlines, buildings, advising, financial aid..."
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          slotProps={{
            input: {
              disableUnderline: true,
              // MUI's default placeholder (black at 42%) is ~3:1, under WCAG's 4.5:1.
              sx: {
                pl: 1.5,
                pr: 0.5,
                py: `${(SEND_SIZE - LINE_HEIGHT) / 2}px`,
                lineHeight: `${LINE_HEIGHT}px`,
                "& textarea::placeholder": { color: "text.secondary", opacity: 1 },
              },
            },
            htmlInput: { "aria-label": "Ask a question", maxLength: MAX, enterKeyHint: "send" },
          }}
        />
        <IconButton
          type="submit"
          aria-label="Send message"
          disabled={disabled || !text.trim()}
          sx={{
            width: SEND_SIZE,
            height: SEND_SIZE,
            flex: "0 0 auto",
            borderRadius: "50%",
            bgcolor: "primary.main",
            color: "primary.contrastText",
            "&:hover": { bgcolor: "primary.dark" },
            "&.Mui-disabled": {
              bgcolor: "primary.main",
              color: "primary.contrastText",
              opacity: 0.45,
            },
          }}
        >
          <ArrowUpwardRounded />
        </IconButton>
      </Paper>
      {/* Ideas to ask go away once the student starts typing their own. */}
      {!text && children}
      {/* Fine print: lighter than other secondary text so it stays out of the
          way, but still 4.7:1 contrast (WCAG AA). One line on laptop-size screens and up;
          tablets and phones are too narrow for that at a readable size, so it wraps.
          Only under the chat's box: the start screen has no answers yet. */}
      {placement === "bottom" && (
        <Typography
          variant="caption"
          component="p"
          sx={{
            mt: 1.25,
            textAlign: "center",
            color: "#7F7169",
            fontSize: "0.8125rem",
            lineHeight: 1.5,
            whiteSpace: { md: "nowrap" },
          }}
        >
          AI answers are written by Claude (Anthropic) using Qwen embedding RAG over SFSU pages and
          can be wrong, so check the source. Subject to{" "}
          <Link
            href="https://www.anthropic.com/legal/aup"
            target="_blank"
            rel="noopener noreferrer"
            color="inherit"
          >
            Anthropic&apos;s Usage Policy
          </Link>
          .
        </Typography>
      )}
    </Box>
  );
}
