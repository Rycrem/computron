"""
Site web de gestion (http://IP_DU_NAS:8092), servi par le bot.
  - chercher un film ou une série, puis laisser faire ou choisir soi-même la version
  - suivre les téléchargements et le partage (qBittorrent)
  - ajouter un torrent depuis un lien, un magnet ou un fichier .torrent
  - parcourir ce que Radarr et Sonarr connaissent déjà

La page est dans www/. Les règles (dossier Anims, « hit and run »…) sont celles du bot : ce module
réutilise ses fonctions, reçues par demarrer() (le bot tourne en __main__, l'importer le doublerait).
Accès : SITE_PASSWORD (.env) protège le site. Sans mot de passe, il reste ouvert sur le réseau local mais
refuse tout ce qui arrive d'Internet par le tunnel Cloudflare.
"""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
import unicodedata
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp import web

import autoconfig as ac

PORT = 8092
WWW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "www")
VERSIONS_TIMEOUT = aiohttp.ClientTimeout(total=180)  # tous les trackers sont interrogés en direct
ESSAIS_MAX, ESSAI_SUIVANT = 3, 5  # recherche d'un titre : nombre d'essais, secondes avant d'en lancer un autre
TORRENT_MAX = 20 * 1024 * 1024


def nettoyer(mdp):
    """Espaces autour ignorés, et accents écrits de la même façon quel que soit le clavier ou l'éditeur."""
    return unicodedata.normalize("NFC", mdp).strip()


PASSWORD = nettoyer(os.getenv("SITE_PASSWORD", ""))
SESSIONS_FILE = "/state/site_sessions.json"
SESSION_JOURS = 90
ESSAIS_IP, ESSAIS_TOTAL, BLOCAGE = 8, 50, 15 * 60  # essais de mot de passe par adresse / au total, par quart d'heure
# Rangement demandé -> catégorie qBittorrent surveillée par Radarr / Sonarr (voir autoconfig.setup_arr)
CATEGORIES = {"aucun": "", "film": "radarr", "serie": "tv-sonarr"}

bot = None  # module du bot, reçu par demarrer()
routes = web.RouteTableDef()


class Refus(Exception):
    """Demande impossible : le message est affiché tel quel sur le site."""


def arr_de(genre):
    if genre not in ("film", "serie"):
        raise Refus("Type inconnu : film ou série attendu.")
    return bot.radarr if genre == "film" else bot.sonarr


def entier(valeur):
    try:
        return int(valeur)
    except (TypeError, ValueError):
        raise Refus("Demande incomplète, recharge la page.")


# ---------- Connexion ----------
sessions = {}  # empreinte du jeton -> expiration ; le jeton lui-même n'est que dans le cookie
echecs = {}    # adresse (ou "total") -> [nombre, fin du blocage]


def empreinte(jeton):
    """Dépend du mot de passe : le changer déconnecte tous les appareils."""
    return hmac.new(PASSWORD.encode(), jeton.encode(), hashlib.sha256).hexdigest()


def par_internet(request):
    return "Cf-Connecting-Ip" in request.headers or "X-Forwarded-For" in request.headers


def connecte(request):
    return not PASSWORD or sessions.get(empreinte(request.cookies.get("computron_sid", "")), 0) > time.time()


def charger_sessions():
    try:
        with open(SESSIONS_FILE, encoding="utf-8") as f:
            sessions.update(json.load(f))
    except (FileNotFoundError, ValueError):
        pass


def enregistrer_sessions():
    for k in [k for k, fin in sessions.items() if fin < time.time()]:
        del sessions[k]
    with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(sessions, f)


def trop_d_essais(cle, maximum):
    n, fin = echecs.get(cle, (0, 0))
    return n >= maximum and fin > time.time()


