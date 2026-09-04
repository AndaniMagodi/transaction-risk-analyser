import { AxiosError } from "axios"

const FALLBACK_MESSAGE = "Something went wrong. Please try again."

interface ValidationDetail {
  loc?: (string | number)[]
  msg?: string
}

const fromValidationDetail = (detail: ValidationDetail[]) => {
  const first = detail[0]
  if (!first?.msg) return FALLBACK_MESSAGE
  const field = first.loc?.filter((part) => part !== "body").join(".")
  return field ? `${field}: ${first.msg}` : first.msg
}

export const apiErrorMessage = (error: unknown): string => {
  if (!(error instanceof AxiosError)) {
    return error instanceof Error ? error.message : FALLBACK_MESSAGE
  }

  if (error.code === "ERR_NETWORK") {
    return "Could not reach the server. Check that the backend is running."
  }

  const detail = error.response?.data?.detail
  if (typeof detail === "string") return detail
  if (Array.isArray(detail)) return fromValidationDetail(detail)

  return error.message || FALLBACK_MESSAGE
}
