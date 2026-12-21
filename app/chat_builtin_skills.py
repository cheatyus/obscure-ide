"""Built-in universal workflow skills bundled with Obscure."""
from __future__ import annotations

_BUILTIN_SKILLS: tuple[dict[str, str], ...] = (
    {
        "id": "skill-builtin-browser",
        "label": "browser",
        "description": "Controlar e inspecionar páginas web no navegador (clicar, preencher, DOM, console e screenshots).",
        "text": """# Universal Skill: Browser Automation & Live Web Inspection

Use this workflow whenever a task involves opening, testing, scraping/reading, debugging, or interacting with a live website or local web app (`http://` / `https://` / `localhost`).

## Tooling order on Windows / Obscure
1. **Native `workspace.browser` tool (preferred when available):**
   - `open` (`url`): navigate to an `http://` or `https://` URL and wait for page load.
   - `read`: inspect current URL, page title, rendered visible text, interactive element selectors, and captured `console.error` / `pageerror` / HTTP >= 400 errors.
   - `click` (`selector`): click buttons, links, tabs, or `text=<label>` elements, then re-read page state.
   - `type` (`selector`, `value`): fill inputs or textareas cleanly (triggers React/DOM input events).
   - `eval` (`value`): run a JS expression inside the live DOM when you need computed styles, bounding boxes, network state, or DOM queries.
   - `screenshot` (`value` optional relative path): save a PNG screenshot to inspect or archive visual evidence.
   - `close`: shut down the headless Chromium session when finished.
2. **CLI fallback (`run_command` when `workspace.browser` is not exposed, e.g. Codex / Antigravity CLI):**
   - Start any local dev server cleanly in the background first and wait for `127.0.0.1:<port>` to respond instead of blocking a foreground command.
   - Use project Playwright (`playwright` in Node/Python) if installed; otherwise drive the installed Windows Chromium/Edge binary (`%LOCALAPPDATA%\\ms-playwright\\chromium-*` or `msedge.exe` / `chrome.exe`) via `--headless=new --remote-debugging-port=0` and CDP, and always terminate the child browser process before finishing.

## Rules & boundaries
- Observe real rendered DOM text, layout geometry, and console/network errors — never guess page state without loading it.
- Only visit `http://` and `https://` URLs. Never attempt to bypass logins, paywalls, or anti-bot / CAPTCHA gates; report the block cleanly to the user.
- After UI edits, verify both desktop (`>=1280px`) and mobile (`~390px`) viewports and confirm zero uncaught console or page errors.""",
    },
    {
        "id": "skill-builtin-debugger",
        "label": "debugger",
        "description": "Diagnosticar bugs na causa raiz usando logs, stack traces, Terminal e Problemas.",
        "text": """# Universal Skill: Systematic Debugger

Diagnose errors, flaky behavior, crashes, and test failures by locating and proving the root cause before patching.

## Process
1. **Gather live signals first:**
   - Call `read_problems` and `read_terminal` when investigating build, syntax, runtime, or UI issues.
   - Read exact stack traces, error codes, exit statuses, and the exact source lines referenced before hypothesizing.
2. **Reproduce minimally:**
   - Isolate a fast reproduction command or unit test via `run_command` so you can observe the failure before and after the fix.
3. **Trace data & state flow:**
   - Check recent changes, race conditions, async lifecycle cleanup, stale closures, path normalization on Windows, and silent `except`/error swallowing.
   - Verify assumptions against real code — never blame external dependencies without proving where values diverge.
4. **Fix at the source & add regression test:**
   - Patch the root cause minimally without broad side edits.
   - Re-run the failing reproduction plus surrounding tests cleanly and report exact commands and observed outputs.""",
    },
    {
        "id": "skill-builtin-code-review",
        "label": "code-review",
        "description": "Revisão rigorosa de código e diffs buscando bugs, regressões, edge cases e duplicação.",
        "text": """# Universal Skill: Rigorous Code Review

Review changed or target code like a senior engineer auditing production code before merge.

## What to hunt
1. **Correctness & regressions:** off-by-one errors, broken invariants, null/None dereferences, stale closures, wrong Windows path handling, missing error propagation.
2. **Concurrency & resources:** unclosed processes/sockets/files/timers, thread lock ordering, cancelled turns leaking background work.
3. **Edge cases & bounds:** empty inputs, oversized payloads, invalid UTF-8, symlinks/reparse points, unexpected API response shapes.
4. **Code quality:** duplicated logic that should share one helper, deep nesting replaceable with early returns, overly complex special cases.

## Output rules
- Read the actual implementation and callers (`read`, `list`, `run_command` `git diff`) before commenting.
- Cite exact file paths, line numbers, trigger scenarios, and concrete fixes for every real issue found — avoid nitpicks with zero impact.""",
    },
    {
        "id": "skill-builtin-verifier",
        "label": "verifier",
        "description": "Validar mudanças ponta a ponta com build, testes reais e checagem observada.",
        "text": """# Universal Skill: End-to-End Verification

Verify that changes actually work in practice by exercising builds, real commands, UIs, and tests — never relying on static inspection alone.

## Verification workflow
1. Identify the exact proof needed: unit tests, typecheck/bundler build (`tsc` / `vite build`), native binary smoke test / `--self-check`, or live HTTP/browser flow.
2. Check `read_problems` and `read_terminal` to ensure zero leftover errors or warnings.
3. Run the verification suite *after* your final edit (`run_command`, `browser`, etc.).
4. Check edge cases and negative paths, not just the happy path.
5. Report only verified results directly observed in tool output, naming exact commands, counts, failures, or skipped checks without extrapolating.""",
    },
    {
        "id": "skill-builtin-plan",
        "label": "plan",
        "description": "Planejar arquitetura, mapear arquivos e definir etapas seguras antes de codar.",
        "text": """# Universal Skill: Software Architect & Planner

Explore the codebase thoroughly and design a clear, modular implementation plan before making risky or multi-file changes.

## Planning checklist
1. **Map affected scope:** list directories/files and read key entry points, data types, IPC/bridge contracts, and existing tests.
2. **Preserve existing patterns & invariants:** reuse existing helpers, respect security/path boundaries, localization catalogs, and test contracts.
3. **Consider trade-offs cleanly:** highlight breaking changes, backwards compatibility, edge cases, and simpler alternatives.
4. **Write concrete ordered steps:** specify exact files, responsibilities, and verification commands so execution has zero guesswork.""",
    },
    {
        "id": "skill-builtin-simplify",
        "label": "simplify",
        "description": "Refatorar código buscando clareza, reuso, funções menores e zero lógica duplicada.",
        "text": """# Universal Skill: Code Simplification & Reuse

Refactor working code so it stays clean, idiomatic, readable, and easy to maintain without altering external behavior.

## Refactoring principles
1. **Eliminate duplication:** extract repeated blocks or data-driven mappings instead of maintaining parallel branches.
2. **Flatten control flow:** prefer shallow nesting and early returns over deeply indented `if/else` chains.
3. **Single-purpose functions:** split long functions with clear responsibilities and keep helpers cohesive.
4. **Stay scoped:** clean only the relevant module(s) cleanly and re-run existing tests afterward to confirm behavior is unchanged.""",
    },
    {
        "id": "skill-builtin-frontend-design",
        "label": "frontend-design",
        "description": "Engenharia de interface UI/UX acessível (WCAG), hierarquia visual, tipografia e responsividade.",
        "text": """# Universal Skill: Frontend UI/UX Design Engineering

Build refined, purposeful web and desktop interfaces with crisp hierarchy, accessible semantics, and zero generic visual clutter.

## Design principles
1. **Match the host system:** reuse existing CSS variables, spacing rhythm, typography scale, dark/light tokens, and icon grammar cleanly instead of inventing conflicting styles.
2. **Clear visual hierarchy:** prioritize primary actions, concise copy, scannable density, and clean alignment without overcrowded toolbars.
3. **Complete UI states:** handle loading, empty, error, disabled, overflow/long filenames, and keyboard focus (`aria-*`, semantic buttons/inputs, Escape/Enter navigation).
4. **Verify visually & structurally:** check build/typecheck cleanly and, when running a web surface, verify rendered layout across desktop and narrow widths.""",
    },
    {
        "id": "skill-builtin-security-review",
        "label": "security-review",
        "description": "Auditar fronteiras de confiança, validação de entradas, caminhos, comandos, segredos e auth.",
        "text": """# Universal Skill: Security Audit & Hardening

Audit target code and diffs specifically for high-confidence vulnerabilities and unsafe trust boundaries.

## Security checklist
1. **Filesystem & paths:** block traversal (`..`), UNC/drive escapes, symlinks/junctions/reparse points, and unsafe overwrites outside granted roots.
2. **Command & script execution:** avoid shell string interpolation of untrusted inputs; pass arguments/env arrays explicitly with strict validation.
3. **Web & URLs:** restrict URL schemes (`http`/`https` only), neutralize XSS (`dangerouslySetInnerHTML`, unescaped HTML/XML), validate CORS/CSP/redirects.
4. **Secrets & auth:** never log, embed in prompts, or store plaintext tokens/API keys on disk; confirm scoped credentials and clean teardown on disconnect.""",
    },
)

_BY_ID: dict[str, dict[str, str]] = {row["id"]: row for row in _BUILTIN_SKILLS}


def list_builtin_skills() -> list[dict[str, object]]:
    """Return metadata-only entries for built-in universal skills."""
    return [
        {
            "id": row["id"],
            "label": row["label"],
            "description": row["description"],
            "builtin": True,
        }
        for row in _BUILTIN_SKILLS
    ]


def is_builtin_skill(skill_id: object) -> bool:
    return isinstance(skill_id, str) and skill_id in _BY_ID


def load_builtin_skill(skill_id: str) -> dict[str, str] | None:
    """Return full manifest dict ({id, label, description, text}) or None if unknown."""
    row = _BY_ID.get(skill_id)
    if row is None:
        return None
    return dict(row)
