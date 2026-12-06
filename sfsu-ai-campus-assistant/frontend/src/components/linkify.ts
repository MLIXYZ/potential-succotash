import type { Element, ElementContent, Root } from "hast";

// Finds web addresses, emails and US phone numbers in answer text so they can
// be clicked. rehypeLinkify runs inside react-markdown, which builds React
// elements (never HTML strings), so model text cannot inject markup. Only
// https?:, mailto: and tel: hrefs are ever produced, never javascript:.

export type Piece =
  { kind: "text"; text: string } | { kind: "url" | "email" | "phone"; text: string; href: string };

const URL_RE = String.raw`\bhttps?:\/\/[^\s<>"]+|\bwww\.[^\s<>"]+`;
const EMAIL_RE = String.raw`\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b`;
// (415) 338-1111, 415-338-1111, 415.338.1111, +1 415 338 1111, 1-800-123-4567,
// optionally "ext. 12" / "x12". Requires 3-3-4 grouping so dates and IDs don't match.
const PHONE_RE = String.raw`(?<![\w+])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?:\s?(?:ext\.?|x)\s?\d{1,5})?(?!\w)`;
const LINK_RE = new RegExp(`(${URL_RE})|(${EMAIL_RE})|(${PHONE_RE})`, "gi");

// A URL at the end of a sentence or before a citation keeps none of it:
// "see https://sfsu.edu/." or "https://sfsu.edu/[1]" or "(https://sfsu.edu/)".
function trimUrl(raw: string): string {
  let url = raw;
  for (;;) {
    const before = url;
    url = url.replace(/\[\d+\]$/, "").replace(/[.,;:!?'"]+$/, "");
    for (const [open, close] of [
      ["(", ")"],
      ["[", "]"],
    ]) {
      if (url.endsWith(close) && url.split(open).length < url.split(close).length) {
        url = url.slice(0, -1);
      }
    }
    if (url === before) return url;
  }
}

function telHref(phone: string): string {
  const [main, ext] = phone.split(/\s?(?:ext\.?|x)\s?/i);
  let digits = main.replace(/\D/g, "");
  if (digits.length === 10) digits = `1${digits}`;
  return `tel:+${digits}${ext ? `;ext=${ext}` : ""}`;
}

export function splitLinks(text: string): Piece[] {
  const pieces: Piece[] = [];
  let last = 0;
  const pushText = (s: string) => {
    if (!s) return;
    const prev = pieces[pieces.length - 1];
    if (prev?.kind === "text") prev.text += s;
    else pieces.push({ kind: "text", text: s });
  };

  for (const m of text.matchAll(LINK_RE)) {
    const start = m.index ?? 0;
    let match = m[0];
    let piece: Piece;
    if (m[1]) {
      match = trimUrl(match);
      if (!match.replace(/^(https?:\/\/|www\.)/i, "").includes(".")) continue;
      const href = /^www\./i.test(match) ? `https://${match}` : match;
      piece = { kind: "url", text: match, href };
    } else if (m[2]) {
      piece = { kind: "email", text: match, href: `mailto:${match}` };
    } else {
      piece = { kind: "phone", text: match, href: telHref(match) };
    }
    pushText(text.slice(last, start));
    pieces.push(piece);
    last = start + match.length;
  }
  pushText(text.slice(last));
  return pieces;
}

// Text inside these is left alone: it's already a link, or it's code.
const SKIP = new Set(["a", "code", "pre"]);

function linkifyChildren(parent: Root | Element): void {
  const out: ElementContent[] = [];
  for (const child of parent.children as ElementContent[]) {
    if (child.type === "element") {
      if (!SKIP.has(child.tagName)) linkifyChildren(child);
      out.push(child);
    } else if (child.type === "text") {
      for (const p of splitLinks(child.value)) {
        out.push(
          p.kind === "text"
            ? { type: "text", value: p.text }
            : {
                type: "element",
                tagName: "a",
                properties: { href: p.href },
                children: [{ type: "text", value: p.text }],
              },
        );
      }
    } else {
      out.push(child);
    }
  }
  parent.children = out;
}

/** Rehype plugin: turns URLs, emails and phone numbers in text into links. */
export function rehypeLinkify() {
  return (tree: Root) => linkifyChildren(tree);
}
