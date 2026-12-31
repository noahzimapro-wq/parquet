#!/usr/bin/env python3
"""Robot de mise à jour de Parquet.

Récupère les données d'API-NBA (API-Sports) avec la clé APISPORTS_KEY :
calendrier et scores de la saison, box scores des joueurs. Le classement est
recalculé à partir des résultats. Le robot surveille son quota (100 requêtes
par jour en formule gratuite) et remplit l'historique petit à petit.
Écrit data/league.json et data/players.json au format lu par index.html.
"""
import json, os, re, sys, time, unicodedata, urllib.request, urllib.error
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


HEADERS = {"User-Agent": "parquet-bot (+https://github.com/noahzimapro-wq/parquet)", "Accept": "application/json"}


def get(url, tries=2, timeout=30, headers=None):
    h = dict(HEADERS, **(headers or {}))
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            print(f'  ! {url.split("?")[0]} ({e}), essai {i + 1}/{tries}', file=sys.stderr)
            time.sleep(2 + 3 * i)
    return None


API = 'https://v2.nba.api-sports.io'
KEY = os.environ.get('APISPORTS_KEY', '').strip()
QUOTA = {'left': None, 'used': 0}


def api(path):
    """Une requête API-NBA ; met à jour le quota restant d'après les en-têtes."""
    if QUOTA['left'] is not None and QUOTA['left'] <= 3:
        return None
    req = urllib.request.Request(API + path, headers=dict(HEADERS, **{'x-apisports-key': KEY}))
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            QUOTA['used'] += 1
            left = r.headers.get('x-ratelimit-requests-remaining')
            if left is not None and str(left).lstrip('-').isdigit(): QUOTA['left'] = int(left)
            j = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print(f'  ! API-NBA {path.split("?")[0]} ({e})', file=sys.stderr)
        return None
    err = j.get('errors')
    if err:
        print(f'  ! API-NBA {path} : {err}', file=sys.stderr)
        if isinstance(err, dict) and any(k in err for k in ('requests', 'rateLimit', 'token', 'access', 'plan')):
            QUOTA['left'] = 0
        return None
    return j.get('response') or []


def slug(n):
    n = unicodedata.normalize('NFD', n)
    n = ''.join(c for c in n if unicodedata.category(c) != 'Mn').lower()
    return re.sub(r'\s+', '-', re.sub(r'[^a-z ]', '', n).strip())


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


# ---------- lecture d'un match (summary) ----------
def parse_box(summ):
    out = {}
    for side in (summ.get('boxscore') or {}).get('players') or []:
        t = ab((side.get('team') or {}).get('abbreviation'))
        rows = []
        for st in side.get('statistics') or []:
            labels = [str(x).upper() for x in (st.get('labels') or st.get('names') or [])]
            keys = [str(x) for x in (st.get('keys') or [])]
            def idx(lab, key):
                if lab in labels: return labels.index(lab)
                for i, k in enumerate(keys):
                    if k == key or k.startswith(key): return i
                return None
            I = {k: idx(*v) for k, v in {'min': ('MIN', 'minutes'), 'pts': ('PTS', 'points'), 'reb': ('REB', 'rebounds'),
                 'ast': ('AST', 'assists'), 'stl': ('STL', 'steals'), 'blk': ('BLK', 'blocks'), 'tov': ('TO', 'turnovers'),
                 'fg3': ('3PT', 'threePointFieldGoalsMade')}.items()}
            for a in st.get('athletes') or []:
                s = a.get('stats') or []
                if a.get('didNotPlay') or not s: continue
                g = lambda k: s[I[k]] if I[k] is not None and I[k] < len(s) else '0'
                m = mins(g('min'))
                if m == 0 and num(g('pts')) == 0 and num(g('reb')) == 0 and num(g('ast')) == 0: continue
                ath = a.get('athlete') or {}
                name = ath.get('displayName') or ath.get('shortName') or '?'
                rows.append([name, slug(name), pos((ath.get('position') or {}).get('abbreviation')), max(m, 1),
                             num(g('pts')), num(g('reb')), num(g('ast')), num(g('stl')), num(g('blk')), num(g('tov')), num(g('fg3'))])
        if t and rows: out[t] = rows
    return out


def predictor(summ, h, a):
    pr = summ.get('predictor') or {}
    try:
        hp = float((pr.get('homeTeam') or {}).get('gameProjection'))
        ap = float((pr.get('awayTeam') or {}).get('gameProjection') or (100 - hp))
        if 0 < hp < 100: return {h: round(hp, 1), a: round(ap, 1)}
    except Exception:
        pass
    return None


def season_of(now):
    return now.year if now.month >= 9 else now.year - 1


