import "@testing-library/jest-dom";

// jsdom lacks APIs that Astryx relies on (native <dialog>, the Popover API,
// ResizeObserver, matchMedia). Minimal stand-ins so components can mount and
// open in tests; layout/animation behaviour is not simulated.
const dialogProto = HTMLDialogElement.prototype as unknown as Record<string, unknown>;
dialogProto.showModal ??= function (this: HTMLDialogElement) {
  this.setAttribute("open", "");
};
dialogProto.show ??= function (this: HTMLDialogElement) {
  this.setAttribute("open", "");
};
dialogProto.close ??= function (this: HTMLDialogElement) {
  this.removeAttribute("open");
  this.dispatchEvent(new Event("close"));
};

const elementProto = HTMLElement.prototype as unknown as Record<string, unknown>;
elementProto.showPopover ??= function (this: HTMLElement) {
  this.setAttribute("data-popover-open", "");
};
elementProto.hidePopover ??= function (this: HTMLElement) {
  this.removeAttribute("data-popover-open");
};
elementProto.togglePopover ??= function () {
  return true;
};

const globals = globalThis as unknown as Record<string, unknown>;
globals.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

if (typeof window.matchMedia !== "function") {
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
}
