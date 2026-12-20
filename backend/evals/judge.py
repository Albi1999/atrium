"""Optional LLM-as-judge: grades an answer against the case's reference answer."""

from __future__ import annotations

import json
import logging

import litellm

from evals.scoring import EvalCase

logger = logging.getLogger(__name__)

PROMPT = """\
You are grading an AI assistant. Compare the ANSWER with the REFERENCE for the QUESTION.
Score correctness and completeness from 1 to 5:
5 = fully correct and complete, 4 = correct with a minor omission, 3 = partially correct,
2 = mostly wrong or missing key facts, 1 = wrong, invented facts or no answer.
Extra helpful detail is fine as long as it is not contradicted by the reference.
Reply with JSON only: {{"score": <1-5>, "reason": "<one sentence>"}}

QUESTION: {question}
REFERENCE: {reference}
ANSWER: {answer}
"""


def make_judge(model: str):
    async def judge(case: EvalCase, answer: str) -> float | None:
        if not case.reference:
            return None
        try:
            response = await litellm.acompletion(
                model=model,
                temperature=0,
                messages=[
                    {
                        "role": "user",
                        "content": PROMPT.format(
                            question=case.prompt, reference=case.reference, answer=answer[:6000]
                        ),
                    }
                ],
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content or "{}"
            value = float(json.loads(content[content.find("{") : content.rfind("}") + 1])["score"])
            return min(5.0, max(1.0, value))
        except Exception as exc:
            logger.warning("Judge failed on %s: %s", case.id, exc)
            return None

    return judge
