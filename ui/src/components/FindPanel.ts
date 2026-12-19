import { EditorState } from "@codemirror/state";
import { searchPanelOpen } from "@codemirror/search";
import { EditorView, ViewPlugin, type ViewUpdate } from "@codemirror/view";
import "./find-panel.css";

type Point = { x: number; y: number };
type Drag = Point & { id: number; left: number; top: number };

const CENTER = 0.5;
const INSET = 8;
let position: Point = { x: CENTER, y: CENTER };

// Restyle the stock search controls without replacing their query or key handlers.
function organizeFindPanel(panel: HTMLElement, handle: HTMLButtonElement) {
  const doc = panel.ownerDocument;
  const search = panel.querySelector<HTMLInputElement>('input[name="search"]');
  const replace = panel.querySelector<HTMLInputElement>('input[name="replace"]');
  const close = panel.querySelector<HTMLButtonElement>('button[name="close"]');
  if (!search || !close) {
    panel.prepend(handle);
    return;
  }
  const active = doc.activeElement;
  const focusedField = active === search ? search : active === replace ? replace : null;
  const selection = focusedField && [focusedField.selectionStart, focusedField.selectionEnd] as const;
  const options = Array.from(panel.querySelectorAll("label"));
  const row = (className: string) => {
    const wrapper = doc.createElement("div");
    wrapper.className = "obscure-find-" + className;
    return wrapper;
  };
  const controls = (input: HTMLInputElement, buttons: string[]) => {
    const line = row("row");
    const actions = row("actions");
    for (const name of buttons) {
      const button = panel.querySelector('button[name="' + name + '"]');
      if (button) actions.append(button);
    }
    line.append(input, actions);
    return line;
  };

  const title = row("title");
  title.append(handle, close);
  const settings = row("options");
  settings.append(...options);
  const query = controls(search, ["next", "prev", "select"]);
  const replacement = replace ? controls(replace, ["replace", "replaceAll"]) : null;
  panel.replaceChildren(title, query, settings, ...(replacement ? [replacement] : []));
  panel.setAttribute("role", "search");
  if (focusedField && selection) {
    focusedField.focus({ preventScroll: true });
    if (selection[0] !== null && selection[1] !== null) {
      focusedField.setSelectionRange(selection[0], selection[1]);
    }
  }
}

