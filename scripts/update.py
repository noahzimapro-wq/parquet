#!/usr/bin/env python3
"""Robot de mise à jour de Parquet.

Récupère les données publiques de NBA.com (programme de la saison, scores en
direct, box scores, cotes) et écrit data/league.json et data/players.json au
format lu par index.html. Le classement est recalculé à partir des résultats.
L'infirmerie vient d'ESPN quand ESPN répond. Aucune dépendance.

Lancé toutes les 10 minutes par .github/workflows/update.yml.
"""
import json, os, re, sys, time, unicodedata, urllib.request, urllib.error
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'cache', 'games.json')
BASE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba'
NBA = 'https://cdn.nba.com/static/json'
SCHED_EVERY = 3600  # le calendrier complet (lourd) n'est relu qu'une fois par heure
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


HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
           "Accept": "application/json, text/plain, */*", "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
           "Accept-Encoding": "gzip, deflate", "Cache-Control": "no-cache", "Pragma": "no-cache"}


def get(url, tries=3, timeout=40):
    import gzip, zlib
    h = dict(HEADERS)
    if 'nba.com' in url:
        h.update({"Origin": "https://www.nba.com", "Referer": "https://www.nba.com/"})
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                enc = (r.headers.get('Content-Encoding') or '').lower()
                if enc == 'gzip' or raw[:2] == b'\x1f\x8b': raw = gzip.decompress(raw)
                elif enc == 'deflate': raw = zlib.decompress(raw)
                return json.loads(raw.decode('utf-8'))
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


def dur(v):
    m = re.match(r'PT(\d+)M', str(v or ''))
    return int(m.group(1)) if m else mins(v)


FR_STATUS = [(r'^Q(\d) (\d+:\d+)', lambda m: f"{m.group(1)}{'er' if m.group(1) == '1' else 'e'} QT · {m.group(2)}"),
             (r'^End Q(\d)', lambda m: f"Fin du {m.group(1)}{'er' if m.group(1) == '1' else 'e'} QT"),
             (r'^Half', lambda m: 'Mi-temps'), (r'^OT(\d*) (\d+:\d+)', lambda m: f"Prolongation {m.group(1)} · {m.group(2)}".replace('  ', ' ')),
             (r'^Final', lambda m: 'Terminé')]


def fr_status(t):
    t = (t or '').strip()
    for pat, f in FR_STATUS:
        m = re.match(pat, t)
        if m: return f(m)
    return t or 'En cours'


def nba_box(bx):
    out = {}
    g = (bx or {}).get('game') or {}
    for side in ('homeTeam', 'awayTeam'):
        tm = g.get(side) or {}
        t = ab(tm.get('teamTricode'))
        rows = []
        for p in tm.get('players') or []:
            st = p.get('statistics') or {}
            if str(p.get('played', '1')) != '1': continue
            m = dur(st.get('minutes') or st.get('minutesCalculated'))
            pts, reb, ast = num(st.get('points')), num(st.get('reboundsTotal')), num(st.get('assists'))
            if m == 0 and pts == 0 and reb == 0 and ast == 0: continue
            name = p.get('name') or f"{p.get('firstName', '')} {p.get('familyName', '')}".strip()
            rows.append([name, slug(name), pos(p.get('position')), max(m, 1), pts, reb, ast, num(st.get('steals')),
                         num(st.get('blocks')), num(st.get('turnovers')), num(st.get('threePointersMade'))])
        if t and rows: out[t] = rows
    return out


def odds_wp(od):
    res = {}
    for g in (od or {}).get('games') or []:
        try:
            for mk in g.get('markets') or []:
                if str(mk.get('name')).lower() not in ('2way', 'moneyline'): continue
                hs, as_ = [], []
                for bk in mk.get('books') or []:
                    oc = {o.get('type'): float(o.get('odds')) for o in bk.get('outcomes') or [] if o.get('odds')}
                    if oc.get('home', 0) > 1 and oc.get('away', 0) > 1:
                        hs.append(1 / oc['home']); as_.append(1 / oc['away'])
                if hs:
                    h, a = sum(hs) / len(hs), sum(as_) / len(as_)
                    res[str(g.get('gameId'))] = (round(100 * h / (h + a), 1), round(100 * a / (h + a), 1))
                    break
        except Exception:
            pass
    return res


