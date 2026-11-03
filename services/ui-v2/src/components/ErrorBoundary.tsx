import { Component, type ErrorInfo, type ReactNode } from "react";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "shell.error-boundary.title", defaultMessage: "Đã xảy ra lỗi hiển thị", description: "Tiêu đề khung lỗi render toàn app" },
  hint: { id: "shell.error-boundary.hint", defaultMessage: "Hãy tải lại trang. Nếu vẫn lỗi, báo đội kỹ thuật.", description: "Chỉ dẫn dưới tiêu đề khung lỗi render" },
  retry: { id: "shell.error-boundary.retry", defaultMessage: "Thử lại", description: "Nút xoá lỗi và vẽ lại" },
});

interface Props {
  children: ReactNode;
  /**
   * Thay khung lỗi toàn app khi có lỗi render (spec platform-feedback AD-12). Không truyền ⇒ khung
   * mặc định như cũ; `fallback={null}` ⇒ ẩn hẳn phần bị lỗi (widget phụ trợ, trang vẫn chạy).
   */
  fallback?: ReactNode;
}
interface State { error: Error | null }

/** Bắt lỗi render để không trắng màn hình cả app. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("UI-V2 render error:", error, info.componentStack);
  }
  render(): ReactNode {
    if (this.state.error) {
      if (this.props.fallback !== undefined) return this.props.fallback;
      return (
        <div className="mx-auto max-w-lg p-10 text-center">
          <h1 className="text-xl font-semibold text-ink">{t(MSG.title)}</h1>
          <p className="mt-2 text-sm text-muted">{t(MSG.hint)}</p>
          <button
            className="mt-4 rounded-xl border border-line px-4 py-2 text-sm text-ink"
            onClick={() => this.setState({ error: null })}
          >
            {t(MSG.retry)}
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
