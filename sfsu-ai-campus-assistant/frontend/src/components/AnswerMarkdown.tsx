import Box from "@mui/material/Box";
import Link from "@mui/material/Link";
import Markdown, { defaultUrlTransform, type Components } from "react-markdown";
import { rehypeLinkify } from "./linkify";

// Answers from Claude use Markdown (**bold**, lists, headings). react-markdown
// builds React elements and shows any raw HTML as plain text, so model output
// can't inject markup. Its default URL filter drops tel:, which rehypeLinkify
// uses for phone numbers, so allow that one protocol on top of the default
// (http, https, mailto and a few others; javascript: is always dropped).
const urlTransform = (url: string) => (/^tel:/i.test(url) ? url : defaultUrlTransform(url));

const components: Components = {
  a({ href, children }) {
    if (!href) return <>{children}</>;
    const external = /^https?:/i.test(href);
    return (
      <Link
        href={href}
        underline="always"
        sx={{ fontWeight: 500 }}
        {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
      >
        {children}
      </Link>
    );
  },
  // Images in an answer would load from arbitrary hosts; show the alt text instead.
  img: ({ alt }) => <>{alt}</>,
};

const plugins = [rehypeLinkify];

export default function AnswerMarkdown({ text }: { text: string }) {
  return (
    <Box
      sx={{
        "& > :first-child": { mt: 0 },
        "& > :last-child": { mb: 0 },
        "& p": { my: 1 },
        "& ul, & ol": { my: 1, pl: 3 },
        "& li + li": { mt: 0.5 },
        "& h1, & h2, & h3, & h4, & h5, & h6": {
          fontSize: "1rem",
          fontWeight: 700,
          mt: 1.5,
          mb: 0.5,
        },
        "& code": {
          fontFamily: "monospace",
          fontSize: "0.9em",
          bgcolor: "action.hover",
          px: 0.5,
          borderRadius: "4px",
        },
        "& pre": { overflowX: "auto", bgcolor: "action.hover", p: 1, borderRadius: "8px" },
        "& pre code": { bgcolor: "transparent", px: 0 },
        "& blockquote": { m: 0, my: 1, pl: 1.5, borderLeft: 3, borderColor: "divider" },
        "& hr": { border: 0, borderTop: 1, borderColor: "divider", my: 1.5 },
      }}
    >
      <Markdown rehypePlugins={plugins} components={components} urlTransform={urlTransform}>
        {text}
      </Markdown>
    </Box>
  );
}
