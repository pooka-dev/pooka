import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "./alert-dialog";
import { Button } from "./button";

function Dialog({ children }: { children: React.ReactNode }) {
  return (
    <AlertDialog open>
      <AlertDialogContent>
        <AlertDialogTitle>Delete sample</AlertDialogTitle>
        <AlertDialogDescription>This removes the sample.</AlertDialogDescription>
        {children}
      </AlertDialogContent>
    </AlertDialog>
  );
}

it("keeps a destructive child button red when used with asChild", () => {
  render(
    <Dialog>
      <AlertDialogAction asChild>
        <Button variant="destructive">Delete</Button>
      </AlertDialogAction>
    </Dialog>,
  );

  const button = screen.getByRole("button", { name: "Delete" });
  expect(button.className).toContain("bg-destructive");
  expect(button.className).not.toContain("bg-primary");
});

it("applies the requested variant when rendered directly", () => {
  render(
    <Dialog>
      <AlertDialogAction variant="destructive">Delete</AlertDialogAction>
    </Dialog>,
  );

  expect(screen.getByRole("button", { name: "Delete" }).className).toContain("bg-destructive");
});
