import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import json
import os
import sys
import requests
import fitz  # pymupdf
import pyperclip

# ── config file lives next to the exe ──────────────────────────────────────
def config_path():
    base = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
    return os.path.join(base, "step1_config.json")

def load_config():
    try:
        with open(config_path()) as f:
            return json.load(f)
    except:
        return {}

def save_config(cfg):
    with open(config_path(), "w") as f:
        json.dump(cfg, f, indent=2)

# ── PDF text extraction ─────────────────────────────────────────────────────
def extract_pdf_text(path, max_chars=400000):
    try:
        doc = fitz.open(path)
        chunks = []
        for page in doc:
            chunks.append(page.get_text())
        return "\n".join(chunks)[:max_chars]
    except Exception as e:
        return ""

# ── AnkiConnect ─────────────────────────────────────────────────────────────
def anki_request(action, **params):
    payload = {"action": action, "version": 6, "params": params}
    r = requests.post("http://127.0.0.1:8765", json=payload, timeout=3)
    return r.json()

def anki_search(terms, deck):
    q = " OR ".join(f'"{t}"' for t in terms)
    result = anki_request("findNotes", query=f'deck:"{deck}" ({q})')
    ids = (result.get("result") or [])[:6]
    if not ids:
        return []
    info = anki_request("notesInfo", notes=ids)
    cards = []
    for n in (info.get("result") or []):
        fields = n.get("fields", {})
        keys = list(fields.keys())
        if not keys:
            continue
        front = fields[keys[0]].get("value", "")
        back  = fields[keys[1]].get("value", "") if len(keys) > 1 else ""
        import re
        front = re.sub(r"<[^>]+>", "", front)[:150]
        back  = re.sub(r"<[^>]+>", "", back)[:250]
        if front:
            cards.append({"front": front, "back": back})
    return cards

def anki_add_card(front, back, deck, tags):
    note = {
        "deckName": deck,
        "modelName": "Basic",
        "fields": {"Front": front, "Back": back},
        "tags": tags,
        "options": {"allowDuplicate": False}
    }
    result = anki_request("addNote", note=note)
    return result.get("result")

# ── Claude API call ─────────────────────────────────────────────────────────
def analyze_question(api_key, question, source, fa_text, mehlman_text):
    pdf_context = ""
    if fa_text:
        pdf_context += f"\n\n[FIRST AID CONTENT — search this for relevant section]\n{fa_text[:60000]}"
    if mehlman_text:
        pdf_context += f"\n\n[MEHLMAN CONTENT — search this for relevant section]\n{mehlman_text[:60000]}"

    prompt = f"""You are a brutal, precise USMLE Step 1 tutor. Analyze this {source.upper()} question.
{"Search the provided PDF text to find the most relevant excerpt (1-3 sentences) for each reference." if pdf_context else "Give chapter/section references by name only."}

Return ONLY a JSON object, no markdown fences, no preamble:
{{
  "concept": "primary concept tested in one sentence",
  "mechanism": "3-5 sentence mechanistic explanation — how and why the correct answer is correct",
  "trap": "the specific cognitive trap this question exploits — why the wrong answer is tempting",
  "buzzwords": ["4-8 high-yield USMLE buzzwords from this question"],
  "anki_terms": ["3-5 short AnKing deck search terms, 1-3 words each"],
  "fa_section": "First Aid: System > Chapter > Topic",
  "fa_excerpt": "relevant 1-2 sentence excerpt from FA PDF if provided, else empty string",
  "mehlman_section": "Mehlman: topic/heading reference",
  "mehlman_excerpt": "relevant 1-2 sentence excerpt from Mehlman PDF if provided, else empty string",
  "fc_front": "Anki-style question front targeting the specific gap this question revealed",
  "fc_back": "Answer with mechanism. Add a mnemonic if useful.",
  "fc_tags": ["Step1", "relevant_system", "relevant_topic"]
}}

QUESTION:
{question}{pdf_context}"""

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json"
    }
    body = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 1500,
        "messages": [{"role": "user", "content": prompt}]
    }
    r = requests.post("https://api.anthropic.com/v1/messages", headers=headers, json=body, timeout=60)
    data = r.json()
    text = "".join(b.get("text", "") for b in data.get("content", []))
    text = text.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
    return json.loads(text)


