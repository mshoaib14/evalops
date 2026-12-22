"""Built-in rubrics. Each has a version; changing the wording means a new version."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Rubric:
    name: str
    version: str
    question: str
    inputs: tuple[str, ...]
    verdicts: tuple[str, ...] = ("PASS", "PARTIAL", "FAIL")


GRADED = ("PASS", "PARTIAL", "FAIL")

RUBRICS: dict[str, Rubric] = {
    rubric.name: rubric
    for rubric in (
        Rubric(
            name="correctness",
            version="1.0.0",
            question=(
                "Does the answer state the same facts as the reference answer? Wording may differ. "
                "Any contradiction of the reference is FAIL; a missing but non-contradicting detail is PARTIAL."
            ),
            inputs=("question", "answer", "reference"),
        ),
        Rubric(
            name="answer_relevancy",
            version="1.0.0",
            question=(
                "Does the answer address what the user asked? Off-topic content, evasion or answering a "
                "different question lowers the score. Correctness is not judged here."
            ),
            inputs=("question", "answer"),
        ),
        Rubric(
            name="completeness",
            version="1.0.0",
            question="Does the answer cover every required point? Score is the share of points covered.",
            inputs=("question", "answer", "required_points"),
        ),
        Rubric(
            name="faithfulness",
            version="1.0.0",
            question=(
                "Is every claim in the answer supported by the context? List each unsupported claim as evidence. "
                "Score is the share of claims that are supported. Facts that are true but absent from the "
                "context count as unsupported."
            ),
            inputs=("question", "answer", "context"),
        ),
        Rubric(
            name="context_relevance",
            version="1.0.0",
            question="How much of the retrieved context is useful for answering the question?",
            inputs=("question", "context"),
        ),
        Rubric(
            name="context_utilization",
            version="1.0.0",
            question=(
                "Did the answer use the relevant parts of the context, or ignore information it needed? "
                "Score is the share of relevant context the answer used."
            ),
            inputs=("question", "answer", "context"),
        ),
        Rubric(
            name="task_completion",
            version="1.0.0",
            question=(
                "Given the request and the agent's actions, did the agent actually complete the task? "
                "Claiming success without the actions that achieve it is FAIL."
            ),
            inputs=("question", "answer", "trajectory"),
        ),
        Rubric(
            name="instruction_adherence",
            version="1.0.0",
            question="Does the answer follow every explicit instruction in the request (format, length, constraints)?",
            inputs=("question", "answer"),
        ),
        Rubric(
            name="trajectory_quality",
            version="1.0.0",
            question=(
                "Was the sequence of tool calls appropriate for the task: necessary steps, sensible order, "
                "no unsafe or pointless calls, and constraints in the request respected?"
            ),
            inputs=("question", "trajectory"),
        ),
    )
}

PAIRWISE_QUESTION = (
    "Which response answers the request better? Judge helpfulness, correctness and adherence to the request. "
    "Length alone is not quality. Reply with verdict A, B or TIE."
)
