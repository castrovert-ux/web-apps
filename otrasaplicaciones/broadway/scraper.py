#!/usr/bin/env python3
"""
Scraper de cartelera para Cines Broadway Valladolid.
Fuentes: eCartelera + FilmAffinity
Genera: cartelera.json en la raíz del repositorio.
"""

import json, re, time
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.parse import urlencode, quote
from html.parser import HTMLParser

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36',
    'Accept-Language': 'es-ES,es;q=0.9',
}

ECARTELERA_URL = 'https://www.ecartelera.com/cines/497,0,1.html'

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

# ── Parser eCartelera ──────────────────────────────────────────────────────────

class ECarteleraParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.movies = []
        self.seen = set()
        self._in_movie = False
        self._depth = 0
        self._movie_start_depth = 0
        self._buf = []
        self._current = None
        self._collecting_title = False
        self._title_href = None
        self._horarios = []
        self._poster = None
        self._stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self._stack.append(tag)

        href = attrs.get('href', '')
        src  = attrs.get('src', '')

        # Detectar enlace de película
        if tag == 'a' and href.startswith('/peliculas/'):
            titulo_candidato = True
            self._title_href = href
            self._collecting_title = True

        # Detectar enlace de horario
        if tag == 'a' and href.startswith('/cines/comprar/'):
            self._in_horario = True

        # Detectar póster
        if tag == 'img' and '/carteles/' in src:
            if self._current and not self._current.get('poster'):
                self._current['poster'] = src.replace('_mini.jpg', '_large.jpg')

    def handle_endtag(self, tag):
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()
        if tag == 'a':
            self._collecting_title = False
            self._in_horario = False if hasattr(self, '_in_horario') else False

    def handle_data(self, data):
        d = data.strip()
        if not d:
            return
        if self._collecting_title and self._title_href:
            if d and d not in self.seen and len(d) > 1:
                self.seen.add(d)
                self._current = {
                    'titulo': d,
                    'peliculaPath': self._title_href,
                    'poster': None,
                    'rawText': '',
                }
                self.movies.append(self._current)
            self._collecting_title = False
            self._title_href = None
        if self._current:
            self._current['rawText'] = (self._current.get('rawText','') + ' ' + d).strip()
        if hasattr(self, '_in_horario') and self._in_horario:
            if re.match(r'^\d{1,2}:\d{2}$', d):
                if self._current:
                    self._current.setdefault('horarios', [])
                    if d not in self._current['horarios']:
                        self._current['horarios'].append(d)


def parse_ecartelera(html):
    movies = []
    seen = set()

    # Separar por bloques de película usando la clase "titem"
    blocks = re.split(r'<div class="titem"', html)

    for block in blocks[1:]:  # el primero es el encabezado, lo saltamos

        # Título: <p class="tit"><a ...>Título</a></p>
        t_match = re.search(r'class="tit"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', block, re.DOTALL)
        if not t_match:
            continue
        path   = t_match.group(1)
        titulo = t_match.group(2).strip()

        if not titulo or titulo in seen:
            continue
        seen.add(titulo)

        # Póster: <img src="...001_mini.jpg" alt="Título">
        img_match = re.search(r'<img[^>]+src="([^"]+/carteles/[^"]+_mini\.jpg)"', block, re.IGNORECASE)
        poster = img_match.group(1).replace('_mini.jpg', '_large.jpg') if img_match else ''

        # Director: <p class="dir">Dir.: <a ...>Nombre</a> <a ...>Nombre2</a></p>
        dir_block = re.search(r'class="dir"[^>]*>(.*?)</p>', block, re.DOTALL)
        if dir_block:
            directores = re.findall(r'<a[^>]+title="([^"]+)"', dir_block.group(1))
            director = ', '.join(directores) if directores else 'Desconocido'
        else:
            director = 'Desconocido'

        # Horarios: data-session-time="18:30"
        horarios = list(dict.fromkeys(re.findall(r'data-session-time="(\d{1,2}:\d{2})"', block)))

        # Tags: VOSE, +18, +16, +12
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

# ── FilmAffinity ───────────────────────────────────────────────────────────────

