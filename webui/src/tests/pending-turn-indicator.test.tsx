import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PendingTurnIndicator } from "@/components/thread/PendingTurnIndicator";

describe("PendingTurnIndicator", () => {
  it("is a collapsed, clickable toggle by default", () => {
    render(<PendingTurnIndicator startedAtMs={Date.now()} />);
    expect(screen.getByTestId("pending-turn-indicator")).toBeInTheDocument();
    const toggle = screen.getByRole("button");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByText("The model's thinking will appear here as it starts."),
    ).not.toBeInTheDocument();
  });

  it("expands on click to reveal the pending-thinking affordance", () => {
    render(<PendingTurnIndicator startedAtMs={Date.now()} />);
    const toggle = screen.getByRole("button");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByText("The model's thinking will appear here as it starts."),
    ).toBeInTheDocument();
    // Toggling again collapses it.
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });
});
