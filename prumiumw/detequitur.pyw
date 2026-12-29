import base64
import json
import os
import threading
import tkinter as tk
import urllib.error
import urllib.request
from io import BytesIO
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox
import tkinter.scrolledtext as scrolledtext
from tkinter import ttk

try:
    from PIL import Image, ImageGrab
    PIL_OK = True
except ImportError:
    PIL_OK = False

VERSOES_API = ["v1beta", "v1"]
MODELOS_PADRAO = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
]
ARQUIVO_CONFIG = os.path.join(os.path.expanduser("~"), "Desktop", ".gemini_config.json")

PROMPT_PADRAO = (
    "Leia esta imagem de uma lista ou tabela de músicas (por exemplo, do Spotify). "
    "Extraia cada faixa no formato exato: Artista - Música. "
    "Se o nome do artista ou da música estiver cortado/truncado (ex.: '初音ミ...' ou 'Hatsune ...'), "
    "complete com o nome mais provável se tiver segurança, sem inventar faixas que não existem na imagem. "
    "Ignore números de linha, cabeçalhos, ícones como 'E', álbuns e durações. "
    "Responda APENAS com uma faixa por linha, sem numeração e sem comentários."
)


def carregar_config():
    padrao = {
        "api_key": os.environ.get("GEMINI_API_KEY", "").strip(),
        "api_version": "v1beta",
        "model": "gemini-2.5-flash",
    }
    try:
        if os.path.isfile(ARQUIVO_CONFIG):
            with open(ARQUIVO_CONFIG, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    padrao.update({k: v for k, v in dados.items() if v is not None})
    except Exception:
        pass
    return padrao


def salvar_config(api_key, api_version, model):
    try:
        os.makedirs(os.path.dirname(ARQUIVO_CONFIG), exist_ok=True)
        with open(ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "api_key": api_key.strip(),
                    "api_version": api_version.strip() or "v1beta",
                    "model": model.strip() or "gemini-2.5-flash",
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception:
        pass


def imagem_para_png_base64(img):
    buf = BytesIO()
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def chamar_gemini_visao(api_key, api_version, modelo, img):
    b64 = imagem_para_png_base64(img)
    versao = (api_version or "v1beta").strip().strip("/")
    modelo_limpo = (modelo or "gemini-2.5-flash").strip()
    url = (
        f"https://generativelanguage.googleapis.com/{versao}/models/"
        f"{modelo_limpo}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": PROMPT_PADRAO},
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": b64,
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"temperature": 0.1},
    }
    dados = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=dados,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            corpo = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"[{versao}/{modelo_limpo}] HTTP {e.code}: {detalhe[:400]}") from e

    candidatos = corpo.get("candidates") or []
    if not candidatos:
        raise RuntimeError("Nenhuma resposta retornada pelo Gemini.")
    partes = (candidatos[0].get("content") or {}).get("parts") or []
    texto = "\n".join(p.get("text", "") for p in partes if p.get("text")).strip()
    if not texto:
        raise RuntimeError("O Gemini não retornou texto na imagem.")

    linhas = []
    vistas = set()
    for linha in texto.splitlines():
        limpa = linha.strip().lstrip("-•* ").strip()
        if limpa and limpa not in vistas:
            vistas.add(limpa)
            linhas.append(limpa)
    return "\n".join(linhas)