@routes.post("/api/connexion")
async def connexion(request):
    # L'adresse vient d'un en-tête falsifiable hors Cloudflare : le compteur total borne quand même les essais
    ip = request.headers.get("Cf-Connecting-Ip") or request.remote
    if trop_d_essais(ip, ESSAIS_IP) or trop_d_essais("total", ESSAIS_TOTAL):
        return web.json_response({"erreur": "Trop d'essais. Réessaie dans un quart d'heure."}, status=429)
    donne = nettoyer(str((await request.json()).get("mot_de_passe") or ""))
    if not PASSWORD or not hmac.compare_digest(donne.encode(), PASSWORD.encode()):
        for k in [k for k, (_, fin) in echecs.items() if fin < time.time()]:
            del echecs[k]
        for cle in (ip, "total"):
            echecs[cle] = (echecs.get(cle, (0, 0))[0] + 1, time.time() + BLOCAGE)
        print(f"[site] mot de passe refusé depuis {ip}", flush=True)
        await asyncio.sleep(0.6)
        return web.json_response({"erreur": "Mot de passe incorrect"}, status=403)
    echecs.pop(ip, None)
    jeton = secrets.token_urlsafe(32)
    sessions[empreinte(jeton)] = time.time() + SESSION_JOURS * 86400
    enregistrer_sessions()
    r = web.json_response({})
    r.set_cookie("computron_sid", jeton, max_age=SESSION_JOURS * 86400, httponly=True, samesite="Lax",
                 secure=request.headers.get("X-Forwarded-Proto") == "https")
    return r


@routes.post("/api/deconnexion")
async def deconnexion(request):
    if sessions.pop(empreinte(request.cookies.get("computron_sid", "")), None):
        enregistrer_sessions()
    r = web.json_response({})
    r.del_cookie("computron_sid")
    return r


async def entetes(request, reponse):
    reponse.headers["X-Frame-Options"] = "DENY"
    reponse.headers["X-Robots-Tag"] = "noindex, nofollow"


def lisible(ex):
    """Garde seulement le message d'une erreur Radarr / Sonarr (réponse JSON)."""
    texte = ac.why(ex)
    debut, _, corps = texte.partition(" : ")
    try:
        return f"{debut} : {json.loads(corps)['message']}"[:400]
    except (ValueError, KeyError, TypeError):
        return texte[:400]


@web.middleware
async def garde(request, handler):
    if not PASSWORD and par_internet(request):
        return web.Response(status=403, text="Accès par Internet fermé : ajoute SITE_PASSWORD dans le .env de "
                                             "Computron, puis redéploie le projet.")
    if request.path.startswith("/api/") and request.path != "/api/connexion" and not connecte(request):
        return web.json_response({"erreur": "Connexion requise"}, status=401)
    # Un autre site ouvert dans le navigateur ne peut pas ajouter cet en-tête : il ne peut donc rien déclencher ici
    if request.method == "POST" and request.headers.get("X-Computron") != "1":
        return web.json_response({"erreur": "Requête refusée."}, status=403)
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except Refus as ex:
        return web.json_response({"erreur": str(ex)}, status=400)
    except aiohttp.ClientConnectorError as ex:
        return web.json_response({"erreur": f"{ex.host} ne répond pas (il démarre encore ?)."}, status=500)
    except Exception as ex:
        print(f"[site] {request.method} {request.path} : {ac.why(ex)}", flush=True)
        # Jamais 502 ni 504 : Cloudflare remplace ces réponses par sa propre page et l'explication se perd
        return web.json_response({"erreur": lisible(ex)}, status=500)


# ---------- Films et séries ----------
def resume(genre, item):
    """Ce que la page affiche d'un film ou d'une série de Radarr / Sonarr."""
    stats = item.get("statistics") or {}
    if genre == "film":
        a, total = int(bool(item.get("hasFile"))), 1
    else:
        a, total = stats.get("episodeFileCount", 0), stats.get("totalEpisodeCount", 0)
    return {"type": genre, "id": item.get("id") or None,
            "ref": item.get("tmdbId") if genre == "film" else item.get("tvdbId"),
            "titre": item.get("title"), "annee": item.get("year") or None,
            "affiche": item.get("remotePoster") or bot.poster_of(item), "resume": item.get("overview") or "",
            "duree": item.get("runtime") or 0, "anime": bot.is_anime(item),
            "presents": a, "total": total, "taille": stats.get("sizeOnDisk") or item.get("sizeOnDisk") or 0}


