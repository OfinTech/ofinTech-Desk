/** Mezgeb branding, kept in one place so the fork's diff against upstream OfinTech Desk stays small.
 *
 *  Interface strings stay written as upstream writes them ("OfinTech Desk ..."), because the English text is also
 *  the key into every translation dictionary. `tr()` swaps the product name after the lookup, so the dictionaries
 *  and upstream's own string changes keep merging cleanly. */

/** The edition this build is running as: the desktop app is Mezgeb Desk, the Team Server is Mezgeb Enterprise. */
export const TIER: "Desk" | "Enterprise" = typeof window !== "undefined" && window.desk ? "Desk" : "Enterprise";

export const BRAND = {
  /** The full product name shown to people. */
  name: `Mezgeb ${TIER}`,
  /** The word in the wordmark. */
  wordmark: "MEZGEB",
  tier: TIER,
  /** The upstream product this is built on (Apache-2.0); the name is used only to describe the origin. */
  upstream: "OfinTech Desk",
} as const;

/** The product name as upstream writes it in interface text. */
const UPSTREAM_NAMES = ["OfinTech Desk"];

/** Replace the upstream product name in an interface string with this build's name. */
export function rebrand(text: string): string {
  let out = text;
  for (const n of UPSTREAM_NAMES) if (out.includes(n)) out = out.split(n).join(BRAND.name);
  return out;
}
