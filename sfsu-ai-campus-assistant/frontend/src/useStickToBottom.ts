import { useCallback, useEffect, useRef } from "react";

// Within this many pixels of the bottom counts as "at the bottom".
const NEAR_BOTTOM = 80;

const reducedMotion = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Keeps the page scrolled to the bottom as the conversation grows, the way chat
 * apps do. It scrolls the whole page to its end rather than a marker into view:
 * the composer is sticky, so lining a marker up with the bottom of the window
 * left the newest lines hidden behind it. A ResizeObserver on the content
 * follows growth that no state change announces, like a map card loading or
 * text streaming in.
 *
 * Scrolling up to reread stops the following; coming back near the bottom, or
 * calling scrollToBottom (on send), starts it again.
 */
export function useStickToBottom<T extends HTMLElement>(smooth: boolean) {
  const pinned = useRef(true);
  const smoothRef = useRef(smooth);
  smoothRef.current = smooth;

  const scrollToBottom = useCallback((behavior?: ScrollBehavior) => {
    pinned.current = true;
    const el = document.scrollingElement ?? document.documentElement;
    window.scrollTo({
      top: el.scrollHeight,
      behavior: behavior ?? (smoothRef.current && !reducedMotion() ? "smooth" : "auto"),
    });
  }, []);

  // Only the reader scrolling up unpins. Our own scrolls only go down, and
  // content growing doesn't move scrollTop, so neither can unpin by mistake.
  useEffect(() => {
    const el = document.scrollingElement ?? document.documentElement;
    let lastTop = el.scrollTop;
    const onScroll = () => {
      const top = el.scrollTop;
      const fromBottom = el.scrollHeight - el.clientHeight - top;
      if (fromBottom <= NEAR_BOTTOM) pinned.current = true;
      else if (top < lastTop) pinned.current = false;
      lastTop = top;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // A callback ref, not an effect on mount: the conversation isn't on the page
  // until the first question (the start screen shows instead), so watching
  // has to start whenever the element appears, and stop when it goes.
  const observer = useRef<ResizeObserver | null>(null);
  const contentRef = useCallback(
    (content: T | null) => {
      observer.current?.disconnect();
      observer.current = null;
      if (!content || typeof ResizeObserver === "undefined") return;
      observer.current = new ResizeObserver(() => {
        if (pinned.current) scrollToBottom();
      });
      observer.current.observe(content);
    },
    [scrollToBottom],
  );
  useEffect(() => () => observer.current?.disconnect(), []);

  return { contentRef, scrollToBottom };
}
