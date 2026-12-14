"""Part 1: the notebook's generator (Llama-2-13B-chat Q5_K_M, local) on the TUNE questions.

Rebuilds the notebook's pipeline as it is: every page of the PDF read with pypdf (what
PyPDFLoader uses), RecursiveCharacterTextSplitter 1000/200, all-MiniLM-L6-v2 into Chroma (L2
distance, LangChain's default), k=3, the notebook's system prompt and Llama-2 prompt string,
temperature 0.01, top_p 0.95, top_k 50, repeat_penalty 1.2, 1024 tokens. The model runs in Ollama
on 127.0.0.1 (`raw` mode, so the prompt string is sent exactly as the notebook builds it).
Nothing leaves the machine. TUNE only (tests/questions.json), full-book scope.

Scores per answerable question: right page cited (the "Page: N" the model writes, N is the
notebook's 0-based page index so N+1 is the PDF page), key phrase in the answer, both, and
whether an expected page was among the 3 retrieved chunks. Unanswerable questions: a reply that
is not the refusal phrase counts as a false answer (model memory included).

Run: .venv/bin/python spike/notebook_generator_trial.py   (long: about 40 minutes; resumable)
"""

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CLINIC_SCOPE"] = "full"

import chromadb
import httpx
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.config import load_settings
from app.eval import QUESTIONS_PATH, for_scope, load_questions, squash

WORK = Path(os.environ["TRIAL_DIR"])  # scratch folder for the index and the answers
MODEL = "llama2:13b-chat-q5_K_M"
REFUSAL = "out of my knowledge base"
NOTEBOOK = Path(__file__).resolve().parent.parent / "Project2_Medical_Assistant_GouseMohiddin.ipynb"

# The notebook's own system prompt, read from its cell (the text between the triple quotes).
cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
cell = next(
    "".join(c["source"]) for c in cells if "medical_system_message =" in "".join(c["source"])
)
SYSTEM = re.search(r'medical_system_message = """(.*?)"""', cell, re.DOTALL).group(1)

settings = load_settings()
embedder = DefaultEmbeddingFunction()
client = chromadb.PersistentClient(
    path=str(WORK / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
)
existing = {c.name for c in client.list_collections()}
if "medical_knowledge_base" not in existing:
    print("reading every page ...", flush=True)
    reader = PdfReader(str(settings.pdf_path))
    docs = [(i, page.extract_text() or "") for i, page in enumerate(reader.pages)]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        add_start_index=True,
        separators=["\n\n", "\n", ".", " ", ""],
    )
    texts, metas = [], []
    for index, text in docs:
        for piece in splitter.split_text(text):
            texts.append(piece)
            metas.append({"page": index})
    print(f"{len(docs)} pages, {len(texts)} chunks; embedding ...", flush=True)
    collection = client.create_collection("medical_knowledge_base", embedding_function=embedder)
    for start in range(0, len(texts), 2000):
        collection.add(
            ids=[str(n) for n in range(start, min(start + 2000, len(texts)))],
            documents=texts[start : start + 2000],
            metadatas=metas[start : start + 2000],
        )
else:
    collection = client.get_collection("medical_knowledge_base", embedding_function=embedder)
print("chunks in the notebook index:", collection.count(), flush=True)


def retrieve(query: str, k: int = 3) -> list[tuple[int, str]]:
    found = collection.query(query_texts=[query], n_results=k)
    return [
        (m["page"], d) for m, d in zip(found["metadatas"][0], found["documents"][0], strict=True)
    ]


def generate(query: str, docs: list[tuple[int, str]]) -> str:
    context = ""
    for page, text in docs:
        context += f"\n[Document: {settings.pdf_path.name}, Page: {page}]\n{text}\n"
    prompt = (
        f"<s>[INST] <<SYS>>\n{SYSTEM}\n<</SYS>>\n\n###Context\n{context}\n\n"
        f"Question: {query} [/INST]"
    )
    body = {
        "model": MODEL,
        "prompt": prompt,
        "raw": True,
        "stream": False,
        "options": {
            "temperature": 0.01,
            "top_p": 0.95,
            "top_k": 50,
            "repeat_penalty": 1.2,
            "num_predict": 1024,
            "num_ctx": 4096,
            "seed": 0,
            "stop": ["</s>", "[/INST]", "[INST]", "User:", "Question:"],
        },
    }
    reply = httpx.post("http://127.0.0.1:11434/api/generate", json=body, timeout=900)
    reply.raise_for_status()
    return reply.json()["response"].strip()


out = WORK / "answers.jsonl"
done = {json.loads(line)["id"] for line in out.read_text().splitlines()} if out.exists() else set()
questions = [q for q in (for_scope(x, "full") for x in load_questions(QUESTIONS_PATH)) if q]
for q in questions:
    if q.id in done:
        continue
    started = time.time()
    docs = retrieve(q.question)
    answer = generate(q.question, docs)
    row = {
        "id": q.id,
        "category": q.category,
        "question": q.question,
        "answer": answer,
        "retrieved_pages_1based": [p + 1 for p, _ in docs],
        "retrieved_has_key": any(squash(q.must_contain) in squash(t) for _, t in docs)
        if q.must_contain
        else None,
        "seconds": round(time.time() - started, 1),
    }
    with out.open("a") as handle:
        handle.write(json.dumps(row) + "\n")
    print(f"{q.id:<12}{row['seconds']:>6}s  pages {row['retrieved_pages_1based']}", flush=True)
print("generation finished", flush=True)
