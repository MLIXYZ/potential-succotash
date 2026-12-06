import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { lookupIcon } from "./lookupIcons";

const iconName = (label: string) =>
  render(lookupIcon(label)).container.querySelector("svg")?.getAttribute("data-testid");

describe("lookupIcon", () => {
  it.each([
    ["Reading www.sfsu.edu/departments/computer-science", "ArticleOutlinedIcon"],
    ["Searching sfsu.edu for “parking”", "TravelExploreOutlinedIcon"],
    ["Searching the Bulletin for “CSC 648”", "MenuBookOutlinedIcon"],
    ["Searching the staff directory for “Puder”", "PersonSearchOutlinedIcon"],
  ])("%s → %s", (label, icon) => {
    expect(iconName(label)).toBe(icon);
  });
});
