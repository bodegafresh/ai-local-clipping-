"""Local editorial signals, independent of observed follower conversion."""
from __future__ import annotations

import re
from dataclasses import replace
from textwrap import shorten

from .schema import ClipCandidate, Transcript, sanitize_social_copy


_REACTION = re.compile(r"\b(no{3,}|puta|mierda|we[áa]|we[óo]n|cagada)\b", re.I)
_ACTION = re.compile(
    r"\b(paso|cómo|configura|evitar|prueba|resolver|ejecutar|corregir|permiso|muestra|muestro|necesita)\b", re.I,
)


def evaluate(clip: ClipCandidate, transcript: Transcript) -> dict:
    def excerpt(start: float, end: float) -> str:
        # With word timestamps, a silent opening must not inherit the whole segment.
        parts = []
        for segment in transcript.segments:
            if segment.end <= start or segment.start >= end:
                continue
            if segment.words:
                parts.extend(w.text for w in segment.words if w.end > start and w.start < end)
            else:
                parts.append(segment.text)
        text = " ".join(parts)
        return " ".join(re.sub(r"\[[^\]]*\]", "", text).split())

    opening_end = min(clip.start + 3, clip.end)
    opening = excerpt(clip.start, opening_end)
    text = excerpt(clip.start, clip.end)
    closing = excerpt(max(clip.start, clip.end - 8), clip.end)
    vague = not opening or _REACTION.search(opening) or re.match(
        r"^(?:hola|bueno|entonces|porque|ya no|es claro|como (?:les|te) (?:decía|estaba)|acá está|esto|eso|y|pero)\b",
        opening, re.I,
    )
    question = bool(re.search(r"[¿?]|\b(cómo|por qué|qué pasa)\b", opening, re.I))
    proof = bool(re.search(
        r"\b(resultado|devuelve|muestra|funciona|resuelto|solución|obtenemos|comprobamos|terminó|log)\b",
        closing, re.I,
    ))
    useful = any(_ACTION.search(line) and not _REACTION.search(line)
                 for line in re.split(r"[.!?]", text))
    complete_question = any(len(q.split()) >= 5 and not _REACTION.search(q)
                            for q in re.findall(r"¿[^?]+[?]", text))
    signals = {
        "gancho": 25 if not vague and (question or re.search(r"\d|error|fallo", opening, re.I)) else 0,
        "utilidad": 20 if useful else 0,
        "curiosidad": 15 if complete_question or (question and not vague) else 0,
        "cierre": 15 if proof else 0,
        "autonomia": 10 if not vague and len(opening.split()) >= 3 else 0,
        "continuidad": 10 if re.search(r"\b(sígueme|serie|episodio|próxim[oa])\b", text, re.I) else 0,
        "evidencia_audiovisual": 5 if clip.evidencia_acustica_visual.strip() else 0,
    }
    return {
        "puntos": sum(signals.values()), "desglose": signals,
        "prioridad": (sum(signals.values()) + (clip.score_total or clip.score * 100)) / 2,
        "inicio": clip.start, "fin_apertura": opening_end, "apertura_transcrita": opening,
        "fin": clip.end, "cierre_transcrito": closing,
        "revisar": not proof or not signals["autonomia"],
    }


def prioritize(clips: list[ClipCandidate], transcript: Transcript, count: int) -> list[ClipCandidate]:
    def score(clip: ClipCandidate) -> float:
        return evaluate(clip, transcript)["prioridad"]

    best = sorted(clips, key=score, reverse=True)[:count]
    return sorted(best, key=lambda clip: clip.start)


def prepare(clips: list[ClipCandidate], transcript: Transcript, series: str | None,
            first_episode: int, hook: str) -> tuple[list[ClipCandidate], list[dict]]:
    prepared, notes = [], []
    for episode, clip in enumerate(clips, first_episode):
        note = evaluate(clip, transcript)
        source = sanitize_social_copy(transcript.text_for_range(clip.start, clip.end))
        sentences = [line.strip() for line in re.split(r"(?<=[.!?])\s+|(?=¿)", source)
                     if len(line.split()) >= 3 and not _REACTION.search(line)]
        questions = [line for line in sentences if line.startswith("¿") and line.endswith("?")]
        statements = [line for line in sentences if not line.endswith("?")]
        excerpt = max(reversed(statements), key=lambda line: bool(_ACTION.search(line)), default="")
        if not excerpt:
            excerpt = shorten(source, width=75, placeholder="…")
            note["revisar"] = True
        topic = shorten(excerpt, width=50, placeholder="…").strip("¿?!.")
        question = max(questions, key=lambda line: bool(_ACTION.search(line)), default="")
        variants = {
            "pregunta": question or f"¿Por qué importa «{topic}»?",
            "extracto": shorten(excerpt, width=75, placeholder="…"),
        }
        if hook in variants:
            clip = replace(clip, hook_visual_pantalla=variants[hook], gancho_3s=variants[hook])
        cta = f"Sígueme para ver más de {series}." if series else "¿Qué paso quieres que explique en detalle?"
        if series:
            caption = f"{series} · Episodio {episode}\n{clip.description}\n{cta}"
            clip = replace(clip, descripcion_redes=caption)
        note.update(aperturas_sugeridas=variants, gancho_elegido=hook, cierre_sugerido=cta,
                    serie=series, episodio=episode if series else None)
        prepared.append(clip)
        notes.append(note)
    return prepared, notes
