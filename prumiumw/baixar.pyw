import base64
import csv
import html as html_lib
import json
import os
import re
import shutil
import threading
import traceback
import urllib.parse
import urllib.request
from io import BytesIO
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
import yt_dlp

try:
    from PIL import Image, ImageTk
    PIL_DISPONIVEL = True
except ImportError:
    PIL_DISPONIVEL = False

PLACEHOLDER_URL = "Cole o link do YouTube aqui"

QUALIDADES_VIDEO = {
    "Melhor disponível": [
        "bv*+ba/b",
        "bestvideo*+bestaudio/best",
        "best",
    ],
    "1080p (Full HD)": [
        "bv*[height<=1080]+ba/b[height<=1080]",
        "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "bv*+ba/b",
    ],
    "720p (HD)": [
        "bv*[height<=720]+ba/b[height<=720]",
        "bestvideo[height<=720]+bestaudio/best[height<=720]",
        "bv*+ba/b",
    ],
    "480p": [
        "bv*[height<=480]+ba/b[height<=480]",
        "bestvideo[height<=480]+bestaudio/best[height<=480]",
        "bv*+ba/b",
    ],
    "360p": [
        "bv*[height<=360]+ba/b[height<=360]",
        "bestvideo[height<=360]+bestaudio/best[height<=360]",
        "bv*+ba/b",
    ],
}

CLIENTES_YOUTUBE = [
    None,
    ["web"],
    ["android", "web"],
    ["tv_embedded", "web"],
    ["ios", "web"],
]

PASTA_APP = os.path.dirname(os.path.abspath(__file__))
PASTA_VIDEOS = os.path.join(PASTA_APP, "VideosYouTube")
PASTA_MUSICAS = os.path.join(PASTA_APP, "MusicasYouTube")
PASTA_PLAYLISTS = os.path.join(PASTA_MUSICAS, "Playlists")
ARQUIVO_HISTORICO = os.path.join(PASTA_APP, "historico_downloads.json")
ARQUIVO_PLAYLISTS = os.path.join(PASTA_APP, "playlists_personalizadas.json")

PASTA_PADRAO_MUSICAS = "(Padrão - MusicasYouTube)"

MANUAL_CONTEUDO = """MANUAL DE USO - BAIXADOR YOUTUBE + SPOTIFY + LEITOR GEMINI
============================================================

1. ARQUIVOS DO PACOTE
- baixar.pyw         : Baixador de YouTube (vídeo/áudio) + fila Spotify -> YouTube + playlists em subpastas.
- detequitur.pyw     : Leitor de imagem via API Gemini (Ctrl+V / abrir imagem) sem motor OCR local.
- MANUAL_DE_USO.txt  : Este manual.

2. DEPENDÊNCIAS
Python:
  pip install yt-dlp pillow

Ferramenta externa recomendada (para converter áudio em MP3 e mesclar vídeo+áudio):
  FFmpeg instalado e no PATH do Windows (no rodapé do app deve aparecer "FFmpeg: OK").

3. COMO USAR - LEITOR DE IMAGEM (detequitur.pyw)
1) Obtenha uma API Key no Google AI Studio.
2) Abra o app, cole a chave, escolha a versão da API (v1beta ou v1) e o modelo (ex.: gemini-3.5-flash-lite).
3) Use Win+Shift+S para capturar a tela e aperte Ctrl+V na janela.
4) Clique em "Ler e Identificar" -> o resultado sai em "Artista - Música" e já vai para o Ctrl+C.

4. COMO USAR - BAIXADOR (baixar.pyw)
Aba YouTube:
- Cole o link, escolha Vídeo + Áudio / Vídeo / Áudio e a qualidade.
- No modo Áudio, escolha uma playlist em "Playlists\\..." ou clique em "+ Nova Playlist".

Aba Spotify -> YouTube:
- Importe por Link público, "Colar Ctrl+C", ".txt/.csv" ou Spotify API.
- Escolha/crie a playlist em "Playlists\\...".
- Clique em "Identificar no YouTube" e depois em "Baixar Fila".

5. ONDE FICAM AS PASTAS
Tudo fica dentro desta pasta:
- VideosYouTube\\
- MusicasYouTube\\
- MusicasYouTube\\Playlists\\<NomeDaPlaylist>\\
- historico_downloads.json
- playlists_personalizadas.json
"""

thumb_img = None
ultimo_url_carregado = ""
fila_faixas = []  # lista de dicts: {"query": str, "duracao_ms": int|None, "url": str|None, "titulo": str|None, "status": str}


def preparar_pacote_local():
    os.makedirs(PASTA_VIDEOS, exist_ok=True)
    os.makedirs(PASTA_MUSICAS, exist_ok=True)
    os.makedirs(PASTA_PLAYLISTS, exist_ok=True)
    caminho_manual = os.path.join(PASTA_APP, "MANUAL_DE_USO.txt")
    if not os.path.isfile(caminho_manual):
        try:
            with open(caminho_manual, "w", encoding="utf-8") as f:
                f.write(MANUAL_CONTEUDO.strip() + "\n")
        except Exception:
            pass


def sanitizar_nome_pasta(nome):
    limpo = re.sub(r'[\\/:*?"<>|]+', "_", (nome or "").strip())
    return limpo.strip(" .")


def caminho_playlist_personalizada(nome_playlist):
    nome = sanitizar_nome_pasta(nome_playlist)
    return os.path.join(PASTA_PLAYLISTS, nome) if nome else PASTA_PLAYLISTS