async def chercher(arr, terme):
    """La base en ligne de Radarr / Sonarr met parfois 30 s ou échoue, puis répond aussitôt à la demande suivante :
    sans réponse au bout de 5 s on redemande en parallèle, et la première bonne réponse gagne."""
    debut, essais, erreur = time.time(), {}, None
    try:
        while True:
            if len(essais) < ESSAIS_MAX:
                essais[asyncio.create_task(arr._req("GET", f"{arr.kind}/lookup", params={"term": terme},
                                                    timeout=aiohttp.ClientTimeout(total=40)))] = len(essais) + 1
            en_cours = [t for t in essais if not t.done()]
            if not en_cours:
                break
            finis, _ = await asyncio.wait(en_cours, timeout=ESSAI_SUIVANT if len(essais) < ESSAIS_MAX else None,
                                          return_when=asyncio.FIRST_COMPLETED)
            for t in finis:
                if not t.exception():
                    print(f"[site] recherche « {terme} » dans {arr.name} : {len(t.result())} en "
                          f"{time.time() - debut:.1f} s (essai {essais[t]} sur {len(essais)})", flush=True)
                    return t.result()
                erreur = t.exception()
                print(f"[site] recherche « {terme} » dans {arr.name}, essai {essais[t]} : {ac.why(erreur)}", flush=True)
                await asyncio.sleep(1)
    finally:
        for t in essais:
            t.cancel()
    if isinstance(erreur, asyncio.TimeoutError):
        raise Refus(f"La base en ligne de {arr.name} met trop de temps à répondre. Réessaie dans une minute.")
    raise erreur


# La base de films / séries est sur Internet et répond en 1 à 30 s : on garde ce qu'elle a déjà donné.
TITRES_DUREE = 24 * 3600
titres = {}   # (film/série, texte cherché) -> (heure, fiches)
fiches = {}   # (film/série, identifiant tmdb ou tvdb) -> (heure, fiche)


def recent(cache, cle):
    quand, valeur = cache.get(cle, (0, None))
    return valeur if time.time() - quand < TITRES_DUREE else None


def memoriser(cache, cle, valeur):
    if len(cache) > 1000:
        cache.clear()
    cache[cle] = (time.time(), valeur)


def ref_de(genre):
    return "tmdbId" if genre == "film" else "tvdbId"


@routes.get("/api/recherche")
async def recherche(request):
    genre, titre = request.query.get("type"), request.query.get("q", "").strip()
    if not titre:
        raise Refus("Tape un titre.")
    arr, champ = arr_de(genre), ref_de(genre)
    trouves = recent(titres, (genre, titre.lower()))
    if trouves is None:
        trouves = (await chercher(arr, titre))[:30]
        if trouves:
            memoriser(titres, (genre, titre.lower()), trouves)
            for i in trouves:
                memoriser(fiches, (genre, i.get(champ)), i)
    else:  # ce qui est dans la médiathèque a pu changer depuis : relu sur place, c'est immédiat
        presents = {i.get(champ): i for i in await arr._req("GET", arr.kind)}
        trouves = [presents.get(i.get(champ)) or {**i, "id": 0, "hasFile": False, "statistics": {}} for i in trouves]
    return web.json_response([resume(genre, i) for i in trouves])


