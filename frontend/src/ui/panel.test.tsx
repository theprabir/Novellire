import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Panel } from "./panel";

describe("Panel", () => {
  it("renders its title, description and content", () => {
    render(
      <Panel title="Story Bible" description="Approved canon">
        <p>Premise text</p>
      </Panel>,
    );

    expect(screen.getByRole("heading", { name: "Story Bible" })).toBeInTheDocument();
    expect(screen.getByText("Approved canon")).toBeInTheDocument();
    expect(screen.getByText("Premise text")).toBeInTheDocument();
  });
});
