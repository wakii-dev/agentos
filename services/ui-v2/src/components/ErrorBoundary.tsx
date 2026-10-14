import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props { children: ReactNode }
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
      return (
        <div className="mx-auto max-w-lg p-10 text-center">
          <h1 className="text-xl font-semibold text-ink">Đã xảy ra lỗi hiển thị</h1>
          <p className="mt-2 text-sm text-muted">Hãy tải lại trang. Nếu vẫn lỗi, báo đội kỹ thuật.</p>
          <button
            className="mt-4 rounded-xl border border-line px-4 py-2 text-sm text-ink"
            onClick={() => this.setState({ error: null })}
          >
            Thử lại
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
