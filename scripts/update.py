#!/usr/bin/env python3
"""Robot de mise à jour de Parquet.

Récupère les données publiques d'ESPN (programme, scores, box scores,
classement, infirmerie) et écrit data/league.json et data/players.json
au format lu par index.html. Aucune dépendance : bibliothèque standard.

Lancé toutes les 10 minutes par .github/workflows/update.yml.
"""
import json, os, re, sys, time, unicodedata, urllib.request, urllib.error
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'cache', 'games.json')
BASE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba'
STAND_URL = 'https://site.api.espn.com/apis/v2/sports/basketball/nba/standings'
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


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (parquet-bot)", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:
            print(f'  ! {url} ({e}), essai {i + 1}/{tries}', file=sys.stderr)
            time.sleep(2 + 3 * i)
    return None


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


def main():
    now = dt.datetime.now(UTC)
    et = now - dt.timedelta(hours=5)
    d0 = (et - dt.timedelta(days=DAYS_BACK)).strftime('%Y%m%d')
    d1 = (et + dt.timedelta(days=DAYS_AHEAD)).strftime('%Y%m%d')
    sb = get(f'{BASE}/scoreboard?dates={d0}-{d1}&limit=1000')
    if not sb or 'events' not in sb:
        print('Programme ESPN indisponible : rien n\'est modifié.')
        return
    cache = load(CACHE, {})
    old = load(os.path.join(DATA, 'league.json'), {})
    events = []
    for ev in sb.get('events') or []:
        try:
            c = (ev.get('competitions') or [{}])[0]
            comp = {x.get('homeAway'): x for x in c.get('competitors') or []}
            h, a = ab(comp['home']['team']['abbreviation']), ab(comp['away']['team']['abbreviation'])
            if h not in TEAMS or a not in TEAMS: continue
            stt = (c.get('status') or ev.get('status') or {})
            ty = stt.get('type') or {}
            t = P(ev.get('date') or c.get('date'))
            events.append({'eid': str(ev['id']), 't': t, 'h': h, 'a': a,
                           'state': ty.get('state', 'pre'), 'done': bool(ty.get('completed')),
                           'hs': num(comp['home'].get('score')), 'as': num(comp['away'].get('score')),
                           'detail': ty.get('shortDetail') or ty.get('detail') or '',
                           'clock': stt.get('displayClock') or '', 'period': stt.get('period') or 0,
                           'name': ty.get('name') or ''})
        except Exception as e:
            print('  ! match illisible', e, file=sys.stderr)
    print(f'{len(events)} matchs dans la fenêtre {d0}-{d1}')

    # box scores des matchs terminés (une seule fois) et des matchs en cours
    fetched = 0
    for e in events:
        if e['name'] in ('STATUS_POSTPONED', 'STATUS_CANCELED'): continue
        k = e['eid']
        if e['done'] and k in cache and cache[k].get('box'):
            continue
        if not e['done'] and e['state'] != 'in':
            continue
        summ = get(f'{BASE}/summary?event={k}')
        fetched += 1
        time.sleep(0.25)
        if not summ: continue
        box = parse_box(summ)
        if e['done']:
            cache[k] = {'t': iso(e['t']), 'h': e['h'], 'a': e['a'], 'hs': e['hs'], 'as': e['as'], 'box': box}
        else:
            e['box'] = box
    print(f'{fetched} box scores lus')

    # probabilités ESPN pour les matchs des 36 prochaines heures
    sched = []
    for e in sorted(events, key=lambda x: x['t']):
        if e['done'] or e['name'] in ('STATUS_POSTPONED', 'STATUS_CANCELED'): continue
        x = {'id': gid(e['t'], e['h'], e['a']), 't': iso(e['t']), 'h': e['h'], 'a': e['a'], 'st': e['state']}
        if e['state'] == 'in':
            x['live'] = {'hs': e['hs'], 'as': e['as'], 'txt': e['detail']}
        if e['state'] == 'pre' and e['t'] - now < dt.timedelta(hours=36):
            summ = get(f'{BASE}/summary?event={e["eid"]}')
            time.sleep(0.25)
            wp = predictor(summ or {}, e['h'], e['a'])
            if wp: x['wp'] = wp
        if not x.get('wp'):
            prev = next((g for g in old.get('schedule', []) if g.get('id') == x['id'] and g.get('wp')), None)
            if prev: x['wp'] = prev['wp']
        sched.append(x)

    # infirmerie
    inj = {}
    ij = get(f'{BASE}/injuries')
    full = {f'{v[0]} {v[1]}'.lower(): k for k, v in TEAMS.items()}
    full.update({'la clippers': 'LAC', 'los angeles clippers': 'LAC', 'los angeles lakers': 'LAL', 'philadelphia 76ers': 'PHI',
                 'new orleans pelicans': 'NOP'})
    for tm in (ij or {}).get('injuries') or []:
        k = full.get((tm.get('displayName') or '').lower()) or ab((tm.get('team') or {}).get('abbreviation'))
        if k not in TEAMS: continue
        lst = []
        for it in tm.get('injuries') or []:
            nm = (it.get('athlete') or {}).get('displayName')
            if not nm: continue
            det = it.get('details') or {}
            typ = (det.get('type') or '').strip()
            loc = (det.get('location') or det.get('side') or '').strip()
            r = BODY.get(typ.lower(), typ)
            st = STATUS.get((it.get('status') or det.get('fantasyStatus', {}).get('description') or '').lower(), it.get('status') or '')
            lst.append({'n': nm, 'r': r, 's': st})
        inj[k] = lst
    if ij:
        for x in sched:
            if x['t'] and P(x['t']) - now < dt.timedelta(hours=48):
                x['inj'] = {x['h']: inj.get(x['h'], []), x['a']: inj.get(x['a'], [])}

    # classement
    teams = {k: {'v': v[0], 'n': v[1], 'c1': v[2], 'c2': v[3], 'c': v[4], 'dv': v[5]} for k, v in TEAMS.items()}
    stj = get(STAND_URL)
    got = 0
    for conf in (stj or {}).get('children') or []:
        for en in (conf.get('standings') or {}).get('entries') or []:
            k = ab((en.get('team') or {}).get('abbreviation'))
            if k not in teams: continue
            s = {x.get('name') or x.get('type'): x for x in en.get('stats') or []}
            val = lambda n: (s.get(n) or {}).get('value')
            if val('wins') is None: continue
            teams[k].update({'w': int(val('wins')), 'l': int(val('losses') or 0)})
            if val('playoffSeed'): teams[k]['cr'] = int(val('playoffSeed'))
            got += 1
    if got < 30:  # on garde l'ancien bilan si ESPN n'a pas répondu
        for k, t in (old.get('teams') or {}).items():
            if k in teams and 'w' not in teams[k] and 'w' in t:
                teams[k].update({x: t[x] for x in ('w', 'l', 'cr') if x in t})
    wp_ = lambda k: teams[k].get('w', 0) / max(1, teams[k].get('w', 0) + teams[k].get('l', 0))
    for c in ('E', 'O'):
        L = sorted([k for k in teams if teams[k]['c'] == c], key=lambda k: (teams[k].get('cr', 99), -wp_(k)))
        if any('cr' not in teams[k] for k in L):
            L = sorted(L, key=lambda k: -wp_(k))
            for i, k in enumerate(L): teams[k]['cr'] = i + 1
    for d in set(v[5] for v in TEAMS.values()):
        L = sorted([k for k in teams if teams[k]['dv'] == d], key=lambda k: (-wp_(k), teams[k].get('cr', 99)))
        for i, k in enumerate(L): teams[k]['dr'] = i + 1

    # nettoyage du cache, résultats et fiches joueurs
    limit = now - dt.timedelta(days=KEEP_DAYS)
    cache = {k: v for k, v in cache.items() if P(v['t']) >= limit}
    games = sorted(cache.values(), key=lambda g: g['t'], reverse=True)
    results = [{'t': g['t'], 'h': g['h'], 'a': g['a'], 'hs': g['hs'], 'as': g['as'], 'id': gid(P(g['t']), g['h'], g['a'])} for g in games]
    players = {}
    for g in games:
        for side, rows in g['box'].items():
            opp = g['a'] if side == g['h'] else g['h']
            home = 1 if side == g['h'] else 0
            us, them = (g['hs'], g['as']) if home else (g['as'], g['hs'])
            for r in rows:
                name, s, ps, m, pts, reb, ast, stl, blk, tov, fg3 = r
                p = players.setdefault(s, {'s': s, 'n': name, 't': side, 'p': ps, 'g': []})
                if len(p['g']) < 15:
                    p['g'].append([g['t'], side, opp, home, m, pts, reb, ast, stl, blk, tov, fg3, 1 if us > them else 0, f'{us}-{them}'])
                if not p['p'] and ps: p['p'] = ps

    league = {'teams': teams, 'schedule': sched, 'results': results, 'source': 'ESPN'}
    body = json.dumps(league, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    oldbody = json.dumps({k: v for k, v in old.items() if k != 'updated'}, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    rows = [json.dumps(p, ensure_ascii=False, separators=(',', ':')) for p in sorted(players.values(), key=lambda p: p['n'])]
    pbody = '[\n' + ',\n'.join(rows) + '\n]\n'
    try:
        with open(os.path.join(DATA, 'players.json')) as f: oldp = f.read()
    except Exception:
        oldp = ''
    if body == oldbody and pbody == oldp:
        print('Rien de neuf.')
        return
    league['updated'] = iso(now)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, 'w') as f: json.dump(cache, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(DATA, 'league.json'), 'w') as f: json.dump(league, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(DATA, 'players.json'), 'w') as f: f.write(pbody)
    print(f'Écrit : {len(results)} résultats, {len(sched)} matchs à venir, {len(players)} joueurs, {got} équipes au classement.')


if __name__ == '__main__':
    main()
