# 🧠 NexusNote

A free, source-grounded research and study workspace in the spirit of NotebookLM, built with Streamlit and OpenRouter's free models.

## What it does

- **Sources:** PDF, DOCX, PPTX, TXT/MD/CSV, photos of notes (vision OCR), web pages, YouTube transcripts, pasted text.
- **Real research:** pulls actual pages from Wikipedia, arXiv and web search as separate sources. The AI invents nothing here.
- **Grounded chat:** BM25 retrieval over every chunk of every source (no silent truncation), page-level citations like `[S2 p.14]` with a "Cited passages" panel showing the evidence, chat memory, streaming answers, voice questions, and a warning if the model cites a source that wasn't in its context.
- **Folders, tags, cross-notebook search:** filter notebooks by folder and tag; ask across all notebooks at once.
- **Studio:** two-voice podcast (MP3) you can interrupt by voice or text, editable `.pptx` deck with speaker notes, mind map, infographic (PNG), study guide, briefing doc, FAQ, timeline, data table. Every output accepts a focus instruction and an output language.
- **Verified contradictions:** claims are extracted with verbatim quotes, quotes that don't exist in the source are discarded in code, then only verified claims are compared. You see the quotes side by side.
- **Study Lab:** Leitner flashcards (Got it / Missed it, 5 boxes), quizzes with correct grading, Anki export.
- **Backup:** JSON export/restore (add or replace), optional Supabase cloud sync.

## Project layout

```
app.py                      UI
core/llm.py                 OpenRouter: retries, streaming, JSON repair, free-model list
core/ingest.py              files, safe URL fetch, YouTube, voice, research
core/retrieval.py           chunking + BM25
core/studio.py              generators, verified contradictions, pptx/audio
core/store.py               data model, backup, cloud sync
tests/test_core.py          python tests/test_core.py
.streamlit/config.toml      dark theme
.streamlit/secrets.toml.example
```

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Open the sidebar, paste your OpenRouter key (free at https://openrouter.ai/keys), and go.

## Deploy on Streamlit Community Cloud (free)

1. **Create a GitHub repo.** Create a new repository (public or private) and upload everything in this folder, keeping the structure above. Make sure `.streamlit/secrets.toml` is **not** uploaded (the `.gitignore` already excludes it). Never put a key in any file.
2. **Sign in** at https://share.streamlit.io with GitHub and click **Create app → Deploy a public app from GitHub**.
3. **Pick** your repository, branch `main`, and set **Main file path** to `app.py`.
4. **Advanced settings:** choose Python 3.12 (3.11 also works).
5. **Secrets (optional):** only add `OPENROUTER_API_KEY` if the app is for you alone. On a public app, leave it out. Each visitor pastes their own free key in the sidebar, so nobody drains your quota. Add the Supabase values here later if you want cloud sync (see below).
6. Click **Deploy**. The first build takes a few minutes. Every `git push` redeploys automatically.

## Optional: cloud sync with Supabase (free tier)

Streamlit apps forget everything on refresh and when the app sleeps, so save a backup or use this.

1. Create a project at https://supabase.com.
2. In **SQL Editor**, run:

```sql
create table workspaces (
  code_hash text primary key,
  data jsonb not null,
  updated_at timestamptz default now()
);
alter table workspaces enable row level security;   -- no policies: the table is closed to direct access

create function ws_get(p_hash text) returns jsonb
language sql security definer as $$ select data from workspaces where code_hash = p_hash $$;

create function ws_put(p_hash text, p_data jsonb) returns void
language sql security definer as $$
  insert into workspaces(code_hash, data) values (p_hash, p_data)
  on conflict (code_hash) do update set data = excluded.data, updated_at = now()
$$;

grant execute on function ws_get(text), ws_put(text, jsonb) to anon;
```

3. In **Project Settings → API**, copy the **Project URL** and the **anon public** key.
4. Add them to Streamlit **Secrets** (or local `.streamlit/secrets.toml`):

```toml
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_KEY = "YOUR-ANON-PUBLIC-KEY"
```

5. In the app: **Notes & Backup → Cloud sync**, enter a long private phrase, then **Save to cloud** / **Load from cloud**.

Notes: the phrase is hashed before it leaves the browser session, but the workspace itself is stored unencrypted, and anyone who knows your phrase can load it. Free Supabase projects may pause after a period of inactivity; your data survives, and you can resume the project from the dashboard.

## Free-tier limits to know about

- OpenRouter's `:free` models allow about 20 requests/minute and 50/day per account (1,000/day after a one-time $10 credit purchase). Limits change, so check https://openrouter.ai/docs/limits. Extra keys or fallback models do not raise them. The sidebar shows a request counter.
- Studio actions cost 1 request each. Verified contradictions costs one per source plus one.
- Free models are rate-limited and sometimes slow or busy. If one fails, pick another in the sidebar.

## Known limitations

- **YouTube transcripts** often fail from cloud servers because YouTube blocks them. It works more reliably locally; otherwise paste the transcript via *Paste text*.
- **Voice input** and **two-voice audio** use unofficial free endpoints (Google web speech, Microsoft Edge TTS). They can break without notice; the app falls back to a single gTTS voice and shows clear errors.
- **Scanned PDFs** have no text layer. Export pages as images and upload them for OCR.
- Retrieval is keyword-based (BM25). It is excellent for names, numbers and terms, weaker for paraphrased concepts.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Add your free OpenRouter key" | Paste it in the sidebar. |
| "Daily free-model limit reached" | Wait for 00:00 UTC, use another account's key, or add $10 credit once. |
| "model did not return valid JSON" | Pick a larger free model in the sidebar and retry. |
| Build fails on Streamlit Cloud | Open *Manage app → Logs*; most often a Python version mismatch. Select 3.12. |
| Data vanished after refresh | Expected: use backup or cloud sync. |