@routes.post("/api/demander")
async def demander(request):
    """auto=true : tout chercher et télécharger. auto=false : ajouter seulement, pour choisir la version ensuite."""
    d = await request.json()
    genre, auto, ref = d.get("type"), bool(d.get("auto")), entier(d.get("ref"))
    arr, champ, message = arr_de(genre), ref_de(genre), "Recherche lancée"
    deja = await arr._req("GET", arr.kind, params={champ: ref})
    item = next((i for i in deja if i.get(champ) == ref), None)
    if not item:
        item = recent(fiches, (genre, ref))
        if not item or item.get("id"):  # jamais vue, ou retirée de la médiathèque depuis : fiche à redemander
            trouves = await chercher(arr, f"{'tmdb' if genre == 'film' else 'tvdb'}:{ref}")
            if not trouves:
                raise Refus(f"{arr.name} ne retrouve plus ce titre.")
            item = trouves[0]
        item = await arr.add(item, search=auto)
    elif auto and not await bot.relaunch(arr, item):
        message = "Déjà complet dans ta médiathèque"
    return web.json_response({"id": item["id"], "message": message})


@routes.get("/api/saisons")
async def saisons(request):
    serie = await bot.sonarr._req("GET", f"series/{entier(request.query.get('id'))}")
    out = []
    for s in sorted(serie.get("seasons") or [], key=lambda s: (s["seasonNumber"] == 0, -s["seasonNumber"])):
        st = s.get("statistics") or {}
        out.append({"numero": s["seasonNumber"], "presents": st.get("episodeFileCount", 0),
                    "total": st.get("totalEpisodeCount", 0)})
    return web.json_response(out)


@routes.post("/api/saison")
async def saison_auto(request):
    """Surveille une saison et laisse Sonarr choisir les versions."""
    d = await request.json()
    sid, numero = entier(d.get("id")), entier(d.get("saison"))
    serie = await bot.sonarr._req("GET", f"series/{sid}")
    serie["monitored"] = True
    for s in serie.get("seasons") or []:
        if s["seasonNumber"] == numero:
            s["monitored"] = True
    await bot.sonarr._req("PUT", f"series/{sid}", json=serie)
    episodes = await bot.sonarr._req("GET", "episode", params={"seriesId": sid, "seasonNumber": numero})
    ids = [e["id"] for e in episodes if not e.get("hasFile")]
    if not ids:
        return web.json_response({"message": "Cette saison est déjà complète"})
    await bot.sonarr._req("PUT", "episode/monitor", json={"episodeIds": ids, "monitored": True})
    await bot.sonarr._req("POST", "command", json={"name": "SeasonSearch", "seriesId": sid, "seasonNumber": numero})
    return web.json_response({"message": "Recherche lancée"})


# Recherches de versions, en cours ou finies : (film/série, id, saison) -> tâche. Gardées 20 min : Radarr et
# Sonarr n'acceptent de prendre une version que dans les 30 min qui suivent leur recherche.
VERSIONS_DUREE = 20 * 60
recherches = {}


async def interroger(arr, params):
    debut = time.time()
    trouvees = await arr._req("GET", "release", params=params, timeout=VERSIONS_TIMEOUT)
    print(f"[site] versions dans {arr.name} : {len(trouvees)} en {time.time() - debut:.1f} s", flush=True)
    return trouvees


