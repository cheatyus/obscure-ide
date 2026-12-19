// Like Code OSS's SelectionsOverlay, paint the selected *text* on each visual
// line. DOM text ranges retain shaped tabs, ligatures and bidi segments;
// the visual row box supplies the vertical extent (including leading).
// Measure only CodeMirror's visible ranges during its batched read phase.
import { StateEffect } from "@codemirror/state";
import { Direction, EditorView, RectangleMarker, ViewPlugin, layer } from "@codemirror/view";

type Box = {left:number; right:number; top:number; bottom:number};
type Rows = {top:number; bottom:number; height:number; count:number};
const fill = "cm-selectionBackground";
const layers = new WeakMap<EditorView,HTMLElement>();
const reflow = StateEffect.define<null>();

// Continuous selection joins have square corners. A radius on every shaped
// rectangle creates apparent holes even when the rectangles meet exactly.
const continuousSelection = EditorView.theme({
  ".cm-selectionLayer .cm-selectionBackground": { borderRadius: "0" },
  ":root[data-theme] &.cm-editor > .cm-scroller > .cm-selectionLayer .cm-selectionBackground": {
    borderRadius: "0",
  },
});

function domLine(node:Node, offset:number):HTMLElement|null {
  const owner = node instanceof HTMLElement ? node : node.parentElement;
  const line = owner?.closest<HTMLElement>(".cm-line");
  if (line) return line;
  const child = node.childNodes[offset];
  const childElement = child instanceof HTMLElement ? child : child?.parentElement;
  return childElement?.closest<HTMLElement>(".cm-line") ?? null;
}

function readRows(line:HTMLElement, scale:number):Rows|null {
  const box = line.getBoundingClientRect();
  const css = getComputedStyle(line);
  const pixels = (value:string) => (parseFloat(value) || 0) * scale;
  const top = box.top + pixels(css.paddingTop) + pixels(css.borderTopWidth);
  const bottom = box.bottom - pixels(css.paddingBottom) - pixels(css.borderBottomWidth);
  const total = bottom - top;
  if (total <= 0) return null;
  const pitch = pixels(css.lineHeight);
  if (pitch <= 0) return null;
  const count = Math.max(1, Math.round(total / pitch));
  // A wrapping run has uniform CSS line-height. Use the measured total so
  // the first and last edges agree at fractional zoom; do not round boxes
  // independently. Fall back to the Range geometry for unusual widgets.
  if (count > 1 && Math.abs(total - count * pitch) > Math.max(.75, pitch * .19)) return null;
  return {top, bottom, height:total / count, count};
}

function fillRow(box:Box, row:Rows|null):Box {
  if (!row) return box;
  const middle = (box.top + box.bottom) / 2;
  if (middle < row.top || middle > row.bottom) return box;
  const index = Math.min(row.count - 1, Math.floor((middle - row.top) / row.height));
  return {left:box.left, right:box.right, top:row.top + index * row.height,
    bottom:index + 1 === row.count ? row.bottom : row.top + (index + 1) * row.height};
}


