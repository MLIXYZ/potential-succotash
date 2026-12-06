import type { ReactElement } from "react";
import ArticleOutlined from "@mui/icons-material/ArticleOutlined";
import MenuBookOutlined from "@mui/icons-material/MenuBookOutlined";
import PersonSearchOutlined from "@mui/icons-material/PersonSearchOutlined";
import TravelExploreOutlined from "@mui/icons-material/TravelExploreOutlined";

// An icon for each kind of lookup, read from the label the backend writes
// (backend/app/services/claude_service.py: "Reading <page>" or
// "Searching <place> for “<query>”").
export function lookupIcon(label: string): ReactElement {
  if (label.startsWith("Reading")) return <ArticleOutlined fontSize="small" />;
  if (label.startsWith("Searching the staff directory"))
    return <PersonSearchOutlined fontSize="small" />;
  if (label.startsWith("Searching the Bulletin")) return <MenuBookOutlined fontSize="small" />;
  return <TravelExploreOutlined fontSize="small" />;
}

// The round, tinted badge the icon sits in.
export const iconBadge = {
  width: 28,
  height: 28,
  flexShrink: 0,
  borderRadius: "50%",
  display: "grid",
  placeItems: "center",
  bgcolor: "#EFEBF6",
  color: "primary.main",
} as const;
