"""Lê o perfil público do Gulak no MesaQuest e grava dados/mesaquest.json pra página de links.

Roda no GitHub Actions (.github/workflows/mesaquest.yml). Se a leitura falhar ou vier estranha,
sai com erro e NÃO mexe no arquivo de dados: a página continua com os últimos dados bons e o
GitHub manda um email avisando que a rodada falhou.
"""
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

PERFIL = "https://mesaquest.com.br/usuario/mestre-gulak-mestrando-o-mestre-krjvt2jz"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQ = os.path.join(RAIZ, "dados", "mesaquest.json")
FOTOS = os.path.join(RAIZ, "img", "avaliacoes")
UA = {"User-Agent": "Mozilla/5.0 (pagina-links-mestrando-o-mestre)"}

# mesas antigas que eram one-shot mas não dizem isso no nome
ONESHOTS = {"Sangue, Trem e Vingança!", "Os que restaram", "Um Golpe de Sorte"}
MAX_AVALIACOES = 10
MAX_POR_PESSOA = 2
MAX_CARACTERES = 280


def baixar(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=30).read()


def pegar_bloco(texto, inicio):
    """Devolve o JSON (objeto ou lista) que começa em texto[inicio]."""
    prof, aspas, escape = 0, False, False
    for k in range(inicio, len(texto)):
        ch = texto[k]
        if aspas:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                aspas = False
            continue
        if ch == '"':
            aspas = True
        elif ch in "[{":
            prof += 1
        elif ch in "]}":
            prof -= 1
            if prof == 0:
                return json.loads(texto[inicio:k + 1])
    raise ValueError("bloco sem fim")


def achar(texto, chave):
    i = texto.find(f'"{chave}":')
    if i < 0:
        raise ValueError(f"não achei {chave} na página")
    j = i + len(chave) + 3
    return pegar_bloco(texto, j)


def encurtar(txt):
    txt = re.sub(r"\s+", " ", (txt or "").replace("\\n", " ")).strip()
    txt = txt[:1].upper() + txt[1:]
    if len(txt) <= MAX_CARACTERES:
        return txt
    corte = txt[:MAX_CARACTERES].rsplit(" ", 1)[0].rstrip(",;:. ")
    return corte + "…"


def nome_mesa(nome, slug, tipos):
    base = (nome or "").split(" - ")[0].strip()
    oneshot = (
        re.search(r"one ?-?shot", nome or "", re.I)
        or base in ONESHOTS
        or tipos.get(slug) == "ADVENTURE"
    )
    return base + (" · one-shot" if oneshot else "")


def foto_local(pessoa):
    """Baixa a foto (128px, webp) pra não depender do MesaQuest. Falhou: usa o endereço original."""
    url, slug = pessoa.get("image"), pessoa.get("slug") or pessoa.get("id")
    if not url or not slug:
        return None
    arquivo = os.path.join(FOTOS, f"{slug}.webp")
    if os.path.exists(arquivo):
        return f"img/avaliacoes/{slug}.webp"
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(baixar(url))).convert("RGB")
        w, h = im.size
        s = min(w, h)
        im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        im.thumbnail((128, 128))
        os.makedirs(FOTOS, exist_ok=True)
        im.save(arquivo, quality=82)
        return f"img/avaliacoes/{slug}.webp"
    except Exception as e:
        print(f"aviso: foto de {slug} não baixou ({e})")
        return url