def main():
    now = dt.datetime.now(UTC)
    cache = load(CACHE, {})
    old = load(os.path.join(DATA, 'league.json'), {})

    # calendrier de la saison (relu au plus une fois par heure)
    sc = cache.get('_sched') or {}
    if not sc.get('games') or (now - P(sc.get('at', '2000-01-01T00:00:00Z'))).total_seconds() > SCHED_EVERY:
        sj = get(f'{NBA}/staticData/scheduleLeagueV2.json', timeout=90)
        games = []
        for day in ((sj or {}).get('leagueSchedule') or {}).get('gameDates') or []:
            for g in day.get('games') or []:
                gid_ = str(g.get('gameId') or '')
                if not gid_[:3] in ('002', '004', '005', '006'): continue
                h, a = ab((g.get('homeTeam') or {}).get('teamTricode')), ab((g.get('awayTeam') or {}).get('teamTricode'))
                if h not in TEAMS or a not in TEAMS or not g.get('gameDateTimeUTC'): continue
                games.append([gid_, iso(P(g['gameDateTimeUTC'])), h, a, int(g.get('gameStatus') or 1),
                              num((g.get('homeTeam') or {}).get('score')), num((g.get('awayTeam') or {}).get('score')),
                              g.get('gameStatusText') or ''])
        if games:
            sc = {'at': iso(now), 'games': games}
            cache['_sched'] = sc
            print(f'Calendrier NBA relu : {len(games)} matchs')
        elif not sc.get('games'):
            print('Calendrier NBA indisponible : rien n\'est modifié.')
            return
    G = {g[0]: {'eid': g[0], 't': P(g[1]), 'h': g[2], 'a': g[3], 'stat': g[4], 'hs': g[5], 'as': g[6], 'txt': g[7]} for g in sc['games']}

    # scores du jour en direct
    tb = get(f'{NBA}/liveData/scoreboard/todaysScoreboard_00.json')
    for g in ((tb or {}).get('scoreboard') or {}).get('games') or []:
        e = G.get(str(g.get('gameId')))
        if not e: continue
        e.update({'stat': int(g.get('gameStatus') or e['stat']), 'hs': num((g.get('homeTeam') or {}).get('score')),
                  'as': num((g.get('awayTeam') or {}).get('score')), 'txt': g.get('gameStatusText') or e['txt']})
    lo, hi = now - dt.timedelta(days=DAYS_BACK), now + dt.timedelta(days=DAYS_AHEAD)
    events = sorted([e for e in G.values() if lo <= e['t'] <= hi], key=lambda e: e['t'])
    print(f'{len(events)} matchs dans la fenêtre')

    # box scores : matchs terminés (une fois) et matchs en cours
    fetched = 0
    for e in events:
        if 'PPD' in e['txt'].upper(): continue
        done, live = e['stat'] == 3, e['stat'] == 2
        if done and e['eid'] in cache and cache[e['eid']].get('box'): continue
        if not done and not live: continue
        bx = get(f'{NBA}/liveData/boxscore/boxscore_{e["eid"]}.json')
        fetched += 1
        time.sleep(0.2)
        if not bx: continue
        box = nba_box(bx)
        if done and box:
            cache[e['eid']] = {'t': iso(e['t']), 'h': e['h'], 'a': e['a'], 'hs': e['hs'], 'as': e['as'], 'box': box}
    print(f'{fetched} box scores lus')

    # cotes du jour -> probabilités implicites
    wpc = odds_wp(get(f'{NBA}/liveData/odds/odds_todaysGames.json'))
    sched = []
    for e in events:
        if e['stat'] == 3 or 'PPD' in e['txt'].upper(): continue
        x = {'id': gid(e['t'], e['h'], e['a']), 't': iso(e['t']), 'h': e['h'], 'a': e['a'], 'st': 'in' if e['stat'] == 2 else 'pre'}
        if e['stat'] == 2:
            x['live'] = {'hs': e['hs'], 'as': e['as'], 'txt': fr_status(e['txt'])}
        if e['eid'] in wpc:
            x['wp'] = {e['h']: wpc[e['eid']][0], e['a']: wpc[e['eid']][1]}
        else:
            prev = next((g for g in old.get('schedule', []) if g.get('id') == x['id'] and g.get('wp')), None)
            if prev: x['wp'] = prev['wp']
        sched.append(x)

    # infirmerie (ESPN, si disponible)
    ij = get(f'{BASE}/injuries', tries=1)
    if ij:
        inj = {}
        full = {f'{v[0]} {v[1]}'.lower(): k for k, v in TEAMS.items()}
        full.update({'la clippers': 'LAC', 'los angeles clippers': 'LAC', 'philadelphia 76ers': 'PHI', 'new orleans pelicans': 'NOP'})
        for tm in ij.get('injuries') or []:
            k = full.get((tm.get('displayName') or '').lower()) or ab((tm.get('team') or {}).get('abbreviation'))
            if k not in TEAMS: continue
            lst = []
            for it in tm.get('injuries') or []:
                nm = (it.get('athlete') or {}).get('displayName')
                if not nm: continue
                typ = ((it.get('details') or {}).get('type') or '').strip()
                lst.append({'n': nm, 'r': BODY.get(typ.lower(), typ), 's': STATUS.get((it.get('status') or '').lower(), it.get('status') or '')})
            inj[k] = lst
        for x in sched:
            if P(x['t']) - now < dt.timedelta(hours=48):
                x['inj'] = {x['h']: inj.get(x['h'], []), x['a']: inj.get(x['a'], [])}
    else:
        for x in sched:
            prev = next((g for g in old.get('schedule', []) if g.get('id') == x['id'] and g.get('inj')), None)
            if prev: x['inj'] = prev['inj']

    # classement recalculé sur tous les matchs de saison régulière terminés
    teams = {k: {'v': v[0], 'n': v[1], 'c1': v[2], 'c2': v[3], 'c': v[4], 'dv': v[5], 'w': 0, 'l': 0} for k, v in TEAMS.items()}
    for e in G.values():
        if e['stat'] != 3 or not e['eid'].startswith('002') or e['hs'] == e['as']: continue
        w, l = (e['h'], e['a']) if e['hs'] > e['as'] else (e['a'], e['h'])
        teams[w]['w'] += 1; teams[l]['l'] += 1
    wp_ = lambda k: teams[k]['w'] / max(1, teams[k]['w'] + teams[k]['l'])
    for c in ('E', 'O'):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['c'] == c], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['cr'] = i + 1
    for d in set(v[5] for v in TEAMS.values()):
        for i, k in enumerate(sorted([k for k in teams if teams[k]['dv'] == d], key=lambda k: (-wp_(k), -teams[k]['w']))):
            teams[k]['dr'] = i + 1

    # nettoyage du cache, résultats et fiches joueurs
    limit = now - dt.timedelta(days=KEEP_DAYS)
    cache = {k: v for k, v in cache.items() if k == '_sched' or P(v['t']) >= limit}
    games = sorted([v for k, v in cache.items() if k != '_sched'], key=lambda g: g['t'], reverse=True)
    results = [{'t': g['t'], 'h': g['h'], 'a': g['a'], 'hs': g['hs'], 'as': g['as'], 'id': gid(P(g['t']), g['h'], g['a'])} for g in games]
    prevpos = {p.get('s'): p.get('p') for p in load(os.path.join(DATA, 'players.json'), []) if isinstance(p, dict)}
    players = {}
    for g in games:
        for side, rows in g['box'].items():
            opp = g['a'] if side == g['h'] else g['h']
            home = 1 if side == g['h'] else 0
            us, them = (g['hs'], g['as']) if home else (g['as'], g['hs'])
            for r in rows:
                name, s_, ps, m, pts, reb, ast, stl, blk, tov, fg3 = r
                p = players.setdefault(s_, {'s': s_, 'n': name, 't': side, 'p': ps or prevpos.get(s_) or '', 'g': []})
                if len(p['g']) < 15:
                    p['g'].append([g['t'], side, opp, home, m, pts, reb, ast, stl, blk, tov, fg3, 1 if us > them else 0, f'{us}-{them}'])
                if not p['p'] and ps: p['p'] = ps

    league = {'teams': teams, 'schedule': sched, 'results': results, 'source': 'NBA.com'}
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
    if body == oldbody and pbody == oldp:
        print('Rien de neuf.')
        return
    league['updated'] = iso(now)
    with open(os.path.join(DATA, 'league.json'), 'w') as f: json.dump(league, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(DATA, 'players.json'), 'w') as f: f.write(pbody)
    print(f'Écrit : {len(results)} résultats, {len(sched)} matchs à venir, {len(players)} joueurs.')


if __name__ == '__main__':
    main()
