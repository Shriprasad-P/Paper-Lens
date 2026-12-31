<!-- palette: primary #2547C9, secondary #1D5C3A -->
<a id="top"></a>
<div align="center">
  <h1>PaperLens</h1>
  <p><strong>Famous papers, explained so you can check every claim.</strong></p>
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2547C9?style=flat-square">
  <img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11+-2547C9?style=flat-square">
  <img alt="Next.js 16" src="https://img.shields.io/badge/next.js-16-1D5C3A?style=flat-square">
  <p><a href="docs/media/paperlens-film.mp4">Watch the 25-second film</a> · <a href="#quick-start">Quick start</a> · <a href="../../issues">Report a mistake</a></p>
  <img alt="An AI-written sentence is searched for in a paper. Seven words are not there, so they fall away and are replaced with words the paper supports, with a page number." src="docs/media/paperlens-demo.gif" width="88%">
</div>

---

## Why

AI can explain a paper in seconds, but it can also say things the paper never said. PaperLens checks each factual sentence against the paper, rewrites the ones that go too far, and puts a page number beside the rest.

The animation shows a real case from this project:

| | Sentence |
|---|---|
| **AI draft** | The Transformer turns an input sentence into an output sentence *without reading the input word by word*. |
| **Checker** | Partly supported. The paper does not say that. |
| **Published** | The Transformer turns an input sentence into an output sentence *using attention instead of recurrence*. (p. 2) |

## What you get

<p align="center"><img alt="The How it works chapter, with a panel open that shows the passage on page 2 behind a sentence" src="docs/media/attention-page.png" width="88%"></p>

- **Seven short chapters** for each paper, from the big picture to the limits.
- **Two reading levels:** Simple and Technical.
- **A page number beside each checked sentence.** Open it to read the passage.
- **Honest labels.** Analogies and background definitions are marked as not from the paper.

## Add your own paper

Run PaperLens on your computer and paste a link or upload a PDF. *Attention Is All You Need* is there as the example, with no key needed.

- **Your model, your choice.** Use your own key for Gemini, OpenAI or a compatible service, or a local model with [Ollama](https://ollama.com).
- **Every sentence is checked.** Sentences that fail are marked with the reason, not hidden.
- **Check your own claims.** Type what you think the paper says. You get *supported*, *partly supported*, *not in the paper* or *the paper says otherwise*, with the passage where there is one. This tells you whether the paper says it, not whether it is true.
- **Private by default.** Your key is stored encrypted on your computer. With a local model, the paper never leaves it.
- **No surprises.** You see the number of requests before you start: about 14 for a paper, 42 at most. If your quota runs out, it pauses and continues later.

These pages are checked by AI and not reviewed by a person, and they say so.

## How a page is made

```mermaid
flowchart LR
  P[Paper] --> W[One model writes]
  W --> C[A second model checks each sentence]
  C -->|not supported| W
  C -->|supported, with a quote| R[A person approves each chapter]
  R --> S[Static page]
```

- **Quotes must match.** A sentence passes only if the checker's quote is really in the paper's text.
- **Edits cancel approval.** Changing a chapter means checking and approving it again.
- **No AI runs on the site.** The published pages are plain static files.

## Status

- [x] Write, check and rewrite process
- [x] *Attention Is All You Need*: 192 claims checked against the paper
- [ ] *Attention Is All You Need*: final human review
- [x] Add your own paper and check your own claims. Built and tested with stand-in models. The models tried with real papers will be listed here.
- [ ] LoRA and QLoRA
- [ ] Public website

## Quick start

You need Python 3.11+, Node.js 20+ and npm.

**See the page design** with sample content:

```bash
git clone https://github.com/Shriprasad-P/Paper-Lens && cd Paper-Lens/site
npm ci
SITE_FIXTURE=1 npm run build
python3 -m http.server 4321 --directory out
```

Then open `http://localhost:4321`.

**Run PaperLens** to read the example and add your own papers:

```bash
cd Paper-Lens
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm install)
./scripts/dev.sh
```

Then open `http://localhost:3000`. Choose your model on that page.

For a local model, install [Ollama](https://ollama.com) and pull a model with a long context first. Scanned PDFs are not supported yet.

The older paper reader under *Library* uses a local MLX model, so its AI features need an Apple Silicon Mac. Set `PAPERLENS_VLM_PYTHON` to a Python that has `mlx-vlm` installed.

<details><summary><b>Make a checked page yourself</b></summary>

Import the paper in the local app first. Then set a key for any service with an OpenAI-compatible address:

| Variable | What it is |
|---|---|
| `LAUNCH_API_KEY` | Your key. Set it only in your terminal. |
| `LAUNCH_BASE_URL` | The service's address, starting with `https://` |
| `LAUNCH_WRITER_MODEL` | The model that writes |
| `LAUNCH_CHECKER_MODEL` | A different model that checks |

```bash
.venv/bin/python -m backend.launch draft lora
.venv/bin/python -m backend.launch review lora
.venv/bin/python -m backend.launch approve lora chapter_00_big_picture --by "Your Name"
.venv/bin/python -m backend.launch export lora
```

`export` refuses until every sentence is supported and every chapter is approved. For now this works for `attention`, `lora` and `qlora`.

</details>

<details><summary><b>Project layout and tests</b></summary>

| Folder | What is in it |
|---|---|
| `backend/app/explain` | Write and check a paper, and check a reader's claims |
| `backend/launch` | Review, approve and export the public pages |
| `backend/app` | Paper import, evidence and the local app's API |
| `frontend` | The local app |
| `site` | The public static site |
| `launch/papers` | Drafts, checks and approvals |

```bash
.venv/bin/python -m unittest discover -s backend/tests
```

Tests that need the original PDFs are skipped, because the PDFs belong to their authors and are not included.

</details>

## Found a mistake?

Please [open an issue](../../issues/new) with the sentence and the page of the paper. Wrong claims are the most useful bugs to report.

## Licence and credits

The code is under the [MIT licence](LICENSE). The papers belong to their authors, and PaperLens shows only short passages with links to the originals. Film music: "Happy Beats / Business Moves Vol. 12" by Sascha Ende, [ende.app](https://ende.app/en) (CC BY 4.0). The film's narrator is an AI voice.

---

<div align="center">Built by <a href="https://github.com/Shriprasad-P">Shriprasad R Patil</a> · <a href="#top">Back to top</a></div>
