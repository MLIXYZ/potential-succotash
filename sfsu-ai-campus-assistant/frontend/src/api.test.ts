import { describe, expect, it, vi } from "vitest";
import { ChatError, sendMessage } from "./api";
import type { ChatMessage } from "./types";

function mockFetch(impl: () => Promise<Response>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(impl);
}

async function rejection(promise: Promise<unknown>): Promise<Error> {
  try {
    await promise;
  } catch (err) {
    return err as Error;
  }
  throw new Error("expected the promise to reject");
}

describe("sendMessage", () => {
  it("posts the message and returns the parsed body", async () => {
    const body = { answer: "Hi", sources: [] };
    const fetchSpy = mockFetch(async () => new Response(JSON.stringify(body), { status: 200 }));

    await expect(sendMessage("hello")).resolves.toEqual(body);

    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe("/api/chat");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({
      message: "hello",
      history: [],
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
  });

  it("sends the recent conversation as history", async () => {
    const fetchSpy = mockFetch(
      async () => new Response(JSON.stringify({ answer: "Yes" }), { status: 200 }),
    );
    const previous = Array.from({ length: 8 }, (_, i): ChatMessage =>
      i % 2 === 0 ? { role: "user", text: `q${i}` } : { role: "assistant", text: `a${i}` },
    );

    await sendMessage("does it have a pool", previous);

    const sent = JSON.parse(String(fetchSpy.mock.calls[0][1]?.body));
    expect(sent.history).toHaveLength(6);
    expect(sent.history[0]).toEqual({ role: "user", content: "q2" });
    expect(sent.history[5]).toEqual({ role: "assistant", content: "a7" });
  });

  it("maps a 502 to the temporarily-unavailable message", async () => {
    mockFetch(async () => new Response("", { status: 502 }));

    const err = await rejection(sendMessage("q"));
    expect(err).toBeInstanceOf(ChatError);
    expect(err.message).toMatch(/temporarily unavailable/);
  });

  it("maps a 401 to the sign-in-again message", async () => {
    mockFetch(async () => new Response("", { status: 401 }));

    const err = await rejection(sendMessage("q"));
    expect(err).toBeInstanceOf(ChatError);
    expect(err.message).toMatch(/sign in again/);
  });

  it("maps other errors to a generic message", async () => {
    mockFetch(async () => new Response("", { status: 422 }));

    const err = await rejection(sendMessage("q"));
    expect(err).toBeInstanceOf(ChatError);
    expect(err.message).toMatch(/Something went wrong/);
  });

  it("turns a network failure into a ChatError", async () => {
    mockFetch(async () => {
      throw new TypeError("Failed to fetch");
    });

    const err = await rejection(sendMessage("q"));
    expect(err).toBeInstanceOf(ChatError);
    expect(err.message).toMatch(/Can't reach the assistant/);
  });

  it("rethrows an abort unchanged", async () => {
    const abort = new DOMException("Aborted", "AbortError");
    mockFetch(async () => {
      throw abort;
    });

    await expect(sendMessage("q")).rejects.toBe(abort);
  });
});