def box_rows(resp):
    out = {}
    for x in resp or []:
        t = ab((x.get('team') or {}).get('code'))
        if t not in TEAMS: continue
        m = mins(x.get('min'))
        pts, reb, ast = num(x.get('points')), num(x.get('totReb')), num(x.get('assists'))
        if m == 0 and pts == 0 and reb == 0 and ast == 0: continue
        pl = x.get('player') or {}
        name = f"{pl.get('firstname') or ''} {pl.get('lastname') or ''}".strip() or '?'
        out.setdefault(t, []).append([name, slug(name), pos(x.get('pos')), max(m, 1), pts, reb, ast, num(x.get('steals')),
                                      num(x.get('blocks')), num(x.get('turnovers')), num(x.get('tpm'))])
    return out


LIVE_TXT = {'Q1': '1er QT', 'Q2': '2e QT', 'Q3': '3e QT', 'Q4': '4e QT'}


def main():
    now = dt.datetime.now(UTC)
    if not KEY:
        print('Clé APISPORTS_KEY absente : ajoute-la dans Settings > Secrets and variables > Actions.')
        return
    cache = load(CACHE, {})
    old = load(os.path.join(DATA, 'league.json'), {})
    sc = cache.get('_sched') or {}
    games = sc.get('games') or []

    def in_window():
        for g in games:
            t = P(g[1])
            if g[4] != 3 and t - dt.timedelta(minutes=20) <= now <= t + dt.timedelta(hours=4): return True
        return False

    age = (now - P(sc.get('at', '2000-01-01T00:00:00Z'))).total_seconds()
    # le calendrier complet (1 requête) : toutes les 3 h, ou à chaque passage pendant les matchs
    if not games or age > 3 * 3600 or (in_window() and age > 600):
        season = season_of(now)
        resp = api(f'/games?season={season}&league=standard')
        if resp is not None:
            ng = []
            for g in resp:
                tm = g.get('teams') or {}
                h, a = ab((tm.get('home') or {}).get('code')), ab((tm.get('visitors') or {}).get('code'))
                if h not in TEAMS or a not in TEAMS: continue
                start = ((g.get('date') or {}).get('start'))
                if not start: continue
                st = g.get('status') or {}
                scs = g.get('scores') or {}
                per = (g.get('periods') or {}).get('current') or 0
                txt = ('Mi-temps' if st.get('halftime') else
                       f"{LIVE_TXT.get(f'Q{per}', f'Prolongation {per - 4}' if per > 4 else '')}{' · ' + st['clock'] if st.get('clock') else ''}")
                ng.append([str(g.get('id')), iso(P(start.replace('.000Z', 'Z'))), h, a, int(st.get('short') or 1),
                           num((scs.get('home') or {}).get('points')), num((scs.get('visitors') or {}).get('points')),
                           txt.strip(' ·'), int(g.get('stage') or 2)])
            if ng:
                games = ng
                sc = {'at': iso(now), 'games': games, 'season': season}
                cache['_sched'] = sc
                print(f'Calendrier API-NBA : {len(games)} matchs (saison {season})')
    if not games:
        print('Calendrier indisponible : rien n\'est modifié.')
        return

    lo, hi = now - dt.timedelta(days=DAYS_BACK), now + dt.timedelta(days=DAYS_AHEAD)
    G = [{'eid': g[0], 't': P(g[1]), 'h': g[2], 'a': g[3], 'stat': g[4], 'hs': g[5], 'as': g[6], 'txt': g[7],
          'stage': g[8] if len(g) > 8 else 2} for g in games]
    events = sorted([e for e in G if lo <= e['t'] <= hi], key=lambda e: e['t'])

    # box scores des matchs terminés : du plus récent au plus ancien, en gardant une réserve de quota
    todo = [e for e in sorted(events, key=lambda e: e['t'], reverse=True)
            if e['stat'] == 3 and not (e['eid'] in cache and cache[e['eid']].get('box'))]
    reserve = 25
    fetched = 0
    for e in todo:
        if QUOTA['left'] is not None and QUOTA['left'] <= reserve: break
        if fetched >= 30: break
        resp = api(f'/players/statistics?game={e["eid"]}')
        fetched += 1
        if resp is None: continue
        box = box_rows(resp)
        if box:
            cache[e['eid']] = {'t': iso(e['t']), 'h': e['h'], 'a': e['a'], 'hs': e['hs'], 'as': e['as'], 'box': box}
        time.sleep(6.5)  # 10 requêtes par minute au maximum en formule gratuite
    print(f'{fetched} box scores lus, {len(todo) - fetched} encore à récupérer, quota restant : {QUOTA["left"]}')

    sched = []
    for e in events:
        if e['stat'] == 3: continue
        x = {'id': gid(e['t'], e['h'], e['a']), 't': iso(e['t']), 'h': e['h'], 'a': e['a'], 'st': 'in' if e['stat'] == 2 else 'pre'}
        if e['stat'] == 2:
            x['live'] = {'hs': e['hs'], 'as': e['as'], 'txt': e['txt'] or 'En cours'}
        prev = next((g for g in old.get('schedule', []) if g.get('id') == x['id']), None)
        if prev:
            for k in ('wp', 'inj', 'note'):
                if prev.get(k): x[k] = prev[k]
        sched.append(x)

    # classement recalculé sur les matchs de saison régulière terminés
    teams = {k: {'v': v[0], 'n': v[1], 'c1': v[2], 'c2': v[3], 'c': v[4], 'dv': v[5], 'w': 0, 'l': 0} for k, v in TEAMS.items()}
    for e in G:
        if e['stat'] != 3 or e['stage'] != 2 or e['hs'] == e['as']: continue
        w, l = (e['h'], e['a']) if e['hs'] > e['as'] else (e['a'], e['h'])
        teams[w]['w'] += 1; teams[l]['l'] += 1
    wp_ = lambda k: teams[k]['w'] / max(1, teams[k]['w'] + teams[k]['l'])
    for c in ('E', 'O'):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['c'] == c], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['cr'] = i + 1
    for d in set(v[5] for v in TEAMS.values()):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['dv'] == d], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['dr'] = i + 1

    # résultats et fiches joueurs
    limit = now - dt.timedelta(days=KEEP_DAYS)
    cache = {k: v for k, v in cache.items() if k == '_sched' or P(v['t']) >= limit}
    boxed = {k: v for k, v in cache.items() if k != '_sched'}
    results = []
    for e in sorted(G, key=lambda e: e['t'], reverse=True):
        if e['stat'] == 3 and e['t'] >= limit:
            results.append({'t': iso(e['t']), 'h': e['h'], 'a': e['a'], 'hs': e['hs'], 'as': e['as'], 'id': gid(e['t'], e['h'], e['a'])})
    prevp = {p.get('s'): p for p in load(os.path.join(DATA, 'players.json'), []) if isinstance(p, dict)}
    players = {}
    for g in sorted(boxed.values(), key=lambda g: g['t'], reverse=True):
        for side, rows in g['box'].items():
            opp = g['a'] if side == g['h'] else g['h']
            home = 1 if side == g['h'] else 0
            us, them = (g['hs'], g['as']) if home else (g['as'], g['hs'])
            for r in rows:
                name, s_, ps, m, pts, reb, ast, stl, blk, tov, fg3 = r
                p = players.setdefault(s_, {'s': s_, 'n': name, 't': side, 'p': ps or (prevp.get(s_) or {}).get('p') or '', 'g': []})
                if len(p['g']) < 15:
                    p['g'].append([g['t'], side, opp, home, m, pts, reb, ast, stl, blk, tov, fg3, 1 if us > them else 0, f'{us}-{them}'])
                if not p['p'] and ps: p['p'] = ps
    # tant que l'historique n'est pas complet, on complète avec les anciennes fiches
    first = min((night(P(g['t'])) for g in boxed.values()), default=None)
    for s_, p in prevp.items():
        olds = [x for x in p.get('g', []) if not first or night(P(x[0])) < first]
        if not olds: continue
        q = players.setdefault(s_, {'s': s_, 'n': p['n'], 't': p.get('t'), 'p': p.get('p', ''), 'g': []})
        have = {x[0][:13] for x in q['g']}
        q['g'] = sorted(q['g'] + [x for x in olds if x[0][:13] not in have], key=lambda x: x[0], reverse=True)[:15]

    league = {'teams': teams, 'schedule': sched, 'results': results, 'source': 'API-NBA'}
    body = json.dumps(league, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    oldbody = json.dumps({k: v for k, v in old.items() if k != 'updated'}, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    rows = [json.dumps(p, ensure_ascii=False, separators=(',', ':')) for p in sorted(players.values(), key=lambda p: p['n'])]
    pbody = '[\n' + ',\n'.join(rows) + '\n]\n'
    try:
        with open(os.path.join(DATA, 'players.json')) as f: oldp = f.read()
    except Exception:
        oldp = ''
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, 'w') as f: json.dump(cache, f, ensure_ascii=False, separators=(',', ':'))
    print(f'Requêtes utilisées : {QUOTA["used"]}')
    if body == oldbody and pbody == oldp:
        print('Rien de neuf.')
        return
    league['updated'] = iso(now)
    with open(os.path.join(DATA, 'league.json'), 'w') as f: json.dump(league, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(DATA, 'players.json'), 'w') as f: f.write(pbody)
    print(f'Écrit : {len(results)} résultats, {len(sched)} matchs à venir, {len(players)} joueurs.')


if __name__ == '__main__':
    main()
