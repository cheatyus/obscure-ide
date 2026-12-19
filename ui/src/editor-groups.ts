export type EditorSeat = "main" | "side";
export type SplitAxis = "columns" | "rows";
export type EditorGroups = Readonly<{
  tabs: Readonly<Record<EditorSeat, readonly string[]>>;
  selected: Readonly<Record<EditorSeat, string>>;
  focus: EditorSeat;
  split: boolean;
  axis: SplitAxis;
}>;
export const emptyEditorGroups: EditorGroups = {
  tabs: { main: [], side: [] }, selected: { main: "", side: "" },
  focus: "main", split: false, axis: "columns",
};
export const otherEditorSeat = (group: EditorSeat): EditorSeat => group === "main" ? "side" : "main";
export const seatOf = (state:EditorGroups, uid:string) =>
  state.tabs.main.includes(uid) ? "main" : state.tabs.side.includes(uid) ? "side" : undefined;

function nextAt(list:readonly string[], uid:string, surviving:readonly string[]) {
  return surviving[Math.min(Math.max(list.indexOf(uid),0),surviving.length-1)] || "";
}
export function focusEditorSeat(state:EditorGroups, seat:EditorSeat):EditorGroups {
  return state.focus === seat || (seat === "side" && !state.split) ? state : {...state,focus:seat};
}
export function splitEditorGroups(state:EditorGroups, axis:SplitAxis):EditorGroups {
  return state.split && state.axis === axis ? state : {...state,split:true,axis};
}
export function selectGroupedTab(state:EditorGroups, uid:string, target?:EditorSeat):EditorGroups {
  if(!uid) return state;
  const from=seatOf(state,uid), to=target ?? from ?? state.focus;
  if(from === to && state.selected[to] === uid && state.focus === to) return state;
  const other=otherEditorSeat(to);
  const there=state.tabs[other].filter(id=>id!==uid);
  const next=state.selected[other]===uid ? nextAt(state.tabs[other],uid,there) : state.selected[other];
  return {...state,
    tabs:{ ...state.tabs,
      [to]:from===to ? state.tabs[to] : [...state.tabs[to],uid],
      [other]:there,
    },
    selected:{ ...state.selected,[to]:uid,[other]:next },
    focus:to,split:state.split||to==="side",
  };
}
export function keepGroupedTabs(state:EditorGroups, ids:ReadonlySet<string>):EditorGroups {
  const main=state.tabs.main.filter(uid=>ids.has(uid)), side=state.tabs.side.filter(uid=>ids.has(uid));
  const tabs={main,side};
  const pick=(seat:EditorSeat)=>ids.has(state.selected[seat]) ? state.selected[seat] :
    nextAt(state.tabs[seat],state.selected[seat],tabs[seat]);
  const focus=tabs[state.focus].length || !tabs[otherEditorSeat(state.focus)].length ? state.focus : otherEditorSeat(state.focus);
  return {...state,tabs,focus,selected:{main:pick("main"),side:pick("side")}};
}
/** Close a group container by joining its tabs, not by closing documents. */
export function joinEditorGroups(state:EditorGroups, group:EditorSeat):EditorGroups {
  if(!state.split) return state;
  const retained=otherEditorSeat(group);
  const main=[...state.tabs[retained],...state.tabs[group]];
  return {...emptyEditorGroups,axis:state.axis,tabs:{main,side:[]},
    selected:{main:state.selected[retained] || state.selected[group],side:""}};
}
