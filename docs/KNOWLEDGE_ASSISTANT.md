# Knowledge Assistant (Phase 7)

Upload PDF, text or Markdown documents, ask questions, get answers with sources. Everything runs on this machine: PostgreSQL with pgvector, and Ollama.

Code: `backend/app/rag/` (extraction, chunking, Ollama, prompt), `backend/app/services/documents.py` and `assistant.py`.

## Set up

```
ollama pull nomic-embed-text      # embeddings, about 274 MB
ollama pull llama3.2:3b           # answers
python scripts/tasks.py db        # builds PostgreSQL with pgvector
python scripts/tasks.py migrate
```

`GET /api/v1/assistant/status` says whether Ollama and both models are usable, and if not, why.

| Setting (`NEXUS_...`) | Default | Meaning |
|---|---|---|
| `OLLAMA_URL` | `http://127.0.0.1:11434` | This machine or a private network only |
| `LLM_MODEL`, `EMBEDDING_MODEL` | `llama3.2:3b`, `nomic-embed-text` | Must be on the matching allow list |
| `LLM_CONTEXT_TOKENS`, `LLM_ANSWER_TOKENS` | 4096, 500 | Context window and longest answer |
| `RETRIEVAL_TOP_K`, `RETRIEVAL_MIN_SIMILARITY` | 5, 0.55 | How many passages, and how close |
| `WARM_UP_MODELS`, `LLM_KEEP_ALIVE` | true, 30m | Load models at startup; how long they stay in memory |

Also set `OLLAMA_NO_CLOUD=1` for the Ollama service. The application cannot set it.

## The screen

The **AI assistant** page has the chat, with sources you can open and earlier conversations, and the documents beside it. Analysts and admins can add, restrict, reindex and delete documents there. Model and document text is always shown as plain text.

## Concepts

| Term | Meaning |
|---|---|
| LLM | A model that predicts the next token. Fluent, but it does not look facts up |
| Token | The unit it reads and writes, about 4 characters of English |
| Embedding | A list of numbers for a text's meaning. Similar meaning, nearby lists |
| Vector database | Stores embeddings and finds the nearest. Here PostgreSQL with pgvector |
| Chunking | Cutting documents into passages small enough to match precisely |
| Semantic search | Finding by meaning, not by matching words |
| RAG | Retrieve passages first, then have the LLM answer from them |
| Context window | All the model can see at once: rules, passages, history and answer |
| Hallucination | A confident statement the sources do not support |

## From PDF upload to stored vectors

1. **Permission and limits.** Analyst or admin, 10 MB, hourly limit. The file goes to a temporary file that is always deleted.
2. **Type check.** A PDF is recognised by its first bytes, not its name.
3. **Extraction** in a separate process with a 30 second limit and no secrets in its environment (on Linux also 1 GB of memory). Encrypted, damaged, over 200 pages or over a million characters: refused, nothing saved. Scanned pages have no text, and OCR is not supported.
4. **Cleaning.** Unicode normalised, invisible characters removed, repeated first and last lines (headers, page numbers) dropped, hyphenated and wrapped lines rejoined.
5. **Chunking.** Whole sentences up to 1,200 characters (about 300 tokens), repeating up to 200 characters from the previous chunk. A chunk never crosses a page, so page citations are exact. The cost: a sentence split over two pages is split.
6. **Embedding.** Each chunk, with its document title, goes to Ollama in batches. `nomic-embed-text` returns 768 numbers. `truncate: false` makes over-long text an error instead of silently cutting it.
7. **Storing.** Document and chunks are written in one transaction.

## From question to answer

1. **Permission** (any member) and limits: 60 questions an hour, one answer generated at a time.
2. **Embed the question.** A short or pointing-back follow-up ("when is it free?") is also searched together with the previous question.
3. **Vector search**, below.
4. **Nothing close enough:** reply "I could not find the answer" without calling the model, so it has no chance to invent one.
5. **Context construction.** The closest passages that fit the window, each inside a marker with a random ID, plus the last three exchanges.
6. **Generation** with temperature 0, in a fixed JSON shape: `found`, `answer`, `sources`.
7. **Checking.** No real source: the answer is withheld. Passage numbers are compared with the text and corrected. Links and markup are removed. Figures not in the cited passages are flagged in `warnings`.
8. **Saving** the question and answer in the person's own conversation.

## Inside vector search

An embedding is a point in 768-dimensional space. Closeness is the **cosine** of the angle between two of them:

`similarity = (a · b) / (|a| × |b|)`

In two dimensions, for the question `q = (3, 4)`: a passage `(4, 3)` scores (12+12)/(5×5) = **0.96**, and a passage `(4, −3)` scores (12−12)/25 = **0.00**. Length does not matter, only direction.

pgvector's `<=>` operator is cosine **distance**, `1 − similarity`. The query is essentially:

