import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Orb } from "../orb/Orb";

/** macOS can take the graphics away from a page (sleep, little memory). The orb must come back by itself: 2026-12-26 only its box did. */
describe("an orb whose graphics are taken away", () => {
  let lost: WeakSet<HTMLCanvasElement>;
  beforeEach(() => {
    vi.useFakeTimers();
    lost = new WeakSet();
    const anything = (canvas: HTMLCanvasElement): object => new Proxy({ canvas }, {
      get: (_t, key) => key === "canvas" ? canvas : key === "isContextLost" ? () => lost.has(canvas)
        : key === "getExtension" ? () => null : key === "getShaderParameter" || key === "getProgramParameter" ? () => true
        : typeof key === "string" && /^[A-Z_0-9]+$/.test(key) ? 1 : () => ({ addColorStop() {} }),
    });
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (this: HTMLCanvasElement) { return anything(this) as never; });
  });
  afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });
  const dots = (root: HTMLElement) => root.querySelectorAll("canvas")[1]!;
  const take = (canvas: HTMLCanvasElement) => act(() => { lost.add(canvas); canvas.dispatchEvent(new Event("webglcontextlost")); });

  it("shows the still orb at once, then draws again on a new canvas", () => {
    const { container } = render(<Orb state="IDLE" label="Ready" size={232} reducedMotion={false} />);
    const first = dots(container);
    expect(container.querySelector(".orb__still")).toBeNull();
    take(first);
    expect(container.querySelector(".orb__still")).not.toBeNull();  // never an empty box
    act(() => { vi.advanceTimersByTime(100); });
    expect(dots(container)).not.toBe(first);
    expect(container.querySelector(".orb__still")).toBeNull();
  });

  it("notices when it is shown again too, and does not hurry when it happens over and over", () => {
    const { container } = render(<Orb state="IDLE" label="Ready" size={232} reducedMotion={false} />);
    const first = dots(container);
    lost.add(first);  // while hidden: nothing told the page
    act(() => { window.dispatchEvent(new Event("focus")); vi.advanceTimersByTime(100); });
    const second = dots(container);
    expect(second).not.toBe(first);
    take(second);
    act(() => { vi.advanceTimersByTime(500); });
    expect(dots(container)).toBe(second);  // the second time waits a second
    act(() => { vi.advanceTimersByTime(600); });
    expect(dots(container)).not.toBe(second);
  });

  it("leaves nothing running when it goes", () => {
    const { container, unmount } = render(<Orb state="IDLE" label="Ready" size={232} reducedMotion />);
    take(dots(container));
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
