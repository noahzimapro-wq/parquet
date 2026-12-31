#!/usr/bin/env python3
"""Robot de mise à jour de Parquet.

Récupère les données de Highlightly (clé HIGHLIGHTLY_KEY dans les secrets du
dépôt) : matchs par date, scores, box scores des joueurs, classement. La
formule gratuite donne 100 requêtes par jour : le robot tient un compteur,
garde une réserve pour les soirs de match et remplit l'historique petit à
petit. Écrit data/league.json et data/players.json au format lu par index.html.
"""
import html as H, json, os, re, sys, time, unicodedata, urllib.request, urllib.error
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'cache', 'games.json')
DAYS_BACK, DAYS_AHEAD, KEEP_DAYS = 24, 3, 30
UTC = dt.timezone.utc

TEAMS = {
 "ATL":["Atlanta","Hawks","#E03A3E","#C1D32F","E","Sud-Est"],"BOS":["Boston","Celtics","#007A33","#BA9653","E","Atlantique"],
 "BKN":["Brooklyn","Nets","#2a2a2a","#9a9a9a","E","Atlantique"],"CHA":["Charlotte","Hornets","#1D1160","#00788C","E","Sud-Est"],
 "CHI":["Chicago","Bulls","#CE1141","#1a1a1a","E","Centrale"],"CLE":["Cleveland","Cavaliers","#860038","#FDBB30","E","Centrale"],
 "DET":["Detroit","Pistons","#C8102E","#1D42BA","E","Centrale"],"IND":["Indiana","Pacers","#002D62","#FDBB30","E","Centrale"],
 "MIA":["Miami","Heat","#98002E","#F9A01B","E","Sud-Est"],"MIL":["Milwaukee","Bucks","#00471B","#C8B88A","E","Centrale"],
 "NYK":["New York","Knicks","#006BB6","#F58426","E","Atlantique"],"ORL":["Orlando","Magic","#0077C0","#9aa7b0","E","Sud-Est"],
 "PHI":["Philadelphie","76ers","#006BB6","#ED174C","E","Atlantique"],"TOR":["Toronto","Raptors","#CE1141","#1a1a1a","E","Atlantique"],
 "WAS":["Washington","Wizards","#002B5C","#E31837","E","Sud-Est"],"DAL":["Dallas","Mavericks","#00538C","#8a99a3","O","Sud-Ouest"],
 "DEN":["Denver","Nuggets","#0E2240","#FEC524","O","Nord-Ouest"],"GSW":["Golden State","Warriors","#1D428A","#FFC72C","O","Pacifique"],
 "HOU":["Houston","Rockets","#CE1141","#1a1a1a","O","Sud-Ouest"],"LAC":["Los Angeles","Clippers","#C8102E","#1D428A","O","Pacifique"],
 "LAL":["Los Angeles","Lakers","#552583","#FDB927","O","Pacifique"],"MEM":["Memphis","Grizzlies","#5D76A9","#12173F","O","Sud-Ouest"],
 "MIN":["Minnesota","Timberwolves","#0C2340","#236192","O","Nord-Ouest"],"NOP":["La Nouvelle-Orléans","Pelicans","#0C2340","#C8102E","O","Sud-Ouest"],
 "OKC":["Oklahoma City","Thunder","#007AC1","#EF3B24","O","Nord-Ouest"],"PHX":["Phoenix","Suns","#1D1160","#E56020","O","Pacifique"],
 "POR":["Portland","Trail Blazers","#E03A3E","#1a1a1a","O","Nord-Ouest"],"SAC":["Sacramento","Kings","#5A2D81","#63727A","O","Pacifique"],
 "SAS":["San Antonio","Spurs","#3a3d42","#9aa3ab","O","Sud-Ouest"],"UTA":["Utah","Jazz","#002B5C","#F9A01B","O","Nord-Ouest"]}