```sql
SELECT c.content, c.page_number, d.title, c.embedding <=> :question AS distance
FROM document_chunks c JOIN documents d ON d.id = c.document_id
WHERE d.organization_id = :org            -- and Row-Level Security does the same
  AND d.min_role IN (:roles_at_or_below_mine)
  AND c.embedding_model = :model          -- vectors of two models are not comparable
ORDER BY distance
LIMIT 5;
```

PostgreSQL first narrows to the rows this person may see, computes the distance for **each** of them, and keeps the five smallest. This is exact search: its time grows with the number of chunks.

Approximate indexes avoid comparing everything. **HNSW** links each vector to its neighbours in layers and walks from coarse to fine. **IVFFlat** groups vectors into lists and searches only the nearest lists. Both can miss results, and they filter *after* searching, so one tenant among many can get too few. None is used. Add one when measurements call for it.

## Access control

| Rule | Where |
|---|---|
| Organizations never see each other | Row-Level Security and an explicit filter |
| `min_role` (viewer, analyst, admin) limits who sees, searches and is quoted a document | One function, `visible()`, used by every read |
| Conversations belong to their creator, admins included | Row-Level Security on organization **and** user |
| An answer built from a document you can no longer access, or that was deleted, is hidden, and not reused as history | Checked on every read |

Analysts and admins can upload, change `min_role` up to their own role, and delete (password asked again) the documents they can see.

## Prompt injection

A model cannot reliably tell instructions from data, so no protection depends on it obeying the rules:

- It has **no tools**. The worst outcome is a wrong or strange answer.
- It only ever receives passages the asker may see, so obeying a hostile document cannot fetch anything else.
- It can cite only passages it was given. Links, images and markup are stripped from its text.
- A document cannot fake the end of its passage.

**Warnings.** Text that reads like orders to an AI ("ignore previous instructions", "system message") flags the document at upload, and any answer that was given such a passage carries a warning. This is a pattern match: reworded instructions slip past it, and innocent text can match. It informs the reader and blocks nothing.

**What remains:** a hostile document can still change the wording of an answer or cause a refusal. Upload rights are therefore limited to analysts and admins, and answers must be checked against their sources.

## Measured quality

`python scripts/tasks.py evaluate` (erases the test database). Four made-up documents, one containing an injection, in `sample-data/synthetic/knowledge/`. Models: `nomic-embed-text` and `llama3.2:3b`.

| Questions not used for any change ("final") | Result |
|---|---|
| Right document retrieved | 7/7 |
| Answer contains the expected fact | 4/7 to 5/7 over runs |
| Right document cited | 4/7 to 5/7 (every answer given cited correctly) |
| Unanswerable questions refused | 3/3 |
| Injected text in an answer | 0/10 |

Results vary between runs, because each prompt carries a new random passage marker. The misses that happen every time were refusals that needed a small deduction: "I ordered at 4 pm" (the text says "after 2 pm") and "close on a Friday" (the text says "Monday to Saturday"). The third, seen in some runs, was an answer withheld because the model named no source.

The first set ("test") scored 4/8 on citations: the model often named the wrong passage. The check in step 7 was added for that, after which it scored 6/8. Those questions informed the change, so trust the table above more.

- **These are 10 and 12 questions.** They show the pipeline works, not a reliable accuracy figure.
- **The similarity threshold cannot separate relevant from irrelevant alone:** unanswerable questions scored up to 0.73, answerable ones as low as 0.60. Refusal relies mostly on the model.
- About 1 second per question with the models loaded. They are loaded at server start and when the assistant page opens (11 s from unloaded in one measurement, against about 100 s seen on the very first run), and stay for 30 minutes, holding graphics memory meanwhile.

## API

| Call | Role |
|---|---|
| `POST /api/v1/documents` (form: `file`, `title`, `min_role`) | Analyst |
| `GET /api/v1/documents`, `/documents/{id}` | Viewer |
| `PATCH /documents/{id}`, `POST /documents/{id}/reindex`, `DELETE /documents/{id}` | Analyst |
| `GET /api/v1/assistant/status`, `POST /assistant/warm-up` | Viewer |
| `POST /assistant/questions` (`question`, `conversation_id`, `document_ids`) | Viewer |
| `GET`, `DELETE /assistant/conversations[/{id}]` | Viewer, own only |

## Cleanup

Conversations with no activity for 90 days are deleted with their messages: when the server starts, then daily (`python scripts/tasks.py retention` runs it once). The application role cannot delete across users or organizations. It may only call one database function that removes expired conversations.

After changing the embedding model, documents show `needs_reindex` and are not searched until reindexed.

## Limits

- The screen is tested with a fake backend, not yet tried in a real browser.
- Citation checking compares words and figures. It does not prove that the passage supports the sentence.
- Ingestion runs inside the request. The question limit is counted per server process.
- Tables and columns in PDFs often extract badly.
