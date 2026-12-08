import { useEffect, useState } from "react";
import Box from "@mui/material/Box";
import { keyframes } from "@mui/material/styles";

// How long each mouth shape shows while the assistant is "talking".
export const FRAME_MS = 160;

const FRAMES = ["/mascot-closed.webp", "/mascot-open.webp"] as const;

const WIDTH = 144;
const HEIGHT = 240;

// The picture's middle sits on the page's corner, so with the tilt the body
// runs diagonally out of the corner and the chest is right at the edge.
// While idle it sinks back along its body until only the head peeks out;
// while talking it bobs in and out by a little.
// Both are a share of the height.
const IDLE_SINK = 20;
const BOB_SINK = 7;

// Out and back in along its body, one bob per open-close of the mouth.
const bob = keyframes`
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(${BOB_SINK}%); }
`;

const reducedMotion = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * The mascot peeking out of the bottom-left corner, tilted 45° so its head
 * leans into the page and its body disappears past the corner. While an
 * answer streams in it pops further out, bobs in and out, and flaps its mouth
 * by swapping between a closed and an open picture. Both pictures are always
 * on the page (one hidden), so swapping never waits on a download.
 *
 * Only on wide screens: narrower ones have no free corner beside the question
 * box. Decorative, so screen readers skip it; it lets clicks pass through.
 */
export default function Mascot({ talking }: { talking: boolean }) {
  const [open, setOpen] = useState(false);
  const still = reducedMotion();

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
      data-talking={talking}
      sx={{
        position: "fixed",
        // Centred on the corner; rotating about the middle leans the head up
        // and to the right, into the page, and the feet off it.
        left: -WIDTH / 2,
        bottom: -HEIGHT / 2,
        zIndex: 2,
        width: WIDTH,
        height: HEIGHT,
        transform: "rotate(45deg)",
        transformOrigin: "50% 50%",
        pointerEvents: "none",
        display: { xs: "none", lg: "block" },
      }}
    >
      {/* Slides along the body: in toward the corner, or out of it. */}
      <Box
        data-testid="mascot-body"
        sx={{
          position: "absolute",
          inset: 0,
          transform: `translateY(${talking ? 0 : IDLE_SINK}%)`,
          transition: still ? "none" : "transform 250ms cubic-bezier(0.34, 1.56, 0.64, 1)",
        }}
      >
        <Box
          sx={{
            position: "absolute",
            inset: 0,
            animation: talking && !still ? `${bob} ${FRAME_MS * 2}ms ease-in-out infinite` : "none",
          }}
        >
          {FRAMES.map((src, i) => (
            <Box
              key={src}
              component="img"
              src={src}
              alt=""
              width={WIDTH}
              height={HEIGHT}
              data-frame={i === 0 ? "closed" : "open"}
              sx={{
                position: "absolute",
                inset: 0,
                visibility: (i === 1) === open ? "visible" : "hidden",
              }}
            />
          ))}
        </Box>
      </Box>
    </Box>
  );
}
