import { useEffect, useRef, useState } from "react";
import Box from "@mui/material/Box";
import { keyframes } from "@mui/material/styles";

// How long each mouth shape shows while the assistant is "talking".
export const FRAME_MS = 160;
// One hop while it's thinking: out of the corner and back.
export const BOUNCE_MS = 640;

/**
 * - idle: nothing asked yet, or the answer is done.
 * - thinking: a question was sent and no answer text has arrived yet (it may
 *   be looking things up).
 * - talking: the answer is streaming in.
 */
export type MascotMood = "idle" | "thinking" | "talking";

const FRAMES = [
  { name: "closed", src: "/mascot-closed.webp" },
  { name: "open", src: "/mascot-open.webp" },
  { name: "thinking", src: "/mascot-thinking.webp" },
] as const;
type Frame = (typeof FRAMES)[number]["name"];

// Faces for when someone hovers over it while it's resting. Each is the same
// size as the frames, transparent but for a face drawn over the body's head.
export const FACES = ["angry", "drool", "goofy", "puffed", "uh", "wink"] as const;

/** A face other than the last one, so each hover shows something new. */
function pickFace(last: number | null) {
  const choices = FACES.map((_, i) => i).filter((i) => i !== last);
  return choices[Math.floor(Math.random() * choices.length)];
}

const WIDTH = 158;
const HEIGHT = 264;

// The picture's middle starts on the page's corner, so with the tilt the body
// runs diagonally out of the corner. It's moved out along its body far enough
// that, even resting, the SF on its chest shows.
// Resting it sinks back a little; while talking it pops out further and bobs
// in and out. All are a share of the height.
const OUT = 40;
const IDLE_SINK = 20;
// Hovered while resting: comes up to show off its face.
const HOVER_SINK = 8;
const BOB_SINK = 7;

// Out and back in along its body, one bob per open-close of the mouth.
const bob = keyframes`
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(${BOB_SINK}%); }
`;

// Thinking: hops up out of the corner and drops back, like a ball, easing
// out on the way up and in on the way down.
const bounce = keyframes`
  0%, 100% {
    transform: translateY(8%);
    animation-timing-function: cubic-bezier(0.33, 1, 0.68, 1);
  }
  50% {
    transform: translateY(-6%);
    animation-timing-function: cubic-bezier(0.32, 0, 0.67, 0);
  }
`;

const reducedMotion = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * The mascot peeking out of the bottom-left corner, tilted 45° so its head
 * leans into the page and its body disappears past the corner. Once a
 * question is sent it pops out with a puzzled face and bounces while it
 * thinks; when the answer streams in it bobs in and out and flaps its mouth
 * by swapping between a closed and an open picture. All the pictures are
 * always on the page (all but one hidden), so swapping never waits on a
 * download.
 *
 * Hovering over it while it rests pops it up with a random face.
 *
 * Only on wide screens: narrower ones have no free corner beside the question
 * box. Decorative, so screen readers skip it.
 */
export default function Mascot({ mood }: { mood: MascotMood }) {
  const [open, setOpen] = useState(false);
  const [face, setFace] = useState<number | null>(null);
  const lastFace = useRef<number | null>(null);
  const idle = mood === "idle";
  const hoverFace = idle ? face : null;
  const still = reducedMotion();
  const talking = mood === "talking";
  const shown: Frame = mood === "thinking" ? "thinking" : open ? "open" : "closed";
  const motion = still ? "none" : talking ? "bob" : mood === "thinking" ? "bounce" : "none";
  const animation = {
    none: "none",
    bob: `${bob} ${FRAME_MS * 2}ms ease-in-out infinite`,
    bounce: `${bounce} ${BOUNCE_MS}ms infinite`,
  }[motion];

  useEffect(() => {
    if (!talking || still) {
      setOpen(false);
      return;
    }
    const id = setInterval(() => setOpen((o) => !o), FRAME_MS);
    return () => {
      clearInterval(id);
      setOpen(false);
    };
  }, [talking, still]);

  return (
    <Box
      aria-hidden
      data-testid="mascot"
      data-mood={mood}
      sx={{
        position: "fixed",
        // Centred on the corner; rotating about the middle leans the head up
        // and to the right, into the page, and the feet off it.
        left: -WIDTH / 2,
        bottom: -HEIGHT / 2,
        zIndex: 2,
        width: WIDTH,
        height: HEIGHT,
        transform: `rotate(45deg) translateY(-${OUT}%)`,
        transformOrigin: "50% 50%",
        display: { xs: "none", lg: "block" },
      }}
    >
      {/* Slides along the body: in toward the corner, or out of it. */}
      <Box
        data-testid="mascot-body"
        onMouseEnter={() => {
          const next = pickFace(lastFace.current);
          lastFace.current = next;
          setFace(next);
        }}
        onMouseLeave={() => setFace(null)}
        sx={{
          position: "absolute",
          inset: 0,
          transform: `translateY(${!idle ? 0 : hoverFace === null ? IDLE_SINK : HOVER_SINK}%)`,
          transition: still ? "none" : "transform 250ms cubic-bezier(0.34, 1.56, 0.64, 1)",
        }}
      >
        <Box
          data-motion={motion}
          sx={{
            position: "absolute",
            inset: 0,
            animation,
          }}
        >
          {FRAMES.map(({ name, src }) => (
            <Box
              key={name}
              component="img"
              src={src}
              alt=""
              width={WIDTH}
              height={HEIGHT}
              data-frame={name}
              sx={{
                position: "absolute",
                inset: 0,
                visibility: name === shown ? "visible" : "hidden",
              }}
            />
          ))}
          {FACES.map((name, i) => (
            <Box
              key={name}
              component="img"
              src={`/mascot-face-${name}.webp`}
              alt=""
              width={WIDTH}
              height={HEIGHT}
              data-face={name}
              sx={{
                position: "absolute",
                inset: 0,
                visibility: i === hoverFace ? "visible" : "hidden",
              }}
            />
          ))}
        </Box>
      </Box>
    </Box>
  );
}
