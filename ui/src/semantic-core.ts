/** A TypeScript LanguageService over a bounded, read-only in-memory filesystem. */
import ts from "typescript";
import {supportsSemantic, type SemanticDoc, type SemanticRequest, type SemanticResult,
  type SemanticLocation, type SemanticEdits, type SemanticFormat, type SemanticSpan,
  type SemanticRefactor, type SemanticCall, type SemanticCallNode, type SemanticFix} from "./semantic-model";

const MAX_OPEN = 48;
const MAX_PER_DOCUMENT = 300_000;
const MAX_TOTAL = 1_000_000;
const MAX_MATCHES = 500;
const MAX_CHANGES = 1200;
const MAX_REFACTOR_OUTPUT = 800_000;
const lower = (name: string) => name.toLowerCase();
const base = (path: string) => path.slice(path.lastIndexOf("/") + 1);

type Indexed = SemanticDoc & { file: string; version: number };
const preferences: ts.UserPreferences = {
  providePrefixAndSuffixTextForRename: true,
  allowRenameOfImportPath: false,
  provideRefactorNotApplicableReason: false,
};

function normalizePath(path: string) {
  if (typeof path !== "string" || path.length > 1000 || /[\x00-\x1f\\:]/.test(path))
    throw Error("Caminho virtual inválido para navegação.");
  const parts = path.split("/");
  if (parts[0] !== "" || parts.length < 2 || parts.slice(1).some(p => !p || p === "." || p === ".."))
    throw Error("A navegação exige um caminho virtual absoluto.");
  return path;
}

function formatSettings(options?: SemanticFormat): ts.FormatCodeSettings {
  const size = options?.tabSize ?? 2;
  if (!Number.isInteger(size) || size < 1 || size > 16) throw Error("Largura de tabulação inválida.");
  return {
    indentSize: size, tabSize: size, convertTabsToSpaces: options?.insertSpaces ?? true,
    newLineCharacter: "\n", indentStyle: ts.IndentStyle.Smart,
    insertSpaceAfterCommaDelimiter: true, insertSpaceAfterSemicolonInForStatements: true,
    insertSpaceBeforeAndAfterBinaryOperators: true, insertSpaceAfterKeywordsInControlFlowStatements: true,
    insertSpaceAfterFunctionKeywordForAnonymousFunctions: true,
    insertSpaceAfterOpeningAndBeforeClosingNonemptyBraces: true,
  };
}

function checkedOffset(value: number, doc: Indexed) {
  if (!Number.isInteger(value) || value < 0 || value > doc.text.length)
    throw Error("Posição não corresponde ao documento aberto.");
  return value;
}

function checkedRange(range: SemanticSpan, doc: Indexed): ts.TextRange | number {
  const pos = checkedOffset(range.start, doc), end = checkedOffset(range.end, doc);
  if (pos > end) throw Error("Seleção inválida.");
  return pos === end ? pos : {pos, end};
}

export class LocalSemantic {
  private files = new Map<string, Indexed>();
  private names = new Map<string, Indexed>();
  private dirs = new Map<string, Set<string>>();
  private projectVersion = 0;
  private nextVersion = 0;
  private readonly service: ts.LanguageService;

  constructor(messages?: Record<string, string>) {
    const settings: ts.CompilerOptions = {
      allowJs: true, checkJs: false, noLib: true, noEmit: true, skipLibCheck: true,
      jsx: ts.JsxEmit.Preserve, target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.ESNext,
      moduleResolution: ts.ModuleResolutionKind.Bundler,
      moduleDetection: ts.ModuleDetectionKind.Force,
      resolvePackageJsonExports: false, resolvePackageJsonImports: false, types: [],
    };
    const host: ts.LanguageServiceHost = {
      getLocalizedDiagnosticMessages: () => messages,
      getScriptFileNames: () => [...this.files.values()].map(x => x.file),
      getScriptVersion: file => String(this.files.get(lower(file))?.version ?? 0),
      getScriptSnapshot: file => {
        const doc = this.files.get(lower(file));
        return doc ? ts.ScriptSnapshot.fromString(doc.text) : undefined;
      },
      getCompilationSettings: () => settings,
      getCurrentDirectory: () => "/",
      getDefaultLibFileName: () => "/__no_external_types__.d.ts",
      getProjectVersion: () => String(this.projectVersion),
      useCaseSensitiveFileNames: () => false,
      fileExists: file => this.files.has(lower(file)),
      readFile: file => this.files.get(lower(file))?.text,
      directoryExists: dir => this.dirs.has(lower(dir)),
      getDirectories: dir => [...this.dirs.get(lower(dir)) ?? []],
      readDirectory: () => [], // The host never probes disk, packages, or the network.
    };
    this.service = ts.createLanguageService(host, ts.createDocumentRegistry(false, "/"));
  }

