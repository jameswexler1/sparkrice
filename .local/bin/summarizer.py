import requests
import time
import json
import re
import sys
import os
import subprocess  # For notify-send
from datetime import date

import logging
logging.basicConfig(
    filename=os.path.expanduser("~/.summarizer.log"),
    level=logging.WARNING,
    format="%(asctime)s %(levelname)s %(message)s"
)

# Function to send notification (using subprocess for notify-send)
def send_notification(title, message):
    subprocess.run(['notify-send', title, message])

# Check if file path argument is provided
if len(sys.argv) < 2:
    print("Usage: python summarizer.py <transcription_file>")
    send_notification("Transcription Summarizer", "Error: No transcription file provided.")
    sys.exit(1)

# Configure API key
from api_keys import required
API_KEY = required("GEMINI_API_KEY")

# Choose model
model_name = 'gemini-2.5-flash'

# API endpoint
base_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"

# Headers
headers = {"Content-Type": "application/json", "x-goog-api-key": API_KEY}

# Function to split text into chunks by word count
def chunk_text(text, chunk_size=9000):
    words = text.split()
    chunks = []
    current_chunk = []
    for word in words:
        current_chunk.append(word)
        if len(current_chunk) >= chunk_size:
            chunks.append(' '.join(current_chunk))
            current_chunk = []
    if current_chunk:
        chunks.append(' '.join(current_chunk))
    return chunks

# Function to send message to API with history
def send_message(history, prompt, max_retries=3):
    history.append({"role": "user", "parts": [{"text": prompt}]})
    for attempt in range(max_retries):
        data = {
            "contents": history,
            "generationConfig": {
                "maxOutputTokens": 8192,
                "temperature": 0.2
            }
        }
        try:
            resp = requests.post(base_url, headers=headers, data=json.dumps(data))
            resp.raise_for_status()
            j = resp.json()
            response_text = j["candidates"][0]["content"]["parts"][0]["text"].strip()
            history.append({"role": "model", "parts": [{"text": response_text}]})
            return response_text
        except requests.exceptions.HTTPError as http_err:
            error_msg = str(http_err)
            logging.error(f"HTTP {resp.status_code} on attempt {attempt+1}/{max_retries}: {error_msg}")
            if resp.status_code == 429:
                try:
                    retry_sec = float(re.search(r'Please retry in (\d+\.?\d*)s', error_msg).group(1))
                    wait_time = retry_sec + 5
                except:
                    wait_time = 60
                send_notification("Transcription Summarizer", f"HTTP {resp.status_code} error — check ~/summarizer.log")
                time.sleep(wait_time)
            else:
                send_notification("Transcription Summarizer", f"HTTP {resp.status_code} error — check ~/summarizer.log")
                time.sleep(60)
        except (KeyError, IndexError, TypeError) as e:
            print(f"API response error (attempt {attempt+1}/{max_retries}): {str(e)}")
            send_notification("Transcription Summarizer", "API response error. Retrying...")
            time.sleep(60)
        if attempt == max_retries - 1:
            print("Failed after max retries. Skipping.")
            send_notification("Transcription Summarizer", "Failed after max retries on API call.")
            return None

# Read the transcription file from argument
input_file = sys.argv[1]
send_notification("Transcription Summarizer", "Starting to process transcription: " + os.path.basename(input_file))

with open(input_file, 'r', encoding='utf-8') as file:
    transcription = file.read()

# Split into chunks
chunks = chunk_text(transcription)
print(f"Split into {len(chunks)} chunks.")
send_notification("Transcription Summarizer", f"Transcription split into {len(chunks)} chunks.")

