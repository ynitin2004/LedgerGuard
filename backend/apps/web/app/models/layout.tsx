import { ConsoleShell } from "@/components/console-shell";

export default function ModelsLayout({ children }: LayoutProps<"/models">) {
  return <ConsoleShell>{children}</ConsoleShell>;
}
