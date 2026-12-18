/** Only JavaScript/TypeScript document buffers are provided to the local worker. */
export interface SemanticDoc { id: string; name: string; path: string; text: string }
export interface SemanticSpan { start: number; end: number }
export interface SemanticLocation extends SemanticSpan {
  id: string; name: string; path: string; line: number; column: number;
}
export interface SemanticChange extends SemanticSpan { text: string }
export interface SemanticEdits { id: string; changes: SemanticChange[] }
export interface SemanticFormat { tabSize?: number; insertSpaces?: boolean }
export interface SemanticRefactor { refactor: string; action: string; label: string }
export interface SemanticCall { symbol: string; item: SemanticLocation; sites: SemanticLocation[] }
export interface SemanticCallNode { symbol: string; item: SemanticLocation; incoming: SemanticCall[]; outgoing: SemanticCall[] }
export interface SemanticFix {
  title: string;
  diagnostic: SemanticSpan & { code: number; message: string };
  edits: SemanticEdits[];
}
type Position = "definition" | "references" | "typeDefinition" | "implementations";
export type SemanticRequest = { docs: SemanticDoc[]; current: string } & (
  { operation: Position; offset: number } |
  { operation: "rename"; offset: number; newName: string } |
  { operation: "format"; options?: SemanticFormat } |
  { operation: "calls"; offset: number } |
  { operation: "codeFixes"; range: SemanticSpan; options?: SemanticFormat } |
  { operation: "refactors"; range: SemanticSpan } |
  { operation: "refactor"; range: SemanticSpan; refactor: string; action: string }
);
export type SemanticResult = SemanticLocation[] | SemanticEdits[] | SemanticRefactor[] | SemanticCallNode[] | SemanticFix[];

export const semanticExtensions = /\.(?:[cm]?[jt]s|[jt]sx)$/i;
export const supportsSemantic = (name: string): boolean => semanticExtensions.test(name);