@routes.get("/api/versions")
async def versions(request):
    """Cloudflare coupe une requête après 100 s, les trackers peuvent être plus lents : au bout de 25 s on
    répond « attente » et la page redemande, sans relancer la recherche. frais=1 : ignore le résultat gardé."""
    q = request.query
    genre, ident = q.get("type"), entier(q.get("id"))
    arr = arr_de(genre)
    params = {"movieId": ident} if genre == "film" else {"seriesId": ident, "seasonNumber": entier(q.get("saison"))}
    cle = tuple(params.items())
    tache = recherches.get(cle)
    if not tache or (q.get("frais") and tache.done()):
        tache = recherches[cle] = asyncio.create_task(interroger(arr, params))
        tache.add_done_callback(lambda t: asyncio.get_running_loop().call_later(VERSIONS_DUREE, oublier, cle, t))
    if not (await asyncio.wait({tache}, timeout=25))[0]:
        return web.json_response({"attente": True}, status=202)
    if tache.exception() or not tache.result():
        oublier(cle, tache)  # échec ou rien trouvé : la prochaine demande cherche à nouveau
    try:
        trouvees = tache.result()
    except asyncio.TimeoutError:
        raise Refus("Les trackers n'ont pas répondu en 3 minutes. Réessaie dans un moment.")
    return web.json_response([{
        "guid": r["guid"], "indexeur": r["indexerId"], "nom": r.get("title"),
        "tracker": str(r.get("indexer") or "").removeprefix("Jackett - "),
        "qualite": ((r.get("quality") or {}).get("quality") or {}).get("name") or "?",
        "langues": [x.get("name") for x in r.get("languages") or []],
        "taille": r.get("size") or 0, "seeders": r.get("seeders"), "leechers": r.get("leechers"),
        "age": r.get("age"), "refus": r.get("rejections") or [],
    } for r in trouvees])


def oublier(cle, tache):
    if recherches.get(cle) is tache:
        del recherches[cle]


@routes.post("/api/prendre")
async def prendre(request):
    d = await request.json()
    arr = arr_de(d.get("type"))
    corps = {"guid": d.get("guid"), "indexerId": entier(d.get("indexeur")),
             ("movieId" if arr is bot.radarr else "seriesId"): entier(d.get("id"))}
    try:
        await arr._req("POST", "release", json=corps, timeout=aiohttp.ClientTimeout(total=90))
    except RuntimeError as ex:
        if "in cache" in str(ex):
            for cle in [c for c in recherches if c[0][1] == corps.get("movieId", corps.get("seriesId"))]:
                recherches.pop(cle)
            raise Refus("Cette liste est périmée : clique sur « Actualiser ».")
        if "manually provided" in str(ex):
            raise Refus(f"{arr.name} ne reconnaît pas les épisodes dans ce nom de fichier. Choisis une autre version.")
        if "from indexer failed" in str(ex):
            raise Refus("Le tracker n'a pas donné ce torrent. Choisis une autre version.")
        raise
    return web.json_response({"message": "Téléchargement lancé"})


@routes.get("/api/mediatheque")
async def mediatheque(request):
    genre = request.query.get("type")
    arr = arr_de(genre)
    items = [resume(genre, i) for i in await arr._req("GET", arr.kind)]
    return web.json_response(sorted(items, key=lambda i: ac.norm(i["titre"] or "")))


@routes.post("/api/mediatheque/retirer")
async def retirer_titre(request):
    d = await request.json()
    arr, ident = arr_de(d.get("type")), entier(d.get("id"))
    exclusion = "addImportExclusion" if arr is bot.radarr else "addImportListExclusion"
    await arr._req("DELETE", f"{arr.kind}/{ident}",
                   params={"deleteFiles": "true" if d.get("fichiers") is True else "false", exclusion: "false"},
                   timeout=aiohttp.ClientTimeout(total=90))  # effacer une série entière peut être long
    bot.drop_subscriptions(f"{arr.app}:{ident}")
    return web.json_response({"message": "Titre retiré"})


# ---------- qBittorrent ----------
async def qb_post(chemin, data):
    """POST vers qBittorrent ; renvoie (statut, texte)."""
    async with bot.http.post(f"{ac.QBIT}/api/v2/{chemin}", headers={"Referer": ac.QBIT}, data=data) as r:
        return r.status, await r.text()


file_attente = (0, set())  # (heure, torrents pas encore rangés)


async def pas_ranges():
    """La page redemande la liste toutes les 3 s : la file de Radarr et Sonarr n'est relue que toutes les 30 s,
    pour ne pas les ralentir pendant une recherche."""
    global file_attente
    if time.time() - file_attente[0] > 30:
        file_attente = (time.time(), file_attente[1])  # une seule lecture à la fois
        try:
            file_attente = (time.time(), await bot.queued_hashes())
        except Exception:
            pass  # Radarr/Sonarr injoignables : on affiche quand même la liste
    return file_attente[1]