def carregar_playlists_personalizadas():
    playlists = set()
    if os.path.isfile(ARQUIVO_PLAYLISTS):
        try:
            with open(ARQUIVO_PLAYLISTS, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, list):
                    for item in dados:
                        nome = sanitizar_nome_pasta(str(item))
                        if nome:
                            playlists.add(nome)
        except Exception:
            pass

    if os.path.isdir(PASTA_PLAYLISTS):
        try:
            for entrada in os.listdir(PASTA_PLAYLISTS):
                caminho = os.path.join(PASTA_PLAYLISTS, entrada)
                if os.path.isdir(caminho):
                    playlists.add(entrada)
        except Exception:
            pass

    if not playlists:
        playlists.add("SpotifyImport")
    return sorted(playlists, key=str.lower)


def salvar_playlists_personalizadas(lista):
    try:
        os.makedirs(os.path.dirname(ARQUIVO_PLAYLISTS), exist_ok=True)
        with open(ARQUIVO_PLAYLISTS, "w", encoding="utf-8") as f:
            json.dump(sorted(set(lista), key=str.lower), f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def atualizar_combos_playlists(selecionada=None):
    lista = carregar_playlists_personalizadas()
    opcoes_yt = [PASTA_PADRAO_MUSICAS] + lista

    atual_yt = combo_playlist_yt_audio.get() if selecionada is None else selecionada
    combo_playlist_yt_audio["values"] = opcoes_yt
    if atual_yt in opcoes_yt:
        combo_playlist_yt_audio.set(atual_yt)
    else:
        combo_playlist_yt_audio.set(PASTA_PADRAO_MUSICAS)

    atual_sp = entry_sp_nome.get().strip() if selecionada is None else selecionada
    combo_playlist_sp["values"] = lista
    if atual_sp in lista:
        entry_sp_nome.set(atual_sp)
    elif lista:
        entry_sp_nome.set(lista[0])


def criar_playlist_personalizada(origem="spotify"):
    nome_raw = simpledialog.askstring(
        "Nova Playlist (Subpasta)",
        "Digite o nome da playlist (será criada em MusicasYouTube\\Playlists\\):",
        parent=root,
    )
    if not nome_raw:
        return

    nome = sanitizar_nome_pasta(nome_raw)
    if not nome:
        messagebox.showwarning("Nome inválido", "Use um nome válido para a pasta.")
        return

    caminho_pasta = caminho_playlist_personalizada(nome)
    os.makedirs(caminho_pasta, exist_ok=True)

    lista = carregar_playlists_personalizadas()
    if nome not in lista:
        lista.append(nome)
    salvar_playlists_personalizadas(lista)

    atualizar_combos_playlists(selecionada=nome)
    if origem == "youtube":
        combo_playlist_yt_audio.set(nome)
    else:
        entry_sp_nome.set(nome)

    lbl_status.config(text=f"Playlist criada em Playlists\\{nome}", fg="#a6e3a1")


def obter_url():
    url = entry_url.get().strip()
    if not url or url == PLACEHOLDER_URL:
        return ""
    return url


def formatar_duracao(segundos):
    if not segundos:
        return ""
    minutos, seg = divmod(int(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas}:{minutos:02d}:{seg:02d}" if horas else f"{minutos:02d}:{seg:02d}"


def ffmpeg_disponivel():
    return shutil.which("ffmpeg") is not None


def descrever_erro(exc):
    texto = str(exc).strip()
    return texto if texto else repr(exc)


def registar_erro(pasta_destino, cabecalho=""):
    try:
        os.makedirs(pasta_destino, exist_ok=True)
        caminho_log = os.path.join(pasta_destino, "erro_ytdlp.log")
        with open(caminho_log, "a", encoding="utf-8") as f:
            if cabecalho:
                f.write(cabecalho + "\n")
            f.write(traceback.format_exc() + "\n" + "-" * 50 + "\n")
        return caminho_log
    except Exception:
        return ""


def carregar_historico():
    if not os.path.exists(ARQUIVO_HISTORICO):
        return {"baixados": []}
    try:
        with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
            dados = json.load(f)
            if isinstance(dados, dict) and isinstance(dados.get("baixados"), list):
                return dados
    except Exception:
        pass
    return {"baixados": []}


def guardar_historico(chave):
    dados = carregar_historico()
    if chave not in dados["baixados"]:
        dados["baixados"].append(chave)
        os.makedirs(os.path.dirname(ARQUIVO_HISTORICO), exist_ok=True)
        with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)


def resolver_pasta_destino_final(pasta_destino, playlist_mode=False, subpasta_playlist=""):
    subpasta_limpa = sanitizar_nome_pasta(subpasta_playlist)
    if subpasta_limpa:
        return os.path.join(PASTA_PLAYLISTS, subpasta_limpa)
    if playlist_mode:
        return os.path.join(PASTA_PLAYLISTS, "%(playlist_title)s")
    return pasta_destino


def montar_opcoes_base(pasta_destino, caminho_cookies="", playlist_mode=False, subpasta_playlist=""):
    pasta_base = resolver_pasta_destino_final(pasta_destino, playlist_mode, subpasta_playlist)
    destino_tmpl = os.path.join(pasta_base, "%(title)s.%(ext)s")

    opcoes = {
        "noplaylist": not playlist_mode,
        "outtmpl": destino_tmpl,
        "retries": 3,
        "fragment_retries": 3,
    }
    if caminho_cookies and os.path.isfile(caminho_cookies):
        opcoes["cookiefile"] = caminho_cookies
    return opcoes


def escolher_cookies():
    caminho = filedialog.askopenfilename(
        title="Selecionar cookies.txt (formato Netscape)",
        filetypes=[("Ficheiros de texto", "*.txt"), ("Todos os ficheiros", "*.*")],
    )
    if caminho:
        var_cookies.set(caminho)


def carregar_clipe(silencioso=False):
    global ultimo_url_carregado
    url = obter_url()
    if not url:
        if not silencioso:
            messagebox.showerror("Erro", "Cole um link válido do YouTube.")
        return

    if silencioso and url == ultimo_url_carregado:
        return

    ultimo_url_carregado = url
    lbl_status.config(text="A carregar clipe...", fg="#f9e2af")

    def tarefa():
        global thumb_img
        try:
            opcoes = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
            }
            caminho_cookies = var_cookies.get().strip()
            if caminho_cookies and os.path.isfile(caminho_cookies):
                opcoes["cookiefile"] = caminho_cookies

            with yt_dlp.YoutubeDL(opcoes) as ydl:
                info = ydl.extract_info(url, download=False)

            titulo = info.get("title", "Sem título")
            canal = info.get("uploader", "")
            duracao = formatar_duracao(info.get("duration"))
            meta = " • ".join(p for p in (canal, duracao) if p)

            nova_thumb = None
            thumb_url = info.get("thumbnail")
            if PIL_DISPONIVEL and thumb_url:
                req = urllib.request.Request(thumb_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    img = Image.open(BytesIO(resp.read()))
                img.thumbnail((160, 90))
                nova_thumb = ImageTk.PhotoImage(img)

            def aplicar():
                global thumb_img
                thumb_img = nova_thumb
                if thumb_img:
                    lbl_thumb.config(image=thumb_img, text="")
                else:
                    lbl_thumb.config(image="", text="Sem capa")
                lbl_titulo.config(text=titulo)
                lbl_meta.config(text=meta)
                lbl_status.config(text="Clipe pronto.", fg="#a6e3a1")

            root.after(0, aplicar)
        except Exception as e:
            if not silencioso:
                msg = descrever_erro(e)
                root.after(0, lambda: lbl_status.config(text="Erro ao carregar clipe.", fg="#f38ba8"))
                root.after(0, lambda: messagebox.showerror("Erro", f"Não foi possível carregar o clipe:\n{msg}"))
            else:
                root.after(0, lambda: lbl_status.config(text="", fg="#a6e3a1"))

    threading.Thread(target=tarefa, daemon=True).start()


def alternar_modo(*_):
    tipo = var_tipo.get()
    if tipo in ("Vídeo + Áudio", "Vídeo"):
        combo_qualidade.config(state="readonly")
        combo_playlist_yt_audio.config(state="disabled")
        btn_nova_playlist_yt.config(state="disabled")
        btn_baixar.config(text=f"Baixar {tipo}")
    else:
        combo_qualidade.config(state="disabled")
        combo_playlist_yt_audio.config(state="readonly")
        btn_nova_playlist_yt.config(state="normal")
        btn_baixar.config(text="Baixar Áudio")


def baixar_url_unica(url, tipo, qualidade, pasta_destino, caminho_cookies="", playlist_mode=False, subpasta_playlist=""):
    tem_ffmpeg = ffmpeg_disponivel()
    subpasta_limpa = sanitizar_nome_pasta(subpasta_playlist)
    pasta_final = os.path.join(PASTA_PLAYLISTS, subpasta_limpa) if subpasta_limpa else pasta_destino
    os.makedirs(pasta_final, exist_ok=True)
    ultimo_erro = None

    if tipo == "Áudio":
        opcoes = montar_opcoes_base(pasta_destino, caminho_cookies, playlist_mode, subpasta_limpa)
        opcoes["format"] = "ba/b"
        if tem_ffmpeg:
            opcoes["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        with yt_dlp.YoutubeDL(opcoes) as ydl:
            ydl.download([url])
        return

    formatos = (
        QUALIDADES_VIDEO.get(qualidade, ["bv*+ba/b"])
        if tem_ffmpeg
        else ["b[ext=mp4]/b"]
    )

    for clientes in CLIENTES_YOUTUBE:
        for fmt in formatos:
            opcoes = montar_opcoes_base(pasta_destino, caminho_cookies, playlist_mode, subpasta_limpa)
            opcoes["format"] = fmt
            if tem_ffmpeg and "+" in fmt:
                opcoes["merge_output_format"] = "mp4"
                if tipo == "Vídeo + Áudio":
                    opcoes["postprocessor_args"] = {
                        "ffmpeg": ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
                    }
            if clientes is not None:
                opcoes["extractor_args"] = {"youtube": {"player_client": clientes}}
            try:
                with yt_dlp.YoutubeDL(opcoes) as ydl:
                    ydl.download([url])
                return
            except Exception as e:
                ultimo_erro = e
                registar_erro(
                    pasta_destino,
                    f"Tentativa falhou | tipo={tipo} | clientes={clientes} | formato={fmt} | erro={descrever_erro(e)}",
                )

    raise ultimo_erro or RuntimeError("Falha ao transferir o vídeo.")


def iniciar_download():
    url = obter_url()
    if not url:
        messagebox.showerror("Erro", "Cole um link válido do YouTube.")
        return

    tipo = var_tipo.get()
    qualidade = combo_qualidade.get()
    caminho_cookies = var_cookies.get().strip()
    playlist_yt = var_playlist_yt.get()
    pasta_destino = PASTA_MUSICAS if tipo == "Áudio" else PASTA_VIDEOS

    subpasta_audio = ""
    if tipo == "Áudio":
        escolha = combo_playlist_yt_audio.get().strip()
        if escolha and escolha != PASTA_PADRAO_MUSICAS:
            subpasta_audio = sanitizar_nome_pasta(escolha)

    pasta_exibicao = (
        os.path.join(PASTA_PLAYLISTS, subpasta_audio)
        if subpasta_audio
        else pasta_destino
    )

    btn_baixar.config(state=tk.DISABLED, text="A baixar...")
    lbl_status.config(text=f"A baixar {tipo.lower()}...", fg="#f9e2af")

    def tarefa():
        try:
            chave = f"{tipo}:{url}"
            if not playlist_yt and var_ignorar_dup.get() and chave in carregar_historico()["baixados"]:
                root.after(0, lambda: lbl_status.config(text="Já consta no histórico.", fg="#a6e3a1"))
                root.after(0, lambda: messagebox.showinfo("Histórico", "Este item já foi transferido anteriormente."))
                return

            baixar_url_unica(
                url=url,
                tipo=tipo,
                qualidade=qualidade,
                pasta_destino=pasta_destino,
                caminho_cookies=caminho_cookies,
                playlist_mode=playlist_yt,
                subpasta_playlist=subpasta_audio,
            )
            guardar_historico(chave)
            root.after(0, lambda: lbl_status.config(text="Sucesso!", fg="#a6e3a1"))
            root.after(0, lambda: messagebox.showinfo("Pronto", f"Guardado em:\n{pasta_exibicao}"))
        except Exception as e:
            msg = descrever_erro(e)
            log = registar_erro(pasta_destino, f"ERRO FINAL: {msg}")
            root.after(0, lambda: lbl_status.config(text="Erro no download.", fg="#f38ba8"))
            root.after(0, lambda: messagebox.showerror("Erro", f"{msg}\n\nLog: {log}"))
        finally:
            root.after(0, alternar_modo)
            root.after(0, lambda: btn_baixar.config(state=tk.NORMAL))

    threading.Thread(target=tarefa, daemon=True).start()


# ---------------- Spotify -> YouTube (lista + correspondência + fila) ----------------

def extrair_playlist_id_spotify(url_ou_id):
    texto = url_ou_id.strip()
    m = re.search(r"playlist/([A-Za-z0-9]+)", texto)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{15,}", texto):
        return texto
    return ""


def obter_token_spotify(client_id, client_secret):
    cred = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
    dados = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")
    req = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=dados,
        headers={
            "Authorization": f"Basic {cred}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))["access_token"]


def buscar_faixas_spotify(playlist_id, token):
    faixas = []
    url = f"https://api.spotify.com/v1/playlists/{playlist_id}/tracks?limit=100"
    while url:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        for item in payload.get("items", []):
            track = item.get("track") or {}
            nome = track.get("name")
            artistas = ", ".join(a.get("name", "") for a in track.get("artists", []) if a.get("name"))
            if nome and artistas:
                faixas.append({
                    "query": f"{artistas} - {nome}",
                    "duracao_ms": track.get("duration_ms"),
                    "url": None,
                    "titulo": None,
                    "status": "Pendente",
                })
        url = payload.get("next")
    return faixas


def extrair_faixas_pagina_spotify(url_ou_id):
    pid = extrair_playlist_id_spotify(url_ou_id)
    if not pid:
        raise ValueError("Link ou ID de playlist inválido.")

    urls = [
        f"https://open.spotify.com/embed/playlist/{pid}",
        f"https://open.spotify.com/playlist/{pid}",
    ]
    conteudo = ""
    for u in urls:
        req = urllib.request.Request(
            u,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "pt-PT,pt;q=0.9,en;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                conteudo = resp.read().decode("utf-8", errors="ignore")
            if conteudo:
                break
        except Exception:
            continue

    faixas = []
    vistos = set()

    def adicionar(linha, duracao_ms=None):
        linha = re.sub(r"\s+", " ", html_lib.unescape(linha)).strip()
        if len(linha) >= 2 and linha not in vistos:
            vistos.add(linha)
            faixas.append({
                "query": linha,
                "duracao_ms": duracao_ms,
                "url": None,
                "titulo": None,
                "status": "Pendente",
            })

    for m in re.finditer(r'"name"\s*:\s*"([^"]{2,140})".{0,350}?"artists"\s*:\s*\[([^\]]{2,400})\]', conteudo):
        nome = m.group(1).encode("utf-8").decode("unicode_escape", errors="ignore").strip()
        artistas = re.findall(r'"name"\s*:\s*"([^"]{1,100})"', m.group(2))
        if nome and artistas and nome.lower() not in {"spotify", "playlist"}:
            adicionar(f"{', '.join(artistas)} - {nome}")

    if not faixas:
        for t in re.findall(r'data-testid="internal-track-link"[^>]*>([^<]+)<', conteudo):
            adicionar(t)

    if not faixas:
        for url_meta in re.findall(r'<meta[^>]+property="music:song"[^>]+content="([^"]+)"', conteudo):
            slug = url_meta.rstrip("/").split("/")[-1]
            if slug:
                adicionar(slug.replace("-", " "))

    return faixas


def limpar_texto_copiado_spotify(texto_bruto):
    ruido = {
        "título", "titulo", "álbum", "album", "adicionada em", "data de adição",
        "playlists", "bibliotecas", "pesquisar", "curtir", "seguir", "compartilhar",
        "prévia", "previa", "ao vivo", "explicit", "e", "spotify",
    }
    linhas_limpas = []
    vistas = set()

    for linha in texto_bruto.splitlines():
        s = re.sub(r"\s+", " ", linha).strip()
        if not s:
            continue
        low = s.lower()
        if low in ruido:
            continue
        if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", s):
            continue
        if re.fullmatch(r"\d+", s):
            continue
        if re.fullmatch(r"(há\s+)?\d+\s+(dia|dias|semana|semanas|mês|meses|ano|anos)", low):
            continue
        if "\t" in linha:
            partes = [p.strip() for p in linha.split("\t") if p.strip()]
            if len(partes) >= 2:
                s = f"{partes[1]} - {partes[0]}"
        if s not in vistas:
            vistas.add(s)
            linhas_limpas.append(s)

    return linhas_limpas


def atualizar_caixa_fila():
    txt_fila.delete("1.0", tk.END)
    for i, item in enumerate(fila_faixas, 1):
        extra = f" -> {item['titulo']}" if item.get("titulo") else ""
        txt_fila.insert(tk.END, f"{i:02d}. [{item['status']}] {item['query']}{extra}\n")


def carregar_lista_na_fila(linhas, guardar_txt=True):
    global fila_faixas
    fila_faixas = [
        {"query": l, "duracao_ms": None, "url": None, "titulo": None, "status": "Pendente"}
        for l in linhas
    ]
    atualizar_caixa_fila()
    if guardar_txt and fila_faixas:
        os.makedirs(PASTA_MUSICAS, exist_ok=True)
        caminho_txt = os.path.join(PASTA_MUSICAS, "playlist_spotify.txt")
        with open(caminho_txt, "w", encoding="utf-8") as f:
            for item in fila_faixas:
                f.write(item["query"] + "\n")


def abrir_janela_colar_spotify():
    janela = tk.Toplevel(root)
    janela.title("Colar Ctrl+C do Spotify")
    janela.geometry("540x360")
    janela.config(bg="#1e1e2e")

    tk.Label(
        janela,
        text="Cole aqui o texto copiado do Spotify (Ctrl+A / Ctrl+C) ou uma música por linha:",
        bg="#1e1e2e",
        fg="#cdd6f4",
        font=("Arial", 9),
    ).pack(anchor="w", padx=12, pady=(10, 4))

    caixa = scrolledtext.ScrolledText(janela, height=14, bg="#181825", fg="#cdd6f4", font=("Consolas", 9))
    caixa.pack(fill="both", expand=True, padx=12, pady=6)

    def aplicar():
        linhas = limpar_texto_copiado_spotify(caixa.get("1.0", tk.END))
        if not linhas:
            messagebox.showwarning("Vazio", "Nenhuma música válida encontrada no texto colado.")
            return
        carregar_lista_na_fila(linhas, guardar_txt=True)
        lbl_status.config(text=f"{len(linhas)} faixa(s) limpa(s) e carregada(s).", fg="#a6e3a1")
        janela.destroy()

    tk.Button(janela, text="Limpar e Enviar para Fila", command=aplicar, bg="#a6e3a1", fg="#11111b", font=("Arial", 9, "bold"), padx=12, pady=5).pack(pady=(0, 10))


def importar_spotify_publico():
    pid = extrair_playlist_id_spotify(entry_sp_url.get())
    if not pid:
        messagebox.showerror("Spotify", "Cole o link da playlist do Spotify.")
        return

    lbl_status.config(text="A ler link público do Spotify...", fg="#f9e2af")

    def tarefa():
        global fila_faixas
        try:
            faixas = extrair_faixas_pagina_spotify(pid)
            if not faixas:
                raise RuntimeError(
                    "O Spotify não expôs as faixas no link público.\n"
                    "Use o botão 'Colar Ctrl+C' (copiando do app desktop) ou 'Importar .txt / .csv'."
                )
            fila_faixas = faixas
            os.makedirs(PASTA_MUSICAS, exist_ok=True)
            caminho_txt = os.path.join(PASTA_MUSICAS, "playlist_spotify.txt")
            with open(caminho_txt, "w", encoding="utf-8") as f:
                for item in faixas:
                    f.write(item["query"] + "\n")
            root.after(0, atualizar_caixa_fila)
            root.after(0, lambda: lbl_status.config(text=f"{len(faixas)} faixa(s) lida(s) sem API.", fg="#a6e3a1"))
            root.after(0, lambda: messagebox.showinfo("Spotify", f"{len(faixas)} faixa(s) guardada(s) em:\n{caminho_txt}"))
        except Exception as e:
            msg = descrever_erro(e)
            root.after(0, lambda: lbl_status.config(text="Link público bloqueado.", fg="#f38ba8"))
            root.after(0, lambda: messagebox.showwarning("Aviso", msg))

    threading.Thread(target=tarefa, daemon=True).start()


def importar_txt_csv():
    caminho = filedialog.askopenfilename(
        title="Importar lista de músicas (.txt ou .csv)",
        filetypes=[("Texto / CSV", "*.txt *.csv"), ("Todos", "*.*")],
    )
    if not caminho:
        return
    novas = []
    if caminho.lower().endswith(".csv"):
        with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
            leitor = csv.reader(f)
            for linha in leitor:
                if not linha:
                    continue
                texto = " - ".join(p.strip() for p in linha if p.strip())
                if texto:
                    novas.append(texto)
    else:
        with open(caminho, "r", encoding="utf-8", errors="ignore") as f:
            for linha in f:
                texto = linha.strip()
                if texto and not texto.startswith("#"):
                    novas.append(texto)
    carregar_lista_na_fila(novas, guardar_txt=False)
    lbl_status.config(text=f"{len(fila_faixas)} faixa(s) importada(s).", fg="#a6e3a1")


def importar_spotify_api():
    cid = entry_sp_id.get().strip()
    csec = entry_sp_secret.get().strip()
    pid = extrair_playlist_id_spotify(entry_sp_url.get())
    if not cid or not csec or not pid:
        messagebox.showerror("Spotify API", "Preencha Client ID, Client Secret e o link/ID da playlist do Spotify.")
        return

    lbl_status.config(text="A ler playlist no Spotify...", fg="#f9e2af")

    def tarefa():
        global fila_faixas
        try:
            token = obter_token_spotify(cid, csec)
            faixas = buscar_faixas_spotify(pid, token)
            os.makedirs(PASTA_MUSICAS, exist_ok=True)
            caminho_txt = os.path.join(PASTA_MUSICAS, "playlist_spotify.txt")
            with open(caminho_txt, "w", encoding="utf-8") as f:
                for item in faixas:
                    f.write(item["query"] + "\n")
            fila_faixas = faixas
            root.after(0, atualizar_caixa_fila)
            root.after(0, lambda: lbl_status.config(text=f"{len(faixas)} faixa(s) importada(s).", fg="#a6e3a1"))
            root.after(0, lambda: messagebox.showinfo("Spotify", f"Lista guardada em:\n{caminho_txt}"))
        except Exception as e:
            msg = descrever_erro(e)
            root.after(0, lambda: lbl_status.config(text="Erro no Spotify.", fg="#f38ba8"))
            root.after(0, lambda: messagebox.showerror("Erro Spotify", msg))

    threading.Thread(target=tarefa, daemon=True).start()


def resolver_no_youtube():
    if not fila_faixas:
        messagebox.showwarning("Fila vazia", "Importe uma lista do Spotify, cole o texto ou carregue .txt/.csv primeiro.")
        return

    lbl_status.config(text="A identificar faixas no YouTube...", fg="#f9e2af")

    def tarefa():
        opcoes = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": False,
            "default_search": "ytsearch1",
        }
        linhas_relatorio = []
        with yt_dlp.YoutubeDL(opcoes) as ydl:
            for item in fila_faixas:
                consulta = f"ytsearch1:{item['query']} official audio"
                try:
                    info = ydl.extract_info(consulta, download=False)
                    entradas = info.get("entries") if isinstance(info, dict) else None
                    escolhido = entradas[0] if entradas else info
                    if escolhido and escolhido.get("webpage_url"):
                        item["url"] = escolhido["webpage_url"]
                        item["titulo"] = escolhido.get("title", "")
                        dur_yt = escolhido.get("duration")
                        if item.get("duracao_ms") and dur_yt:
                            diff = abs((item["duracao_ms"] / 1000.0) - dur_yt)
                            item["status"] = "OK" if diff <= 15 else f"Conferir ({int(diff)}s)"
                        else:
                            item["status"] = "OK"
                        linhas_relatorio.append(f"{item['status']} | {item['query']} -> {item['url']}")
                    else:
                        item["status"] = "Sem match"
                        linhas_relatorio.append(f"Sem match | {item['query']}")
                except Exception as e:
                    item["status"] = "Erro match"
                    linhas_relatorio.append(f"Erro match | {item['query']} | {descrever_erro(e)}")

        os.makedirs(PASTA_MUSICAS, exist_ok=True)
        relatorio = os.path.join(PASTA_MUSICAS, "relatorio_match.txt")
        with open(relatorio, "w", encoding="utf-8") as f:
            f.write("\n".join(linhas_relatorio) + "\n")

        root.after(0, atualizar_caixa_fila)
        root.after(0, lambda: lbl_status.config(text="Correspondências concluídas.", fg="#a6e3a1"))
        root.after(0, lambda: messagebox.showinfo("Match concluído", f"Relatório salvo em:\n{relatorio}"))

    threading.Thread(target=tarefa, daemon=True).start()


def baixar_fila_resolvida():
    resolvidos = [x for x in fila_faixas if x.get("url")]
    if not resolvidos:
        messagebox.showwarning("Sem links", "Resolva as faixas no YouTube antes de baixar.")
        return

    subpasta = sanitizar_nome_pasta(entry_sp_nome.get()) or "SpotifyImport"
    os.makedirs(caminho_playlist_personalizada(subpasta), exist_ok=True)
    lista = carregar_playlists_personalizadas()
    if subpasta not in lista:
        lista.append(subpasta)
        salvar_playlists_personalizadas(lista)
        root.after(0, lambda: atualizar_combos_playlists(selecionada=subpasta))

    caminho_cookies = var_cookies.get().strip()
    lbl_status.config(text=f"A baixar {len(resolvidos)} música(s)...", fg="#f9e2af")

    def tarefa():
        ok = 0
        falhas = 0
        for item in resolvidos:
            chave = f"Áudio:{item['url']}"
            if var_ignorar_dup.get() and chave in carregar_historico()["baixados"]:
                item["status"] = "Duplicada"
                root.after(0, atualizar_caixa_fila)
                continue
            try:
                baixar_url_unica(
                    url=item["url"],
                    tipo="Áudio",
                    qualidade="Melhor disponível",
                    pasta_destino=PASTA_MUSICAS,
                    caminho_cookies=caminho_cookies,
                    playlist_mode=True,
                    subpasta_playlist=subpasta,
                )
                guardar_historico(chave)
                item["status"] = "Baixada"
                ok += 1
            except Exception as e:
                item["status"] = "Falhou"
                falhas += 1
                registar_erro(PASTA_MUSICAS, f"Fila falhou | {item['query']} | {descrever_erro(e)}")
            root.after(0, atualizar_caixa_fila)

        pasta_final = caminho_playlist_personalizada(subpasta)
        root.after(0, lambda: lbl_status.config(text=f"Fila: {ok} ok, {falhas} falha(s).", fg="#a6e3a1"))
        root.after(0, lambda: messagebox.showinfo("Fila concluída", f"Baixadas: {ok}\nFalhas: {falhas}\nPasta: {pasta_final}"))

    threading.Thread(target=tarefa, daemon=True).start()


# ---------------- Interface Gráfica ----------------

preparar_pacote_local()

root = tk.Tk()
root.title("Baixador do YouTube + Lista Spotify")
root.geometry("690x690")
root.config(bg="#1e1e2e")

notebook = ttk.Notebook(root)
notebook.pack(fill="both", expand=True, padx=10, pady=10)

# Aba 1: YouTube
aba_yt = tk.Frame(notebook, bg="#1e1e2e")
notebook.add(aba_yt, text="YouTube")

tk.Label(aba_yt, text="🎬 Baixador do YouTube", font=("Arial", 12, "bold"), bg="#1e1e2e", fg="#cdd6f4").pack(pady=(10, 6))

entry_url = tk.Entry(aba_yt, width=56, font=("Arial", 10), justify="center")
entry_url.pack(ipady=4)
entry_url.insert(0, PLACEHOLDER_URL)


def limpar_texto(e):
    if entry_url.get() == PLACEHOLDER_URL:
        entry_url.delete(0, tk.END)


def ao_colar(e):
    root.after(80, lambda: carregar_clipe(silencioso=True))


entry_url.bind("<FocusIn>", limpar_texto)
entry_url.bind("<<Paste>>", ao_colar)
entry_url.bind("<Return>", lambda e: carregar_clipe(silencioso=False))

frame_clipe = tk.Frame(aba_yt, bg="#313244", padx=8, pady=8)
frame_clipe.pack(fill="x", padx=20, pady=10)

lbl_thumb = tk.Label(frame_clipe, text="Clipe", width=18, height=5, bg="#181825", fg="#a6adc8", font=("Arial", 8))
lbl_thumb.pack(side="left", padx=(0, 10))

frame_texto = tk.Frame(frame_clipe, bg="#313244")
frame_texto.pack(side="left", fill="both", expand=True)

lbl_titulo = tk.Label(frame_texto, text="Cole o link para ver o clipe", font=("Arial", 9, "bold"), bg="#313244", fg="#cdd6f4", wraplength=380, justify="left", anchor="w")
lbl_titulo.pack(fill="x")

lbl_meta = tk.Label(frame_texto, text="", font=("Arial", 8), bg="#313244", fg="#bac2de", justify="left", anchor="w")
lbl_meta.pack(fill="x", pady=(4, 0))

frame_opcoes = tk.Frame(aba_yt, bg="#1e1e2e")
frame_opcoes.pack(pady=4)

var_tipo = tk.StringVar(value="Vídeo + Áudio")
combo_tipo = ttk.Combobox(frame_opcoes, textvariable=var_tipo, values=["Vídeo + Áudio", "Vídeo", "Áudio"], state="readonly", width=14)
combo_tipo.grid(row=0, column=0, padx=6)
combo_tipo.bind("<<ComboboxSelected>>", alternar_modo)

combo_qualidade = ttk.Combobox(frame_opcoes, values=list(QUALIDADES_VIDEO.keys()), state="readonly", width=18)
combo_qualidade.set("720p (HD)")
combo_qualidade.grid(row=0, column=1, padx=6)

frame_pasta_yt = tk.Frame(aba_yt, bg="#1e1e2e")
frame_pasta_yt.pack(pady=(8, 2))
tk.Label(frame_pasta_yt, text="Playlist (Playlists\\...):", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).pack(side="left", padx=(0, 6))
combo_playlist_yt_audio = ttk.Combobox(frame_pasta_yt, values=[PASTA_PADRAO_MUSICAS], state="disabled", width=26)
combo_playlist_yt_audio.set(PASTA_PADRAO_MUSICAS)
combo_playlist_yt_audio.pack(side="left", padx=(0, 6))
btn_nova_playlist_yt = tk.Button(frame_pasta_yt, text="+ Nova Playlist", command=lambda: criar_playlist_personalizada("youtube"), state="disabled", font=("Arial", 8))
btn_nova_playlist_yt.pack(side="left")

var_playlist_yt = tk.BooleanVar(value=False)
tk.Checkbutton(aba_yt, text="Baixar playlist inteira do YouTube", variable=var_playlist_yt, bg="#1e1e2e", fg="#cdd6f4", selectcolor="#313244", activebackground="#1e1e2e").pack(pady=(6, 0))

var_ignorar_dup = tk.BooleanVar(value=True)
tk.Checkbutton(aba_yt, text="Ignorar itens já presentes no histórico", variable=var_ignorar_dup, bg="#1e1e2e", fg="#cdd6f4", selectcolor="#313244", activebackground="#1e1e2e").pack()

frame_cookies = tk.Frame(aba_yt, bg="#1e1e2e")
frame_cookies.pack(pady=8)
var_cookies = tk.StringVar(value="")
tk.Entry(frame_cookies, textvariable=var_cookies, width=38, font=("Arial", 8)).pack(side="left", padx=(0, 6))
tk.Button(frame_cookies, text="cookies.txt", command=escolher_cookies, font=("Arial", 8)).pack(side="left")

btn_baixar = tk.Button(aba_yt, text="Baixar Vídeo + Áudio", command=iniciar_download, font=("Arial", 10, "bold"), bg="#89b4fa", fg="#11111b", padx=16, pady=6)
btn_baixar.pack(pady=12)

# Aba 2: Spotify -> YouTube
aba_sp = tk.Frame(notebook, bg="#1e1e2e")
notebook.add(aba_sp, text="Spotify → YouTube")

grade = tk.Frame(aba_sp, bg="#1e1e2e")
grade.pack(fill="x", padx=14, pady=10)

tk.Label(grade, text="Link/ID Playlist:", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=0, column=0, sticky="w", pady=3)
entry_sp_url = tk.Entry(grade, width=50, font=("Arial", 9))
entry_sp_url.grid(row=0, column=1, columnspan=2, padx=6, pady=3, sticky="w")

tk.Label(grade, text="Playlist (Playlists\\...):", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=1, column=0, sticky="w", pady=3)
entry_sp_nome = tk.StringVar(value="SpotifyImport")
combo_playlist_sp = ttk.Combobox(grade, textvariable=entry_sp_nome, values=["SpotifyImport"], width=34)
combo_playlist_sp.grid(row=1, column=1, padx=(6, 4), pady=3, sticky="w")
tk.Button(grade, text="+ Nova Playlist", command=lambda: criar_playlist_personalizada("spotify"), font=("Arial", 8)).grid(row=1, column=2, padx=(0, 6), pady=3, sticky="w")

tk.Label(grade, text="Client ID (opcional):", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=2, column=0, sticky="w", pady=3)
entry_sp_id = tk.Entry(grade, width=50, font=("Arial", 9))
entry_sp_id.grid(row=2, column=1, columnspan=2, padx=6, pady=3, sticky="w")

tk.Label(grade, text="Client Secret (opcional):", bg="#1e1e2e", fg="#cdd6f4", font=("Arial", 9)).grid(row=3, column=0, sticky="w", pady=3)
entry_sp_secret = tk.Entry(grade, width=50, font=("Arial", 9), show="*")
entry_sp_secret.grid(row=3, column=1, columnspan=2, padx=6, pady=3, sticky="w")

barra_sp1 = tk.Frame(aba_sp, bg="#1e1e2e")
barra_sp1.pack(pady=(6, 2))
tk.Button(barra_sp1, text="Link público (sem API)", command=importar_spotify_publico, bg="#f9e2af", fg="#11111b", font=("Arial", 9, "bold")).pack(side="left", padx=4)
tk.Button(barra_sp1, text="Colar Ctrl+C", command=abrir_janela_colar_spotify, font=("Arial", 9)).pack(side="left", padx=4)
tk.Button(barra_sp1, text="Importar .txt / .csv", command=importar_txt_csv, font=("Arial", 9)).pack(side="left", padx=4)
tk.Button(barra_sp1, text="Ler via Spotify API", command=importar_spotify_api, font=("Arial", 9)).pack(side="left", padx=4)

barra_sp2 = tk.Frame(aba_sp, bg="#1e1e2e")
barra_sp2.pack(pady=(2, 6))
tk.Button(barra_sp2, text="Identificar no YouTube", command=resolver_no_youtube, bg="#a6e3a1", fg="#11111b", font=("Arial", 9, "bold")).pack(side="left", padx=6)
tk.Button(barra_sp2, text="Baixar Fila", command=baixar_fila_resolvida, bg="#89b4fa", fg="#11111b", font=("Arial", 9, "bold")).pack(side="left", padx=6)

txt_fila = scrolledtext.ScrolledText(aba_sp, height=13, bg="#181825", fg="#cdd6f4", font=("Consolas", 8))
txt_fila.pack(fill="both", expand=True, padx=14, pady=8)

# Rodapé comum
texto_ffmpeg = "FFmpeg: OK" if ffmpeg_disponivel() else "FFmpeg: não encontrado"
tk.Label(root, text=texto_ffmpeg, font=("Arial", 8), bg="#1e1e2e", fg="#a6adc8").pack()
lbl_status = tk.Label(root, text="", font=("Arial", 9), bg="#1e1e2e", fg="#a6e3a1")
lbl_status.pack(pady=(2, 6))

atualizar_combos_playlists()
alternar_modo()
root.mainloop()