import { useState } from "react"
import { useMutation } from "@tanstack/react-query"
import {
  Box, Paper, Typography, TextField, Button, CircularProgress, Stack, Alert
} from "@mui/material"
import { askAboutAnalysis } from "../api/analysis"
import { apiErrorMessage } from "../utils/errors"

const MAX_QUESTION_LENGTH = 500

interface Exchange {
  question: string
  answer: string
}

export default function AskAnalysis({ analysisId }: { analysisId: string }) {
  const [question, setQuestion] = useState("")
  const [conversation, setConversation] = useState<Exchange[]>([])

  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: (q: string) => askAboutAnalysis(analysisId, q),
    onSuccess: (answer, q) => {
      setConversation((prev) => [...prev, { question: q, answer }])
      setQuestion("")
    },
  })

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = question.trim()
    if (!trimmed || isPending) return
    reset()
    mutate(trimmed)
  }

  return (
    <Paper sx={{ p: 2 }}>
      <Typography variant="h6" sx={{ mb: 1.5 }}>
        Ask About Analysis
      </Typography>

      <Box component="form" onSubmit={handleSubmit} sx={{ display: "flex", gap: 1, mb: 2 }}>
        <TextField
          size="small"
          label="Your question"
          value={question}
          onChange={(e) => setQuestion(e.target.value.slice(0, MAX_QUESTION_LENGTH))}
          helperText={`${question.length}/${MAX_QUESTION_LENGTH}`}
          fullWidth
          disabled={isPending}
        />
        <Button
          type="submit"
          variant="contained"
          disabled={isPending || !question.trim()}
          sx={{ alignSelf: "flex-start", height: 40 }}
        >
          {isPending ? <CircularProgress size={20} color="inherit" /> : "Ask"}
        </Button>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {apiErrorMessage(error)}
        </Alert>
      )}

      <Stack spacing={1}>
        {conversation.map((entry, idx) => (
          <Box
            key={idx}
            sx={{ p: 1, border: "1px solid", borderColor: "divider", borderRadius: 1 }}
          >
            <Typography variant="subtitle2" color="text.secondary">
              Q:
            </Typography>
            <Typography variant="body2" sx={{ mb: 0.5 }}>
              {entry.question}
            </Typography>
            <Typography variant="subtitle2" color="text.secondary">
              A:
            </Typography>
            <Typography variant="body2">{entry.answer}</Typography>
          </Box>
        ))}
      </Stack>
    </Paper>
  )
}
