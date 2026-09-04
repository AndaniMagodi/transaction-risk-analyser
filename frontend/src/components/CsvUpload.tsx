import { useRef, useState } from "react"
import Papa from "papaparse"
import { Box, Typography } from "@mui/material"
import UploadFileIcon from "@mui/icons-material/UploadFile"
import type { Transaction } from "../api/analysis"

const REQUIRED_COLUMNS = ["amount", "merchant", "date"]
const MAX_TRANSACTIONS = 2000
const MAX_FILE_BYTES = 5 * 1024 * 1024
const MAX_REPORTED_ROWS = 5

interface Props {
  onParsed: (transactions: Transaction[] | null) => void
}

interface ParsedRow {
  [key: string]: unknown
}

const missingColumns = (fields: string[]) => {
  const present = new Set(fields.map((f) => f.trim().toLowerCase()))
  return REQUIRED_COLUMNS.filter((column) => !present.has(column))
}

const toTransaction = (row: ParsedRow, index: number): Transaction | null => {
  const amount = Number(row.amount)
  const merchant = String(row.merchant ?? "").trim()
  const date = String(row.date ?? "").trim()

  if (!Number.isFinite(amount) || !merchant || !date) return null

  return {
    id: (row.id as string | number) ?? index + 1,
    amount,
    merchant,
    date,
  }
}

export default function CsvUpload({ onParsed }: Props) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [fileName, setFileName] = useState("")
  const [error, setError] = useState("")

  const fail = (message: string) => {
    setError(message)
    onParsed(null)
  }

  const handleFile = (file: File) => {
    setError("")
    setFileName(file.name)

    if (file.size > MAX_FILE_BYTES) {
      fail(`File is too large — the limit is ${MAX_FILE_BYTES / 1024 / 1024}MB`)
      return
    }

    Papa.parse<ParsedRow>(file, {
      header: true,
      dynamicTyping: true,
      skipEmptyLines: true,
      transformHeader: (header) => header.trim().toLowerCase(),
      complete: (results) => {
        const missing = missingColumns(results.meta.fields ?? [])
        if (missing.length > 0) {
          fail(`CSV is missing required column(s): ${missing.join(", ")}`)
          return
        }

        if (results.data.length === 0) {
          fail("No rows found in CSV")
          return
        }

        if (results.data.length > MAX_TRANSACTIONS) {
          fail(
            `CSV has ${results.data.length} rows — the limit is ${MAX_TRANSACTIONS} per analysis`
          )
          return
        }

        const transactions: Transaction[] = []
        const invalidRows: number[] = []

        results.data.forEach((row, index) => {
          const transaction = toTransaction(row, index)
          if (transaction) {
            transactions.push(transaction)
          } else {
            invalidRows.push(index + 2)
          }
        })

        if (invalidRows.length > 0) {
          const shown = invalidRows.slice(0, MAX_REPORTED_ROWS).join(", ")
          const remainder = invalidRows.length - MAX_REPORTED_ROWS
          fail(
            `${invalidRows.length} row(s) have a missing or non-numeric amount, ` +
              `merchant or date — line(s) ${shown}${remainder > 0 ? ` and ${remainder} more` : ""}`
          )
          return
        }

        onParsed(transactions)
      },
      error: () => fail("Failed to read file"),
    })
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }

  return (
    <Box
      onDrop={handleDrop}
      onDragOver={(e) => e.preventDefault()}
      onClick={() => fileInputRef.current?.click()}
      sx={{
        border: "2px dashed",
        borderColor: error ? "error.main" : "divider",
        borderRadius: 2,
        p: 4,
        textAlign: "center",
        cursor: "pointer",
        transition: "all 0.15s",
        "&:hover": { borderColor: "text.secondary", bgcolor: "action.hover" },
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept=".csv"
        style={{ display: "none" }}
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) handleFile(file)
          e.target.value = ""
        }}
      />
      <UploadFileIcon sx={{ fontSize: 32, color: "text.disabled", mb: 1 }} />
      <Typography variant="body2" color="text.secondary">
        {fileName ? `Loaded: ${fileName}` : "Drop a CSV file here, or click to browse"}
      </Typography>
      <Typography variant="caption" color="text.disabled" sx={{ mt: 0.5, display: "block" }}>
        Columns: id, amount, merchant, date
      </Typography>
      {error && (
        <Typography variant="caption" color="error" sx={{ mt: 1, display: "block" }}>
          {error}
        </Typography>
      )}
    </Box>
  )
}