function measuredRanges(view:EditorView):RectangleMarker[] {
  const {ranges, main} = view.state.selection;
  if (ranges.length === 1 && main.empty) return [];
  const result:RectangleMarker[] = [];
  // This is a one-CSS-pixel calibration box. Its actual origin follows
  // scroll, CSS zoom and CM's inverse layer transform even during a resize.
  const base=layers.get(view)?.getBoundingClientRect();
  if(!base || base.width<=0 || base.height<=0) return [];
  const char=view.defaultCharacterWidth;
  const rect=(cls:string,x:number,y:number,w:number|null,h:number)=>new RectangleMarker(
    cls,(x-base.left)/base.width,(y-base.top)/base.height,w===null?null:w/base.width,h/base.height);
  const doc = view.state.doc, range = view.dom.ownerDocument.createRange();
  const boxes:Box[] = [];
  const rowCache = new Map<HTMLElement,Rows|null>();
  const layoutFor = (node:Node, offset:number) => {
    const line = domLine(node, offset);
    if (!line) return null;
    if (!rowCache.has(line)) rowCache.set(line, readRows(line, view.scaleY || 1));
    return rowCache.get(line) ?? null;
  };
  const visible=view.visibleRanges;
  let firstVisible=0;
  for (const selection of ranges) {
    while(firstVisible<visible.length && visible[firstVisible].to<selection.from) firstVisible++;
    if(firstVisible===visible.length) break;
    if(selection.empty) {
      if(selection!==main && selection.head>=visible[firstVisible].from) {
        const edge=view.coordsAtPos(selection.head,selection.assoc || 1);
        if(edge) result.push(rect("cm-cursor cm-cursor-secondary",edge.left,edge.top,null,edge.bottom-edge.top));
      }
      continue;
    }
    for(let i=firstVisible;i<visible.length && visible[i].from<selection.to;i++) {
      const clip=visible[i], a=Math.max(selection.from,clip.from), b=Math.min(selection.to,clip.to);
      if(a>b) continue;
      let pos=a;
      for(;;) {
        const line=doc.lineAt(pos), end=Math.min(line.to,b);
        let layout:Rows|null = null;
        if(pos<end) {
          const startDOM=view.domAtPos(pos), endDOM=view.domAtPos(end);
          layout=layoutFor(startDOM.node,startDOM.offset);
          range.setStart(startDOM.node,startDOM.offset);
          range.setEnd(endDOM.node,endDOM.offset);
          for(const box of range.getClientRects())
            if(box.width>.01 && box.height>0) boxes.push(fillRow(box,layout));
        }
        if(selection.to>line.to && line.to<=b && line.number<doc.lines) {
          // A selected line break is one cell, not the remaining panel width.
          const edge=view.coordsAtPos(line.to,-1);
          if(edge) {
            const direction=view.textDirectionAt(line.to), rtl=direction===Direction.RTL;
            let outside=edge.left;
            // The logical end of a trailing RTL run can be inside the line.
            // Place the newline cell *outside* the last visual row instead.
            if(view.bidiSpans(line).some(span=>span.to===line.length && span.dir!==direction)) {
              const start=view.domAtPos(Math.max(line.from,clip.from)), finish=view.domAtPos(line.to);
              range.setStart(start.node,start.offset);range.setEnd(finish.node,finish.offset);
              const y=(edge.top+edge.bottom)/2;
              for(const r of range.getClientRects()) if(r.top<=y && y<r.bottom)
                outside=rtl?Math.min(outside,r.left):Math.max(outside,r.right);
            }
            const x=outside-(rtl ? char : 0);
            if(!layout) {
              const endDOM=view.domAtPos(line.to);
              layout=layoutFor(endDOM.node,endDOM.offset);
            }
            boxes.push(fillRow({left:x,right:x+char,top:edge.top,bottom:edge.bottom},layout));
          }
        }
        if(line.to>=b) break;
        pos=line.to+1;
      }
    }
  }
  // A DOM Range may return a syntax span AND its text node, or disconnected
  // fragments for one bidi selection. Union touching pieces, never bridge gaps.
  boxes.sort((a,b)=>a.top-b.top || a.left-b.left);
  let current:Box|undefined;
  const emit=()=>{if(current) result.push(rect(fill,current.left,current.top,current.right-current.left,current.bottom-current.top));};
  for(const box of boxes) {
    if(current && Math.abs(current.top-box.top)<.05 && Math.abs(current.bottom-box.bottom)<.05
      && box.left<=current.right+.02*(view.scaleX || 1))
      current.right=Math.max(current.right,box.right);
    else {emit();current={left:box.left,right:box.right,top:box.top,bottom:box.bottom};}
  }
  emit();
  return result;
}

// CSS zoom and sidebar resizing can rewrap an already selected long line
// without a document transaction. Ask for a fresh measurement, only when
// there is a visible range/multicaret to draw. No editor writes or scrolling.
const reflowObserver=ViewPlugin.fromClass(class {
  readonly observer:ResizeObserver;
  constructor(view:EditorView) {
    this.observer=new ResizeObserver(()=>{
      const s=view.state.selection;
      if(view.dom.isConnected && (s.ranges.length>1 || !s.main.empty))
        view.dispatch({effects:reflow.of(null)});
    });
    this.observer.observe(view.contentDOM);
    this.observer.observe(view.scrollDOM);
  }
  destroy(){this.observer.disconnect();}
});
export const editorSelectionLayer=[continuousSelection,reflowObserver,layer({
  above:false, class:"cm-selectionLayer",
  mount:(dom,view)=>{layers.set(view,dom);},
  destroy:(_dom,view)=>{layers.delete(view);},
  markers:measuredRanges,
  update:u=>u.docChanged || u.selectionSet || u.viewportChanged || u.geometryChanged ||
    u.transactions.some(tr=>tr.effects.some(e=>e.is(reflow))),
})];