# ── UI ───────────────────────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Step 1 Review")
        self.geometry("820x780")
        self.minsize(700, 600)
        self.configure(bg="#FAFAF9")

        self.cfg = load_config()
        self.fa_text = ""
        self.mehlman_text = ""
        self.last_result = None

        self._setup_styles()
        self._build_ui()
        self._load_cfg_into_ui()

    def _setup_styles(self):
        self.BG      = "#FAFAF9"
        self.SURFACE = "#FFFFFF"
        self.BORDER  = "#E0DED8"
        self.TEXT    = "#1A1A18"
        self.MUTED   = "#6B6B68"
        self.ACCENT  = "#1D9E75"
        self.AMBER   = "#BA7517"
        self.RED     = "#A32D2D"
        self.BLUE    = "#185FA5"
        self.FONT    = ("Segoe UI", 10)
        self.FONT_SM = ("Segoe UI", 9)
        self.FONT_LG = ("Segoe UI", 12)
        self.FONT_H  = ("Segoe UI", 14, "bold")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=self.BG)
        style.configure("Surface.TFrame", background=self.SURFACE)
        style.configure("TLabel", background=self.BG, foreground=self.TEXT, font=self.FONT)
        style.configure("Muted.TLabel", background=self.BG, foreground=self.MUTED, font=self.FONT_SM)
        style.configure("Surface.TLabel", background=self.SURFACE, foreground=self.TEXT, font=self.FONT)
        style.configure("Heading.TLabel", background=self.BG, foreground=self.TEXT, font=self.FONT_H)
        style.configure("TButton", font=self.FONT, relief="flat", borderwidth=1)
        style.configure("Accent.TButton", font=self.FONT, relief="flat")
        style.configure("TEntry", fieldbackground=self.SURFACE, font=self.FONT)
        style.configure("TNotebook", background=self.BG, borderwidth=0)
        style.configure("TNotebook.Tab", font=self.FONT, padding=[12, 6])

    def _build_ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=0, pady=0)

        self.review_tab = ttk.Frame(nb)
        self.setup_tab  = ttk.Frame(nb)
        nb.add(self.review_tab, text="  Review session  ")
        nb.add(self.setup_tab,  text="  Setup  ")

        self._build_review_tab()
        self._build_setup_tab()

    # ── Review tab ────────────────────────────────────────────────────────
    def _build_review_tab(self):
        f = self.review_tab
        f.configure(style="TFrame")

        top = ttk.Frame(f); top.pack(fill="x", padx=16, pady=(14, 0))
        ttk.Label(top, text="Session review", font=self.FONT_H, background=self.BG).pack(side="left")

        self.anki_status_var = tk.StringVar(value="Anki: not tested")
        self.anki_dot_canvas = tk.Canvas(top, width=10, height=10, bg=self.BG, highlightthickness=0)
        self.anki_dot_canvas.pack(side="right", pady=3)
        self.anki_dot = self.anki_dot_canvas.create_oval(1, 1, 9, 9, fill="#CCCCCA", outline="")
        ttk.Label(top, textvariable=self.anki_status_var, style="Muted.TLabel", background=self.BG).pack(side="right", padx=(0,6))

        # source buttons
        src_row = ttk.Frame(f); src_row.pack(fill="x", padx=16, pady=(10, 4))
        ttk.Label(src_row, text="Source:", style="Muted.TLabel", background=self.BG).pack(side="left", padx=(0,8))
        self.source_var = tk.StringVar(value="Mehlman")
        for s in ["Mehlman", "NBME", "Other"]:
            rb = tk.Radiobutton(src_row, text=s, variable=self.source_var, value=s,
                                font=self.FONT_SM, bg=self.BG, fg=self.TEXT,
                                selectcolor=self.BG, activebackground=self.BG,
                                relief="flat", borderwidth=0, padx=8)
            rb.pack(side="left")

        # input box
        input_frame = tk.Frame(f, bg=self.SURFACE, relief="flat",
                               highlightbackground=self.BORDER, highlightthickness=1)
        input_frame.pack(fill="x", padx=16, pady=(0, 8))

        self.q_input = scrolledtext.ScrolledText(
            input_frame, height=10, font=self.FONT,
            bg=self.SURFACE, fg=self.TEXT, relief="flat",
            wrap="word", borderwidth=0, padx=10, pady=10,
            insertbackground=self.TEXT
        )
        self.q_input.pack(fill="both", expand=True)
        self.q_input.insert("1.0",
            "Paste or type the full question stem + answer choices.\n"
            "Include: correct answer, your answer if different, what confused you.\n\n"
            "Ctrl+Enter to submit."
        )
        self.q_input.bind("<FocusIn>", self._clear_placeholder)
        self.q_input.bind("<Control-Return>", lambda e: self._run_analysis())

        btn_row = tk.Frame(input_frame, bg=self.SURFACE)
        btn_row.pack(fill="x", padx=10, pady=(0, 8))
        ttk.Label(btn_row, text="Ctrl+Enter to submit", style="Muted.TLabel",
                  background=self.SURFACE).pack(side="left")
        self.analyze_btn = tk.Button(
            btn_row, text="Analyze", font=self.FONT,
            bg="#2C2C2A", fg="white", relief="flat",
            padx=16, pady=4, cursor="hand2",
            activebackground="#444441", activeforeground="white",
            command=self._run_analysis
        )
        self.analyze_btn.pack(side="right")

        # status
        self.status_var = tk.StringVar(value="")
        self.status_lbl = ttk.Label(f, textvariable=self.status_var, style="Muted.TLabel", background=self.BG)
        self.status_lbl.pack(padx=16, pady=2, anchor="w")

        # results
        results_container = tk.Frame(f, bg=self.BG)
        results_container.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        canvas = tk.Canvas(results_container, bg=self.BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(results_container, orient="vertical", command=canvas.yview)
        self.results_frame = ttk.Frame(canvas)
        self.results_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.results_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1*(e.delta/120)), "units"))

    def _clear_placeholder(self, event):
        current = self.q_input.get("1.0", "end-1c")
        if current.startswith("Paste or type"):
            self.q_input.delete("1.0", "end")

    def _run_analysis(self):
        question = self.q_input.get("1.0", "end-1c").strip()
        if not question or question.startswith("Paste or type"):
            messagebox.showwarning("No question", "Paste a question first.")
            return
        api_key = self.cfg.get("api_key", "").strip()
        if not api_key:
            messagebox.showerror("No API key", "Enter your Anthropic API key in the Setup tab.")
            return
        self.analyze_btn.config(state="disabled", text="Analyzing...")
        self.status_var.set("Calling Claude API...")
        for w in self.results_frame.winfo_children():
            w.destroy()
        threading.Thread(target=self._analysis_thread, args=(question, api_key), daemon=True).start()

    def _analysis_thread(self, question, api_key):
        try:
            result = analyze_question(api_key, question, self.source_var.get(),
                                      self.fa_text, self.mehlman_text)
            self.after(0, lambda: self.status_var.set("Searching Anki..."))

            anki_cards = []
            try:
                deck = self.cfg.get("deck", "AnKing")
                terms = result.get("anki_terms", [])
                if terms:
                    anki_cards = anki_search(terms, deck)
            except:
                pass

            self.last_result = result
            self.after(0, lambda: self._render_results(result, anki_cards))
        except Exception as e:
            self.after(0, lambda: self._show_error(str(e)))

    def _render_results(self, r, anki_cards):
        self.status_var.set("")
        self.analyze_btn.config(state="normal", text="Analyze")
        f = self.results_frame

        def block(title, color=None):
            outer = tk.Frame(f, bg=self.SURFACE,
                             highlightbackground=self.BORDER, highlightthickness=1)
            outer.pack(fill="x", pady=(0, 8))
            hdr = tk.Frame(outer, bg=self.SURFACE)
            hdr.pack(fill="x", padx=12, pady=(10, 2))
            c = color or self.MUTED
            tk.Label(hdr, text=title.upper(), font=("Segoe UI", 8, "bold"),
                     bg=self.SURFACE, fg=c).pack(side="left")
            body = tk.Frame(outer, bg=self.SURFACE)
            body.pack(fill="x", padx=12, pady=(0, 10))
            return body

        # concept
        b = block("Core concept", self.ACCENT)
        tk.Label(b, text=r.get("concept",""), font=self.FONT, bg=self.SURFACE,
                 fg=self.TEXT, wraplength=700, justify="left").pack(anchor="w")

        # mechanism + trap
        b = block("Mechanism", self.BLUE)
        tk.Label(b, text=r.get("mechanism",""), font=self.FONT, bg=self.SURFACE,
                 fg=self.TEXT, wraplength=700, justify="left").pack(anchor="w")
        trap = r.get("trap","")
        if trap:
            trap_frame = tk.Frame(b, bg="#FFF4F4",
                                  highlightbackground="#F09595", highlightthickness=1)
            trap_frame.pack(fill="x", pady=(8,0))
            tk.Label(trap_frame, text="The trap:  " + trap,
                     font=self.FONT_SM, bg="#FFF4F4", fg="#791F1F",
                     wraplength=680, justify="left", padx=10, pady=8).pack(anchor="w")

        # buzzwords
        b = block("Buzzwords", self.AMBER)
        bw_inner = tk.Frame(b, bg=self.SURFACE)
        bw_inner.pack(anchor="w")
        for word in r.get("buzzwords", []):
            chip = tk.Label(bw_inner, text=word, font=self.FONT_SM,
                            bg="#FAEEDA", fg="#633806",
                            relief="flat", padx=8, pady=2)
            chip.pack(side="left", padx=(0,4), pady=2)

        # references
        b = block("References")
        ref_row = tk.Frame(b, bg=self.SURFACE)
        ref_row.pack(fill="x")

        fa_frame = tk.Frame(ref_row, bg="#EBF4FD",
                            highlightbackground="#85B7EB", highlightthickness=1)
        fa_frame.pack(side="left", fill="x", expand=True, padx=(0,6))
        tk.Label(fa_frame, text="FIRST AID", font=("Segoe UI", 8, "bold"),
                 bg="#EBF4FD", fg="#0C447C", padx=10, pady=(8,2)).pack(anchor="w")
        tk.Label(fa_frame, text=r.get("fa_section","—"), font=self.FONT_SM,
                 bg="#EBF4FD", fg=self.TEXT, wraplength=300,
                 justify="left", padx=10, pady=(0,4)).pack(anchor="w")
        if r.get("fa_excerpt"):
            tk.Label(fa_frame, text=r["fa_excerpt"], font=("Segoe UI", 9, "italic"),
                     bg="#EBF4FD", fg="#185FA5", wraplength=300,
                     justify="left", padx=10, pady=(0,8)).pack(anchor="w")

        me_frame = tk.Frame(ref_row, bg="#E8F7F1",
                            highlightbackground="#5DCAA5", highlightthickness=1)
        me_frame.pack(side="left", fill="x", expand=True)
        tk.Label(me_frame, text="MEHLMAN", font=("Segoe UI", 8, "bold"),
                 bg="#E8F7F1", fg="#085041", padx=10, pady=(8,2)).pack(anchor="w")
        tk.Label(me_frame, text=r.get("mehlman_section","—"), font=self.FONT_SM,
                 bg="#E8F7F1", fg=self.TEXT, wraplength=300,
                 justify="left", padx=10, pady=(0,4)).pack(anchor="w")
        if r.get("mehlman_excerpt"):
            tk.Label(me_frame, text=r["mehlman_excerpt"], font=("Segoe UI", 9, "italic"),
                     bg="#E8F7F1", fg="#0F6E56", wraplength=300,
                     justify="left", padx=10, pady=(0,8)).pack(anchor="w")

        # anki matches
        b = block("Anki matches in your deck")
        if not anki_cards:
            tk.Label(b, text="No matching cards found — good candidate for the new flashcard below.",
                     font=self.FONT_SM, bg=self.SURFACE, fg=self.MUTED).pack(anchor="w")
        else:
            for card in anki_cards:
                cf = tk.Frame(b, bg=self.BG,
                              highlightbackground=self.BORDER, highlightthickness=1)
                cf.pack(fill="x", pady=(0,4))
                tk.Label(cf, text=card["front"], font=("Segoe UI", 10, "bold"),
                         bg=self.BG, fg=self.TEXT, wraplength=680,
                         justify="left", padx=8, pady=(6,2)).pack(anchor="w")
                if card.get("back"):
                    tk.Label(cf, text=card["back"], font=self.FONT_SM,
                             bg=self.BG, fg=self.MUTED, wraplength=680,
                             justify="left", padx=8, pady=(0,6)).pack(anchor="w")

        # flashcard
        b = block("New flashcard", self.ACCENT)
        fc_frame = tk.Frame(b, bg=self.SURFACE,
                            highlightbackground=self.BORDER, highlightthickness=1)
        fc_frame.pack(fill="x")

        front_frame = tk.Frame(fc_frame, bg="#F1EFE8")
        front_frame.pack(fill="x")
        tk.Label(front_frame, text=r.get("fc_front",""), font=("Segoe UI", 11, "bold"),
                 bg="#F1EFE8", fg=self.TEXT, wraplength=680,
                 justify="left", padx=12, pady=10).pack(anchor="w")

        tk.Frame(fc_frame, bg=self.BORDER, height=1).pack(fill="x")

        back_frame = tk.Frame(fc_frame, bg=self.SURFACE)
        back_frame.pack(fill="x")
        tk.Label(back_frame, text=r.get("fc_back",""), font=self.FONT,
                 bg=self.SURFACE, fg=self.TEXT, wraplength=680,
                 justify="left", padx=12, pady=10).pack(anchor="w")

        tags_str = " · ".join(r.get("fc_tags",[]))
        footer = tk.Frame(fc_frame, bg=self.SURFACE)
        footer.pack(fill="x", padx=12, pady=(0,8))
        tk.Label(footer, text=tags_str, font=self.FONT_SM,
                 bg=self.SURFACE, fg=self.MUTED).pack(side="left")

        btn_row2 = tk.Frame(footer, bg=self.SURFACE)
        btn_row2.pack(side="right")

        def do_copy():
            txt = f"FRONT:\n{r.get('fc_front','')}\n\nBACK:\n{r.get('fc_back','')}"
            try:
                pyperclip.copy(txt)
                copy_btn.config(text="Copied!")
                self.after(1500, lambda: copy_btn.config(text="Copy card"))
            except:
                pass

        def do_add():
            try:
                deck = self.cfg.get("deck","AnKing")
                nid = anki_add_card(r.get("fc_front",""), r.get("fc_back",""),
                                    deck, r.get("fc_tags",[]))
                if nid:
                    add_btn.config(text="Added to Anki!")
                    self.after(2000, lambda: add_btn.config(text="Add to Anki"))
                else:
                    messagebox.showwarning("Anki", "Card may already exist or Anki is not connected.")
            except Exception as e:
                messagebox.showerror("Anki error", str(e))

        copy_btn = tk.Button(btn_row2, text="Copy card", font=self.FONT_SM,
                             bg=self.BG, fg=self.TEXT, relief="flat",
                             padx=10, pady=3, cursor="hand2",
                             highlightbackground=self.BORDER, highlightthickness=1,
                             command=do_copy)
        copy_btn.pack(side="left", padx=(0,6))

        add_btn = tk.Button(btn_row2, text="Add to Anki", font=self.FONT_SM,
                            bg="#1D9E75", fg="white", relief="flat",
                            padx=10, pady=3, cursor="hand2",
                            activebackground="#0F6E56", activeforeground="white",
                            command=do_add)
        add_btn.pack(side="left")

        # next question
        next_btn = tk.Button(f, text="Next question →", font=self.FONT,
                             bg=self.BG, fg=self.MUTED, relief="flat",
                             padx=12, pady=6, cursor="hand2",
                             highlightbackground=self.BORDER, highlightthickness=1,
                             command=self._next_question)
        next_btn.pack(fill="x", pady=(0, 16))

    def _next_question(self):
        self.q_input.delete("1.0", "end")
        self.q_input.focus()
        for w in self.results_frame.winfo_children():
            w.destroy()

    def _show_error(self, msg):
        self.status_var.set("Error — see details below.")
        self.analyze_btn.config(state="normal", text="Analyze")
        tk.Label(self.results_frame, text=f"Error: {msg}",
                 font=self.FONT_SM, bg=self.BG, fg=self.RED,
                 wraplength=700, justify="left").pack(anchor="w", padx=4)

    # ── Setup tab ─────────────────────────────────────────────────────────
    def _build_setup_tab(self):
        f = self.setup_tab
        canvas = tk.Canvas(f, bg=self.BG, highlightthickness=0)
        sb = ttk.Scrollbar(f, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        pad = {"padx": 20, "pady": (0,12)}

        ttk.Label(inner, text="Setup", font=self.FONT_H, background=self.BG).pack(anchor="w", padx=20, pady=(16,12))

        # API key
        self._section(inner, "1  Anthropic API key",
            "Required. Get yours at console.anthropic.com → API keys.")
        key_frame = tk.Frame(inner, bg=self.BG); key_frame.pack(fill="x", **pad)
        self.api_key_var = tk.StringVar()
        key_entry = ttk.Entry(key_frame, textvariable=self.api_key_var, show="•", width=50)
        key_entry.pack(side="left", padx=(0,8))
        tk.Button(key_frame, text="Show/Hide", font=self.FONT_SM, bg=self.BG,
                  fg=self.MUTED, relief="flat", cursor="hand2",
                  command=lambda: key_entry.config(show="" if key_entry.cget("show")=="•" else "•")
                  ).pack(side="left")

        # Anki
        self._section(inner, "2  AnkiConnect",
            "Install add-on code 2055492159 in Anki (Tools → Add-ons → Get Add-ons), then restart Anki.")
        anki_row = tk.Frame(inner, bg=self.BG); anki_row.pack(fill="x", **pad)
        ttk.Label(anki_row, text="Deck name:", background=self.BG).pack(side="left", padx=(0,8))
        self.deck_var = tk.StringVar(value="AnKing")
        ttk.Entry(anki_row, textvariable=self.deck_var, width=24).pack(side="left", padx=(0,12))
        self.anki_test_result = tk.StringVar(value="")
        tk.Button(anki_row, text="Test connection", font=self.FONT_SM,
                  bg=self.BG, fg=self.TEXT, relief="flat", cursor="hand2",
                  highlightbackground=self.BORDER, highlightthickness=1,
                  command=self._test_anki).pack(side="left", padx=(0,8))
        ttk.Label(anki_row, textvariable=self.anki_test_result,
                  style="Muted.TLabel", background=self.BG).pack(side="left")

        # PDFs
        self._section(inner, "3  PDF files  (optional but recommended)",
            "Load once — text is extracted and searched for every question.")

        fa_row = tk.Frame(inner, bg=self.BG); fa_row.pack(fill="x", **pad)
        ttk.Label(fa_row, text="First Aid:", background=self.BG, width=12).pack(side="left")
        self.fa_path_var = tk.StringVar(value="not loaded")
        ttk.Label(fa_row, textvariable=self.fa_path_var,
                  style="Muted.TLabel", background=self.BG, width=36).pack(side="left", padx=(0,8))
        tk.Button(fa_row, text="Browse…", font=self.FONT_SM,
                  bg=self.BG, fg=self.TEXT, relief="flat", cursor="hand2",
                  highlightbackground=self.BORDER, highlightthickness=1,
                  command=lambda: self._load_pdf("fa")).pack(side="left")

        me_row = tk.Frame(inner, bg=self.BG); me_row.pack(fill="x", **pad)
        ttk.Label(me_row, text="Mehlman:", background=self.BG, width=12).pack(side="left")
        self.me_path_var = tk.StringVar(value="not loaded")
        ttk.Label(me_row, textvariable=self.me_path_var,
                  style="Muted.TLabel", background=self.BG, width=36).pack(side="left", padx=(0,8))
        tk.Button(me_row, text="Browse…", font=self.FONT_SM,
                  bg=self.BG, fg=self.TEXT, relief="flat", cursor="hand2",
                  highlightbackground=self.BORDER, highlightthickness=1,
                  command=lambda: self._load_pdf("mehlman")).pack(side="left")

        # save
        tk.Frame(inner, bg=self.BORDER, height=1).pack(fill="x", padx=20, pady=(8,12))
        tk.Button(inner, text="Save settings", font=self.FONT,
                  bg="#2C2C2A", fg="white", relief="flat",
                  padx=20, pady=6, cursor="hand2",
                  activebackground="#444441", activeforeground="white",
                  command=self._save_settings).pack(anchor="w", padx=20, pady=(0,16))

    def _section(self, parent, title, subtitle):
        tk.Label(parent, text=title, font=("Segoe UI", 11, "bold"),
                 bg=self.BG, fg=self.TEXT).pack(anchor="w", padx=20, pady=(8,2))
        tk.Label(parent, text=subtitle, font=self.FONT_SM,
                 bg=self.BG, fg=self.MUTED, wraplength=640,
                 justify="left").pack(anchor="w", padx=20, pady=(0,6))

    def _test_anki(self):
        self.anki_test_result.set("Testing...")
        try:
            r = anki_request("version")
            if r.get("result"):
                self.anki_test_result.set(f"Connected (v{r['result']})")
                self.anki_dot_canvas.itemconfig(self.anki_dot, fill="#639922")
                self.anki_status_var.set("Anki: connected")
            else:
                raise Exception("no result")
        except:
            self.anki_test_result.set("Not reachable — is Anki open?")
            self.anki_dot_canvas.itemconfig(self.anki_dot, fill="#E24B4A")
            self.anki_status_var.set("Anki: not connected")

    def _load_pdf(self, which):
        path = filedialog.askopenfilename(filetypes=[("PDF files","*.pdf")])
        if not path:
            return
        label = os.path.basename(path)
        self.status_var.set(f"Loading {label}...")
        def load():
            text = extract_pdf_text(path)
            if which == "fa":
                self.fa_text = text
                self.fa_path_var.set(label)
                self.cfg["fa_path"] = path
            else:
                self.mehlman_text = text
                self.me_path_var.set(label)
                self.cfg["mehlman_path"] = path
            self.after(0, lambda: self.status_var.set(f"{label} loaded ({len(text):,} chars)"))
        threading.Thread(target=load, daemon=True).start()

    def _save_settings(self):
        self.cfg["api_key"] = self.api_key_var.get().strip()
        self.cfg["deck"] = self.deck_var.get().strip() or "AnKing"
        save_config(self.cfg)
        messagebox.showinfo("Saved", "Settings saved.")

    def _load_cfg_into_ui(self):
        self.api_key_var.set(self.cfg.get("api_key",""))
        self.deck_var.set(self.cfg.get("deck","AnKing"))
        fa_path = self.cfg.get("fa_path","")
        me_path = self.cfg.get("mehlman_path","")
        if fa_path and os.path.exists(fa_path):
            self.fa_path_var.set(os.path.basename(fa_path))
            threading.Thread(target=lambda: setattr(self, "fa_text", extract_pdf_text(fa_path)), daemon=True).start()
        if me_path and os.path.exists(me_path):
            self.me_path_var.set(os.path.basename(me_path))
            threading.Thread(target=lambda: setattr(self, "mehlman_text", extract_pdf_text(me_path)), daemon=True).start()


if __name__ == "__main__":
    app = App()
    app.mainloop()
