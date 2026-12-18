/** Local presentation state; no paths, file moves, or imported workspace settings. */
export const explorerSections = ["editors", "folders", "outline", "timeline", "npm", "chat"] as const;
export type ExplorerSectionId = typeof explorerSections[number];
export type ExplorerRootOrders = Record<string, string[]>;
const digest = /^[0-9a-f]{24}$/;

export function cleanExplorerSections(raw: unknown): ExplorerSectionId[] {
  const list = Array.isArray(raw) ? raw.filter((x): x is ExplorerSectionId => explorerSections.includes(x)) : [];
  return Array.from(new Set([...list, ...explorerSections]));
}

export function cleanExplorerRoots(raw: unknown): ExplorerRootOrders {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const pairs = Object.entries(raw).filter(([key, list]) =>
    digest.test(key) && Array.isArray(list) && list.length <= 16 &&
    list.every(x => typeof x === "string" && digest.test(x)) && new Set(list).size === list.length).slice(0, 4);
  return Object.fromEntries(pairs);
}

export function orderVisible<T extends string>(order: readonly T[], shown: readonly T[]): T[] {
  const known = new Set(shown);
  return Array.from(new Set([...order.filter(x => known.has(x)), ...shown]));
}

export function moveBeforeAfter<T extends string>(order: readonly T[], from: T, target: T, after: boolean): T[] {
  if (from === target || !order.includes(from) || !order.includes(target)) return [...order];
  const moved = order.filter(x => x !== from);
  moved.splice(moved.indexOf(target) + Number(after), 0, from);
  return moved;
}
