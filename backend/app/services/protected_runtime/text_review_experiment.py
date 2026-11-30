"""Experimental VeilKit review of text left after POOKA's mandatory masking."""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Literal

import regex
from veilkit import (
    DetectionPolicy,
    PiiMatch,
    TextReviewCandidate,
    TextReviewPlan,
    TextReviewValidationError,
    analyze_text,
    approve_text_review,
    project_text_review,
)

from app.schemas.documents import TextReviewRange, TextReviewSelections
from app.services.protected_runtime.outbound_guard import MaskedField, verify_masked_fields
from app.services.protected_runtime.preview import PreviewExpiredError
from app.services.protected_runtime.privacy import TOKEN, DocumentVault, ProtectionError
from pipeline.privacy.normalization import strip_ignorable_with_offsets

_KINDS = {"NAME": "PER", "ADDRESS": "ADDR", "ORG": "ORG", "TERM": "TERM"}
_GRAPHEME = regex.compile(r"\X")
_RESERVED_VEILKIT = re.compile(r"\[\[veilkit:|veilkit-[0-9a-f]{32}-", re.IGNORECASE)
_MAX_SEGMENTS = 2048
_MAX_CANDIDATES = 4096


def _utf16_offsets(text: str) -> list[int]:
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + (2 if ord(char) > 0xFFFF else 1))
    return offsets


@dataclass(frozen=True)
class _Segment:
    segment_id: str
    start: int
    end: int
    plan: TextReviewPlan

    def read(self, source: MaskedField, group: str, ref: str) -> dict[str, Any]:
        text = source.original[self.start : self.end]
        offsets = _utf16_offsets(text)
        return {
            "segment_id": self.segment_id,
            "field": group,
            "ref": ref,
            "text": text,
            "candidates": [
                {
                    "start": offsets[candidate.start],
                    "end": offsets[candidate.end],
                    "kind": _KINDS[candidate.kind],
                    "sources": candidate.sources,
                }
                for candidate in self.plan.candidates
            ],
        }

    def replacements(
        self,
        source: MaskedField,
        policy_version: str,
        keep: list[TextReviewRange],
        add: list[TextReviewRange],
        vault: DocumentVault,
        boundaries: set[int],
    ) -> list[tuple[int, int, str]]:
        text = source.original[self.start : self.end]
        points = {offset: i for i, offset in enumerate(_utf16_offsets(text))}

        def bounds(selection: TextReviewRange) -> tuple[int, int]:
            start, end = points[selection.start], points[selection.end]
            if self.start + start not in boundaries or self.start + end not in boundaries:
                raise ValueError("Invalid grapheme boundaries")
            return start, end

        approval = approve_text_review(
            text,
            self.plan,
            policy_version=policy_version,
            keep=[bounds(selection) for selection in keep],
            add=[PiiMatch(*bounds(selection), "TERM") for selection in add],
        )

        def issue_token(original: str, candidate: TextReviewCandidate) -> str:
            token = vault.issue_review_token(_KINDS[candidate.kind], original)
            if not isinstance(token, str) or not TOKEN.fullmatch(token):
                raise ProtectionError(message="검토 토큰 형식이 유효하지 않습니다.")
            return token

        try:
            projection = project_text_review(
                text, approval, policy_version=policy_version, replace=issue_token
            )
        except TextReviewValidationError:
            raise PreviewExpiredError() from None
        return [
            (
                self.start + span.source_start,
                self.start + span.source_end,
                projection.text[span.output_start : span.output_end],
            )
            for span in projection.spans
            if span.decision == "veil"
        ]


@dataclass
class _FieldReview:
    source: MaskedField = field(repr=False)
    segments: list[_Segment]


def _boundaries(text: str) -> set[int]:
    return {0, *(match.end() for match in _GRAPHEME.finditer(text))}


