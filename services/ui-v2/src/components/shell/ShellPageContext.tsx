/**
 * Trạng thái trang mà thanh trên + `<main>` của AppShell cần biết (spec portal-topbar-dashboard-overview R-1, R-2):
 *  • tiêu đề trang (+ mô tả cho nút ⓘ) — `PageHeader` từ `lg` đẩy lên đây thay vì vẽ `<h1>` trong trang;
 *    `ShellTopbar` đọc và vẽ. Rời trang ⇒ cleanup xoá.
 *  • cờ "trang bọc khung" (`PageFrame`) — AppShell bỏ cuộn + lề dưới của `<main>` từ `lg` để chỉ còn MỘT thanh cuộn.
 * Hai context tách nhau để đổi tiêu đề không render lại cả cây `<main>`. Ngoài provider (test trang lẻ) mọi hook
 * là no-op và `PageHeader` vẽ tiêu đề trong trang như cũ.
 */
import { createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react";

export type ShellPageTitle = { title: string; desc?: string; titleIsUserContent?: boolean; descIsUserContent?: boolean };

type TitleSetter = (title: ShellPageTitle | null) => void;
type FramedSetter = (framed: boolean) => void;

const TitleValueContext = createContext<ShellPageTitle | null>(null);
const TitleSetterContext = createContext<TitleSetter | null>(null);
const FramedValueContext = createContext(false);
const FramedSetterContext = createContext<FramedSetter | null>(null);

export function ShellPageProvider({ children }: { children: ReactNode }) {
  const [title, setTitle] = useState<ShellPageTitle | null>(null);
  const [framed, setFramed] = useState(false);
  return (
    <TitleSetterContext.Provider value={setTitle}>
      <FramedSetterContext.Provider value={setFramed}>
        <TitleValueContext.Provider value={title}>
          <FramedValueContext.Provider value={framed}>{children}</FramedValueContext.Provider>
        </TitleValueContext.Provider>
      </FramedSetterContext.Provider>
    </TitleSetterContext.Provider>
  );
}

/** Tiêu đề trang đang khai cho thanh trên (null = chưa có). */
export function useShellPageTitle(): ShellPageTitle | null {
  return useContext(TitleValueContext);
}

/** Có provider (đang ở trong AppShell) không — `PageHeader` dùng để quyết định vẽ `<h1>` ở đâu. */
export function useHasShellPage(): boolean {
  return useContext(TitleSetterContext) !== null;
}

/** Khai tiêu đề cho thanh trên; truyền `null` = không khai. Rời trang ⇒ xoá. */
export function usePageTitle(page: ShellPageTitle | null): void {
  const setTitle = useContext(TitleSetterContext);
  const title = page?.title;
  const desc = page?.desc;
  const titleIsUserContent = page?.titleIsUserContent;
  const descIsUserContent = page?.descIsUserContent;
  const value = useMemo<ShellPageTitle | null>(
    () => (title === undefined ? null : { title, desc, titleIsUserContent, descIsUserContent }),
    [title, desc, titleIsUserContent, descIsUserContent],
  );
  useLayoutEffect(() => {
    if (!setTitle || value === null) return undefined;
    setTitle(value);
    return () => setTitle(null);
  }, [setTitle, value]);
}

/** Trang đang bọc khung cao cố định (PageFrame hoặc trang tự dùng SHELL_PAGE_HEIGHT_CLASS). */
export function useShellFramedValue(): boolean {
  return useContext(FramedValueContext);
}

/** Gọi trong trang dùng khung cao cố định ⇒ `<main>` không cuộn từ `lg`. */
export function useShellFramed(): void {
  const setFramed = useContext(FramedSetterContext);
  useLayoutEffect(() => {
    if (!setFramed) return undefined;
    setFramed(true);
    return () => setFramed(false);
  }, [setFramed]);
}