  private update(input: SemanticDoc[]) {
    if (!Array.isArray(input) || input.length > 72)
      throw Error("Feche algumas abas para usar a navegação semântica local.");
    const files = new Map<string, Indexed>();
    const names = new Map<string, Indexed>();
    const dirs = new Map<string, Set<string>>([["/", new Set()]]);
    let total = 0, changed = false;
    for (const doc of input) {
      if (!doc || typeof doc.name !== "string" || doc.name.length > 260 || !supportsSemantic(doc.name)) continue;
      if (typeof doc.id !== "string" || !doc.id || doc.id.length > 200 || typeof doc.text !== "string")
        throw Error("Documento inválido para análise.");
      const file = normalizePath(doc.path), canonical = lower(file);
      if (lower(base(file)) !== lower(doc.name) || files.has(canonical) || names.has(doc.id))
        throw Error("Existem caminhos duplicados ou incompatíveis nas abas.");
      if (doc.text.length > MAX_PER_DOCUMENT)
        throw Error("Uma das abas JS/TS é grande demais para a análise local (limite de 300 mil caracteres).");
      total += doc.text.length;
      if (files.size >= MAX_OPEN || total > MAX_TOTAL)
        throw Error("Limite da análise local: 48 arquivos JS/TS e 1 milhão de caracteres em aberto.");
      const old = this.files.get(canonical);
      const reuse = old?.file === file && old.id === doc.id && old.text === doc.text && old.name === doc.name;
      const entry: Indexed = reuse ? old : {...doc, file, version: ++this.nextVersion};
      changed ||= !reuse;
      files.set(canonical, entry);
      names.set(entry.id, entry);
      let child = file.slice(0, file.lastIndexOf("/")) || "/";
      while (child !== "/") {
        const parent = child.slice(0, child.lastIndexOf("/")) || "/";
        if (!dirs.has(lower(child))) dirs.set(lower(child), new Set());
        const kids = dirs.get(lower(parent)) ?? new Set();
        kids.add(base(child));
        dirs.set(lower(parent), kids);
        child = parent;
      }
    }
    if (changed || files.size !== this.files.size) ++this.projectVersion;
    this.files = files;
    this.names = names;
    this.dirs = dirs;
  }

  private locations(spans: readonly {fileName: string; textSpan: ts.TextSpan}[] | undefined): SemanticLocation[] {
    if (!spans?.length) return [];
    const output: SemanticLocation[] = [], seen = new Set<string>();
    for (const {fileName, textSpan} of spans) {
      const doc = this.files.get(lower(fileName));
      if (!doc) continue;
      const {start, length} = textSpan, end = start + length, key = doc.id + ":" + start + ":" + end;
      if (seen.has(key)) continue;
      seen.add(key);
      if (output.length >= MAX_MATCHES)
        throw Error("Há mais de 500 ocorrências nas abas abertas. A busca não foi truncada.");
      const source = this.service.getProgram()?.getSourceFile(doc.file);
      if (!source) continue;
      const point = source.getLineAndCharacterOfPosition(start);
      output.push({id:doc.id, name:doc.name, path:doc.path, start, end, line:point.line+1, column:point.character+1});
    }
    return output;
  }

