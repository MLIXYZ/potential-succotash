import { useEffect, useState, type ReactElement } from "react";
import Box from "@mui/material/Box";
import List from "@mui/material/List";
import ListItemButton from "@mui/material/ListItemButton";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import EventRounded from "@mui/icons-material/EventRounded";
import PlaceRounded from "@mui/icons-material/PlaceRounded";
import AssignmentRounded from "@mui/icons-material/AssignmentRounded";
import SupportAgentRounded from "@mui/icons-material/SupportAgentRounded";
import NorthEastRounded from "@mui/icons-material/NorthEastRounded";
import { radius } from "../theme";
import Composer from "./Composer";

/** "Good morning" 5am–noon, "Good afternoon" noon–5pm, "Good evening" otherwise. */
export function greetingFor(date: Date): string {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return "Good morning";
  if (hour >= 12 && hour < 17) return "Good afternoon";
  return "Good evening";
}

// Ideas for what to ask, by topic; each visit shows a couple. Taken from the team's
// evaluation set (evaluation/questions.csv): the dates and places are in the
// collected pages; the how-to questions are answered by looking up sfsu.edu.
export const SUGGESTIONS: { icon: ReactElement; questions: string[] }[] = [
  {
    icon: <EventRounded fontSize="small" />,
    questions: [
      "When are fall 2026 final exams?",
      "When do spring 2027 classes start?",
      "When is spring break in 2027?",
      "What is the last day of classes this fall?",
    ],
  },
  {
    icon: <PlaceRounded fontSize="small" />,
    questions: [
      "Where is the library?",
      "How do I get to the Mashouf Wellness Center?",
      "Where is the Cesar Chavez Student Center?",
      "Where is the student health center?",
    ],
  },
  {
    icon: <AssignmentRounded fontSize="small" />,
    questions: [
      "How do I withdraw from a class?",
      "How do I request an official transcript?",
      "How do I apply for graduation?",
    ],
  },
  {
    icon: <SupportAgentRounded fontSize="small" />,
    questions: [
      "What is SFSU's main phone number?",
      "How do I apply for financial aid?",
      "Where can I get tutoring?",
      "How do I get counseling or mental health support on campus?",
    ],
  },
];

export const IDEA_COUNT = 2;

const pick = <T,>(items: T[]) => items[Math.floor(Math.random() * items.length)];

function shuffle<T>(items: T[]): T[] {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

// Re-check the time each minute, so a tab left open past noon says so.
function useGreeting() {
  const [greeting, setGreeting] = useState(() => greetingFor(new Date()));
  useEffect(() => {
    const id = setInterval(() => setGreeting(greetingFor(new Date())), 60_000);
    return () => clearInterval(id);
  }, []);
  return greeting;
}

export interface StartScreenProps {
  onSend: (text: string) => void;
  disabled: boolean;
}

/** The empty chat: a greeting, the question box in the middle, and ideas. */
export default function StartScreen({ onSend, disabled }: StartScreenProps) {
  const greeting = useGreeting();
  // Two ideas from two different topics, chosen once per visit so they don't
  // reshuffle on every render.
  const [ideas] = useState(() =>
    shuffle(SUGGESTIONS)
      .slice(0, IDEA_COUNT)
      .map(({ icon, questions }) => ({ icon, question: pick(questions) })),
  );

  return (
    <Stack
      spacing={3}
      sx={{ flex: "1 1 auto", justifyContent: "center", alignItems: "center", py: 4 }}
    >
      <Box sx={{ textAlign: "center" }}>
        {/* The gator badge, same picture as the favicon (public/icon-192.png).
            Decorative: the greeting under it is the heading. */}
        <Box
          component="img"
          src="/icon-192.png"
          alt=""
          width={96}
          height={96}
          sx={{ display: "block", mx: "auto", mb: 1.5 }}
        />
        <Typography
          variant="h1"
          component="h1"
          color="primary"
          sx={{ fontSize: { xs: 30, sm: 38 } }}
        >
          {greeting}
        </Typography>
        <Typography color="text.secondary" sx={{ mt: 1 }}>
          What would you like to know about SFSU?
        </Typography>
      </Box>

      <Composer onSend={onSend} disabled={disabled} placement="center" autoFocus>
        {/* One idea per line, like a menu under the box. Composer hides them
            once the student starts typing; asking anything removes this page. */}
        <List
          aria-label="Suggested questions"
          disablePadding
          sx={{ mt: 1.5, maxWidth: 760, mx: "auto" }}
        >
          {ideas.map(({ icon, question }, i) => (
            <ListItemButton
              key={question}
              disabled={disabled}
              divider={i < ideas.length - 1}
              onClick={() => onSend(question)}
              sx={{
                gap: 1.5,
                px: 1.5,
                py: 1,
                borderRadius: `${radius.control}px`,
                borderColor: "#E9E4F2",
                color: "text.secondary",
                "&:hover, &.Mui-focusVisible": { bgcolor: "#F6F4FA", color: "primary.main" },
                "&.Mui-focusVisible": {
                  outline: "2px solid",
                  outlineColor: "primary.main",
                  outlineOffset: -2,
                },
              }}
            >
              <Box sx={{ display: "flex", color: "primary.main" }} aria-hidden>
                {icon}
              </Box>
              <Typography variant="body1" sx={{ flex: "1 1 auto", color: "inherit" }}>
                {question}
              </Typography>
              <NorthEastRounded fontSize="small" sx={{ color: "text.disabled" }} aria-hidden />
            </ListItemButton>
          ))}
        </List>
      </Composer>
    </Stack>
  );
}
