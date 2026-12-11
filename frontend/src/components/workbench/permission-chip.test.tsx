import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PermissionChip } from "./permission-chip";

describe("PermissionChip", () => {
  it("shows 5 levels, applies levels 1-4 immediately, and confirms level 5 before switching", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <PermissionChip
        level={3}
        defaultLevel={3}
        disabled={false}
        onChange={onChange}
      />,
    );

    await user.click(screen.getByRole("button", { name: /권한: 자동/ }));
    expect(screen.getByRole("radio", { name: /읽기만/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /모두 자동/ })).toBeInTheDocument();
    expect(
      screen.getByText("실제 값을 되돌려 보내는 호출은 어느 수준에서도 묻습니다"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: /읽기만/ }));
    expect(onChange).toHaveBeenCalledWith(1);

    await user.click(screen.getByRole("button", { name: /권한: 자동/ }));
    await user.click(screen.getByRole("radio", { name: /모두 자동/ }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(screen.getByText("모두 자동으로 바꿀까요?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "모두 자동" }));
    expect(onChange).toHaveBeenCalledWith(5);
  });

  it("disables the chip while running", () => {
    render(
      <PermissionChip
        level={3}
        defaultLevel={3}
        disabled={true}
        onChange={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: /권한: 자동/ })).toBeDisabled();
  });
});