  private changes(edits: readonly ts.FileTextChanges[]): SemanticEdits[] {
    const output = new Map<string, SemanticEdits["changes"]>();
    let count = 0, size = 0;
    for (const file of edits) {
      const doc = this.files.get(lower(file.fileName));
      if (!doc || file.isNewFile)
        throw Error("A ação precisa de um arquivo que não está aberto. Nenhuma mudança foi aplicada.");
      const changes = output.get(doc.id) ?? [];
      for (const item of file.textChanges) {
        const {start, length} = item.span, end = start + length;
        if (start < 0 || end > doc.text.length)
          throw Error("A ação não corresponde ao texto atual.");
        const text = item.newText;
        size += text.length;
        if (++count > MAX_CHANGES || size > MAX_REFACTOR_OUTPUT)
          throw Error("A ação excede o limite de alterações locais; tente em um escopo menor.");
        changes.push({start, end, text});
      }
      output.set(doc.id, changes);
    }
    return [...output].filter(([,changes])=>changes.length>0).map(([id,changes])=>{
      changes.sort((a,b)=>a.start-b.start || a.end-b.end);
      for (let i=1;i<changes.length;i++) {
        if (changes[i].start < changes[i-1].end)
          throw Error("A ação retornou alterações sobrepostas. Nenhuma mudança foi aplicada.");
      }
      return {id,changes};
    });
  }

  private refactorOptions(doc: Indexed, range: ts.TextRange | number, wanted?: {refactor:string; action:string}): SemanticRefactor[] {
    const usable: SemanticRefactor[] = [];
    const groups = this.service.getApplicableRefactors(doc.file, range, preferences, "invoked", undefined, false);
    for (const group of groups) for (const action of group.actions) {
      if (action.notApplicableReason || /move\.(?:newFile|file)/i.test(action.kind ?? "")) continue;
      if (wanted && (group.name !== wanted.refactor || action.name !== wanted.action)) continue;
      usable.push({refactor:group.name, action:action.name, label:action.description});
      if (usable.length === 25) return usable;
    }
    return usable;
  }

  private calls(doc: Indexed, offset: number): SemanticCallNode[] {
    const prepared = this.service.prepareCallHierarchy(doc.file, offset);
    if (!prepared) return [];
    const items = Array.isArray(prepared) ? prepared : [prepared];
    if (items.length > 8) throw Error("Mais de oito símbolos nesta posição; selecione uma função específica.");
    const output: SemanticCallNode[] = [];
    let count = 0, siteCount = 0;
    const place = (item:ts.CallHierarchyItem) =>
      this.locations([{fileName:item.file,textSpan:item.selectionSpan}])[0];
    const shape = (item:ts.CallHierarchyItem, sites: readonly ts.TextSpan[], caller: string): SemanticCall[] => {
      const clicked = place(item);
      if (!clicked) return [];
      if (++count > 120 || (siteCount += sites.length) > MAX_MATCHES)
        throw Error("A hierarquia excedeu 120 relações ou 500 locais de chamada nas abas abertas.");
      return [{symbol:item.name,item:clicked,sites:this.locations(sites.map(textSpan=>({fileName:caller,textSpan})))}];
    };
    for (const tool of items) {
      const item = place(tool);
      if (!item) continue;
      const incoming = this.service.provideCallHierarchyIncomingCalls(tool.file,tool.selectionSpan.start);
      const outgoing = this.service.provideCallHierarchyOutgoingCalls(tool.file,tool.selectionSpan.start);
      output.push({symbol:tool.name,item,
        incoming:incoming.flatMap(c=>shape(c.from,c.fromSpans,c.from.file)),
        outgoing:outgoing.flatMap(c=>shape(c.to,c.fromSpans,tool.file))});
    }
    return output;
  }