@routes.get("/api/torrents")
async def torrents(request):
    liste = await bot.qb_torrents()
    a_ranger = await pas_ranges()
    return web.json_response({"protege": bool(PASSWORD), "hnr": {"jours": ac.HNR_DAYS, "ratio": ac.HNR_RATIO}, "torrents": [{
        "hash": t["hash"], "nom": t["name"], "etat": t["state"], "progres": t["progress"], "taille": t["size"],
        "recu": t.get("dlspeed", 0), "envoi": t.get("upspeed", 0), "envoye": t.get("uploaded", 0),
        "telecharge": t.get("downloaded", 0), "reste": t.get("eta", 0), "ratio": t.get("ratio", 0),
        "seeders": t.get("num_seeds", 0), "seeders_total": t.get("num_complete", -1),
        "leechers": t.get("num_leechs", 0), "partage": t.get("seeding_time", 0),
        "prive": ac.is_private(t), "du": ac.hnr_left(t), "a_ranger": t["hash"].upper() in a_ranger,
        "sans_copie": not t.get("category"),  # inconnu de Radarr/Sonarr : jamais rangé ailleurs
        "dossier": ac.nas_path(t.get("content_path") or t.get("save_path")),
    } for t in liste]})


@routes.post("/api/torrents/action")
async def action_torrent(request):
    d = await request.json()
    h, action = str(d.get("hash") or ""), d.get("action")
    t = next((t for t in await bot.qb_torrents() if t["hash"] == h), None)  # jamais « all » ni une liste
    if not t:
        raise Refus("Ce torrent n'est plus dans qBittorrent.")
    fini = t["progress"] >= 1
    if action in ("pause", "reprendre"):
        if action == "pause" and fini and ac.hnr_left(t):
            raise Refus("Ce torrent doit rester en partage, sinon il compte comme « hit and run ».")
        statut, texte = await qb_post("torrents/stop" if action == "pause" else "torrents/start", {"hashes": h})
        if statut >= 300:
            raise RuntimeError(f"qBittorrent a répondu {statut} : {texte[:200]}")
        message = "Mis en pause" if action == "pause" else "Relancé"
    elif action in ("annuler", "autre_version") and not fini:
        message = await bot.cancel_download(h, retry=action == "autre_version")
    elif action in ("retirer", "retirer_fichiers") and fini:
        await bot.qb_delete([h], action == "retirer_fichiers")
        message = "Torrent retiré"
    else:
        raise Refus("L'état de ce torrent a changé entre-temps, regarde à nouveau la liste.")
    return web.json_response({"message": message})


def est_torrent(contenu):
    return contenu[:1] == b"d" and b"4:info" in contenu


async def telecharger_lien(lien):
    """Suit un lien http(s) et renvoie ('magnet', lien) ou ('fichier', contenu)."""
    for _ in range(6):
        if lien.startswith("magnet:?"):
            return "magnet", lien
        u = urlsplit(lien)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise Refus("Lien non reconnu : colle un lien magnet ou l'adresse d'un fichier .torrent.")
        headers = {}
        # Le cookie IPTorrents ne part que vers IPTorrents, et chiffré
        if u.scheme == "https" and ac.ipt_wanted() and (u.hostname == "iptorrents.com"
                                                        or u.hostname.endswith(".iptorrents.com")):
            headers = {"Cookie": ac.IPT_COOKIE, "User-Agent": ac.IPT_USERAGENT}
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s, \
                    s.get(lien, headers=headers, allow_redirects=False) as r:
                if r.status in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                    suite = r.headers["Location"]
                    lien = suite if suite.startswith("magnet:?") else urljoin(lien, suite)
                    continue
                if r.status != 200:
                    raise Refus(f"{u.hostname} a répondu {r.status} : ce lien demande peut-être d'être connecté. "
                                f"Télécharge le fichier .torrent puis dépose-le ici.")
                contenu = bytearray()
                async for bloc in r.content.iter_chunked(65536):
                    contenu += bloc
                    if len(contenu) > TORRENT_MAX:
                        raise Refus("Ce lien ne mène pas à un fichier .torrent (trop gros).")
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            raise Refus(f"Impossible de joindre {u.hostname} depuis le NAS.")
        if not est_torrent(contenu):
            raise Refus("Ce lien mène à une page web, pas à un fichier .torrent. "
                        "Copie le lien du bouton de téléchargement, ou dépose le fichier.")
        return "fichier", bytes(contenu)
    raise Refus("Ce lien redirige trop de fois.")


