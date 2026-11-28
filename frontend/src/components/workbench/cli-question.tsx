"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { CliQuestionData } from "@/lib/cli-agui";

type Answer = { choice: number } | { text: string };

function validAnswer(answer: Answer) {
  return "choice" in answer || !!answer.text.trim();
}

export function CliQuestion({
  question,
  endpoint,
  disabled,
  onAnswer,
}: {
  question: CliQuestionData;
  endpoint: string;
  disabled: boolean;
  onAnswer: () => void;
}) {
  const ui = useWorkspaceText();
  const [answers, setAnswers] = useState<Answer[]>(question.items.map(() => ({ text: "" })));
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);

  function select(index: number, answer: Answer) {
    setAnswers((current) => current.map((value, item) => (item === index ? answer : value)));
  }

  async function send() {
    if (disabled || sending.current || !answers.every(validAnswer)) return;
    sending.current = true;
    setWaiting(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question.id, answers }),
      });
      const result = await response.json();
      if (!response.ok || result.queued !== true) {
        throw new Error(
          typeof result.detail === "string" ? result.detail : ui("답변을 전달하지 못했습니다."),
        );
      }
      onAnswer();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : ui("답변의 전달을 확인하지 못했습니다."));
    } finally {
      sending.current = false;
      setWaiting(false);
    }
  }

  return (
    <section
      aria-label={ui("Claude Code 질문")}
      className="rounded-dialog bg-card min-w-0 space-y-3 border px-3 py-2"
    >
      {question.items.map((item, index) => {
        const answer = answers[index];
        const selected = answer && "choice" in answer ? answer.choice : null;
        const typed = answer && "text" in answer ? answer.text : "";
        return (
          <fieldset key={item.prompt} disabled={disabled || waiting} className="min-w-0 space-y-2">
            <legend className="text-body font-medium wrap-anywhere">{item.prompt}</legend>
            <div className="flex flex-wrap gap-1.5">
              {item.choices.map((choice, choiceIndex) => (
                <Button
                  key={`${choiceIndex}:${choice}`}
                  type="button"
                  size="sm"
                  variant={selected === choiceIndex ? "secondary" : "outline"}
                  aria-pressed={selected === choiceIndex}
                  onClick={() => select(index, { choice: choiceIndex })}
                >
                  {choice}
                </Button>
              ))}
            </div>
            <label className="text-meta grid gap-1">{ui("직접 답변")}
              <input
                type="text"
                value={typed}
                maxLength={2_000}
                onChange={(e) => select(index, { text: e.target.value })}
                className="min-h-control border-input text-body focus-visible:outline-ring min-w-0 rounded-md border bg-transparent px-2 focus-visible:outline-2"
              />
            </label>
          </fieldset>
        );
      })}
      <Button
        type="button"
        size="decision"
        disabled={disabled || waiting || !answers.every(validAnswer)}
        onClick={() => void send()}
      >
        {waiting ? ui("답변 확인 중…") : ui("답변 보내기")}
      </Button>
      {error && (
        <p role="alert" className="text-body text-status-danger">
          {error}
        </p>
      )}
    </section>
  );
}