// CodeMirror owns the query and search actions; this plugin decorates and positions its panel.
export const floatingFindPanel = ViewPlugin.fromClass(
  class {
    private panel: HTMLElement | null = null;
    private handle: HTMLButtonElement | null = null;
    private drag: Drag | null = null;
    private frame = 0;
    private resize: ResizeObserver | null = null;

    constructor(private readonly view: EditorView) {
      if (searchPanelOpen(view.state)) this.schedule();
    }

    update(update: ViewUpdate) {
      const open = searchPanelOpen(update.state);
      if (open && this.panel && update.state.facet(EditorState.phrases) !== update.startState.facet(EditorState.phrases)) {
        this.localize(this.panel);
      }
      if (open === searchPanelOpen(update.startState)) return;
      if (open) this.schedule();
      else this.detach();
    }

    destroy() {
      this.detach();
    }

    private schedule() {
      cancelAnimationFrame(this.frame);
      this.frame = requestAnimationFrame(() => {
        if (!searchPanelOpen(this.view.state)) return;
        const panel = this.view.dom.querySelector<HTMLElement>(".cm-search");
        if (panel) this.attach(panel);
      });
    }

    // Update labels only, never replace the search fields, query, selection or editor text.
    private localize(panel: HTMLElement) {
      const phrase = (key: string) => this.view.state.phrase(key);
      panel.setAttribute("aria-label", phrase("Localizar e substituir no arquivo"));
      for (const [name, key] of [["search", "Find"], ["replace", "Replace"]]) {
        const field = panel.querySelector<HTMLInputElement>('input[name="'+name+'"]');
        if (field) { field.placeholder = phrase(key); field.setAttribute("aria-label", phrase(key)); }
      }
      for (const [name, key] of [["next","next"],["prev","previous"],["select","all"],["replace","replace"],["replaceAll","replace all"]]) {
        const button = panel.querySelector('button[name="'+name+'"]');
        if (button) button.textContent = phrase(key);
      }
      for (const [name,key] of [["case","match case"],["re","regexp"],["word","by word"]]) {
        const label = panel.querySelector('input[name="'+name+'"]')?.parentElement;
        const text = label?.lastChild;
        if (text?.nodeType === Node.TEXT_NODE) text.textContent = phrase(key);
      }
      const close = panel.querySelector<HTMLButtonElement>('button[name="close"]');
      if (close) { close.title = phrase("Fechar busca (Esc)"); close.setAttribute("aria-label", phrase("close")); }
      if (this.handle) {
        this.handle.title = phrase("Arraste para mover · setas para ajustar · Home para centralizar");
        this.handle.setAttribute("aria-label", phrase("Mover painel de busca"));
        const text = this.handle.lastChild;
        if (text?.nodeType === Node.TEXT_NODE) text.textContent = phrase("Localizar no arquivo");
      }
    }

    private attach(panel: HTMLElement) {
      if (this.panel === panel) return;
      this.detach();
      this.panel = panel;
      const document = panel.ownerDocument;
      const handle = document.createElement("button");
      handle.type = "button";
      handle.className = "obscure-find-handle";
      const grip = document.createElement("span");
      grip.className = "obscure-find-grip";
      grip.setAttribute("aria-hidden", "true");
      handle.append(grip, document.createTextNode(""));
      organizeFindPanel(panel, handle);
      // Feed the stock search query for mouse/touch paste and autofill too.
      panel.addEventListener("input", this.onInput);
      panel.classList.add("obscure-floating-find");
      this.handle = handle;
      this.localize(panel);
      handle.addEventListener("pointerdown", this.begin);
      handle.addEventListener("pointermove", this.move);
      handle.addEventListener("pointerup", this.end);
      handle.addEventListener("pointercancel", this.end);
      handle.addEventListener("lostpointercapture", this.end);
      handle.addEventListener("keydown", this.keyboard);
      this.resize = new ResizeObserver(this.apply);
      this.resize.observe(this.view.dom);
      this.resize.observe(panel);
      this.apply();
    }

    private detach() {
      cancelAnimationFrame(this.frame);
      this.resize?.disconnect();
      this.resize = null;
      this.handle?.remove();
      this.handle = null;
      this.panel?.removeEventListener("input", this.onInput);
      this.panel?.classList.remove("obscure-floating-find");
      this.panel = null;
      this.drag = null;
    }

    private onInput = (event: Event) => {
      const target = event.target;
      if (
        target instanceof HTMLInputElement &&
        (target.name === "search" || target.name === "replace") &&
        !(event as InputEvent).isComposing
      ) {
        target.dispatchEvent(new Event("change", { bubbles: true }));
      }
    };

    private bounds() {
      return {
        x: Math.max(0, this.view.dom.clientWidth - (this.panel?.offsetWidth ?? 0) - 2 * INSET),
        y: Math.max(0, this.view.dom.clientHeight - (this.panel?.offsetHeight ?? 0) - 2 * INSET),
      };
    }

    private apply = () => {
      if (!this.panel) return;
      const range = this.bounds();
      this.panel.style.left = Math.round(INSET + position.x * range.x) + "px";
      this.panel.style.top = Math.round(INSET + position.y * range.y) + "px";
    };

    private place(left: number, top: number) {
      const range = this.bounds();
      const fraction = (px: number, limit: number, fallback: number) =>
        limit ? Math.min(1, Math.max(0, (px - INSET) / limit)) : fallback;
      position = {
        x: fraction(left, range.x, position.x),
        y: fraction(top, range.y, position.y),
      };
      this.apply();
    }

    private begin = (event: PointerEvent) => {
      if (!this.panel || !this.handle || event.button !== 0 || !event.isPrimary) return;
      this.drag = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        left: this.panel.offsetLeft,
        top: this.panel.offsetTop,
      };
      this.handle.setPointerCapture(event.pointerId);
      this.handle.dataset.dragging = "true";
      // Do not steal focus from the current query or replacement field.
      event.preventDefault();
    };

    private move = (event: PointerEvent) => {
      const drag = this.drag;
      if (drag?.id !== event.pointerId) return;
      this.place(drag.left + event.clientX - drag.x, drag.top + event.clientY - drag.y);
    };

    private end = (event: PointerEvent) => {
      if (this.drag?.id !== event.pointerId) return;
      this.drag = null;
      if (this.handle) delete this.handle.dataset.dragging;
    };

    private keyboard = (event: KeyboardEvent) => {
      if (!this.panel) return;
      const step = event.shiftKey ? 48 : 16;
      let x = this.panel.offsetLeft;
      let y = this.panel.offsetTop;
      if (event.key === "ArrowLeft") x -= step;
      else if (event.key === "ArrowRight") x += step;
      else if (event.key === "ArrowUp") y -= step;
      else if (event.key === "ArrowDown") y += step;
      else if (event.key === "Home") {
        position = { x: CENTER, y: CENTER };
        this.apply();
        event.preventDefault();
        return;
      } else return;
      event.preventDefault();
      this.place(x, y);
    };
  },
);
