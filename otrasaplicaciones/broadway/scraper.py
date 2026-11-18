#!/usr/bin/env python3
"""
Scraper de cartelera para Cines Broadway Valladolid.
Fuentes: eCartelera + TMDB
Genera: cartelera.json
"""

import json, re, time, os
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.parse import quote

TMDB_API_KEY = os.environ.get('TMDB_API_KEY', '')

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36',
    'Accept-Language': 'es-ES,es;q=0.9',
}

ECARTELERA_URL = 'https://www.ecartelera.com/cines/497,0,1.html'

# Patrones de spam a eliminar de las sinopsis
SPAM_PATTERNS = [
    r'[¿?][Bb]usc[ao]s?.*?[Gg]oogle[^.]*\.',
    r'[Vv]er\s*ci?ne[ao]\s*com[^.]*\.',
    r'[Pp]elí[ck]ulas?\s+gr[ao]tis[^.]*\.',
    r'[Ss]eries?\s+gr[ao]tis[^.]*\.',
    r'[Nn]o\s+lo\s+cop[ií]es[^.]*\.',
    r'es[ck]rí?be[lL]o\s+tal\s+cual[^.]*\.',
    r'_{2,}',
    r'⁠',
]

def limpiar_sinopsis(texto):
    for pat in SPAM_PATTERNS:
        texto = re.sub(pat, '', texto, flags=re.IGNORECASE)
    texto = re.sub(r'\s{2,}', ' ', texto).strip()
    # Si queda texto cortado al final sin punto, lo recortamos en el último punto
    if texto and texto[-1] not in '.!?»"':
        ultimo_punto = max(texto.rfind('.'), texto.rfind('!'), texto.rfind('?'))
        if ultimo_punto > len(texto) // 2:
            texto = texto[:ultimo_punto + 1]
    return texto

def get_html(url, retries=3):
    for i in range(retries):
        try:
            req = Request(url, headers=HEADERS)
            with urlopen(req, timeout=15) as r:
                return r.read().decode('utf-8', errors='replace')
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2)

def get_json(url, retries=3):
    for i in range(retries):
        try:
            req = Request(url, headers={**HEADERS, 'Accept': 'application/json'})
            with urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2)

# ── Parser eCartelera ─────────────────────────────────────────────────────────

def parse_ecartelera(html):
    movies = []
    seen = set()

    blocks = re.split(r'<div class="titem"', html)

    for block in blocks[1:]:

        t_match = re.search(r'class="tit"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', block, re.DOTALL)
        if not t_match:
            continue
        path   = t_match.group(1)
        titulo = t_match.group(2).strip()

        if not titulo or titulo in seen:
            continue
        seen.add(titulo)

        img_match = re.search(r'<img[^>]+src="([^"]+/carteles/[^"]+_mini\.jpg)"', block, re.IGNORECASE)
        poster = img_match.group(1).replace('_mini.jpg', '_large.jpg') if img_match else ''

        dir_block = re.search(r'class="dir"[^>]*>(.*?)</p>', block, re.DOTALL)
        if dir_block:
            directores = re.findall(r'<a[^>]+title="([^"]+)"', dir_block.group(1))
            director = ', '.join(directores) if directores else 'Desconocido'
        else:
            director = 'Desconocido'

        horarios = list(dict.fromkeys(re.findall(r'data-session-time="(\d{1,2}:\d{2})"', block)))

        tags = []
        if re.search(r'\bVOSE\b', block, re.I): tags.append('VOSE')
        if '+18' in block: tags.append('+18')
        elif '+16' in block: tags.append('+16')
        elif '+12' in block: tags.append('+12')
        if not tags: tags.append('2D')

        movies.append({
            'titulo': titulo,
            'peliculaPath': path,
            'poster': poster,
            'director': director,
            'tags': tags,
            'horarios': horarios if horarios else ['Consultar web'],
        })

    return movies

# ── TMDB ──────────────────────────────────────────────────────────────────────

def fetch_tmdb(titulo):
    try:
        url = f'https://api.themoviedb.org/3/search/movie?api_key={TMDB_API_KEY}&query={quote(titulo)}&language=es-ES'
        data = get_json(url)

        if not data.get('results'):
            return None

        movie    = data['results'][0]
        movie_id = movie['id']

        url_detail = f'https://api.themoviedb.org/3/movie/{movie_id}?api_key={TMDB_API_KEY}&language=es-ES'
        detail = get_json(url_detail)

        rating     = round(detail.get('vote_average', 0), 1)
        votos      = str(detail.get('vote_count', 0))
        sinopsis   = limpiar_sinopsis(detail.get('overview', '')[:600])
        orig_title = detail.get('original_title', '')
        generos    = [g['name'] for g in detail.get('genres', [])]
        genero     = ' / '.join(generos[:2]) if generos else ''

        if rating >= 7.5:
            val = f'Muy bien valorada: {rating:.1f}/10.'
        elif rating >= 6.0:
            val = f'Buena acogida: {rating:.1f}/10.'
        elif rating > 0:
            val = f'Valoración discreta: {rating:.1f}/10.'
        else:
            val = 'Sin valoración disponible aún.'

        return {
            'rating': rating,
            'votos': votos,
            'sinopsis': sinopsis,
            'valoracionGeneral': val,
            'url': f'https://www.themoviedb.org/movie/{movie_id}',
            'originalTitle': orig_title,
            'genero': genero,
        }

    except Exception as e:
        print(f'  TMDB error para "{titulo}": {e}')
        return None

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    if not TMDB_API_KEY:
        print('ERROR: variable de entorno TMDB_API_KEY no definida.')
        return

    print(f'Scraping eCartelera: {ECARTELERA_URL}')
    html = get_html(ECARTELERA_URL)

    movies = parse_ecartelera(html)
    print(f'Películas encontradas: {len(movies)}')

    result = []
    for i, m in enumerate(movies):
        print(f'[{i+1}/{len(movies)}] {m["titulo"]} — buscando en TMDB…')
        tmdb = fetch_tmdb(m['titulo'])
        time.sleep(0.5)

        result.append({
            'id': str(i + 1),
            'titulo': m['titulo'],
            'originalTitle': tmdb['originalTitle'] if tmdb else '',
            'director': m['director'],
            'genero': tmdb['genero'] if tmdb else '',
            'tags': m['tags'],
            'horarios': m['horarios'],
            'poster': m['poster'],
            'filmaffinity': {
                'rating':           tmdb['rating']           if tmdb else 0,
                'votos':            tmdb['votos']            if tmdb else 'Sin datos',
                'sinopsis':         tmdb['sinopsis']         if tmdb else '',
                'valoracionGeneral':tmdb['valoracionGeneral']if tmdb else 'Sin valoración disponible aún.',
                'url':              tmdb['url']              if tmdb else 'https://www.themoviedb.org',
            }
        })

    output = {
        'generado': datetime.now().isoformat(),
        'cine': 'Cines Broadway Valladolid',
        'fuente': 'eCartelera + TMDB',
        'peliculas': result,
    }

    with open('cartelera.json', 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f'cartelera.json generado con {len(result)} películas.')

if __name__ == '__main__':
    main()
