import { useState } from "react";
import type { ReactElement } from "react";
import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Collapse from "@mui/material/Collapse";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import ArticleOutlined from "@mui/icons-material/ArticleOutlined";
import AutoAwesomeOutlined from "@mui/icons-material/AutoAwesomeOutlined";
import BoltOutlined from "@mui/icons-material/BoltOutlined";
import ExpandMoreRounded from "@mui/icons-material/ExpandMoreRounded";
import ForumOutlined from "@mui/icons-material/ForumOutlined";
import LanguageOutlined from "@mui/icons-material/LanguageOutlined";
import PlaceOutlined from "@mui/icons-material/PlaceOutlined";
import StorageOutlined from "@mui/icons-material/StorageOutlined";
import TimerOutlined from "@mui/icons-material/TimerOutlined";
import { iconBadge, lookupIcon } from "./lookupIcons";
import type { ResponseTimings, Stage } from "../types";

// "420 ms" under a second, "4.2 s" above.
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.max(0, Math.round(ms))} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

const NOTES: Record<string, string> = {
  browser: "headless browser",
  cache: "cached",
};

function stageIcon(stage: Stage): ReactElement {
  switch (stage.kind) {
    case "rewrite":
      return <ForumOutlined fontSize="small" />;
    case "rag":
      return <StorageOutlined fontSize="small" />;
    case "places":
      return <PlaceOutlined fontSize="small" />;
    case "model":
      return <AutoAwesomeOutlined fontSize="small" />;
    case "browser":
      return <LanguageOutlined fontSize="small" />;
    case "cache":
      return <BoltOutlined fontSize="small" />;
    case "page":
      return <ArticleOutlined fontSize="small" />;
    default:
      return lookupIcon(stage.label);
  }
}

// How long the answer took, under the answer: a quiet "Took 4.2 s" that opens
// into each step (database search, Claude rounds, page reads...) with its time
// and a bar for its share of the wait. Lookups in one round run at the same
// time, so the steps can add up to more than the total.
export default function ResponseTimingsBar({ timings }: { timings: ResponseTimings }) {
  const [open, setOpen] = useState(false);
  const longest = Math.max(1, ...timings.stages.map((s) => s.ms));

  return (
    <Box>
      <ButtonBase
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        disabled={timings.stages.length === 0}
        sx={{
          gap: 0.5,
          px: 1,
          py: 0.25,
          ml: -1,
          borderRadius: 1,
          color: "text.secondary",
          "&:hover, &.Mui-focusVisible": { bgcolor: "#F6F4FA" },
        }}
      >
        <TimerOutlined sx={{ fontSize: 16 }} />
        <Typography variant="caption">Took {formatDuration(timings.totalMs)}</Typography>
        {timings.stages.length > 0 && (
          <ExpandMoreRounded
            aria-hidden
            sx={{
              fontSize: 18,
              transition: "transform 0.15s",
              transform: open ? "rotate(180deg)" : "none",
              "@media (prefers-reduced-motion: reduce)": { transition: "none" },
            }}
          />
        )}
      </ButtonBase>
      <Collapse in={open} unmountOnExit>
        <Stack
          component="ol"
          spacing={1}
          aria-label="Time taken by each step"
          sx={{ listStyle: "none", m: 0, p: 0, pt: 1 }}
        >
          {timings.stages.map((stage, i) => (
            <Stack
              key={i}
              component="li"
              direction="row"
              spacing={1.5}
              sx={{ alignItems: "center" }}
            >
              <Box sx={iconBadge}>{stageIcon(stage)}</Box>
              <Box sx={{ flex: "1 1 auto", minWidth: 0 }}>
                <Typography
                  variant="body2"
                  color="text.secondary"
                  sx={{ overflowWrap: "anywhere" }}
                >
                  {stage.label}
                  {NOTES[stage.kind] && (
                    <Typography component="span" variant="caption" color="text.disabled">
                      {` (${NOTES[stage.kind]})`}
                    </Typography>
                  )}
                </Typography>
                <Box
                  aria-hidden
                  sx={{
                    mt: 0.5,
                    height: 4,
                    borderRadius: 2,
                    bgcolor: "#EFEBF6",
                    overflow: "hidden",
                  }}
                >
                  <Box
                    sx={{
                      height: "100%",
                      width: `${Math.max(2, (stage.ms / longest) * 100)}%`,
                      bgcolor: "primary.main",
                      opacity: 0.6,
                    }}
                  />
                </Box>
              </Box>
              <Typography
                variant="body2"
                color="text.secondary"
                sx={{
                  flexShrink: 0,
                  minWidth: 56,
                  textAlign: "right",
                  fontVariantNumeric: "tabular-nums",
                }}
              >
                {formatDuration(stage.ms)}
              </Typography>
            </Stack>
          ))}
          {timings.serverMs !== undefined && timings.totalMs > timings.serverMs && (
            <Typography component="li" variant="caption" color="text.disabled" sx={{ pl: 5.5 }}>
              Network and display: {formatDuration(timings.totalMs - timings.serverMs)}
            </Typography>
          )}
        </Stack>
      </Collapse>
    </Box>
  );
}
