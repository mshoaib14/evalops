"""Runs rubric and pairwise judgements with strict output, one repair attempt and a token budget."""

from dataclasses import dataclass
from typing import Literal

from evalops.core.errors import JudgeError
from evalops.evaluation.judges.budget import MemoryBudget, TokenBudget
from evalops.evaluation.judges.config import JudgeConfig
from evalops.evaluation.judges.prompts import PROMPT_VERSION, REPAIR_PROMPT, SYSTEM_PROMPT, render, rubric_prompt
from evalops.evaluation.judges.providers import Completion, CompletionProvider, CompletionRequest
from evalops.evaluation.judges.rubrics import PAIRWISE_QUESTION, Rubric
from evalops.evaluation.judges.verdict import JudgeVerdict, VerdictFormatError, parse_verdict

PairwiseWinner = Literal["A", "B", "TIE", "INCONCLUSIVE"]
_PAIRWISE_VERDICTS = ("A", "B", "TIE")
_SWAPPED = {"A": "B", "B": "A", "TIE": "TIE"}
# Rough characters per token, used only to size the reservation before a call.
_CHARS_PER_TOKEN = 3


@dataclass(frozen=True)
class Judgement:
    verdict: JudgeVerdict
    tokens: int
    model: str


@dataclass(frozen=True)
class PairwiseJudgement:
    winner: PairwiseWinner
    first: str
    second: str
    tokens: int


class Judge:
    def __init__(self, config: JudgeConfig, provider: CompletionProvider, budget: TokenBudget | None = None) -> None:
        self.config = config
        self.prompt_version = PROMPT_VERSION
        self._provider = provider
        self._budget = budget or MemoryBudget()

    async def grade(self, rubric: Rubric, material: dict[str, str]) -> Judgement:
        return await self._judge(rubric_prompt(rubric, material), rubric.verdicts)

    async def compare(self, question: str, response_a: str, response_b: str) -> PairwiseJudgement:
        """Judges both orders. If the verdict changes with the order, the result is INCONCLUSIVE (position bias)."""
        first = await self._judge(
            render(PAIRWISE_QUESTION, _PAIRWISE_VERDICTS, {"request": question, "A": response_a, "B": response_b}),
            _PAIRWISE_VERDICTS,
        )
        second = await self._judge(
            render(PAIRWISE_QUESTION, _PAIRWISE_VERDICTS, {"request": question, "A": response_b, "B": response_a}),
            _PAIRWISE_VERDICTS,
        )
        a_first, a_second = first.verdict.verdict, _SWAPPED[second.verdict.verdict]
        winner: PairwiseWinner = a_first if a_first == a_second else "INCONCLUSIVE"  # type: ignore[assignment]
        return PairwiseJudgement(winner, a_first, a_second, first.tokens + second.tokens)

    async def _judge(self, prompt: str, allowed: tuple[str, ...]) -> Judgement:
        messages: list[dict[str, str]] = [{"role": "user", "content": prompt}]
        completion = await self._call(messages)
        tokens = completion.input_tokens + completion.output_tokens
        try:
            return Judgement(parse_verdict(completion.text, allowed), tokens, completion.model)
        except VerdictFormatError as first_error:
            messages += [
                {"role": "assistant", "content": completion.text or "(empty)"},
                {"role": "user", "content": REPAIR_PROMPT.format(error=first_error)},
            ]
        repaired = await self._call(messages)
        tokens += repaired.input_tokens + repaired.output_tokens
        try:
            return Judgement(parse_verdict(repaired.text, allowed), tokens, repaired.model)
        except VerdictFormatError as exc:
            raise JudgeError(f"judge reply invalid after one repair: {exc}") from exc

    async def _call(self, messages: list[dict[str, str]]) -> Completion:
        prompt_chars = len(SYSTEM_PROMPT) + sum(len(message["content"]) for message in messages)
        reservation = prompt_chars // _CHARS_PER_TOKEN + self.config.max_output_tokens
        await self._budget.reserve(reservation)
        used = 0
        try:
            completion = await self._provider.complete(
                CompletionRequest(
                    system=SYSTEM_PROMPT,
                    messages=tuple(messages),
                    model=self.config.model,
                    max_tokens=self.config.max_output_tokens,
                    effort=self.config.effort,
                    temperature=self.config.temperature,
                )
            )
            used = completion.input_tokens + completion.output_tokens
            return completion
        finally:
            await self._budget.settle(reservation, used)
