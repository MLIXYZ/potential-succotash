import Box from "@mui/material/Box";

const SIZE = 96;

/**
 * The gator badge, same picture as the favicon (public/icon-192.png), shown
 * above the heading on the sign-in page and the start screen. Decorative:
 * the heading under it says what the page is.
 */
export default function GatorBadge() {
  return (
    <Box
      component="img"
      src="/icon-192.png"
      alt=""
      width={SIZE}
      height={SIZE}
      data-testid="gator-badge"
      sx={{ display: "block", mx: "auto", mb: 1.5 }}
    />
  );
}
