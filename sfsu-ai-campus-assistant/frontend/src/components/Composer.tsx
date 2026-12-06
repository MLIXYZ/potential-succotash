import { useState, type KeyboardEvent } from "react";
import Box from "@mui/material/Box";
import IconButton from "@mui/material/IconButton";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import ArrowUpwardRounded from "@mui/icons-material/ArrowUpwardRounded";

const MAX = 2000; // matches ChatRequest.max_length on the backend

export interface ComposerProps {
  onSend: (text: string) => void;
  disabled: boolean;
}

export default function Composer({ onSend, disabled }: ComposerProps) {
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
      component="footer"
      sx={{
        position: "sticky",
        bottom: 0,
        // Above anything that scrolls under it (map cards, chips).
        zIndex: 1,
        bgcolor: "background.paper",
        px: { xs: 2, sm: 3 },
        pt: { xs: 1.5, sm: 2 },
        pb: { xs: 2, sm: 3 },
      }}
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
          p: 1.25,
          display: "flex",
          alignItems: "flex-end",
          gap: 1.25,
          borderRadius: 4,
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
          maxRows={10}
          variant="standard"
          placeholder="Ask about deadlines, buildings, advising, financial aid..."
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          slotProps={{
            input: { disableUnderline: true, sx: { px: 1, py: 1.25 } },
            htmlInput: { "aria-label": "Ask a question", maxLength: MAX, enterKeyHint: "send" },
          }}
        />
        <IconButton
          type="submit"
          aria-label="Send message"
          disabled={disabled || !text.trim()}
          sx={{
            width: 44,
            height: 44,
            flex: "0 0 auto",
            borderRadius: 3,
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
      {/* Fine print: lighter and smaller than other secondary text so it
          stays out of the way, but still 4.7:1 contrast (WCAG AA). */}
      <Typography
        variant="caption"
        component="p"
        sx={{
          mt: 1.25,
          textAlign: "center",
          color: "#7F7169",
          fontSize: "0.6875rem",
          lineHeight: 1.5,
          maxWidth: 760,
          mx: "auto",
        }}
      >
        This assistant uses retrieval-augmented generation (RAG): a Qwen embedding model finds SFSU
        pages and Claude, by Anthropic, writes the answer from them. Either step may be inaccurate,
        so check the linked source before relying on an answer. Use is subject to{" "}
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
    </Box>
  );
}
