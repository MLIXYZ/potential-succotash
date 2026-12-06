import { describe, expect, it } from "vitest";
import { splitLinks } from "./linkify";

const links = (text: string) =>
  splitLinks(text)
    .filter((p) => p.kind !== "text")
    .map((p) => ("href" in p ? [p.text, p.href] : []));

describe("splitLinks", () => {
  it("links US phone numbers in common formats", () => {
    expect(links("Call (415) 338-1111 today")).toEqual([["(415) 338-1111", "tel:+14153381111"]]);
    expect(links("415-338-1111")).toEqual([["415-338-1111", "tel:+14153381111"]]);
    expect(links("415.338.1111")).toEqual([["415.338.1111", "tel:+14153381111"]]);
    expect(links("+1 415 338 1111")).toEqual([["+1 415 338 1111", "tel:+14153381111"]]);
    expect(links("1-800-555-0199")).toEqual([["1-800-555-0199", "tel:+18005550199"]]);
    expect(links("415-338-2222 ext. 45")).toEqual([
      ["415-338-2222 ext. 45", "tel:+14153382222;ext=45"],
    ]);
  });

  it("links emails", () => {
    expect(links("Email registrar@sfsu.edu.")).toEqual([
      ["registrar@sfsu.edu", "mailto:registrar@sfsu.edu"],
    ]);
  });

  it("links URLs without swallowing punctuation or citations", () => {
    expect(links("See https://www.sfsu.edu/.")).toEqual([
      ["https://www.sfsu.edu/", "https://www.sfsu.edu/"],
    ]);
    expect(links("(https://library.sfsu.edu/hours)")).toEqual([
      ["https://library.sfsu.edu/hours", "https://library.sfsu.edu/hours"],
    ]);
    expect(links("at https://sfsu.edu/dates[1] now")).toEqual([
      ["https://sfsu.edu/dates", "https://sfsu.edu/dates"],
    ]);
    expect(links("https://en.wikipedia.org/wiki/Foo_(bar)")).toEqual([
      ["https://en.wikipedia.org/wiki/Foo_(bar)", "https://en.wikipedia.org/wiki/Foo_(bar)"],
    ]);
    expect(links("visit www.sfsu.edu, then")).toEqual([["www.sfsu.edu", "https://www.sfsu.edu"]]);
  });

  it("leaves dates, years, citations and plain numbers alone", () => {
    for (const text of [
      "Classes begin Aug 24, 2026 [1].",
      "Finals are 2026-12-12 to 2026-12-18.",
      "Student ID 912345678 and room 1600.",
      "javascript:alert(1)",
      "http://localhost",
    ]) {
      expect(links(text)).toEqual([]);
    }
  });

  it("keeps all the original text", () => {
    const text = "Call (415) 338-1111 or email a@sfsu.edu, see https://sfsu.edu/.";
    expect(
      splitLinks(text)
        .map((p) => p.text)
        .join(""),
    ).toBe(text);
  });
});