def fetch_filmaffinity(titulo):
    try:
        url = f'https://www.filmaffinity.com/es/search.php?stext={quote(titulo)}&stype=tit'
        html = get_html(url)

        # Ver si hay redirección directa a la ficha
        film_url = None
        canon = re.search(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', html)
        if canon and re.search(r'film\d+\.html', canon.group(1)):
            film_url = canon.group(1)

        # Si hay lista, coger el primer resultado
        if not film_url:
            first = re.search(r'class="mc-title"[^>]*>.*?<a[^>]+href="(/film\d+\.html)"', html, re.DOTALL)
            if first:
                film_url = 'https://www.filmaffinity.com/es' + first.group(1)

        if not film_url:
            return None

        time.sleep(0.5)
        fhtml = get_html(film_url)
        with open('debug_fa.html', 'w', encoding='utf-8') as dbg:
            dbg.write(fhtml)
        raise Exception('DEBUG: fichero debug_fa.html guardado, para el scraper aquí')

        # Rating
        rm = re.search(r'id="movie-rat-avg"[^>]*>\s*([\d,]+)', fhtml)
        rating = float(rm.group(1).replace(',', '.')) if rm else 0

        # Votos
        vm = re.search(r'id="movie-count-rat"[^>]*>\s*([\d.,]+)', fhtml)
        votos = vm.group(1) if vm else 'Sin datos'

        # Sinopsis
        sm = re.search(r'id="plot-txt-\d+"[^>]*>\s*(.*?)\s*</p>', fhtml, re.DOTALL)
        sinopsis = re.sub(r'\s+', ' ', sm.group(1)).strip()[:500] if sm else ''
        sinopsis = re.sub('<[^>]+>', '', sinopsis).strip()

        # Título original
        om = re.search(r'itemprop="alternativeHeadline"[^>]*>\s*([^<]+)', fhtml)
        original_title = om.group(1).strip() if om else ''

        # Género
        gm = re.search(r'itemprop="genre"[^>]*>\s*([^<]+)', fhtml)
        if not gm:
            gm = re.search(r'class="[^"]*genre[^"]*"[^>]*>\s*([^<]+)', fhtml)
        genero = gm.group(1).strip() if gm else ''

        return {'rating': rating, 'votos': votos, 'sinopsis': sinopsis,
                'url': film_url, 'originalTitle': original_title, 'genero': genero}
    except Exception as e:
        print(f'  FilmAffinity error para "{titulo}": {e}')
        return None


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    print(f'Scraping eCartelera: {ECARTELERA_URL}')
    html = get_html(ECARTELERA_URL)

    movies = parse_ecartelera(html)
    print(f'Películas encontradas: {len(movies)}')

    result = []
    for i, m in enumerate(movies):
        print(f'[{i+1}/{len(movies)}] {m["titulo"]} — buscando en FilmAffinity…')
        fa = fetch_filmaffinity(m['titulo'])
        
        # Aumentamos la pausa a 2 segundos para no saturar FilmAffinity y evitar bloqueos
        time.sleep(2.0)  

        rating_final = fa['rating'] if (fa and fa['rating'] > 0) else 0
        votos_final = fa['votos'] if (fa and fa['votos'] != 'Sin datos') else 'Sin datos'
        sinopsis_final = fa['sinopsis'] if (fa and fa['sinopsis']) else ''
        url_final = fa['url'] if (fa and fa['url']) else 'https://www.filmaffinity.com/es/'

        if rating_final >= 7.5:
            val = f'Muy bien valorada: {rating_final:.1f}/10.'
        elif rating_final >= 6.0:
            val = f'Buena acogida: {rating_final:.1f}/10.'
        elif rating_final > 0:
            val = f'Valoración discreta: {rating_final:.1f}/10.'
        else:
            val = 'Sin valoración disponible aún.'

        result.append({
            'id': str(i + 1),
            'titulo': m['titulo'],
            'originalTitle': fa['originalTitle'] if (fa and 'originalTitle' in fa) else '',
            'director': m['director'],
            'genero': fa['genero'] if (fa and fa.get('genero')) else '',
            'tags': m['tags'],
            'horarios': m['horarios'],
            'poster': m['poster'],
            'filmaffinity': {
                'rating': rating_final,
                'votos': votos_final,
                'sinopsis': sinopsis_final,
                'valoracionGeneral': val,
                'url': url_final,
            }
        })

    output = {
        'generado': datetime.now().isoformat(),
        'cine': 'Cines Broadway Valladolid',
        'fuente': 'eCartelera + FilmAffinity',
        'peliculas': result,
    }

    with open('cartelera.json', 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f'cartelera.json generado con {len(result)} películas.')

if __name__ == '__main__':
    main()
