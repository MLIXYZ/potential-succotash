import { useState } from "react";
import ButtonBase from "@mui/material/ButtonBase";
import Chip from "@mui/material/Chip";
import Collapse from "@mui/material/Collapse";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import AnswerMarkdown from "./AnswerMarkdown";
import MapCard from "./MapCard";
import type { ChatMessage, LookupStep } from "../types";

// Only link http(s) URLs: sources come from scraped data, and a javascript:
// URL in a chip would run script when clicked.
const isWebUrl = (url: string) => /^https?:\/\//i.test(url);

const bubble = {
  px: 2,
  py: 1.5,
  lineHeight: 1.5,
  whiteSpace: "pre-wrap",
  overflowWrap: "anywhere",
};

// What the assistant looked up for this answer, folded away by default.
function LookupHistory({ steps }: { steps: LookupStep[] }) {
  const [open, setOpen] = useState(false);
  const count = steps.length === 1 ? "1 lookup" : `${steps.length} lookups`;

  return (
    <div>
      <ButtonBase
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        sx={{ gap: 0.75, px: 1, py: 0.5, borderRadius: 2, color: "text.secondary" }}
      >
        <Typography variant="body2">Used {count}</Typography>
        <Typography
          component="span"
          aria-hidden
          sx={{
            fontSize: 12,
            transition: "transform 0.15s",
            transform: open ? "rotate(180deg)" : "none",
            "@media (prefers-reduced-motion: reduce)": { transition: "none" },
          }}
        >
          ▾
        </Typography>
      </ButtonBase>
      <Collapse in={open} unmountOnExit>
        <Stack
          component="ol"
          spacing={0.5}
          sx={{ listStyle: "none", m: 0, mt: 0.5, pl: 1.5, borderLeft: 2, borderColor: "divider" }}
        >
          {steps.map((step, i) => (
            <Stack
              key={i}
              component="li"
              direction="row"
              spacing={1}
              sx={{ alignItems: "baseline", overflowWrap: "anywhere" }}
            >
              <Typography
                component="span"
                variant="body2"
                color={step.ok ? "success.main" : "text.disabled"}
                aria-label={step.ok ? "Worked" : "Nothing found"}
                sx={{ width: 14, flexShrink: 0, textAlign: "center" }}
              >
                {step.ok ? "✓" : "–"}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                {step.url && isWebUrl(step.url) ? (
                  <Link href={step.url} target="_blank" rel="noopener noreferrer" color="inherit">
                    {step.label}
                  </Link>
                ) : (
                  step.label
                )}
                {!step.ok && " (nothing usable came back)"}
              </Typography>
            </Stack>
          ))}
        </Stack>
      </Collapse>
    </div>
  );
}

export default function Message({ message }: { message: ChatMessage }) {
  if (message.role === "user") {
    return (
      <Paper
        sx={{
          ...bubble,
          alignSelf: "flex-end",
          maxWidth: { xs: "100%", sm: "80%" },
          bgcolor: "primary.main",
          color: "primary.contrastText",
          borderRadius: "16px 16px 4px 16px",
        }}
      >
        {message.text}
      </Paper>
    );
  }

  const sources = (message.sources ?? []).filter((s) => isWebUrl(s.url));
  const steps = message.steps ?? [];

  return (
    <Stack spacing={1.5} sx={{ alignSelf: "flex-start", width: "100%", maxWidth: { sm: "90%" } }}>
      {steps.length > 0 && <LookupHistory steps={steps} />}

      <Paper
        variant="outlined"
        sx={{
          ...bubble,
          alignSelf: "flex-start",
          lineHeight: 1.6,
          // Markdown makes its own paragraphs and line breaks.
          whiteSpace: "normal",
          borderRadius: "16px 16px 16px 4px",
        }}
      >
        <AnswerMarkdown text={message.text} />
      </Paper>

      {message.location && <MapCard location={message.location} />}

      {sources.length > 0 && (
        <Stack direction="row" useFlexGap sx={{ flexWrap: "wrap", alignItems: "center", gap: 1 }}>
          <Typography variant="body2" color="text.secondary">
            Sources
          </Typography>
          {sources.map((s) => (
            <Chip
              key={s.url}
              label={s.title}
              component="a"
              href={s.url}
              target="_blank"
              rel="noopener noreferrer"
              clickable
              size="small"
            />
          ))}
        </Stack>
      )}
    </Stack>
  );
}
