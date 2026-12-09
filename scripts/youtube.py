"""Lê a lista pública de vídeos do canal e grava dados/youtube.json com o vídeo longo mais recente.

Short fica de fora (o link dele na lista é /shorts/). Falhou: sai com erro e não mexe no arquivo,
a página segue mostrando o último vídeo bom.
"""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

CANAL = "UCCi1n056FceUT9FdANW6Rig"  # Mestrando o Mestre
LISTA = f"https://www.youtube.com/feeds/videos.xml?channel_id={CANAL}"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQ = os.path.join(RAIZ, "dados", "youtube.json")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def main():
    req = urllib.request.Request(LISTA, headers={"User-Agent": "Mozilla/5.0 (pagina-links-mestrando-o-mestre)"})
    raiz = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
    entradas = raiz.findall("a:entry", NS)
    if not entradas:
        raise ValueError("a lista de vídeos veio vazia")
    for e in entradas:
        link = e.find("a:link", NS).get("href", "")
        if "/shorts/" in link:
            continue
        titulo = re.sub(r"\s*#\S+", "", e.find("a:title", NS).text or "").strip()
        novo = {
            "id": e.find("yt:videoId", NS).text,
            "titulo": titulo,
            "publicado": (e.find("a:published", NS).text or "")[:10],
        }
        break
    else:
        raise ValueError("nenhum vídeo longo entre os últimos da lista")

    antigo = {}
    if os.path.exists(ARQ):
        with open(ARQ, encoding="utf-8") as f:
            antigo = json.load(f)
    if antigo == novo:
        print("nada mudou")
        return
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(novo, f, ensure_ascii=False, indent=1)
    print("vídeo mais recente:", novo["titulo"])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERRO: {e}")
        sys.exit(1)
