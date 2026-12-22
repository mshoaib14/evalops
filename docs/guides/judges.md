# Judges and calibration

A judge is a versioned configuration. Changing the provider, model, prompt version or limits makes
a new version, so scores are compared only with scores from the same judge.

```yaml
judge:
  config:
    name: support-judge
    version: 1.0.0
    provider: anthropic            # anthropic, openai_compatible or recorded
    model: claude-opus-5-5
    credential: ANTHROPIC_API_KEY  # read from EVALOPS_SECRET_ANTHROPIC_API_KEY
    effort: medium
    max_output_tokens: 8000
  recordings: judge-replies.jsonl  # replay these instead of calling the provider
  record: false                    # true appends live replies to the recordings file
  budget_tokens: 400000            # the run stops judging when this is spent
```

- `openai_compatible` covers any `/chat/completions` endpoint (vLLM, Ollama, hosted gateways).
  Set `base_url`. `temperature` applies only there; current Anthropic models refuse it.
- Calls go through plain HTTP and the egress guard, with retries on 429 and 5xx.
- The judge must answer in strict JSON with a verdict, a reason and quoted evidence. An invalid
  reply gets one repair request; a second invalid reply is an `error` result, never a score.
- A refusal from the model is an error with its reason, not a verdict.
- Recorded replies are keyed by the full request (model, prompt, effort, temperature), so a changed
  prompt misses the recording instead of reusing a stale answer.

## Pairwise

`Judge.compare(question, a, b)` judges both orders. If the winner changes with the order, the result
is `INCONCLUSIVE`, which shows position bias instead of hiding it.

## Calibration

Calibration measures how often a judge agrees with people on the same cases. It is kept apart from
the judge's own confidence and from sampling uncertainty.

```bash
evalops calibrate labels.jsonl --label-type ordinal --scale FAIL,PARTIAL,PASS
```

Each line of `labels.jsonl` is `{"case_key": "...", "human": "PASS", "judge": "PARTIAL"}`.

| Label type | Measure |
|---|---|
| `categorical` | Cohen's kappa |
| `ordinal` | Quadratic weighted kappa over the scale |
| `numeric` | Spearman correlation |

| Status | Rule |
|---|---|
| `calibrated` | agreement 0.6 or above, on at least 30 pairs |
| `weak` | 0.4 to 0.6 |
| `uncalibrated` | below 0.4 |
| `insufficient_data` | fewer than 30 pairs |

The output lists each disagreement by case key. On the server, `POST /judges/{id}/calibrations`
stores the result, and a gate rule with `require_calibrated_judge: true` treats results from any
other judge as missing.

Human reviews (`POST /results/{id}/reviews`) record a reviewer's score, verdict and whether they
disagree with the evaluator. They are the labels calibration needs.
