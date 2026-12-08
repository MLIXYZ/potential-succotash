import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { ChatError, sendMessage as realSendMessage } from "./api";

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  sendMessage: vi.fn(),
}));

const sendMessage = vi.mocked(realSendMessage);

async function ask(question: string) {
  await userEvent.type(screen.getByLabelText("Ask a question"), `${question}{Enter}`);
}

describe("App", () => {
  beforeEach(() => {
    sendMessage.mockReset();
  });

  it("starts with a greeting and ideas, then moves to the conversation", async () => {
    sendMessage.mockResolvedValue({ answer: "The library is open." });
    render(<App />);

    expect(screen.getByRole("heading", { level: 1, name: /^Good / })).toBeInTheDocument();
    const [idea] = screen.getAllByRole("button", { name: /\?$/ });
    const question = idea.textContent ?? "";
    await userEvent.click(idea);

    expect(sendMessage).toHaveBeenCalledWith(
      question,
      [],
      expect.any(AbortSignal),
      expect.any(Function),
      expect.any(Function),
    );
    expect(await screen.findByText("The library is open.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Good / })).not.toBeInTheDocument();
    expect(screen.getByText(/AI answers/)).toBeInTheDocument();
    expect(screen.getByLabelText("Ask a question")).toHaveFocus();
    expect(document.querySelector("[aria-live=polite]")).toHaveTextContent(
      "Answer: The library is open.",
    );
  });

  it("shows the question, then the answer with its sources", async () => {
    sendMessage.mockResolvedValue({
      answer: "The library is open.",
      sources: [{ title: "Library", url: "https://library.sfsu.edu/" }],
    });
    render(<App />);

    await ask("library hours?");

    expect(screen.getByText("library hours?")).toBeInTheDocument();
    expect(await screen.findByText("The library is open.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Library" })).toBeInTheDocument();
    expect(sendMessage).toHaveBeenCalledWith(
      "library hours?",
      [],
      expect.any(AbortSignal),
      expect.any(Function),
      expect.any(Function),
    );
  });

  it("has the mascot think until the answer starts, talk through it, then rest", async () => {
    let stream: (text: string) => void = () => {};
    let finish: (reply: { answer: string }) => void = () => {};
    sendMessage.mockImplementation((_message, _previous, _signal, onText) => {
      stream = (text) => onText?.(text);
      return new Promise((resolve) => {
        finish = resolve;
      });
    });
    render(<App />);
    const mood = () => screen.getByTestId("mascot").dataset.mood;
    expect(mood()).toBe("idle");

    await ask("library hours?");
    expect(mood()).toBe("thinking");

    act(() => stream("The library"));
    expect(mood()).toBe("talking");

    await act(async () => finish({ answer: "The library is open." }));
    expect(mood()).toBe("idle");
  });

  it("shows the answer as it streams in, then the final reply", async () => {
    let finish: (reply: { answer: string }) => void = () => {};
    sendMessage.mockImplementation((_message, _previous, _signal, onText) => {
      onText?.("The library");
      return new Promise((resolve) => {
        finish = resolve;
      });
    });
    render(<App />);

    await ask("library hours?");

    expect(await screen.findByText("The library")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Assistant is typing" })).not.toBeInTheDocument();

    finish({ answer: "The library is open." });

    expect(await screen.findByText("The library is open.")).toBeInTheDocument();
    expect(screen.queryByText("The library")).not.toBeInTheDocument();
  });

  it("shows what the assistant is looking up until the answer arrives", async () => {
    let finish: (reply: { answer: string }) => void = () => {};
    sendMessage.mockImplementation((_message, _previous, _signal, _onText, onStatus) => {
      onStatus?.("Searching sfsu.edu for “transcript”");
      onStatus?.("Reading www.sfsu.edu/departments/registrar/transcripts");
      return new Promise((resolve) => {
        finish = resolve;
      });
    });
    render(<App />);

    await ask("how do I order a transcript?");

    const status = await screen.findByRole("status", { name: "Assistant is looking something up" });
    expect(status).toHaveTextContent("Searching sfsu.edu for “transcript”");
    expect(status).toHaveTextContent("Reading www.sfsu.edu/departments/registrar/transcripts");

    finish({ answer: "Order through the Registrar." });

    expect(await screen.findByText("Order through the Registrar.")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows the ChatError message when the request fails", async () => {
    sendMessage.mockRejectedValue(new ChatError("The assistant is temporarily unavailable."));
    render(<App />);

    await ask("anything");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The assistant is temporarily unavailable.",
    );
  });

  it("shows a generic message for unexpected errors", async () => {
    sendMessage.mockRejectedValue(new Error("boom"));
    render(<App />);

    await ask("anything");

    expect(await screen.findByRole("alert")).toHaveTextContent("Unexpected error");
  });
});