# Start history with initial system-like prompt (as first user message)
history = []
initial_prompt = (
    "You are an expert at creating explanatory lecture notes as cohesive, text-based summaries in Markdown format. "
    "If making item or numbered lists, before you start the list, put an empty line between the previous text and the line. "
    "Detect and use the same language as the transcription for all outputs (e.g., if Italian, summarize in Italian). "
    "Use a standard Markdown header hierarchy: # for main titles, ## for subsections, ### for sub-subsections, and so on. "
    "Make section headers consistent with the content of the sections, reflecting key themes without generic labels. "
    "Use narrative text with Markdown elements like bold (**), italics (*), and bullet points (-) (don't use * for bullet points, only -) for clarity (e.g., key definitions or lists). Always make sure that there is a blank line between the list contents and the text before. "
    "Do not include any introductory phrases like 'Of course', 'Here is the summary', or descriptions of the lecture structure/scenario. "
    "Provide only the pure summary content. "
    "And prefer prose explanations over simple bullet points"
    "When the lecturer explicitly signals an exam-relevant point or a common student mistake — for example with phrases like "
    "'this comes up at the exam', 'a common mistake is', 'remember this', 'the correct answer is', 'do not confuse', "
    "or similar — place that point in a raw LaTeX pearl box immediately after the relevant paragraph, using this exact syntax:\n"
    "\\begin{pearl}[Exam Tip]\n"
    "The tip content here.\n"
    "\\end{pearl}\n"
    "If there is any student question or input that seems relevant to that the professor provided a coherent answer, also add this to a pearl box called student question/answer, with the content"
    "Use pearl boxes sparingly and only when the lecturer clearly flags something as critical or commonly misunderstood. "
    "Do not invent exam tips that were not explicitly signaled by the lecturer. "
    "I will provide chunks of a lecture transcription sequentially. For each, acknowledge the content internally "
    "and build your understanding, as you will write the final summary only at the end once all parts are provided."
)
send_message(history, initial_prompt)

# Process each chunk to build conversation history (responses not used in final output)
for i, chunk in enumerate(chunks, start=1):
    prompt = (
        f"Here is Part {i} of {len(chunks)} of the lecture transcription:\n\n{chunk}\n\n"
        f"Acknowledge this part and note key concepts. Do not write the summary yet — "
        f"wait until all parts have been provided."
    )
    response = send_message(history, prompt)
    if response:
        print(f"Processed Part {i}/{len(chunks)}")
        send_notification("Transcription Summarizer", f"Processed chunk {i}/{len(chunks)}")
    else:
        send_notification("Transcription Summarizer", f"Failed to process chunk {i}/{len(chunks)}")

# Get the single final summary — this is the only output written to file
final_prompt = (
    "Now that all parts of the transcription have been provided, write a single, complete, standalone summary "
    "of the entire lecture. "
    "Use the same language as the transcription. "
    "Use standard Markdown headers (#, ##, ###) that reflect the actual content — avoid generic labels. "
    "Include all key concepts, clinical points, mechanisms, diagnostic criteria, and any exam-relevant details "
    "discussed by the lecturer. Do not omit important distinctions or clinical reasoning explained during the lecture. "
    "Do not repeat yourself across sections. "
    "Where the lecturer explicitly flagged an exam tip or common mistake, place a raw LaTeX pearl box inline "
    "immediately after the relevant paragraph, using this exact syntax:\n"
    "\\begin{pearl}[Exam Tip]\n"
    "The tip content here.\n"
    "\\end{pearl}\n"
    "Use pearl boxes sparingly — only for points the lecturer clearly signaled as critical or commonly misunderstood. "
    "Do not invent tips that were not explicitly flagged by the lecturer. "
    "Do not include any introductory or closing phrases — provide only the pure summary content."
)

final_summary = send_message(history, final_prompt) or "Summary generation failed."
send_notification("Transcription Summarizer", "Final summary generated.")

# --- Build YAML front matter ---
# Derive a clean title from the input filename:
# remove extension, replace underscores/hyphens with spaces, title-case
base_name = os.path.basename(input_file)
name_without_ext = os.path.splitext(base_name)[0]
doc_title = name_without_ext.replace('_', ' ').replace('-', ' ').title()

# subject: edit this string to match your course/subject as needed
doc_subject = "Medicine"

yaml_front_matter = f"""---
title: {doc_title}
subject: {doc_subject}
date: {date.today().isoformat()}
toc: true
bibliography: false
---

"""

# Only the final summary is written to the output file, preceded by YAML header
full_output = yaml_front_matter + final_summary

# Determine output path in the same directory as input file
output_dir = os.path.dirname(input_file)
output_file_name = name_without_ext + '_summary.md'
output_path = os.path.join(output_dir, output_file_name)

# Print and save to Markdown file
print(full_output)
with open(output_path, 'w', encoding='utf-8') as output_file:
    output_file.write(full_output)

print("\nSummary saved to " + output_path)
send_notification("Transcription Summarizer", "Summary saved to " + output_path)
