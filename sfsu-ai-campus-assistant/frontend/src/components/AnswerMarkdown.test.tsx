import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import AnswerMarkdown from "./AnswerMarkdown";

describe("AnswerMarkdown", () => {
  it("renders bold and lists instead of showing the asterisks", () => {
    const { container } = render(
      <AnswerMarkdown
        text={"**Fall 2026** starts:\n\n* Aug 19: semester\n* Aug 24: classes [1]"}
      />,
    );
    expect(container.querySelector("strong")).toHaveTextContent("Fall 2026");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(container).not.toHaveTextContent("*");
    expect(container).toHaveTextContent("Aug 24: classes [1]");
  });

  it("links phone numbers, emails and URLs, even inside bold text", () => {
    render(
      <AnswerMarkdown text="Call **(415) 338-1111**, email help@sfsu.edu or see https://sfsu.edu/." />,
    );

    expect(screen.getByRole("link", { name: "(415) 338-1111" })).toHaveAttribute(
      "href",
      "tel:+14153381111",
    );
    const mail = screen.getByRole("link", { name: "help@sfsu.edu" });
    expect(mail).toHaveAttribute("href", "mailto:help@sfsu.edu");
    expect(mail).not.toHaveAttribute("target");

    const web = screen.getByRole("link", { name: "https://sfsu.edu/" });
    expect(web).toHaveAttribute("target", "_blank");
    expect(web).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("keeps Markdown links and doesn't link inside them or inside code", () => {
    render(
      <AnswerMarkdown text="See [the registrar](https://registrar.sfsu.edu/) or run `call 415-338-1111`." />,
    );
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "the registrar" })).toHaveAttribute(
      "href",
      "https://registrar.sfsu.edu/",
    );
  });

  it("drops javascript: links and shows raw HTML as text", () => {
    const { container } = render(
      <AnswerMarkdown text={'[click](javascript:alert(1)) <img src=x onerror="alert(1)">'} />,
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});
