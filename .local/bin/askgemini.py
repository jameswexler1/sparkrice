#!/usr/bin/env python3
import base64
import mimetypes
import os
import sys
import requests
import re
import argparse

from api_keys import get_key

API_KEY = get_key("GEMINI_API_KEY_OTAVIO")
CLAUDE_API_KEY = get_key("ANTHROPIC_API_KEY")
CLAUDE_MODEL = "claude-sonnet-4-6"
ANTHROPIC_VERSION = "2023-06-01"
REQUEST_TIMEOUT = 45

class ProviderError(Exception):
    pass

def detect_question_type(text: str):
    text = re.sub(r'^[A-Z]{9,}$\n?', '', text, flags=re.MULTILINE)
    if re.search(r"\b[A-D]\)", text) or re.search(r'^\s*[-•*]\s+[A-Za-z]', text, flags=re.MULTILINE) or re.search(r'^\s*\d+\.\s+[A-Za-z]', text, flags=re.MULTILINE):
        return "mcq"
    return "mcq"

def model_settings(model: str):
    if model == "mcq":
        instruction = "Just the answer (e.g., 'Ribavirin'). Be concise—no explanation."
        model_name = "gemini-2.5-flash"
        max_tokens = 512
    elif model == "image":
        instruction = (
            "Read the screenshot and answer the question in it. First classify the answer display mode.\n"
            "Use MODE: mcq for multiple-choice, short-answer, direct factual, or single-result questions.\n"
            "Use MODE: open for open/dissertative questions that need an exam-style paragraph answer.\n"
            "Return exactly this structure:\n"
            "MODE: mcq\n"
            "ANSWER: <concise answer>\n"
            "or:\n"
            "MODE: open\n"
            "ANSWER:\n"
            "<complete answer>"
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 4096
    elif model == "graph":
        instruction = (
            "You are answering an open-ended exam question that asks for a graph or plot.\n\n"
            "Return ONLY valid JSON. Do not use Markdown, code fences, comments, explanations outside JSON, "
            "or trailing text.\n\n"
            "The JSON must have this structure:\n"
            "{\n"
            '  "graph_instructions": ["step 1", "step 2", "step 3"],\n'
            '  "answer": "the dissertative answer in prose",\n'
            '  "graph": {\n'
            '    "title": "short graph title",\n'
            '    "x_label": "x axis label",\n'
            '    "y_label": "y axis label",\n'
            '    "x_min": null,\n'
            '    "x_max": null,\n'
            '    "y_min": null,\n'
            '    "y_max": null,\n'
            '    "series": [\n'
            '      {"label": "series name", "kind": "line", "points": [[0, 0], [1, 1], [2, 4]]}\n'
            "    ],\n"
            '    "annotations": [{"x": 1, "y": 1, "text": "optional note"}]\n'
            "  }\n"
            "}\n\n"
            "Use kind 'line', 'scatter', or 'bar'. For bar charts, use either numeric points or "
            '{"categories": ["A", "B"], "values": [1, 2]}. '
            "If the question asks for a qualitative or schematic graph and gives no exact numbers, "
            "invent simple approximate points from 0 to 10 that preserve the requested shape and relationships. "
            "The graph_instructions must explain step by step how a student should draw the graph by hand. "
            "The answer must answer the non-graph part of the question directly in formal but natural academic English. "
            "Keep the answer concise, normally under 200 words."
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 4096
    elif model == "pharm_graph_plan":
        instruction = (
            "You are preparing a source-backed pharmacology graph answer.\n\n"
            "Read the question and return ONLY valid JSON. Do not use Markdown, code fences, comments, "
            "citations, source names, URLs, or trailing text.\n\n"
            "The JSON must have this structure:\n"
            "{\n"
            '  "drug_names": ["primary drug or pharmacologic class names"],\n'
            '  "search_terms": ["specific pharmacology concepts to search"],\n'
            '  "chart_keywords": ["keywords expected in source chart captions"],\n'
            '  "graph_instructions": ["step 1", "step 2", "step 3"],\n'
            '  "answer": "concise dissertative answer without citations"\n'
            "}\n\n"
            "Prefer drug generic names over brand names. Include pharmacology chart terms such as "
            "pharmacokinetics, pharmacodynamics, plasma concentration, dose response, receptor occupancy, "
            "time curve, AUC, Cmax, Tmax, half-life, clearance, or bioavailability only when relevant. "
            "The graph_instructions must explain how a student should draw the requested graph by hand. "
            "The answer must answer the non-graph part of the question directly. Do not invent source names."
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 2048
    elif model == "pharm_graph_final":
        instruction = (
            "You are answering an open-ended pharmacology exam question using the attached source chart image.\n\n"
            "Return ONLY valid JSON. Do not use Markdown, code fences, comments, citations, source names, URLs, "
            "or trailing text.\n\n"
            "The JSON must have this structure:\n"
            "{\n"
            '  "graph_instructions": ["step 1", "step 2", "step 3"],\n'
            '  "answer": "concise dissertative answer without citations"\n'
            "}\n\n"
            "Base the graph_instructions on the attached chart image. Explain the axis labels, curve/bar shape, "
            "key trend, and any important points a student should reproduce by hand. The answer must address the "
            "question directly in formal but natural academic English. Keep it concise, normally under 200 words."
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 2048
    elif model == "plot_db_select":
        instruction = (
            "You are choosing the best local plot image for a pharmacology exam question.\n\n"
            "The prompt contains the original question and a JSON database of available local plots. "
            "Use only the metadata in that database. Do not invent plot IDs.\n\n"
            "Return ONLY valid JSON. Do not use Markdown, code fences, comments, citations, source names, URLs, "
            "or trailing text.\n\n"
            "The JSON must have this structure:\n"
            "{\n"
            '  "plot_ids": ["matching plot id 1", "matching plot id 2"],\n'
            '  "plot_id": "first/best matching plot id or null",\n'
            '  "confidence": 0.0,\n'
            '  "graph_instructions": ["step 1", "step 2", "step 3"],\n'
            '  "answer": "concise dissertative answer without citations"\n'
            "}\n\n"
            "Choose plots only if they directly match the graphs requested by the question. "
            "If the question asks for more than one graph, return every matching plot ID in plot_ids, "
            "in the same order the question asks for them. Also set plot_id to the first/best match for "
            "backward compatibility. If no plot is a good match, return plot_ids [], plot_id null, "
            "confidence 0, and still provide useful graph instructions and a concise answer. "
            "Confidence should be between 0 and 1. "
            "Do not mention the plot database, local files, citations, or source names in the answer."
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 2048
    else:  # open
        instruction = (
            "You are a strong student writing a pharmacology exam answer.\n\n"
            "The question is open-ended or dissertative. Answer directly in formal but natural academic English, "
            "as a prepared student would.\n\n"
            "Adapt the level of detail to what the question actually asks. For simple factual questions, "
            "definitions, acronyms, or identification questions, give only the direct answer needed. For questions "
            "that ask to explain, compare, discuss, describe mechanisms, or justify reasoning, provide a fuller "
            "but still concise answer.\n\n"
            "Do not expand simple questions into broad background explanations. Do not add alternative meanings, "
            "examples, clinical correlations, or unsolicited information unless clearly relevant. Include the key "
            "concepts and scientific terminology needed for a complete answer.\n\n"
            "Do not exceed 200 words. Do not use Markdown, asterisks, headings, bold text, titles, hashtags, or bullet points. "
            "Only write prose. Keep the wording natural and student-like, not overly polished or formulaic. "
            "Do not mention AI or add meta-commentary."
        )
        model_name = "gemini-2.5-flash"
        max_tokens = 4096
    return instruction, model_name, max_tokens

def build_prompt(prompt: str, model: str, context: str = ""):
    instruction, _, _ = model_settings(model)
    context_block = ""
    if context.strip():
        context_block = (
            "--- CONTEXT (use this as your primary source to answer the question below) ---\n"
            f"{context.strip()}\n"
            "--- END CONTEXT ---\n\n"
        )

    return f"{instruction}\n\n{context_block}{prompt}"

def normalize_answer(text: str, model: str):
    text = text.strip()
    if model == "image":
        display_mode, answer = parse_image_response(text)
        return f"DISPLAY_MODEL={display_mode}\n{normalize_answer(answer, display_mode)}"
    if model in {"graph", "pharm_graph_plan", "pharm_graph_final", "plot_db_select"}:
        return text if text else "No useful response"
    if model != "open":
        text = re.sub(r'\n\s*\n+', '\n', text).strip()
    return text if text else "No useful response"

def parse_image_response(text: str):
    mode = "open"
    answer = text.strip()
    mode_match = re.search(r'^\s*MODE\s*:\s*(mcq|open)\s*$', answer, re.IGNORECASE | re.MULTILINE)

    if mode_match:
        mode = mode_match.group(1).lower()
        answer = answer[:mode_match.start()] + answer[mode_match.end():]

    answer = answer.strip()
    answer = re.sub(r'^\s*ANSWER\s*:\s*', '', answer, count=1, flags=re.IGNORECASE).strip()
    return mode, answer or "No useful response"

def read_image_file(image_file: str):
    if not image_file or not os.path.isfile(image_file):
        raise ProviderError("Image file is missing")
    mime_type = mimetypes.guess_type(image_file)[0] or "image/png"
    with open(image_file, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    return mime_type, data

def query_gemini(prompt: str, model: str, context: str = "", image_file: str = ""):
    _, model_name, max_tokens = model_settings(model)
    full_prompt = build_prompt(prompt, model, context)
    if not API_KEY:
        raise ProviderError("Gemini API key is missing")

    parts = [{"text": full_prompt}]
    if image_file:
        mime_type, image_data = read_image_file(image_file)
        parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": image_data,
            }
        })

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": API_KEY}
    data = {
        "contents": [
            {"parts": parts}
        ],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": 0.1
        }
    }
    try:
        resp = requests.post(url, headers=headers, json=data, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        j = resp.json()
        text = j["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (requests.RequestException, KeyError, IndexError, TypeError) as exc:
        raise ProviderError(str(exc)) from exc
    return normalize_answer(text, model)

def query_claude(prompt: str, model: str, context: str = "", image_file: str = ""):
    _, _, max_tokens = model_settings(model)
    full_prompt = build_prompt(prompt, model, context)
    if not CLAUDE_API_KEY:
        raise ProviderError("Claude API key is missing")

    content = [{"type": "text", "text": full_prompt}]
    if image_file:
        mime_type, image_data = read_image_file(image_file)
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": mime_type,
                "data": image_data,
            }
        })

    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": CLAUDE_API_KEY,
        "anthropic-version": ANTHROPIC_VERSION,
    }
    data = {
        "model": CLAUDE_MODEL,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "user", "content": content}
        ],
    }
    try:
        resp = requests.post(url, headers=headers, json=data, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        j = resp.json()
        text = "\n".join(
            block.get("text", "")
            for block in j["content"]
            if block.get("type") == "text"
        )
    except (requests.RequestException, KeyError, TypeError) as exc:
        raise ProviderError(str(exc)) from exc
    return normalize_answer(text, model)

def query_with_fallback(prompt: str, model: str, context: str = "", image_file: str = ""):
    try:
        return query_gemini(prompt, model, context=context, image_file=image_file)
    except ProviderError:
        try:
            return query_claude(prompt, model, context=context, image_file=image_file)
        except ProviderError:
            return "API error — try again"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--model",
        choices=[
            "mcq",
            "open",
            "image",
            "graph",
            "pharm_graph_plan",
            "pharm_graph_final",
            "plot_db_select",
        ],
        help="Override answer mode",
    )
    parser.add_argument("--context-file", help="Path to a file whose contents are sent as context")
    parser.add_argument("--image-file", help="Path to an image sent with the prompt")
    args = parser.parse_args()

    prompt = sys.stdin.read().strip()
    if not prompt and not args.image_file:
        sys.exit(0)

    context = ""
    if args.context_file and os.path.isfile(args.context_file):
        with open(args.context_file, "r") as f:
            context = f.read()

    qtype = detect_question_type(prompt)
    model = args.model or qtype
    answer = query_with_fallback(prompt, model, context=context, image_file=args.image_file or "")
    print(answer)

if __name__ == "__main__":
    main()