@dataclass
class TextReviewDraft:
    vault: DocumentVault = field(repr=False)
    fields: list[_FieldReview] = field(default_factory=list, repr=False)
    readers: list[dict[str, Any]] = field(default_factory=list, repr=False)

    def add_field(
        self,
        source: MaskedField,
        group: Literal["targets", "evidence"] | None,
        ref: str,
        policy: DetectionPolicy,
        policy_version: str,
    ) -> None:
        if _RESERVED_VEILKIT.search(
            unicodedata.normalize("NFKC", strip_ignorable_with_offsets(source.original)[0])
        ):
            raise ProtectionError()
        segments: list[_Segment] = []
        if group is not None:
            boundaries = _boundaries(source.original)
            cursor = 0
            for start, end, _ in [
                *source.replacements,
                (len(source.original), len(source.original), ""),
            ]:
                if cursor < start:
                    plan = analyze_text(
                        source.original[cursor:start], policy_version=policy_version, policy=policy
                    )
                    if any(
                        cursor + candidate.start not in boundaries
                        or cursor + candidate.end not in boundaries
                        for candidate in plan.candidates
                    ):
                        raise ProtectionError()
                    if len(self.readers) == _MAX_SEGMENTS:
                        raise ProtectionError()
                    segment = _Segment(str(len(self.readers)), cursor, start, plan)
                    segments.append(segment)
                    self.readers.append(segment.read(source, group, ref))
                cursor = end
        self.fields.append(_FieldReview(source, segments))

    def project(self, selections: TextReviewSelections, policy_version: str) -> dict[str, Any]:
        keep = _by_segment(selections.keep)
        add = _by_segment(selections.add)
        pairs: list[tuple[MaskedField, str]] = []
        projection: dict[str, Any] = {"instruction": "", "targets": [], "evidence": []}
        try:
            for field_review in self.fields:
                source = field_review.source
                boundaries = _boundaries(source.original) if field_review.segments else set()
                for segment in field_review.segments:
                    source.replacements.extend(
                        segment.replacements(
                            source,
                            policy_version,
                            keep.pop(segment.segment_id, []),
                            add.pop(segment.segment_id, []),
                            self.vault,
                            boundaries,
                        )
                    )
                source.replacements.sort()
                cursor = 0
                parts = []
                for start, end, token in source.replacements:
                    parts.extend((source.original[cursor:start], token))
                    cursor = end
                parts.append(source.original[cursor:])
                text = "".join(parts)
                pairs.append((source, text))
                if "field" in source.location:
                    projection["instruction"] = text
                elif "target_ref" in source.location:
                    projection["targets"].append({**source.location, "text": text})
                else:
                    projection["evidence"].append({**source.location, "text": text})
            if keep or add:
                raise ValueError("Unknown review segment")
            verify_masked_fields(self.vault, pairs)
        except ProtectionError:
            raise
        except (KeyError, TypeError, ValueError):
            raise ProtectionError(
                message="검토 범위를 확인하고 발신 미리보기를 다시 만드세요."
            ) from None
        except Exception:
            raise ProtectionError(message="검토 결과를 확인할 수 없습니다.") from None
        return projection


def _by_segment(ranges: list[TextReviewRange]) -> dict[str, list[TextReviewRange]]:
    grouped: dict[str, list[TextReviewRange]] = {}
    for selection in ranges:
        grouped.setdefault(selection.segment_id, []).append(selection)
    return grouped


def analyze_draft(
    vault: DocumentVault,
    fields: list[MaskedField],
    *,
    policy_version: str,
    candidates: bool,
) -> TextReviewDraft:
    try:
        policy = DetectionPolicy(
            kinds=("NAME", "ADDRESS", "ORG") if candidates else (),
            korean_prose=candidates,
            sensitive_fields=False,
        )
        draft = TextReviewDraft(vault)
        for source in fields:
            if "target_ref" in source.location:
                draft.add_field(
                    source, "targets", source.location["target_ref"], policy, policy_version
                )
            elif "evidence_ref" in source.location:
                draft.add_field(
                    source, "evidence", source.location["evidence_ref"], policy, policy_version
                )
            else:
                draft.add_field(source, None, "", policy, policy_version)
        if sum(len(segment["candidates"]) for segment in draft.readers) > _MAX_CANDIDATES:
            raise ProtectionError()
    except ProtectionError:
        raise
    except Exception:
        raise ProtectionError() from None
    return draft
