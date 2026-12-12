import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ThemeSwitcher } from "./theme-switcher";

describe("ThemeSwitcher", () => {
  it("marks the active preference and reports changes", async () => {
    const changes: string[] = [];

    render(<ThemeSwitcher preference="system" onChange={(preference) => changes.push(preference)} />);

    expect(screen.getByRole("button", { name: /system/i })).toHaveAttribute("aria-pressed", "true");

    await userEvent.click(screen.getByRole("button", { name: /light/i }));

    expect(changes).toEqual(["light"]);
  });
});