def main():
    html = baixar(PERFIL).decode("utf-8")
    texto = html.replace('\\"', '"')

    stats = achar(texto, "ratingStats")
    mesas_brutas = achar(texto, "gameTables")
    avaliacoes_brutas = achar(texto, "reviews")["data"]

    nota, total = stats.get("overallRating"), stats.get("totalRatings")
    if not isinstance(nota, (int, float)) or not isinstance(total, int) or total < 1:
        raise ValueError(f"nota ou total estranhos: {nota!r} {total!r}")
    if not isinstance(mesas_brutas, list) or not isinstance(avaliacoes_brutas, list):
        raise ValueError("mesas ou avaliações não vieram como lista")

    tipos = {m["slug"]: m.get("type") for m in mesas_brutas}
    mesas = {}
    for m in mesas_brutas:
        lugares, inscritos = m.get("seatsTotal") or 0, m.get("enrolledCount") or 0
        ativa = m.get("status") == "ACTIVE"
        # aventura que já começou não recebe mais ninguém; campanha recebe
        aceita = ativa and (m.get("type") == "CAMPAIGN" or not m.get("isUnderway"))
        mesas[m["slug"]] = {
            "nome": m.get("name"),
            "tipo": m.get("type"),
            "lugares": lugares,
            "inscritos": inscritos,
            "espera": m.get("waitlistCount") or 0,
            "vagas": max(0, lugares - inscritos) if aceita else 0,
        }

    avaliacoes, por_pessoa = [], {}
    for a in avaliacoes_brutas:
        texto_av = encurtar(a.get("comment"))
        pessoa = a.get("rater") or {}
        if len(texto_av) < 20 or not pessoa.get("name"):
            continue
        quem = pessoa.get("id") or pessoa["name"]
        if por_pessoa.get(quem, 0) >= MAX_POR_PESSOA:
            continue
        por_pessoa[quem] = por_pessoa.get(quem, 0) + 1
        mesa = a.get("table") or {}
        avaliacoes.append({
            "texto": texto_av,
            "nome": " ".join(pessoa["name"].split()[:2]),
            "foto": foto_local(pessoa),
            "mesa": nome_mesa(mesa.get("name"), mesa.get("slug"), tipos),
            "data": (a.get("createdAt") or "")[:10],
        })
        if len(avaliacoes) >= MAX_AVALIACOES:
            break
    if len(avaliacoes) < 3:
        raise ValueError(f"só {len(avaliacoes)} avaliações com texto, algo mudou na página")

    novo = {
        "nota": nota,
        "total": total,
        "forcas": [s["label"] for s in (stats.get("topSkills") or [])[:4]],
        "mesas": mesas,
        "avaliacoes": avaliacoes,
    }

    agora = datetime.now(timezone.utc)
    antigo = {}
    if os.path.exists(ARQ):
        with open(ARQ, encoding="utf-8") as f:
            antigo = json.load(f)
    mudou = {k: antigo.get(k) for k in novo} != novo
    # sem mudança, só reescreve uma vez por mês: o commit mantém o agendamento vivo
    # (o GitHub desliga agendamento de repositório parado há 60 dias)
    visto = antigo.get("verificado_em")
    velho = not visto or agora - datetime.fromisoformat(visto) > timedelta(days=30)
    if not mudou and not velho:
        print("nada mudou")
        return

    novo["atualizado_em"] = agora.isoformat(timespec="seconds") if mudou else antigo.get("atualizado_em")
    novo["verificado_em"] = agora.isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(novo, f, ensure_ascii=False, indent=1)
    print("mudou" if mudou else "verificação mensal", "·", total, "avaliações ·",
          ", ".join(f"{v['nome']}: {v['vagas']} vaga(s)" for v in mesas.values()))


# o MesaQuest às vezes fica fora do ar ou lento por uns minutos: antes de desistir (e o GitHub
# mandar email de falha), tenta de novo depois de 1 e de 3 minutos
ESPERAS = [60, 180]

if __name__ == "__main__":
    import time
    for tentativa in range(len(ESPERAS) + 1):
        try:
            main()
            break
        except Exception as e:
            print(f"ERRO (tentativa {tentativa + 1}): {e}")
            if tentativa == len(ESPERAS):
                sys.exit(1)
            print(f"tentando de novo em {ESPERAS[tentativa]} s")
            time.sleep(ESPERAS[tentativa])
