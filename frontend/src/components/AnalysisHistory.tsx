import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  Paper, Typography, Box, Chip, Stack, Divider, Collapse, CircularProgress, Alert
} from "@mui/material"
import { getAnalyses, getAnalysisDetail } from "../api/analysis"
import { riskChipColor } from "../utils/risk"
import { formatTimestamp } from "../utils/format"
import { apiErrorMessage } from "../utils/errors"
import FlaggedTable from "./FlaggedTable"

interface Props {
  account?: string
  expandAnalysisId?: string | null
}

function AnalysisDetailPanel({ analysisId }: { analysisId: string }) {
  const { data, isPending, error } = useQuery({
    queryKey: ["analysisDetail", analysisId],
    queryFn: () => getAnalysisDetail(analysisId),
    staleTime: Infinity,
  })

  if (isPending) {
    return (
      <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
        <CircularProgress size={20} />
      </Box>
    )
  }

  if (error) {
    return <Alert severity="error">{apiErrorMessage(error)}</Alert>
  }

  return (
    <Stack spacing={1.5}>
      <FlaggedTable flags={data.flags} transactions={data.transactions} />
      {data.recommendations.length > 0 && (
        <Box>
          <Typography variant="caption" sx={{ fontWeight: 600, display: "block", mb: 0.5 }}>
            Recommendations
          </Typography>
          <Stack spacing={0.5}>
            {data.recommendations.map((rec, idx) => (
              <Typography key={idx} variant="caption" color="text.secondary">
                → {rec}
              </Typography>
            ))}
          </Stack>
        </Box>
      )}
    </Stack>
  )
}

export default function AnalysisHistory({ account, expandAnalysisId }: Props) {
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [autoExpandedId, setAutoExpandedId] = useState<string | null>(null)

  const { data: analyses = [], error } = useQuery({
    queryKey: ["analyses", account],
    queryFn: () => getAnalyses(account),
    refetchInterval: 5000,
  })

  if (expandAnalysisId && expandAnalysisId !== autoExpandedId) {
    setAutoExpandedId(expandAnalysisId)
    setExpandedId(expandAnalysisId)
  }

  const handleToggle = (id: string) => {
    setExpandedId((current) => (current === id ? null : id))
  }

  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h6" sx={{ mb: 1.5 }}>
        Analysis History
      </Typography>

      {error ? (
        <Alert severity="error">{apiErrorMessage(error)}</Alert>
      ) : analyses.length === 0 ? (
        <Typography variant="body2" color="text.secondary">
          No analyses yet.
        </Typography>
      ) : (
        <Stack spacing={1.5} sx={{ maxHeight: 480, overflowY: "auto" }}>
          {analyses.map((a, i) => (
            <Box key={a.id}>
              <Box
                onClick={() => handleToggle(a.id)}
                sx={{
                  cursor: "pointer",
                  "&:hover": { opacity: 0.8 },
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: 1,
                  bgcolor: expandedId === a.id ? "action.hover" : "transparent",
                  borderRadius: 1,
                  p: expandedId === a.id ? 1 : 0,
                  mx: expandedId === a.id ? -1 : 0,
                }}
              >
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {formatTimestamp(a.created_at)}
                  </Typography>
                  <Typography variant="caption" color="primary" sx={{ display: "block" }}>
                    {a.account_name}
                  </Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
                    {a.summary}
                  </Typography>
                  <Typography variant="caption" color="text.disabled" sx={{ mt: 0.5, display: "block" }}>
                    {a.total_transactions} transactions · {a.flagged_transactions} flagged
                  </Typography>
                </Box>
                <Chip
                  label={a.risk_score}
                  color={riskChipColor(a.risk_level)}
                  size="small"
                  sx={{ fontWeight: 700, flexShrink: 0, mt: 0.3 }}
                />
              </Box>

              <Collapse in={expandedId === a.id} unmountOnExit>
                <Box sx={{ mt: 1.5 }}>
                  <AnalysisDetailPanel analysisId={a.id} />
                </Box>
              </Collapse>

              {i < analyses.length - 1 && <Divider sx={{ mt: 1.5 }} />}
            </Box>
          ))}
        </Stack>
      )}
    </Paper>
  )
}
