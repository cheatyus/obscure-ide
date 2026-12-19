/** Shared filename and Markdown fence lookup. Grammar chunks stay local. */
import { LanguageDescription, LanguageSupport, StreamLanguage, type StreamParser } from "@codemirror/language";
import { css } from "@codemirror/lang-css";
import { html } from "@codemirror/lang-html";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { python } from "@codemirror/lang-python";
import { xml } from "@codemirror/lang-xml";
import { styleTags, Tag, tags } from "@lezer/highlight";

const suffixes = new Map<string, LanguageDescription>();
const aliases = new Map<string, LanguageDescription>();
const filenames = new Map<string, LanguageDescription>();
function register(name:string, extensions:string[], fenceAliases:string[], support:LanguageSupport|(() => Promise<LanguageSupport>),
                  exact:string[]=[]){
  const description = LanguageDescription.of({
    name, extensions, alias:fenceAliases,
    ...(typeof support === "function" ? {load:support} : {support}),
  });
  for(const ext of extensions)suffixes.set(ext,description);
  for(const alias of [name.toLowerCase(), ...fenceAliases])aliases.set(alias,description);
  for(const file of exact)filenames.set(file,description);
}
const stream = (name:string, parser:StreamParser<unknown>) => new LanguageSupport(StreamLanguage.define({...parser,name}));

export const cppDirectiveTag = Tag.define(tags.processingInstruction);
const cppDirectiveProps = styleTags({
  "PreprocDirectiveName #include #ifdef #ifndef #if #define #else #endif #elif": cppDirectiveTag,
});

register("C++", ["c","cpp","cc","cxx","c++","cp","h","hh","hpp","hxx","h++","inl","ipp","tpp","ixx","cppm"],
  ["c","cpp","cxx","cc","h","hpp"], () => import("@codemirror/lang-cpp").then(({cppLanguage}) =>
    new LanguageSupport(cppLanguage.configure({props:[cppDirectiveProps]}))));
register("C#", ["cs","csx"], ["csharp","cs"], () => import("@codemirror/legacy-modes/mode/clike").then(m=>stream("csharp",m.csharp)));
register("Visual Basic", ["vb"], ["vb","vbnet","visualbasic"], () => import("@codemirror/legacy-modes/mode/vb").then(m=>stream("vb",m.vb)));
register("Java", ["java"], [], () => import("@codemirror/legacy-modes/mode/clike").then(m=>stream("java",m.java)));
register("Rust", ["rs"], ["rs"], () => import("@codemirror/legacy-modes/mode/rust").then(m=>stream("rust",m.rust)));
register("Lua", ["lua"], [], () => import("@codemirror/legacy-modes/mode/lua").then(m=>stream("lua",m.lua)));
register("Go", ["go"], ["golang"], () => import("@codemirror/legacy-modes/mode/go").then(m=>stream("go",m.go)));
register("SQL", ["sql"], [], () => import("@codemirror/legacy-modes/mode/sql").then(m=>stream("sql",m.standardSQL)));
register("PostgreSQL", ["psql"], ["postgres","pg"], () => import("@codemirror/legacy-modes/mode/sql").then(m=>stream("sql",m.pgSQL)));
register("Shell", ["sh","bash","zsh"], ["sh","bash","zsh"], () => import("@codemirror/legacy-modes/mode/shell").then(m=>stream("shell",m.shell)),
  [".bashrc",".bash_profile",".zshrc",".profile"]);
register("PowerShell", ["ps1","psm1","psd1"], ["ps1","ps","pwsh"],
  () => import("@codemirror/legacy-modes/mode/powershell").then(m=>stream("powershell",m.powerShell)));
register("Batch", ["bat","cmd"], ["cmd","dosbatch"], () => import("./script-languages").then(m=>m.batch));
register("PostScript", ["ps"], [], () => import("./script-languages").then(m=>m.postScript));
register("Python", ["py","pyw"], ["py","python3"], python());
register("JavaScript", ["js","mjs","cjs"], ["js","mjs","cjs","node"], javascript({jsx:true}));
register("JSX", ["jsx"], [], javascript({jsx:true}));
register("TypeScript", ["ts","mts","cts"], ["ts","mts","cts"], javascript({typescript:true}));
register("TSX", ["tsx"], [], javascript({typescript:true,jsx:true}));
register("JSON", ["json"], [], json());
register("JSONC", ["jsonc"], [], () => import("@codemirror/legacy-modes/mode/javascript").then(m=>stream("jsonc",m.json)));
register("XML", ["xml","xsd","xhtml","svg","xaml","slnx","csproj","vcxproj","vbproj","props","targets"], ["svg","xhtml"], xml());
register("HTML", ["html","htm"], ["htm"], html());
register("CSS", ["css"], [], css());
register("SCSS", ["scss"], [], () => import("@codemirror/legacy-modes/mode/css").then(m=>stream("scss",m.sCSS)));
register("Less", ["less"], [], () => import("@codemirror/legacy-modes/mode/css").then(m=>stream("less",m.less)));
register("YAML", ["yaml","yml"], ["yml"], () => import("@codemirror/legacy-modes/mode/yaml").then(m=>stream("yaml",m.yaml)));
register("TOML", ["toml"], [], () => import("@codemirror/legacy-modes/mode/toml").then(m=>stream("toml",m.toml)), ["cargo.lock"]);
register("Ruby", ["rb","rake","gemspec"], ["rb"], () => import("@codemirror/legacy-modes/mode/ruby").then(m=>stream("ruby",m.ruby)),
  ["gemfile","rakefile"]);
register("PHP", ["php","phtml"], [], () => import("@codemirror/lang-php").then(m=>m.php()));
const phpFence = LanguageDescription.of({name:"PHP snippet",load:()=>import("@codemirror/lang-php").then(m=>m.php({plain:true}))});
aliases.set("php",phpFence);
register("Dockerfile", [], ["docker"], () => import("@codemirror/legacy-modes/mode/dockerfile").then(m=>stream("dockerfile",m.dockerFile)),
  ["dockerfile","containerfile"]);
register("CMake", ["cmake"], [], () => import("@codemirror/legacy-modes/mode/cmake").then(m=>stream("cmake",m.cmake)),
  ["cmakelists.txt"]);
register("Properties", ["properties","ini"], ["ini"], () => import("@codemirror/legacy-modes/mode/properties").then(m=>stream("properties",m.properties)));

export function languageForFilename(name:string):LanguageDescription|undefined {
  const lower=name.toLowerCase();
  const index=lower.lastIndexOf(".");
  return filenames.get(lower) ?? (lower.endsWith(".vcxproj.filters") ? suffixes.get("xml")
    : index>0 ? suffixes.get(lower.slice(index+1)) : undefined);
}

/** Exact aliases only: an unknown fence remains code without invented tokens. */
export function languageForFence(info:string):LanguageDescription|null {
  return aliases.get(info.toLowerCase()) ?? null;
}
