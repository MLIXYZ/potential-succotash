import { useState } from "react";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Chip from "@mui/material/Chip";
import Collapse from "@mui/material/Collapse";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import CheckCircleRounded from "@mui/icons-material/CheckCircleRounded";
import ExpandMoreRounded from "@mui/icons-material/ExpandMoreRounded";
import LinkRounded from "@mui/icons-material/LinkRounded";
import ManageSearchRounded from "@mui/icons-material/ManageSearchRounded";
import RemoveCircleOutlineRounded from "@mui/icons-material/RemoveCircleOutlineRounded";
import { radius } from "../theme";
import AnswerMarkdown from "./AnswerMarkdown";
import { iconBadge, lookupIcon } from "./lookupIcons";
import MapCard from "./MapCard";
import ResponseTimingsBar from "./ResponseTimings";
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

// What the assistant looked up for this answer, folded away by default: a
// full-width bar that opens into the list, one icon per kind of lookup.
function LookupHistory({ steps }: { steps: LookupStep[] }) {
  const [open, setOpen] = useState(false);
  const count = steps.length === 1 ? "1 lookup" : `${steps.length} lookups`;

  return (
    <Paper variant="outlined" sx={{ borderRadius: `${radius.card}px`, overflow: "hidden" }}>
      <ButtonBase
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        sx={{
          width: "100%",
          justifyContent: "flex-start",
          gap: 1,
          px: 2,
          py: 1,
          color: "text.secondary",
          "&:hover, &.Mui-focusVisible": { bgcolor: "#F6F4FA" },
        }}
      >
        <ManageSearchRounded fontSize="small" color="primary" />
        <Typography variant="body2" sx={{ flex: "1 1 auto", textAlign: "left" }}>
          Used {count}
        </Typography>
        <ExpandMoreRounded
          aria-hidden
          sx={{
            transition: "transform 0.15s",
            transform: open ? "rotate(180deg)" : "none",
            "@media (prefers-reduced-motion: reduce)": { transition: "none" },
          }}
        />
      </ButtonBase>
      <Collapse in={open} unmountOnExit>
        <Stack component="ol" spacing={1} sx={{ listStyle: "none", m: 0, px: 2, pt: 0.5, pb: 1.5 }}>
          {steps.map((step, i) => (
            <Stack
              key={i}
              component="li"
              direction="row"
              spacing={1.5}
              sx={{ alignItems: "center", overflowWrap: "anywhere" }}
            >
              <Box sx={iconBadge}>{lookupIcon(step.label)}</Box>
              <Typography variant="body2" color="text.secondary" sx={{ flex: "1 1 auto" }}>
                {step.url && isWebUrl(step.url) ? (
                  <Link href={step.url} target="_blank" rel="noopener noreferrer" color="inherit">
                    {step.label}
                  </Link>
                ) : (
                  step.label
                )}
                {!step.ok && " (nothing usable came back)"}
              </Typography>
              {step.ok ? (
                <CheckCircleRounded fontSize="small" color="success" aria-label="Worked" />
              ) : (
                <RemoveCircleOutlineRounded
                  fontSize="small"
                  sx={{ color: "text.disabled" }}
                  aria-label="Nothing found"
                />
              )}
            </Stack>
          ))}
        </Stack>
      </Collapse>
    </Paper>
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
          borderRadius: `${radius.card}px ${radius.card}px ${radius.tail}px ${radius.card}px`,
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
          borderRadius: `${radius.card}px ${radius.card}px ${radius.card}px ${radius.tail}px`,
        }}
      >
        <AnswerMarkdown text={message.text} />
      </Paper>

      {message.timings && <ResponseTimingsBar timings={message.timings} />}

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
              icon={<LinkRounded />}
              clickable
              size="small"
            />
          ))}
        </Stack>
      )}
    </Stack>
  );
}
