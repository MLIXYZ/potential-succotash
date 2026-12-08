import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import Mascot, { FACES, FRAME_MS } from "./Mascot";

const visible = () =>
  [...screen.getByTestId("mascot").querySelectorAll("img")].filter(
    (img) => getComputedStyle(img).visibility !== "hidden",
  );
const shown = () => visible().flatMap((img) => img.dataset.frame ?? []);
const face = () => visible().flatMap((img) => img.dataset.face ?? []);
const hover = () => fireEvent.mouseEnter(screen.getByTestId("mascot-body"));
const unhover = () => fireEvent.mouseLeave(screen.getByTestId("mascot-body"));

function preferReducedMotion(reduce: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: reduce && query.includes("reduce"),
    addEventListener() {},
    removeEventListener() {},
  }));
}

describe("Mascot", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    preferReducedMotion(false);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("keeps its mouth closed while the assistant isn't answering", () => {
    render(<Mascot mood="idle" />);
    act(() => vi.advanceTimersByTime(FRAME_MS * 3));
    expect(shown()).toEqual(["closed"]);
  });

  it("opens and closes its mouth while the answer streams, then stops closed", () => {
    const { rerender } = render(<Mascot mood="talking" />);
    expect(shown()).toEqual(["closed"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["open"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["closed"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["open"]);

    rerender(<Mascot mood="idle" />);
    expect(shown()).toEqual(["closed"]);
  });

  it("shows its puzzled face and bounces while thinking, then talks", () => {
    const motion = () =>
      (screen.getByTestId("mascot-body").firstElementChild as HTMLElement).dataset.motion;
    const { rerender } = render(<Mascot mood="thinking" />);
    act(() => vi.advanceTimersByTime(FRAME_MS * 3));
    expect(shown()).toEqual(["thinking"]);
    expect(motion()).toBe("bounce");

    rerender(<Mascot mood="talking" />);
    expect(shown()).toEqual(["closed"]);
    expect(motion()).toBe("bob");
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["open"]);
  });

  it("pops out of the corner to think, as it does to talk", () => {
    const body = () => getComputedStyle(screen.getByTestId("mascot-body")).transform;
    render(<Mascot mood="thinking" />);
    expect(body()).toBe("translateY(0%)");
  });

  it("peeks from the corner while idle and pops out to talk", () => {
    const body = () => getComputedStyle(screen.getByTestId("mascot-body")).transform;
    const { rerender } = render(<Mascot mood="idle" />);
    expect(body()).toMatch(/translateY\([1-9]\d*%\)/);

    rerender(<Mascot mood="talking" />);
    expect(body()).toBe("translateY(0%)");

    rerender(<Mascot mood="idle" />);
    expect(body()).toMatch(/translateY\([1-9]\d*%\)/);
  });

  it("stays still for people who ask for reduced motion", () => {
    preferReducedMotion(true);
    const { rerender } = render(<Mascot mood="talking" />);
    act(() => vi.advanceTimersByTime(FRAME_MS * 3));
    expect(shown()).toEqual(["closed"]);

    // Still shows that it's thinking, just without bouncing.
    rerender(<Mascot mood="thinking" />);
    expect(shown()).toEqual(["thinking"]);
    const inner = screen.getByTestId("mascot-body").firstElementChild as HTMLElement;
    expect(inner.dataset.motion).toBe("none");
  });

  it("pulls a random face when hovered while resting, and drops it after", () => {
    vi.spyOn(Math, "random").mockReturnValue(0);
    const body = () => getComputedStyle(screen.getByTestId("mascot-body")).transform;
    render(<Mascot mood="idle" />);
    const resting = body();
    expect(face()).toEqual([]);

    hover();
    expect(face()).toEqual([FACES[0]]);
    expect(shown()).toEqual(["closed"]);
    expect(body()).not.toBe(resting);

    unhover();
    expect(face()).toEqual([]);
    expect(body()).toBe(resting);
  });

  it("never pulls the same face twice in a row", () => {
    vi.spyOn(Math, "random").mockReturnValue(0);
    render(<Mascot mood="idle" />);
    const seen: string[] = [];
    for (let i = 0; i < 4; i++) {
      hover();
      seen.push(...face());
      unhover();
    }
    expect(seen).toHaveLength(4);
    seen.slice(1).forEach((f, i) => expect(f).not.toBe(seen[i]));
  });

  it("keeps its thinking and talking faces when hovered", () => {
    const { rerender } = render(<Mascot mood="thinking" />);
    hover();
    expect(face()).toEqual([]);
    expect(shown()).toEqual(["thinking"]);

    rerender(<Mascot mood="talking" />);
    expect(face()).toEqual([]);
  });

  it("is hidden from screen readers", () => {
    render(<Mascot mood="idle" />);
    expect(screen.getByTestId("mascot")).toHaveAttribute("aria-hidden", "true");
  });
});
