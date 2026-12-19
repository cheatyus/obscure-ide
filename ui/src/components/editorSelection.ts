// Like Code OSS's SelectionsOverlay, paint the selected *text* on each visual
// line. The browser has already shaped tabs, ligatures, RTL and wrapped text.
// Measure only CodeMirror's visible ranges during its batched read phase.
import { StateEffect } from "@codemirror/state";
import { Direction, EditorView, RectangleMarker, ViewPlugin, layer } from "@codemirror/view";

type Box = {left:number; right:number; top:number; bottom:number};
const fill = "cm-selectionBackground";
const layers = new WeakMap<EditorView,HTMLElement>();
const reflow = StateEffect.define<null>();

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
        if(pos<end) {
          const startDOM=view.domAtPos(pos), endDOM=view.domAtPos(end);
          range.setStart(startDOM.node,startDOM.offset);
          range.setEnd(endDOM.node,endDOM.offset);
          for(const box of range.getClientRects())
            if(box.width>.01 && box.height>0) boxes.push(box);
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
            boxes.push({left:x,right:x+char,top:edge.top,bottom:edge.bottom});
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
    if(current && Math.abs(current.top-box.top)<.6 && Math.abs(current.bottom-box.bottom)<.6 && box.left<=current.right+.6)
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
export const editorSelectionLayer=[reflowObserver,layer({
  above:false, class:"cm-selectionLayer",
  mount:(dom,view)=>{layers.set(view,dom);},
  destroy:(_dom,view)=>{layers.delete(view);},
  markers:measuredRanges,
  update:u=>u.docChanged || u.selectionSet || u.viewportChanged || u.geometryChanged ||
    u.transactions.some(tr=>tr.effects.some(e=>e.is(reflow))),
})];
