import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { act, render } from "@testing-library/react";
import { useStickToBottom } from "./useStickToBottom";

// jsdom has no layout: fake the page's scroll measurements and the observer.
const page = { scrollHeight: 2000, clientHeight: 500, scrollTop: 0 };
let resized: () => void = () => {};
// Every element an observer is watching, and the callback that fires for it.
const watched = new Map<Element, () => void>();

function Harness({ onReady }: { onReady: (scroll: () => void) => void }) {
  const { contentRef, scrollToBottom } = useStickToBottom<HTMLDivElement>(true);
  onReady(scrollToBottom);
  return <div ref={contentRef} />;
}

function scrollTo(top: number) {
  page.scrollTop = top;
  window.dispatchEvent(new Event("scroll"));
}

describe("useStickToBottom", () => {
  let scrollSpy: ReturnType<typeof vi.fn>;
  let scrollToBottom: () => void = () => {};

  beforeEach(() => {
    Object.assign(page, { scrollHeight: 2000, clientHeight: 500, scrollTop: 0 });
    const el = document.scrollingElement ?? document.documentElement;
    for (const key of Object.keys(page) as (keyof typeof page)[]) {
      Object.defineProperty(el, key, { configurable: true, get: () => page[key] });
    }
    scrollSpy = vi.fn();
    vi.stubGlobal("scrollTo", scrollSpy);
    vi.stubGlobal(
      "ResizeObserver",
      class {
        cb: () => void;
        constructor(cb: () => void) {
          this.cb = cb;
          resized = cb;
        }
        observe(el: Element) {
          watched.set(el, this.cb);
        }
        disconnect() {
          for (const [el, cb] of watched) if (cb === this.cb) watched.delete(el);
        }
      },
    );
    render(<Harness onReady={(fn) => (scrollToBottom = fn)} />);
  });

  afterEach(() => {
    watched.clear();
    vi.unstubAllGlobals();
  });

  it("scrolls to the very bottom of the page, not just a marker into view", () => {
    act(() => scrollToBottom());
    expect(scrollSpy).toHaveBeenLastCalledWith({ top: 2000, behavior: "smooth" });
  });

  it("follows the content as it grows while the reader is at the bottom", () => {
    page.scrollHeight = 2400;
    act(() => resized());
    expect(scrollSpy).toHaveBeenLastCalledWith({ top: 2400, behavior: "smooth" });
  });

  it("stops following when the reader scrolls up, and resumes near the bottom", () => {
    scrollTo(1500); // at the bottom
    scrollTo(600); // scrolled up to reread
    scrollSpy.mockClear();
    act(() => resized());
    expect(scrollSpy).not.toHaveBeenCalled();

    scrollTo(1450); // back within reach of the bottom
    act(() => resized());
    expect(scrollSpy).toHaveBeenCalled();
  });

  it("jumps back to the bottom on send even after scrolling up", () => {
    scrollTo(1500);
    scrollTo(200);
    act(() => scrollToBottom());
    scrollSpy.mockClear();
    act(() => resized());
    expect(scrollSpy).toHaveBeenCalled();
  });

  it("follows content that appears after the page loads, like the chat after the start screen", () => {
    let show: (on: boolean) => void = () => {};
    function Later() {
      const { contentRef } = useStickToBottom<HTMLDivElement>(true);
      const [on, setOn] = useState(false);
      show = setOn;
      return on ? <div data-testid="later" ref={contentRef} /> : null;
    }
    const { getByTestId } = render(<Later />);
    act(() => show(true));

    const grew = watched.get(getByTestId("later"));
    expect(grew).toBeDefined();
    scrollSpy.mockClear();
    page.scrollHeight = 2600;
    act(() => grew?.());
    expect(scrollSpy).toHaveBeenLastCalledWith({ top: 2600, behavior: "smooth" });
  });
});
