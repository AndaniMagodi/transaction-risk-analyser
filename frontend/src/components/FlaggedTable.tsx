import {
  Paper, Typography, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, Chip, Box
} from "@mui/material"
import type { Flag, Transaction } from "../api/analysis"
import { riskChipColor } from "../utils/risk"
import { formatZar } from "../utils/format"

interface Props {
  flags: Flag[]
  transactions: Transaction[]
}

export default function FlaggedTable({ flags, transactions }: Props) {
  const byId = new Map(transactions.map((t) => [String(t.id), t]))

  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h6" sx={{ mb: 1.5 }}>
        Flagged Transactions ({flags.length})
      </Typography>
      <TableContainer>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>ID</TableCell>
              <TableCell>Merchant</TableCell>
              <TableCell>Amount</TableCell>
              <TableCell>Reason</TableCell>
              <TableCell align="right">Severity</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {flags.map((flag, i) => {
              const txn = byId.get(String(flag.transaction_id))
              return (
                <TableRow key={`${flag.transaction_id}-${i}`} hover>
                  <TableCell sx={{ fontWeight: 600 }}>#{flag.transaction_id}</TableCell>
                  <TableCell>{txn?.merchant ?? "—"}</TableCell>
                  <TableCell>{txn ? formatZar(txn.amount) : "—"}</TableCell>
                  <TableCell sx={{ color: "text.secondary" }}>{flag.reason}</TableCell>
                  <TableCell align="right">
                    <Chip
                      label={flag.severity}
                      color={riskChipColor(flag.severity)}
                      size="small"
                      sx={{ fontWeight: 600 }}
                    />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </TableContainer>
      {flags.length === 0 && (
        <Box sx={{ py: 3, textAlign: "center" }}>
          <Typography variant="body2" color="text.secondary">
            No flagged transactions
          </Typography>
        </Box>
      )}
    </Paper>
  )
}
