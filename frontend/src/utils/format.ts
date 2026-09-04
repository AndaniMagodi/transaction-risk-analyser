const zarFormatter = new Intl.NumberFormat("en-ZA", {
  style: "currency",
  currency: "ZAR",
  maximumFractionDigits: 2,
})

export const formatZar = (amount: number) =>
  Number.isFinite(amount) ? zarFormatter.format(amount) : "—"

export const formatTimestamp = (iso: string) => {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? "Unknown date" : date.toLocaleString()
}
