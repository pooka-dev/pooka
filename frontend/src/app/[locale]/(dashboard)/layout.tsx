import { AuthGuard } from "@/components/layout/auth-guard";
import { CommandPalette } from "@/components/layout/command-palette";
import { DashboardFrame } from "@/components/layout/dashboard-frame";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <DashboardFrame commands={<CommandPalette />}>{children}</DashboardFrame>
    </AuthGuard>
  );
}
