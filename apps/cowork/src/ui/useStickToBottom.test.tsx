/**
 * R-1 (cowork-chat-sessions): the feed follows new content only while the reader
 * is at the bottom. jsdom has no layout, so the scroller's geometry is stubbed.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useStickToBottom } from "./useStickToBottom";

const CLIENT = 400;
const ROW = 100;

function Feed({ count }: { count: number }) {
  const feed = useStickToBottom([count]);
  return (
    <>
      <div data-testid="feed" ref={(el) => {
        feed.scrollRef.current = el;
        if (el) {
          // Content height grows with the number of rows.
          Object.defineProperty(el, "clientHeight", { configurable: true, value: CLIENT });
          Object.defineProperty(el, "scrollHeight", { configurable: true, get: () => count * ROW });
        }
      }} onScroll={feed.onScroll} />
      {feed.hasNew && <button type="button" onClick={feed.jumpToBottom}>Tin mới</button>}
    </>
  );
}

const feedEl = () => screen.getByTestId("feed");
const scrollTo = (top: number) => act(() => {
  feedEl().scrollTop = top;
  fireEvent.scroll(feedEl());
});

describe("useStickToBottom", () => {
  afterEach(cleanup);

  it("at the bottom ⇒ follows new content, no button", () => {
    const { rerender } = render(<Feed count={10} />);
    expect(feedEl().scrollTop).toBe(1000);
    rerender(<Feed count={12} />);
    expect(feedEl().scrollTop).toBe(1200);
    expect(screen.queryByRole("button", { name: "Tin mới" })).toBeNull();
  });

  it("scrolled up ⇒ keeps position and shows “Tin mới”", () => {
    const { rerender } = render(<Feed count={10} />);
    scrollTo(100);
    rerender(<Feed count={12} />);
    expect(feedEl().scrollTop).toBe(100);
    expect(screen.getByRole("button", { name: "Tin mới" })).toBeTruthy();
  });

  it("the button jumps to the bottom, hides, and following resumes", () => {
    const { rerender } = render(<Feed count={10} />);
    scrollTo(0);
    rerender(<Feed count={12} />);
    fireEvent.click(screen.getByRole("button", { name: "Tin mới" }));
    expect(feedEl().scrollTop).toBe(1200);
    expect(screen.queryByRole("button", { name: "Tin mới" })).toBeNull();
    rerender(<Feed count={15} />);
    expect(feedEl().scrollTop).toBe(1500);
  });

  it("scrolling back to the bottom by hand clears the button", () => {
    const { rerender } = render(<Feed count={10} />);
    scrollTo(0);
    rerender(<Feed count={12} />);
    scrollTo(1200 - CLIENT);
    expect(screen.queryByRole("button", { name: "Tin mới" })).toBeNull();
  });
});