  private codeFixes(doc: Indexed, range: SemanticSpan, options?: SemanticFormat): SemanticFix[] {
    const start = checkedOffset(range.start,doc), end = checkedOffset(range.end,doc);
    if (start > end) throw Error("Seleção inválida para correção de código.");
    const diagnostics = [
      ...this.service.getSyntacticDiagnostics(doc.file),
      ...this.service.getSemanticDiagnostics(doc.file),
    ];
    const fixes: SemanticFix[] = [], seen = new Set<string>();
    const settings = formatSettings(options);
    for (const diagnostic of diagnostics) {
      if (diagnostic.category !== ts.DiagnosticCategory.Error || !diagnostic.file
          || diagnostic.start === undefined || diagnostic.length === undefined) continue;
      const left = diagnostic.start, right = left+diagnostic.length;
      if (right < start || left > end) continue;
      const options = this.service.getCodeFixesAtPosition(doc.file,left,right,[diagnostic.code],settings,preferences);
      for (const alternative of options) {
        // Some TS code actions want to run an external command (such as installing
        // a package), generate unopened files, or write elsewhere. Never expose those.
        if (alternative.commands?.length) continue;
        const key = JSON.stringify([alternative.description,alternative.changes]);
        if (seen.has(key)) continue;
        seen.add(key);
        let edits: SemanticEdits[];
        try { edits = this.changes(alternative.changes); }
        catch { continue; }
        if (!edits.length) continue;
        fixes.push({title:alternative.description,
          diagnostic:{code:diagnostic.code,message:ts.flattenDiagnosticMessageText(diagnostic.messageText,"\n"),
            start:left,end:right},edits});
        if (fixes.length >= 20) return fixes;
      }
    }
    return fixes;
  }

  request(input: SemanticRequest): SemanticResult {
    this.update(input.docs);
    const doc = this.names.get(input.current);
    if (!doc) throw Error("A navegação semântica está disponível para arquivos JavaScript e TypeScript abertos.");
    const file = doc.file;
    switch (input.operation) {
      case "definition": return this.locations(this.service.getDefinitionAtPosition(file, checkedOffset(input.offset,doc)));
      case "references": return this.locations(this.service.getReferencesAtPosition(file, checkedOffset(input.offset,doc)));
      case "typeDefinition": return this.locations(this.service.getTypeDefinitionAtPosition(file, checkedOffset(input.offset,doc)));
      case "implementations": return this.locations(this.service.getImplementationAtPosition(file, checkedOffset(input.offset,doc)));
      case "calls": return this.calls(doc,checkedOffset(input.offset,doc));
      case "codeFixes": return this.codeFixes(doc,input.range,input.options);
      case "format": return this.changes([{fileName:file,textChanges:this.service.getFormattingEditsForDocument(file,formatSettings(input.options))}]);
      case "rename": {
        const offset = checkedOffset(input.offset,doc), name = input.newName;
        if (typeof name !== "string" || !/^#?[$_\p{ID_Start}][$\p{ID_Continue}\u200c\u200d]*$/u.test(name) || name.length > 120)
          throw Error("Escolha um novo identificador JavaScript/TypeScript válido.");
        const scan = ts.createScanner(ts.ScriptTarget.ESNext, true, ts.LanguageVariant.Standard, name);
        const kind = scan.scan();
        if (kind !== ts.SyntaxKind.Identifier && kind !== ts.SyntaxKind.PrivateIdentifier)
          throw Error("A palavra escolhida é reservada em JavaScript/TypeScript.");
        const info = this.service.getRenameInfo(file,offset,preferences);
        if (!info.canRename) throw Error(info.localizedErrorMessage || "Este símbolo não pode ser renomeado.");
        if (info.displayName.startsWith("#") !== name.startsWith("#"))
          throw Error("Mantenha o prefixo de campo privado, quando houver.");
        const matches = this.service.findRenameLocations(file,offset,false,false,preferences);
        if (!matches?.length) throw Error("Nenhuma ocorrência do símbolo nas abas abertas.");
        const edits: ts.FileTextChanges[] = matches.map(match=>({fileName:match.fileName,textChanges:[{
          span:match.textSpan, newText:(match.prefixText ?? "") + name + (match.suffixText ?? ""),
        }]}));
        return this.changes(edits);
      }
      case "refactors": return this.refactorOptions(doc,checkedRange(input.range,doc));
      case "refactor": {
        const range = checkedRange(input.range,doc);
        const option = this.refactorOptions(doc,range,input)[0];
        if (!option) throw Error("A refatoração não está disponível para esta seleção.");
        const edits = this.service.getEditsForRefactor(file,formatSettings(),range,option.refactor,option.action,preferences);
        if (!edits) throw Error("O TypeScript não retornou alterações para esta ação.");
        return this.changes(edits.edits);
      }
    }
  }

  dispose() { this.service.dispose(); }
}