ESPN_AB = {"GS": "GSW", "NY": "NYK", "NO": "NOP", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA"}
STATUS = {"out": "Absent", "day-to-day": "Incertain", "questionable": "Incertain", "doubtful": "Douteux",
          "probable": "Probable", "suspension": "Absent", "available": "Disponible"}
BODY = {"ankle": "Cheville", "knee": "Genou", "hamstring": "Ischio-jambier", "calf": "Mollet", "back": "Dos",
        "illness": "Maladie", "foot": "Pied", "hip": "Hanche", "shoulder": "Épaule", "wrist": "Poignet", "hand": "Main",
        "groin": "Aine", "achilles": "Tendon d'Achille", "thigh": "Cuisse", "quadriceps": "Quadriceps", "rest": "Repos",
        "personal": "Raisons personnelles", "concussion": "Commotion", "elbow": "Coude", "finger": "Doigt", "toe": "Orteil",
        "abdomen": "Abdomen", "oblique": "Oblique", "neck": "Cou", "heel": "Talon", "shin": "Tibia", "leg": "Jambe",
        "lower leg": "Jambe", "not injury related": "Hors blessure", "suspension": "Suspension", "thumb": "Pouce",
        "chest": "Poitrine", "ribs": "Côtes", "face": "Visage", "eye": "Œil", "nose": "Nez", "head": "Tête",
        "pelvis": "Bassin", "adductor": "Adducteur", "glute": "Fessier", "arm": "Bras", "forearm": "Avant-bras",
        "plantar fascia": "Aponévrose plantaire", "rib": "Côte", "jaw": "Mâchoire", "mouth": "Bouche"}


def ab(x):
    x = (x or '').upper()
    return ESPN_AB.get(x, x)


def slug(n):
    n = unicodedata.normalize('NFD', n)
    n = ''.join(c for c in n if unicodedata.category(c) != 'Mn').lower()
    return re.sub(r'\s+', '-', re.sub(r'[^a-z ]', '', n).strip())


BREF_URL = 'https://www.basketball-reference.com/leagues/NBA_{y}_per_game.html'
BREF_EVERY = 6 * 3600  # une seule page, lue au plus toutes les 6 heures
BREF_AB = {'BRK': 'BKN', 'PHO': 'PHX', 'CHO': 'CHA'}


def nk(n):
    n = unicodedata.normalize('NFKD', n or '')
    n = ''.join(c for c in n if not unicodedata.combining(c)).lower().replace("'", '').replace('.', '')
    return ' '.join(w for w in re.sub(r'[^a-z]+', ' ', n).split() if w not in ('jr', 'sr', 'ii', 'iii', 'iv'))


def bref(now, cache):
    """Moyennes de saison régulière de tous les joueurs, depuis Basketball-Reference (une page)."""
    y = now.year + 1 if now.month >= 9 else now.year
    b = cache.get('_bref') or {}
    fresh = b.get('y') == y and b.get('rows') and (now - P(b['at'])).total_seconds() < BREF_EVERY
    if fresh: return b
    req = urllib.request.Request(BREF_URL.format(y=y), headers={'User-Agent': HEADERS['User-Agent'], 'Accept': 'text/html'})
    try:
        with urllib.request.urlopen(req, timeout=40) as r: page = r.read().decode('utf-8', 'replace')
    except Exception as e:
        print(f'  ! Basketball-Reference : {getattr(e, "code", "") or e}', file=sys.stderr)
        return b if b.get('y') == y and b.get('rows') else None
    m = re.search(r'<table[^>]*id="per_game_stats".*?</table>', page, re.S)
    if not m:
        print('  ! Basketball-Reference : tableau introuvable', file=sys.stderr)
        return b if b.get('y') == y and b.get('rows') else None
    rows = {}
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', m.group(0), re.S):
        c = {k: H.unescape(re.sub(r'<[^>]+>', '', v)).strip() for k, v in re.findall(r'<t[dh][^>]*data-stat="([^"]+)"[^>]*>(.*?)</t[dh]>', tr, re.S)}
        name = c.get('name_display') or c.get('player') or ''
        gp = c.get('games') or c.get('g') or ''
        if not name or name in ('Player', 'League Average') or not gp.isdigit(): continue
        team = c.get('team_name_abbr') or c.get('team_id') or ''
        team = BREF_AB.get(team, team)
        k = nk(name)
        if k in rows:  # joueur transféré : la 1re ligne est le total, les suivantes ses équipes
            rows[k][10] = team
            continue
        def f(x):
            try: return round(float(c.get(x) or 0), 1)
            except ValueError: return 0.0
        rows[k] = [int(gp), f('mp_per_g'), f('pts_per_g'), f('trb_per_g'), f('ast_per_g'), f('stl_per_g'),
                   f('blk_per_g'), f('tov_per_g'), f('fg3_per_g'), name, team]
    if len(rows) < 100:
        print(f'  ! Basketball-Reference : seulement {len(rows)} joueurs lus', file=sys.stderr)
        return b if b.get('y') == y and b.get('rows') else None
    b = {'y': y, 'at': iso(now), 'rows': rows}
    cache['_bref'] = b
    print(f'Basketball-Reference : moyennes de saison de {len(rows)} joueurs lues.')
    return b


BREF_INJ = 'https://www.basketball-reference.com/friv/injuries.fcgi'
INJ_EVERY = 2 * 3600  # rapport des blessures relu au plus toutes les 2 heures
INJ_ST = [('out for season', 'Absent (saison)'), ('out', 'Absent'), ('day to day', 'Incertain'), ('doubtful', 'Douteux'),
          ('questionable', 'Incertain'), ('probable', 'Probable'), ('suspended', 'Suspendu'), ('suspension', 'Suspendu')]


def bref_inj(now, cache):
    """Rapport des blessures de toutes les équipes, depuis Basketball-Reference (une page)."""
    b = cache.get('_inj') or {}
    if b.get('at') and (now - P(b['at'])).total_seconds() < INJ_EVERY: return b
    req = urllib.request.Request(BREF_INJ, headers={'User-Agent': HEADERS['User-Agent'], 'Accept': 'text/html'})
    try:
        with urllib.request.urlopen(req, timeout=40) as r: page = r.read().decode('utf-8', 'replace')
    except Exception as e:
        print(f'  ! Blessures Basketball-Reference : {getattr(e, "code", "") or e}', file=sys.stderr)
        return b or None
    m = re.search(r'<table[^>]*id="injuries".*?</table>', page, re.S)
    if not m:
        print('  ! Blessures : tableau introuvable', file=sys.stderr)
        return b or None
    out = {}
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', m.group(0), re.S):
        cells = re.findall(r'<t[dh][^>]*data-stat="([^"]+)"[^>]*>(.*?)</t[dh]>', tr, re.S)
        c = {k: H.unescape(re.sub(r'<[^>]+>', '', v)).strip() for k, v in cells}
        vals = [H.unescape(re.sub(r'<[^>]+>', '', v)).strip() for _, v in cells]
        if len(vals) < 4: continue
        name = c.get('player') or c.get('name_display') or vals[0]
        team = EN.get(c.get('team_name') or c.get('team') or vals[1])
        desc = c.get('note') or c.get('description') or vals[3]
        if not team or not name or name == 'Player': continue
        dl = desc.lower()
        st = next((fr for en, fr in INJ_ST if dl.startswith(en)), 'Incertain')
        mm = re.match(r'^[^(]*\(([^)]*)\)', desc)
        why = (mm.group(1) if mm else '').strip()
        why = BODY.get(why.lower(), why)
        out.setdefault(team, []).append({'n': name, 's': slug(name), 'st': st, 'r': why, 'd': c.get('date_update') or vals[2]})
    if not out:
        print('  ! Blessures : aucune ligne lue', file=sys.stderr)
        return b or None
    b = {'at': iso(now), 'teams': out}
    cache['_inj'] = b
    print(f'Blessures : {sum(len(v) for v in out.values())} joueurs signalés dans {len(out)} équipes.')
    return b


ODDS_KEY = os.environ.get('ODDS_API_KEY', '').strip()
ODDS_URL = 'https://api.the-odds-api.com/v4/sports/basketball_nba/odds/?apiKey={k}&regions=eu&markets=h2h,spreads,totals&oddsFormat=decimal'
ODDS_EVERY = 6 * 3600  # 3 crédits par lecture : environ 360 crédits par mois sur 500 gratuits


def odds(now, cache):
    """Cotes des bookmakers européens (The Odds API), si la clé ODDS_API_KEY est fournie."""
    b = cache.get('_odds') or {}
    if not ODDS_KEY: return None
    if b.get('at') and (now - P(b['at'])).total_seconds() < ODDS_EVERY: return b
    try:
        with urllib.request.urlopen(urllib.request.Request(ODDS_URL.format(k=ODDS_KEY), headers=HEADERS), timeout=40) as r:
            left = r.headers.get('x-requests-remaining')
            j = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print(f'  ! Cotes : {getattr(e, "code", "") or e}', file=sys.stderr)
        return b or None
    med = lambda v: sorted(v)[len(v) // 2] if v else None
    ev = []
    for e in j if isinstance(j, list) else []:
        h, a = EN.get(e.get('home_team')), EN.get(e.get('away_team'))
        if not h or not a: continue
        mlh, mla, imp, sp, tt = [], [], [], [], []
        for bk in e.get('bookmakers') or []:
            for mk in bk.get('markets') or []:
                oc = {o.get('name'): o for o in mk.get('outcomes') or []}
                if mk.get('key') == 'h2h':
                    ph, pa = (oc.get(e['home_team']) or {}).get('price'), (oc.get(e['away_team']) or {}).get('price')
                    if ph and pa:
                        mlh.append((ph, bk.get('title'))); mla.append((pa, bk.get('title')))
                        imp.append((1 / ph) / (1 / ph + 1 / pa))
                elif mk.get('key') == 'spreads':
                    o = oc.get(e['home_team']); o2 = oc.get(e['away_team'])
                    if o and o2 and o.get('point') is not None: sp.append((o['point'], o['price'], o2['price']))
                elif mk.get('key') == 'totals':
                    o, u = oc.get('Over'), oc.get('Under')
                    if o and u and o.get('point') is not None: tt.append((o['point'], o['price'], u['price']))
        if not imp: continue
        rec = {'h': h, 'a': a, 't': e.get('commence_time'), 'n': len(imp),
               'ml': {'h': max(mlh)[0], 'hb': max(mlh)[1], 'a': max(mla)[0], 'ab': max(mla)[1]},
               'p': {'h': round(sum(imp) / len(imp) * 100, 1), 'a': round(100 - sum(imp) / len(imp) * 100, 1)}}
        if sp:
            pt = med([x[0] for x in sp]); at = [x for x in sp if x[0] == pt]
            rec['sp'] = {'pt': pt, 'h': max(x[1] for x in at), 'a': max(x[2] for x in at)}
        if tt:
            pt = med([x[0] for x in tt]); at = [x for x in tt if x[0] == pt]
            rec['tot'] = {'pt': pt, 'o': max(x[1] for x in at), 'u': max(x[2] for x in at)}
        ev.append(rec)
    b = {'at': iso(now), 'ev': ev}
    cache['_odds'] = b
    print(f'Cotes : {len(ev)} matchs lus' + (f', {left} crédits restants ce mois-ci' if left else '') + '.')
    return b


def pos(p):
    p = (p or '').upper()
    if p in ('PG', 'SG', 'G'): return 'G'
    if p in ('SF', 'PF', 'F'): return 'F'
    if p == 'C': return 'C'
    if p in ('G-F', 'F-G', 'F-C', 'C-F'): return p
    return p[:3]


def P(s):
    s = s.replace('Z', '+00:00')
    if re.match(r'.*T\d\d:\d\d\+', s): s = s.replace('+', ':00+', 1)
    return dt.datetime.fromisoformat(s).astimezone(UTC)


def iso(t): return t.strftime('%Y-%m-%dT%H:%M:%SZ')
def night(t): return (t - dt.timedelta(hours=6)).strftime('%Y-%m-%d')
def gid(t, h, a): return 'm' + night(t).replace('-', '') + '-' + a.lower() + '-' + h.lower()


def num(v):
    try: return int(float(str(v).split('-')[0].replace('+', '')))
    except Exception: return 0


def mins(v):
    v = str(v or '0')
    if ':' in v: v = v.split(':')[0]
    return num(v)


def load(path, default):
    try:
        with open(path) as f: return json.load(f)
    except Exception: return default


HEADERS = {"User-Agent": "parquet-bot (+https://github.com/noahzimapro-wq/parquet)", "Accept": "application/json"}
HL = 'https://nba.highlightly.net'
KEY = os.environ.get('HIGHLIGHTLY_KEY', '').strip()
DAILY_CAP, RESERVE, BACKFILL_DAYS = 92, 30, 14
SEASON_KEEP_DAYS = 330  # les box scores de toute la saison sont gardés pour les moyennes
EN = {"Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI",
      "Cleveland Cavaliers": "CLE", "Detroit Pistons": "DET", "Indiana Pacers": "IND", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL",
      "New York Knicks": "NYK", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Toronto Raptors": "TOR", "Washington Wizards": "WAS",
      "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "LA Clippers": "LAC",
      "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Minnesota Timberwolves": "MIN",
      "New Orleans Pelicans": "NOP", "Oklahoma City Thunder": "OKC", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR",
      "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Utah Jazz": "UTA"}
NICK = {v[1].lower(): k for k, v in TEAMS.items()}
BASE_AT = '2026-12-31T12:00:00Z'  # bilans de référence : avant les matchs du 31 décembre


class Quota:
    def __init__(self, cache, now):
        q = cache.get('_quota') or {}
        day = now.strftime('%Y-%m-%d')
        self.q = q if q.get('day') == day else {'day': day, 'used': 0}
        cache['_quota'] = self.q

    def left(self): return DAILY_CAP - self.q['used']
    def take(self): self.q['used'] += 1


def team_of(t):
    t = t or {}
    for k in ('displayName', 'name'):
        v = (t.get(k) or '').strip()
        if v in EN: return EN[v]
        if v.lower() in NICK: return NICK[v.lower()]
    a = ab(t.get('abbreviation'))
    return a if a in TEAMS else None


def total(x):
    if isinstance(x, (int, float)): return int(x)
    if isinstance(x, list): return int(sum(v or 0 for v in x if isinstance(v, (int, float))))
    return num(x)


def hl(path, quota):
    if quota.left() <= 0: return None
    quota.take()
    req = urllib.request.Request(HL + path, headers=dict(HEADERS, **{'x-rapidapi-key': KEY}))
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            j = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        try: msg = e.read().decode('utf-8')[:300]
        except Exception: msg = ''
        print(f'  ! Highlightly {path} : HTTP {e.code} {msg}', file=sys.stderr)
        if e.code in (401, 403, 429): quota.q['used'] = DAILY_CAP
        return None
    except Exception as e:
        print(f'  ! Highlightly {path} ({e})', file=sys.stderr)
        return None
    plan = j.get('plan') if isinstance(j, dict) else None
    if plan and plan.get('message') and not quota.q.get('plan_noted'):
        print(f'  i formule {plan.get("tier")} : {plan.get("message")}')
        quota.q['plan_noted'] = 1
    return j


def parse_match(m):
    h, a = team_of(m.get('homeTeam')), team_of(m.get('awayTeam'))
    if not h or not a or not m.get('date'): return None
    st = m.get('state') or {}
    d = (st.get('description') or '').lower()
    sc = st.get('score') or {}
    if d in ('postponed', 'suspended', 'cancelled', 'canceled', 'abandoned'): stat = -1
    elif d == 'finished': stat = 3
    elif d in ('in progress', 'end period', 'half time'): stat = 2
    else: stat = 1
    per = st.get('period') or 0
    if d == 'half time': txt = 'Mi-temps'
    elif d == 'end period': txt = f"Fin du {per}{'er' if per == 1 else 'e'} QT" if per else 'Fin de période'
    elif stat == 2: txt = (f"{per}{'er' if per == 1 else 'e'} QT" if per and per <= 4 else (f'Prolongation {per - 4}' if per > 4 else 'En cours'))
    else: txt = ''
    t = P(m['date'].replace('.000Z', 'Z'))
    return {'eid': str(m.get('id')), 't': iso(t), 'h': h, 'a': a, 'stat': stat, 'season': m.get('season'),
            'hs': total(sc.get('homeTeam')), 'as': total(sc.get('awayTeam')), 'txt': txt}


STAT_NAMES = {'min': 'total minutes played', 'pts': 'total points scored', 'reb': 'total rebounds', 'ast': 'total assists',
              'stl': 'total steals', 'blk': 'total blocks', 'tov': 'total turnovers', 'fg3': 'successful 3pt field goals'}


def parse_box(j, h, a):
    arr = j if isinstance(j, list) else (j or {}).get('data') or []
    out = {}
    for i, side in enumerate(arr[:2]):
        t = team_of(side.get('team')) or (h if i == 0 else a)
        rows = []
        for b in side.get('boxScores') or []:
            st = {str(x.get('name', '')).lower(): x.get('value') for x in b.get('statistics') or []}
            g = lambda k: num(st.get(STAT_NAMES[k]))
            m, pts, reb, ast = g('min'), g('pts'), g('reb'), g('ast')
            if m == 0 and pts == 0 and reb == 0 and ast == 0: continue
            name = ((b.get('player') or {}).get('name') or '?').strip()
            rows.append([name, slug(name), '', max(m, 1), pts, reb, ast, g('stl'), g('blk'), g('tov'), g('fg3')])
        if rows: out[t] = rows
    return out


def main():
    now = dt.datetime.now(UTC)
    if not KEY:
        print('Clé HIGHLIGHTLY_KEY absente : ajoute-la dans Settings > Secrets and variables > Actions.')
        return
    cache = load(CACHE, {})
    for k in [k for k in cache if k == '_sched']: cache.pop(k)  # ancien format
    quota = Quota(cache, now)
    old = load(os.path.join(DATA, 'league.json'), {})
    dates = cache.setdefault('_dates', {})      # date ET -> {'at': iso, 'm': [matchs]}
    et_today = (now - dt.timedelta(hours=5)).date()
    D = lambda n: (et_today + dt.timedelta(days=n)).isoformat()

    def fetch_date(d):
        j = hl(f'/matches?league=NBA&date={d}&timezone=America/New_York&limit=100', quota)
        if j is None: return False
        ms = [x for x in (parse_match(m) for m in (j.get('data') or [])) if x]
        dates[d] = {'at': iso(now), 'm': ms}
        print(f'  {d} : {len(ms)} matchs')
        return True

    def age(d): return (now - P(dates[d]['at'])).total_seconds() if d in dates else 1e12

    def live_window(d):
        for m in (dates.get(d) or {}).get('m', []):
            t = P(m['t'])
            if m['stat'] in (1, 2) and t - dt.timedelta(minutes=20) <= now <= t + dt.timedelta(hours=4): return True
        return False

    # 1) ce soir : à chaque passage pendant les matchs, sinon toutes les 3 h
    if live_window(D(0)) or age(D(0)) > 3 * 3600: fetch_date(D(0))
    # 2) la veille : tant qu'un match n'y est pas marqué terminé (toutes les 30 min), sinon une fois
    yd = dates.get(D(-1))
    if not yd or any(m['stat'] in (1, 2) for m in yd['m']) and age(D(-1)) > 800: fetch_date(D(-1))
    # 3) demain et après-demain : toutes les 6 h
    for n in (1, 2):
        if age(D(n)) > 6 * 3600 and quota.left() > RESERVE: fetch_date(D(n))
    # 4) historique : les jours jamais lus, du plus récent au plus ancien
    for n in range(2, BACKFILL_DAYS + 1):
        if D(-n) not in dates and quota.left() > RESERVE + 10: fetch_date(D(-n))

    # 5) liste complète des matchs de la saison (une fois, en ~13 requêtes, reprise si le quota manque)
    seas = next((m.get('season') for n in (0, 1, -1) for m in (dates.get(D(n)) or {}).get('m', []) if m.get('season')), None)
    sl = cache.setdefault('_season', {})
    if seas and sl.get('s') != seas: sl.clear(); sl.update({'s': seas, 'off': 0, 'done': False})
    while seas and not sl.get('done') and quota.left() > RESERVE + 10:
        j = hl(f'/matches?league=NBA&season={seas}&limit=100&offset={sl["off"]}', quota)
        if j is None: break
        data = j.get('data') or []
        for x in (parse_match(m) for m in data):
            if not x: continue
            d = (P(x['t']) - dt.timedelta(hours=5)).date().isoformat()
            if d in dates and d >= D(-BACKFILL_DAYS): continue
            ent = dates.setdefault(d, {'at': iso(now), 'm': []})
            if not any(y['eid'] == x['eid'] for y in ent['m']): ent['m'].append(x)
        tot = ((j.get('pagination') or {}).get('totalCount')) or 0
        sl['off'] += len(data)
        print(f'  saison {seas} : {sl["off"]}/{tot} matchs lus')
        if not data or sl['off'] >= tot: sl['done'] = True; sl['at'] = iso(now)

    # box scores des matchs terminés, du plus récent au plus ancien, sans entamer ce qu'il faut pour ce soir
    allm = {m['eid']: m for d in dates.values() for m in d['m']}
    end_day = now.replace(hour=23, minute=59, second=0)
    tonight = [m for m in allm.values() if m['stat'] in (1, 2) and P(m['t']) - dt.timedelta(minutes=20) <= end_day and P(m['t']) + dt.timedelta(hours=4) >= now]
    if tonight:
        w0 = max(now, min(P(m['t']) for m in tonight) - dt.timedelta(minutes=20))
        w1 = min(end_day, max(P(m['t']) for m in tonight) + dt.timedelta(hours=4))
        live_runs = max(0, int((w1 - w0).total_seconds() // 900) + 1)
    else:
        live_runs = 0
    dyn_reserve = live_runs + 4 + (2 if age(D(1)) > 3 * 3600 else 0)
    todo = sorted([m for m in allm.values() if m['stat'] == 3 and not (cache.get(m['eid']) or {}).get('box')],
                  key=lambda m: m['t'], reverse=True)
    got = 0
    for m in todo:
        if quota.left() <= dyn_reserve: break
        j = hl(f'/box-score/{m["eid"]}', quota)
        if j is None: continue
        box = parse_box(j, m['h'], m['a'])
        if box:
            cache[m['eid']] = {'t': m['t'], 'h': m['h'], 'a': m['a'], 'hs': m['hs'], 'as': m['as'], 'box': box}
            got += 1
        time.sleep(1)
    print(f'{got} box scores lus, {len(todo) - got} encore à récupérer, réserve gardée : {dyn_reserve}, requêtes du jour : {quota.q["used"]}/{DAILY_CAP}')

    # programme
    inj = bref_inj(now, cache)
    ob = odds(now, cache)
    sched = []
    for m in sorted(allm.values(), key=lambda m: m['t']):
        if m['stat'] not in (1, 2) or P(m['t']) < now - dt.timedelta(hours=6) or P(m['t']) > now + dt.timedelta(days=DAYS_AHEAD): continue
        x = {'id': gid(P(m['t']), m['h'], m['a']), 't': m['t'], 'h': m['h'], 'a': m['a'], 'st': 'in' if m['stat'] == 2 else 'pre'}
        if m['stat'] == 2: x['live'] = {'hs': m['hs'], 'as': m['as'], 'txt': m['txt'] or 'En cours'}
        prev = next((g for g in old.get('schedule', []) if g.get('id') == x['id']), None)
        if prev:
            for k in ('wp', 'inj', 'note', 'odds'):
                if prev.get(k): x[k] = prev[k]
        if inj:
            x['inj'] = {k: [{'n': i['n'], 'r': i['r'], 's': i['st']} for i in inj['teams'].get(k, [])] for k in (m['h'], m['a'])}
            x.pop('note', None)
        if ob:
            o = next((e for e in ob['ev'] if e['h'] == m['h'] and e['a'] == m['a'] and e.get('t') and abs((P(e['t']) - P(m['t'])).total_seconds()) < 12 * 3600), None)
            if o:
                x['odds'] = {k: o[k] for k in ('ml', 'sp', 'tot', 'n') if k in o}; x['odds']['at'] = ob['at']
                x['wp'] = {m['h']: round(o['p']['h']), m['a']: round(o['p']['a'])}
        sched.append(x)
    seen_nights = {night(P(m['t'])) for m in allm.values() if P(m['t']) >= now - dt.timedelta(days=KEEP_DAYS)}
    for g in old.get('schedule', []):  # matchs à venir pas encore relus
        if night(P(g['t'])) not in seen_nights and P(g['t']) > now - dt.timedelta(hours=3): sched.append(g)
    sched.sort(key=lambda g: g['t'])

    # résultats : matchs lus + anciens résultats des nuits pas encore relues
    limit = now - dt.timedelta(days=KEEP_DAYS)
    results = [{'t': m['t'], 'h': m['h'], 'a': m['a'], 'hs': m['hs'], 'as': m['as'], 'id': gid(P(m['t']), m['h'], m['a'])}
               for m in allm.values() if m['stat'] == 3 and P(m['t']) >= limit]
    have = {r['id'] for r in results}
    for r in old.get('results', []):
        if r['id'] not in have and night(P(r['t'])) not in seen_nights and P(r['t']) >= limit: results.append(r)
    results.sort(key=lambda r: r['t'], reverse=True)

    # classement : bilans de référence + résultats depuis
    teams = {k: {'v': v[0], 'n': v[1], 'c1': v[2], 'c2': v[3], 'c': v[4], 'dv': v[5]} for k, v in TEAMS.items()}
    base = cache.get('_base')
    if not base:
        base = {'at': BASE_AT, 'wl': {k: [t.get('w', 0), t.get('l', 0)] for k, t in (old.get('teams') or {}).items() if k in TEAMS}}
        cache['_base'] = base
    for k in teams: teams[k]['w'], teams[k]['l'] = base['wl'].get(k, [0, 0])
    for r in results:
        if r['t'] < base['at'] or r['hs'] == r['as']: continue
        w, l = (r['h'], r['a']) if r['hs'] > r['as'] else (r['a'], r['h'])
        teams[w]['w'] += 1; teams[l]['l'] += 1
    wp_ = lambda k: teams[k]['w'] / max(1, teams[k]['w'] + teams[k]['l'])
    for c in ('E', 'O'):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['c'] == c], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['cr'] = i + 1
    for d in set(v[5] for v in TEAMS.values()):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['dv'] == d], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['dr'] = i + 1

    # fiches joueurs : box scores lus + anciennes fiches pour les nuits plus anciennes
    far = now - dt.timedelta(days=SEASON_KEEP_DAYS)
    for k in [k for k, v in cache.items() if not k.startswith('_') and P(v['t']) < far]: cache.pop(k)
    for d in [d for d in dates if d < (et_today - dt.timedelta(days=SEASON_KEEP_DAYS)).isoformat()]: dates.pop(d)
    boxed = [v for k, v in cache.items() if not k.startswith('_')]
    fin = sorted([m for m in allm.values() if m['stat'] == 3], key=lambda m: m['t'], reverse=True)
    reg = set()
    for k in TEAMS:
        n = sum(base['wl'].get(k, [0, 0]))
        mine = [m for m in fin if k in (m['h'], m['a'])]
        reg.update(m['eid'] for m in mine if m['t'] >= base['at'])
        reg.update(m['eid'] for m in [m for m in mine if m['t'] < base['at']][:n])
    regkey = {(allm[e]['t'][:10], allm[e]['h'], allm[e]['a']) for e in reg}
    tot = {}
    prevp = {p.get('s'): p for p in load(os.path.join(DATA, 'players.json'), []) if isinstance(p, dict)}
    players = {}
    for g in sorted(boxed, key=lambda g: g['t'], reverse=True):
        for side, rows in g['box'].items():
            opp = g['a'] if side == g['h'] else g['h']
            home = 1 if side == g['h'] else 0
            us, them = (g['hs'], g['as']) if home else (g['as'], g['hs'])
            isreg = (g['t'][:10], g['h'], g['a']) in regkey
            for r in rows:
                name, s_, ps, m, pts, reb, ast, stl, blk, tov, fg3 = r
                p = players.setdefault(s_, {'s': s_, 'n': name, 't': side, 'p': (prevp.get(s_) or {}).get('p', ''), 'g': []})
                if len(p['g']) < 15:
                    p['g'].append([g['t'], side, opp, home, m, pts, reb, ast, stl, blk, tov, fg3, 1 if us > them else 0, f'{us}-{them}'])
                if isreg:
                    t_ = tot.setdefault(s_, [0] * 9)
                    for i, v in enumerate((1, m, pts, reb, ast, stl, blk, tov, fg3)): t_[i] += v
    boxed_nights = {night(P(g['t'])) + '|' + side for g in boxed for side in g['box']}
    for s_, p in prevp.items():
        olds = [x for x in p.get('g', []) if night(P(x[0])) + '|' + x[1] not in boxed_nights and P(x[0]) >= limit]
        if not olds: continue
        q = players.setdefault(s_, {'s': s_, 'n': p['n'], 't': p.get('t'), 'p': p.get('p', ''), 'g': []})
        q['g'] = sorted(q['g'] + olds, key=lambda x: x[0], reverse=True)[:15]
        q['t'] = q['g'][0][1]

    for s_, t_ in tot.items():
        if s_ in players:
            n = t_[0]
            players[s_]['sa'] = dict(zip(('gp', 'min', 'pts', 'reb', 'ast', 'stl', 'blk', 'tov', 'fg3'),
                                         [n] + [round(v / n, 1) for v in t_[1:]]))
    reg_done = sum(1 for e in reg if (cache.get(e) or {}).get('box'))
    cov = {'done': reg_done, 'total': len(reg), 'season': (sl or {}).get('done', False)}
    season = sorted([[allm[e]['t'], allm[e]['h'], allm[e]['a'], allm[e]['hs'], allm[e]['as']] for e in reg], key=lambda x: x[0])
    b = bref(now, cache)
    if b:
        rows = b['rows']
        last = {}
        for k, r in rows.items(): last.setdefault((k.split()[-1], r[10]), []).append(k)
        hit, miss = 0, []
        for p in players.values():
            k = nk(p['n'])
            if k not in rows:
                c_ = last.get((k.split()[-1] if k else '', p['t'])) or []
                k = c_[0] if len(c_) == 1 else None
            if k:
                p['sa'] = dict(zip(('gp', 'min', 'pts', 'reb', 'ast', 'stl', 'blk', 'tov', 'fg3'), rows[k][:9]))
                hit += 1
            else:
                p.pop('sa', None)
                miss.append(p['n'])
        print(f'Moyennes de saison : {hit} joueurs reliés, {len(miss)} sans correspondance' + (f' ({", ".join(miss[:12])})' if miss else ''))
        cov = {'src': 'bref', 'at': b['at']}
        if inj:  # stats de saison des absents, même sans fiche sur le site
            for tm_, lst in inj['teams'].items():
                for i in lst:
                    k = nk(i['n'])
                    if k not in rows:
                        c_ = last.get((k.split()[-1] if k else '', tm_)) or []
                        k = c_[0] if len(c_) == 1 else None
                    if k: i['sa'] = rows[k][:3]
    plist = sorted(players.values(), key=lambda p: p['n'])
    idx = {p['s']: i for i, p in enumerate(plist)}
    tg = {}
    for g in sorted(boxed, key=lambda g: g['t']):
        if (g['t'][:10], g['h'], g['a']) not in regkey: continue
        for side, rws in g['box'].items():
            home = 1 if side == g['h'] else 0
            us, them = (g['hs'], g['as']) if home else (g['as'], g['hs'])
            tg.setdefault(side, []).append([g['t'], g['a'] if home else g['h'], home, us, them, sorted(idx[r[1]] for r in rws if r[1] in idx and r[3] > 0)])
    league = {'teams': teams, 'schedule': sched, 'results': results, 'source': 'Highlightly', 'cov': cov, 'season': season, 'tg': tg}
    if inj: league['inj'] = {'at': inj['at'], 'teams': inj['teams']}
    if ob: league['odds_at'] = ob['at']
    body = json.dumps(league, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    oldbody = json.dumps({k: v for k, v in old.items() if k != 'updated'}, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    rows = [json.dumps(p, ensure_ascii=False, separators=(',', ':')) for p in plist]
    pbody = '[\n' + ',\n'.join(rows) + '\n]\n'
    try:
        with open(os.path.join(DATA, 'players.json')) as f: oldp = f.read()
    except Exception:
        oldp = ''
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, 'w') as f:
        f.write('{\n' + ',\n'.join(json.dumps(k) + ':' + json.dumps(v, ensure_ascii=False, separators=(',', ':')) for k, v in cache.items()) + '\n}\n')
    if body == oldbody and pbody == oldp:
        print('Rien de neuf.')
        return
    league['updated'] = iso(now)
    with open(os.path.join(DATA, 'league.json'), 'w') as f: json.dump(league, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(DATA, 'players.json'), 'w') as f: f.write(pbody)
    print(f'Écrit : {len(results)} résultats, {len(sched)} matchs à venir, {len(players)} joueurs.')


if __name__ == '__main__':
    main()