async def ajouter_un(sorte, valeur, nom, categorie):
    form = aiohttp.FormData()
    if sorte == "magnet":
        form.add_field("urls", valeur)
    else:
        form.add_field("torrents", valeur, filename=nom, content_type="application/x-bittorrent")
    if categorie:
        form.add_field("category", categorie)
    statut, texte = await qb_post("torrents/add", form)
    try:  # qBittorrent >= 5.2 répond en JSON, avant : « Ok. » / « Fails. »
        rep = json.loads(texte)
        rate = isinstance(rep, dict) and rep.get("failure_count", 0) > 0
    except ValueError:
        rate = texte.strip() == "Fails."
    if statut == 409 or rate:
        raise Refus("déjà dans qBittorrent, ou torrent invalide")
    if statut >= 300:
        raise RuntimeError(f"qBittorrent a répondu {statut} : {texte[:200]}")


@routes.post("/api/torrents/ajouter")
async def ajouter(request):
    form = await request.post()
    if form.get("rangement") not in CATEGORIES:
        raise Refus("Choisis où ranger ce torrent.")
    categorie = CATEGORIES[form["rangement"]]
    demandes = [("lien", x.strip(), x.strip()[:80]) for x in str(form.get("liens") or "").splitlines() if x.strip()]
    demandes += [("fichier", f.file.read(), os.path.basename(f.filename))
                 for f in form.getall("fichiers", []) if isinstance(f, web.FileField)]
    if not demandes:
        raise Refus("Colle un lien ou choisis un fichier .torrent.")
    ajoutes, erreurs = 0, []
    for sorte, valeur, nom in demandes:
        try:
            if sorte == "lien":
                sorte, valeur = await telecharger_lien(valeur)
                await ajouter_un(sorte, valeur, "lien.torrent", categorie)
            elif est_torrent(valeur):
                await ajouter_un(sorte, valeur, nom, categorie)
            else:
                raise Refus("ce n'est pas un fichier .torrent")
            ajoutes += 1
        except Exception as ex:
            erreurs.append({"nom": nom, "erreur": ac.why(ex)[:300]})
    return web.json_response({"ajoutes": ajoutes, "erreurs": erreurs})


# ---------- Page ----------
@routes.get("/")
async def page(request):
    return web.FileResponse(os.path.join(WWW, "index.html"), headers={"Cache-Control": "no-cache"})


@routes.get("/logo.svg")
async def logo(request):
    return web.FileResponse(os.path.join(WWW, "logo.svg"))


def application(module_bot):
    global bot
    bot = module_bot
    app = web.Application(middlewares=[garde], client_max_size=5 * TORRENT_MAX)
    app.add_routes(routes)
    app.on_response_prepare.append(entetes)
    charger_sessions()
    return app


async def demarrer(module_bot):
    try:  # le site ne doit jamais empêcher le bot Discord de démarrer
        runner = web.AppRunner(application(module_bot))
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        print(f"[site] site de gestion prêt : http://IP_DU_NAS:{PORT} "
              + ("(protégé par mot de passe)" if PASSWORD else
                 "(sans SITE_PASSWORD : réseau local seulement)"), flush=True)
    except Exception as ex:
        print(f"[site] site de gestion indisponible : {ac.why(ex)}", flush=True)
