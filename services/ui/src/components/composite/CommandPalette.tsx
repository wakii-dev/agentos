import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator } from "@/components/ui/command";
import { api } from "@/lib/api";

interface CommandEntry {
  id: string;
  label: string;
  group: string;
  action: () => void;
  roles?: string[];
}

export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    const openPalette = () => setOpen(true);
    document.addEventListener("keydown", down);
    window.addEventListener("agentops:open-palette", openPalette);
    return () => {
      document.removeEventListener("keydown", down);
      window.removeEventListener("agentops:open-palette", openPalette);
    };
  }, []);

  const user = api.user();
  const roles = user?.roles ?? [];

  const commands: CommandEntry[] = [
    { id: "nav-dashboard", label: "Tổng quan", group: "Điều hướng", action: () => navigate("/dashboard") },
    { id: "nav-templates", label: "Quy trình", group: "Điều hướng", action: () => navigate("/workflows") },
    { id: "nav-runs", label: "Lịch sử", group: "Điều hướng", action: () => navigate("/runs") },
    { id: "nav-approvals", label: "Phê duyệt", group: "Điều hướng", action: () => navigate("/approvals") },
    { id: "nav-sessions", label: "Phiên làm việc", group: "Điều hướng", action: () => navigate("/sessions") },
    { id: "nav-settings", label: "Cài đặt", group: "Điều hướng", action: () => navigate("/settings") },
    { id: "admin-users", label: "Quản lý người dùng", group: "Quản trị", action: () => navigate("/admin/users"), roles: ["platform.admin"] },
    { id: "admin-policies", label: "Chính sách phê duyệt", group: "Quản trị", action: () => navigate("/admin/policies"), roles: ["platform.admin"] },
    { id: "admin-departments", label: "Phòng ban", group: "Quản trị", action: () => navigate("/admin/departments"), roles: ["platform.admin"] },
  ];

  // RBAC filter: show command only if user has required role or no role restriction
  const visible = commands.filter((c) => !c.roles || c.roles.some((r) => roles.includes(r)));
  const groups = [...new Set(visible.map((c) => c.group))];

  return (
    <CommandDialog open={open} onOpenChange={setOpen}>
      <CommandInput placeholder="Tìm kiếm lệnh..." />
      <CommandList>
        <CommandEmpty>Không tìm thấy kết quả.</CommandEmpty>
        {groups.map((group, i) => (
          <div key={group}>
            {i > 0 && <CommandSeparator />}
            <CommandGroup heading={group}>
              {visible.filter((c) => c.group === group).map((cmd) => (
                <CommandItem key={cmd.id} onSelect={() => { cmd.action(); setOpen(false); }}>
                  {cmd.label}
                </CommandItem>
              ))}
            </CommandGroup>
          </div>
        ))}
      </CommandList>
    </CommandDialog>
  );
}
