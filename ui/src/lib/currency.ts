// How many decimals the amounts of a currency are shown and compared with.
//
// The same list as the engine's (engine/desk_engine/currency.py), which a test compares with this one. Intl is not
// asked: it gives IQD three decimals and JPY none, and the engine keeps both to two.

export const THREE_DECIMALS = ["BHD", "JOD", "KWD", "OMR"];

/** The decimals of a currency code; two when the code is unknown or missing. */
export function decimals(currency?: string | null): number {
  return THREE_DECIMALS.includes((currency || "").toUpperCase()) ? 3 : 2;
}

/** Half the smallest amount of a currency: anything nearer to zero than this is shown as zero. */
export function halfUnit(currency?: string | null): number {
  return 0.5 * 10 ** -decimals(currency);
}
