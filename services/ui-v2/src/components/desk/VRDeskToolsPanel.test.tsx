import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { VRDeskToolsPanel } from "./VRDeskToolsPanel";
import { VRDeskPromptLibraryModal } from "./VRDeskPromptLibraryModal";
import { DEFAULT_QUICK_PROMPTS } from "./vrDeskTools";

describe("VRDeskToolsPanel", () => {
  it("handles todos, notes, focus audio, and tool modal triggers", () => {
    const onAddTodo = vi.fn();
    const onToggleTodo = vi.fn();
    const onDeleteTodo = vi.fn();
    const onClearDoneTodos = vi.fn();
    const onChangeNotes = vi.fn();
    const onChangeFocusSound = vi.fn();
    const onOpenPromptLibrary = vi.fn();
    const onOpenBriefing = vi.fn();

    render(
      <VRDeskToolsPanel
        timerSeconds={1500}
        timerRunning={false}
        timerDurationMin={25}
        onSelectDuration={vi.fn()}
        onToggleTimer={vi.fn()}
        onResetTimer={vi.fn()}
        focusSound="off"
        focusVolume={0.3}
        chimeEnabled
        onChangeFocusSound={onChangeFocusSound}
        onChangeFocusVolume={vi.fn()}
        onToggleChime={vi.fn()}
        onTestChime={vi.fn()}
        breakIntervalMin={50}
        breakRemainingMin={42}
        onChangeBreakInterval={vi.fn()}
        onStartBreakNow={vi.fn()}
        onOpenPromptLibrary={onOpenPromptLibrary}
        onOpenBriefing={onOpenBriefing}
        todos={[{ id: "t1", text: "Review PR", done: true }]}
        onAddTodo={onAddTodo}
        onToggleTodo={onToggleTodo}
        onDeleteTodo={onDeleteTodo}
        onClearDoneTodos={onClearDoneTodos}
        notes="Ghi chú cũ"
        onChangeNotes={onChangeNotes}
      />,
    );

    expect(screen.getByTestId("vr-timer-display").textContent).toBe("25:00");

    fireEvent.change(screen.getByTestId("vr-todo-input"), { target: { value: "Kiểm tra SLA" } });
    fireEvent.click(screen.getByTestId("vr-todo-add"));
    expect(onAddTodo).toHaveBeenCalledWith("Kiểm tra SLA");

    fireEvent.click(screen.getByText("Dọn mục xong"));
    expect(onClearDoneTodos).toHaveBeenCalled();

    fireEvent.change(screen.getByTestId("vr-notes-input"), { target: { value: "Ghi chú mới" } });
    expect(onChangeNotes).toHaveBeenCalledWith("Ghi chú mới");

    fireEvent.click(screen.getByTestId("vr-sound-rain"));
    expect(onChangeFocusSound).toHaveBeenCalledWith("rain");

    fireEvent.click(screen.getByText("Thư viện lệnh mẫu"));
    expect(onOpenPromptLibrary).toHaveBeenCalled();

    fireEvent.click(screen.getByText("Tóm tắt ca trực"));
    expect(onOpenBriefing).toHaveBeenCalled();
  });
});

describe("VRDeskPromptLibraryModal", () => {
  it("allows creating and using a custom quick prompt", () => {
    const onSavePrompts = vi.fn();
    const onUsePrompt = vi.fn();
    const onClose = vi.fn();

    render(
      <VRDeskPromptLibraryModal
        open
        prompts={DEFAULT_QUICK_PROMPTS}
        onClose={onClose}
        onSavePrompts={onSavePrompts}
        onUsePrompt={onUsePrompt}
      />,
    );

    fireEvent.click(screen.getByTestId("vr-prompt-new-btn"));
    fireEvent.change(screen.getByTestId("vr-prompt-label-input"), { target: { value: "Soát PR" } });
    fireEvent.change(screen.getByTestId("vr-prompt-body-input"), { target: { value: "Review {task} giúp {user}" } });
    fireEvent.click(screen.getByTestId("vr-prompt-save-btn"));

    expect(onSavePrompts).toHaveBeenCalledTimes(1);
    const saved = onSavePrompts.mock.calls[0][0];
    expect(saved[0].label).toBe("Soát PR");
    expect(saved[0].prompt).toBe("Review {task} giúp {user}");
  });
});
