import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import Mascot, { FRAME_MS } from "./Mascot";

const shown = () =>
  [...screen.getByTestId("mascot").querySelectorAll("img")]
    .filter((img) => getComputedStyle(img).visibility !== "hidden")
    .map((img) => img.dataset.frame);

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
  });

  it("keeps its mouth closed while the assistant isn't answering", () => {
    render(<Mascot talking={false} />);
    act(() => vi.advanceTimersByTime(FRAME_MS * 3));
    expect(shown()).toEqual(["closed"]);
  });

  it("opens and closes its mouth while the answer streams, then stops closed", () => {
    const { rerender } = render(<Mascot talking />);
    expect(shown()).toEqual(["closed"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["open"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["closed"]);
    act(() => vi.advanceTimersByTime(FRAME_MS));
    expect(shown()).toEqual(["open"]);

    rerender(<Mascot talking={false} />);
    expect(shown()).toEqual(["closed"]);
  });

  it("peeks from the corner while idle and pops out to talk", () => {
    const body = () => getComputedStyle(screen.getByTestId("mascot-body")).transform;
    const { rerender } = render(<Mascot talking={false} />);
    expect(body()).toMatch(/translateY\([1-9]\d*%\)/);

    rerender(<Mascot talking />);
    expect(body()).toBe("translateY(0%)");

    rerender(<Mascot talking={false} />);
    expect(body()).toMatch(/translateY\([1-9]\d*%\)/);
  });

  it("stays still for people who ask for reduced motion", () => {
    preferReducedMotion(true);
    render(<Mascot talking />);
    act(() => vi.advanceTimersByTime(FRAME_MS * 3));
    expect(shown()).toEqual(["closed"]);
  });

  it("is hidden from screen readers", () => {
    render(<Mascot talking={false} />);
    expect(screen.getByTestId("mascot")).toHaveAttribute("aria-hidden", "true");
  });
});