class AppGeminiImagem:
    def __init__(self, root):
        self.root = root
        self.root.title("Leitor de Imagem -> Gemini (Ctrl+C / Ctrl+V)")
        self.root.geometry("740x560")
        self.root.config(bg="#1e1e2e")

        cfg = carregar_config()
        self.imagem_atual = None

        self.var_key = tk.StringVar(value=cfg["api_key"])
        self.var_version = tk.StringVar(
            value=cfg["api_version"] if cfg["api_version"] in VERSOES_API else "v1beta"
        )
        self.var_model = tk.StringVar(value=cfg["model"])
        self.var_salvar = tk.BooleanVar(value=True)
        self.var_mostrar_key = tk.BooleanVar(value=False)

        # Menu superior
        menubar = tk.Menu(root)
        menu_api = tk.Menu(menubar, tearoff=0)
        menu_api.add_command(label="Configurar API e versão...", command=self.abrir_janela_api)
        menu_api.add_command(label="Salvar configuração agora", command=self.salvar_agora)
        menubar.add_cascade(label="API", menu=menu_api)
        root.config(menu=menubar)

        # Barra de API + Versão + Modelo
        frame_key = tk.Frame(root, bg="#1e1e2e")
        frame_key.pack(fill="x", padx=12, pady=(10, 4))

        tk.Label(frame_key, text="API Key:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).pack(side="left")
        self.entry_key = tk.Entry(frame_key, textvariable=self.var_key, show="*", font=("Arial", 9), width=26)
        self.entry_key.pack(side="left", fill="x", expand=True, padx=(4, 4))

        tk.Checkbutton(
            frame_key,
            text="Ver",
            variable=self.var_mostrar_key,
            command=self.alternar_visibilidade_key,
            bg="#1e1e2e",
            fg="#cdd6f4",
            selectcolor="#313244",
            activebackground="#1e1e2e",
        ).pack(side="left", padx=(0, 8))

        tk.Label(frame_key, text="Versão API:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).pack(side="left")
        self.combo_version = ttk.Combobox(
            frame_key,
            textvariable=self.var_version,
            values=VERSOES_API,
            state="readonly",
            width=8,
        )
        self.combo_version.pack(side="left", padx=(4, 8))

        tk.Label(frame_key, text="Modelo:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).pack(side="left")
        self.combo_model = ttk.Combobox(
            frame_key,
            textvariable=self.var_model,
            values=MODELOS_PADRAO,
            width=18,
        )
        self.combo_model.pack(side="left", padx=(4, 6))

        tk.Button(
            frame_key,
            text="Config...",
            command=self.abrir_janela_api,
            bg="#313244",
            fg="#cdd6f4",
            font=("Arial", 8),
            padx=6,
        ).pack(side="left")

        # Barra de ações
        topo = tk.Frame(root, bg="#1e1e2e")
        topo.pack(fill="x", padx=12, pady=6)

        tk.Button(
            topo,
            text="Colar Imagem (Ctrl+V)",
            command=self.colar_clipboard,
            bg="#89b4fa",
            fg="#11111b",
            font=("Arial", 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            topo,
            text="Abrir Imagem...",
            command=self.abrir_arquivo,
            bg="#313244",
            fg="#cdd6f4",
            font=("Arial", 9),
            padx=10,
            pady=4,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            topo,
            text="Ler e Identificar",
            command=self.executar_thread,
            bg="#a6e3a1",
            fg="#11111b",
            font=("Arial", 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            topo,
            text="Copiar (Ctrl+C)",
            command=self.copiar_resultado,
            bg="#f9e2af",
            fg="#11111b",
            font=("Arial", 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            topo,
            text="Salvar .txt",
            command=self.salvar_txt,
            bg="#313244",
            fg="#cdd6f4",
            font=("Arial", 9),
            padx=8,
            pady=4,
        ).pack(side="right")

        self.lbl_img = tk.Label(
            root,
            text="Nenhuma imagem. Use Win+Shift+S e aperte Ctrl+V aqui (ou abra um arquivo).",
            bg="#181825",
            fg="#a6adc8",
            font=("Arial", 9),
            pady=10,
        )
        self.lbl_img.pack(fill="x", padx=12, pady=(0, 8))

        self.txt = scrolledtext.ScrolledText(
            root,
            bg="#181825",
            fg="#cdd6f4",
            insertbackground="#cdd6f4",
            font=("Consolas", 10),
        )
        self.txt.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        self.root.bind("<Control-v>", self.atalho_colar)
        self.root.bind("<Control-V>", self.atalho_colar)

        self.lbl_status = tk.Label(
            root,
            text=f"API: {self.var_version.get()} | Modelo: {self.var_model.get()}",
            bg="#1e1e2e",
            fg="#a6adc8",
            font=("Arial", 8),
        )
        self.lbl_status.pack(pady=(0, 8))

    def alternar_visibilidade_key(self):
        self.entry_key.config(show="" if self.var_mostrar_key.get() else "*")

    def salvar_agora(self):
        salvar_config(self.var_key.get(), self.var_version.get(), self.var_model.get())
        self.lbl_status.config(
            text=f"Configuração salva ({self.var_version.get()} / {self.var_model.get()}).",
            fg="#a6e3a1",
        )

    def abrir_janela_api(self):
        win = tk.Toplevel(self.root)
        win.title("Configuração da API Gemini")
        win.geometry("460x220")
        win.config(bg="#1e1e2e")
        win.transient(self.root)
        win.grab_set()

        tk.Label(win, text="Gemini API Key:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=0, column=0, sticky="w", padx=12, pady=(16, 6))
        e_key = tk.Entry(win, textvariable=self.var_key, width=42, font=("Arial", 9))
        e_key.grid(row=0, column=1, padx=8, pady=(16, 6))

        tk.Label(win, text="Versão da API:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=1, column=0, sticky="w", padx=12, pady=6)
        c_ver = ttk.Combobox(win, textvariable=self.var_version, values=VERSOES_API, state="readonly", width=18)
        c_ver.grid(row=1, column=1, sticky="w", padx=8, pady=6)

        tk.Label(win, text="Modelo:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=2, column=0, sticky="w", padx=12, pady=6)
        c_mod = ttk.Combobox(win, textvariable=self.var_model, values=MODELOS_PADRAO, width=30)
        c_mod.grid(row=2, column=1, sticky="w", padx=8, pady=6)

        tk.Checkbutton(
            win,
            text="Salvar automaticamente em Desktop\\.gemini_config.json",
            variable=self.var_salvar,
            bg="#1e1e2e",
            fg="#cdd6f4",
            selectcolor="#313244",
            activebackground="#1e1e2e",
        ).grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=(8, 12))

        def confirmar():
            if self.var_salvar.get():
                salvar_config(self.var_key.get(), self.var_version.get(), self.var_model.get())
            self.lbl_status.config(
                text=f"API: {self.var_version.get()} | Modelo: {self.var_model.get()}",
                fg="#a6e3a1",
            )
            win.destroy()

        tk.Button(win, text="Aplicar", command=confirmar, bg="#a6e3a1", fg="#11111b", font=("Arial", 9, "bold"), padx=14, pady=4).grid(row=4, column=1, sticky="e", padx=12)

    def atalho_colar(self, event):
        if event.widget in (self.txt, self.entry_key, self.combo_model):
            return
        self.colar_clipboard()
        return "break"

    def colar_clipboard(self):
        if not PIL_OK:
            messagebox.showerror("Dependência", "Instale Pillow: pip install pillow")
            return
        try:
            dados = ImageGrab.grabclipboard()
        except Exception as e:
            messagebox.showerror("Clipboard", f"Falha ao ler área de transferência:\n{e}")
            return

        if isinstance(dados, Image.Image):
            self.definir_imagem(dados, "Área de transferência")
        elif isinstance(dados, list) and dados and os.path.isfile(dados[0]):
            self.carregar_caminho(dados[0])
        else:
            messagebox.showinfo("Clipboard", "Nenhuma imagem encontrada no Ctrl+V.")

    def abrir_arquivo(self):
        if not PIL_OK:
            messagebox.showerror("Dependência", "Instale Pillow: pip install pillow")
            return
        caminho = filedialog.askopenfilename(
            title="Selecionar imagem",
            filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Todos", "*.*")],
        )
        if caminho:
            self.carregar_caminho(caminho)

    def carregar_caminho(self, caminho):
        try:
            img = Image.open(caminho)
            self.definir_imagem(img.copy(), os.path.basename(caminho))
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao abrir imagem:\n{e}")

    def definir_imagem(self, img, origem):
        self.imagem_atual = img
        w, h = img.size
        self.lbl_img.config(text=f"Imagem: {origem} ({w}x{h}px)", fg="#a6e3a1")
        if self.var_key.get().strip():
            self.executar_thread()

    def executar_thread(self):
        api_key = self.var_key.get().strip()
        if not api_key:
            messagebox.showwarning("API Key", "Cole sua Gemini API Key no topo ou em API -> Configurar.")
            return
        if self.imagem_atual is None:
            messagebox.showwarning("Imagem", "Cole ou abra uma imagem primeiro.")
            return

        api_version = self.var_version.get().strip() or "v1beta"
        modelo = self.var_model.get().strip() or "gemini-2.5-flash"

        if self.var_salvar.get():
            salvar_config(api_key, api_version, modelo)

        img = self.imagem_atual.copy()
        self.lbl_status.config(text=f"Enviando para {api_version}/{modelo}...", fg="#f9e2af")

        def tarefa():
            try:
                resultado = chamar_gemini_visao(api_key, api_version, modelo, img)

                def aplicar():
                    self.txt.delete("1.0", tk.END)
                    self.txt.insert("1.0", resultado)
                    self.copiar_resultado(silencioso=True)
                    qtd = len([l for l in resultado.splitlines() if l.strip()])
                    self.lbl_status.config(
                        text=f"{qtd} faixa(s) ({api_version}/{modelo}) copiada(s).",
                        fg="#a6e3a1",
                    )

                self.root.after(0, aplicar)
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: self.lbl_status.config(text="Erro na API do Gemini.", fg="#f38ba8"))
                self.root.after(0, lambda: messagebox.showerror("Erro Gemini", msg))

        threading.Thread(target=tarefa, daemon=True).start()

    def copiar_resultado(self, silencioso=False):
        texto = self.txt.get("1.0", tk.END).strip()
        if not texto:
            if not silencioso:
                messagebox.showinfo("Vazio", "Não há texto para copiar.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(texto)
        self.root.update()
        if not silencioso:
            self.lbl_status.config(text="Copiado para a área de transferência (Ctrl+C).", fg="#a6e3a1")

    def salvar_txt(self):
        texto = self.txt.get("1.0", tk.END).strip()
        if not texto:
            messagebox.showinfo("Vazio", "Não há lista para salvar.")
            return
        caminho = filedialog.asksaveasfilename(
            title="Salvar lista de músicas",
            defaultextension=".txt",
            initialfile="lista_spotify.txt",
            filetypes=[("Texto", "*.txt")],
        )
        if caminho:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(texto + "\n")
            self.lbl_status.config(text=f"Salvo em {os.path.basename(caminho)}.", fg="#a6e3a1")


if __name__ == "__main__":
    root = tk.Tk()
    AppGeminiImagem(root)
    root.mainloop()