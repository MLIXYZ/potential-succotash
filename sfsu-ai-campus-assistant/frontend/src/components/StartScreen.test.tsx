import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import StartScreen, { IDEA_COUNT, SUGGESTIONS, greetingFor } from "./StartScreen";

const at = (hour: number, minute = 0) => new Date(2026, 11, 5, hour, minute);

describe("greetingFor", () => {
  it.each([
    [at(5), "Good morning"],
    [at(11, 59), "Good morning"],
    [at(12), "Good afternoon"],
    [at(16, 59), "Good afternoon"],
    [at(17), "Good evening"],
    [at(23, 30), "Good evening"],
    [at(0), "Good evening"],
    [at(4, 59), "Good evening"],
  ])("%s → %s", (date, greeting) => {
    expect(greetingFor(date)).toBe(greeting);
  });
});

describe("StartScreen", () => {
  it("greets by the time of day and offers two ideas from different topics", () => {
    render(<StartScreen onSend={vi.fn()} disabled={false} />);

    expect(
      screen.getByRole("heading", { level: 1, name: greetingFor(new Date()) }),
    ).toBeInTheDocument();
    const ideas = screen.getAllByRole("button", { name: /\?$/ });
    expect(ideas).toHaveLength(IDEA_COUNT);
    // Each from a different topic.
    const topics = ideas.map((idea) =>
      SUGGESTIONS.findIndex((topic) => topic.questions.includes(idea.textContent ?? "")),
    );
    expect(topics).not.toContain(-1);
    expect(new Set(topics).size).toBe(IDEA_COUNT);
  });

  it("asks a suggested question when it is clicked", async () => {
    const onSend = vi.fn();
    render(<StartScreen onSend={onSend} disabled={false} />);

    const [first] = screen.getAllByRole("button", { name: /\?$/ });
    await userEvent.click(first);

    expect(onSend).toHaveBeenCalledWith(first.textContent);
  });

  it("puts the cursor in the question box", () => {
    render(<StartScreen onSend={vi.fn()} disabled={false} />);
    expect(screen.getByLabelText("Ask a question")).toHaveFocus();
  });

  it("hides the ideas once the student starts typing their own question", async () => {
    render(<StartScreen onSend={vi.fn()} disabled={false} />);
    expect(screen.getByRole("list", { name: "Suggested questions" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Ask a question"), "parking");
    expect(screen.queryByRole("list", { name: "Suggested questions" })).not.toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Ask a question"));
    expect(screen.getByRole("list", { name: "Suggested questions" })).toBeInTheDocument();
  });

  it("leaves the AI fine print for the chat, after the first question", () => {
    render(<StartScreen onSend={vi.fn()} disabled={false} />);
    expect(screen.queryByText(/AI answers/)).not.toBeInTheDocument();
  });
});
