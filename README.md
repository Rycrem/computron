<p align="center"><img src="assets/logo.png" width="160" alt="Logo : tête de pirate"></p>

<h1 align="center">Médiathèque NAS pilotée par Discord</h1>

<p align="center">
Films, séries et animes demandés depuis Discord, téléchargés et rangés tout seuls sur ton NAS.<br>
Une seule installation Docker : seuls 3 secrets et 2 dossiers sont à renseigner, tout le reste se configure automatiquement.
</p>

<p align="center"><img src="docs/images/discord-demande.png" width="620" alt="Le bot annonce un film demandé avec /film, puis prévient quand un épisode est prêt"></p>

---

## Ce que ça fait

| Commande Discord | Effet |
|---|---|
| `/film titre:Dune` | Choisis le film dans la liste : il est cherché, téléchargé puis rangé dans `Films`. |
| `/serie titre:The Bear` | Pareil pour une série ; les nouveaux épisodes arrivent tout seuls à leur sortie. |
| `/torrent fichier:… type:Film` | Lance le téléchargement d'un fichier `.torrent` donné en pièce jointe. Type **Film** ou **Série ou anime** : le titre est reconnu (ou choisi dans une liste), puis le fichier est rangé comme les autres. Type **Autre** : il reste dans `Téléchargements`. L'option `titre` sert si le nom du torrent n'est pas reconnu. |
| `/qb` | Torrents de qBittorrent avec onglets **En cours / Terminés / Tous** (progression, vitesse, temps restant, seeders, ratio). Menu pour annuler un téléchargement ou retirer un torrent terminé (avec ou sans ses fichiers), bouton pour retirer d'un coup tous les terminés déjà rangés, et bouton **🗑️ Tout supprimer** qui efface tous les torrents de l'onglet affiché (en cours, terminés ou tous) avec leurs fichiers, après confirmation (les copies rangées dans Films/Séries/Anims restent). |
| `/suivre titre:…` · `/suivis` | Être prévenu en message privé quand un film ou un épisode est prêt. |
| `/notifications` | Annoncer tout ce qui arrive dans le salon courant (réservé aux gérants du serveur). |
| `/etat` | Vérifie que chaque maillon fonctionne et explique ce qui bloque. |
| `/help` | Toutes les commandes. |

<table>
<tr>
<td width="50%"><img src="docs/images/discord-qb.png" alt="/qb : torrents en cours avec progression, vitesse, temps restant et seeders"></td>
<td width="50%"><img src="docs/images/discord-etat.png" alt="/etat : chaque maillon de l'installation vérifié"></td>
</tr>
<tr>
<td align="center"><code>/qb</code> : suivre et gérer les torrents</td>
<td align="center"><code>/etat</code> : tout vérifier en un coup d'œil</td>
</tr>
</table>

<sub>Illustrations reconstituées à partir des messages du bot, avec des données d'exemple.</sub>

### Le site web

Ouvre `http://IP_DU_NAS:8092` depuis ton réseau, sur ordinateur ou téléphone.

- **Chercher** un film ou une série, puis **Télécharger la meilleure version** (choix automatique) ou **Choisir la version** dans la liste des trackers : qualité, taille, seeders, langues. Pour une série, le choix se fait saison par saison. Un titre ajouté de cette façon n'est ensuite ni remplacé ni recherché chaque nuit.
- **En cours** : progression, vitesse, temps restant, pause, annulation ou recherche d'une autre version.
- **Partage** : ce qui est en seeding, ratio, envoi, et temps restant avant de pouvoir retirer un torrent de tracker privé sans « hit and run ».
- **Médiathèque** : les titres suivis par Radarr et Sonarr, avec ce qui manque.
- **Ajouter un torrent** : lien magnet, lien vers un `.torrent` (ceux d'IPTorrents utilisent le cookie du `.env`) ou fichier, à glisser n'importe où sur la page.

**Y accéder depuis Internet**, avec un [tunnel Cloudflare](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) (aucun port à ouvrir sur la box) :

1. Dans `.env`, mets une phrase longue dans `SITE_PASSWORD`, puis redéploie le projet. Sans mot de passe, le site refuse toute visite venant du tunnel.
2. Dans Cloudflare, ouvre le tunnel qui tourne déjà sur le NAS (par exemple celui de Foyer) → **Routes** → **Add route** → **Published application** : sous-domaine `tor`, ton domaine, service `http://localhost:8092`.
3. Ouvre `https://tor.ton-domaine.fr` et connecte-toi. Changer `SITE_PASSWORD` déconnecte tous les appareils.

`localhost` convient à un tunnel lancé en `network_mode: host`, comme celui de Foyer. Sinon, mets l'adresse IP du NAS.

<table>
<tr>
<td width="50%"><img src="docs/images/site-versions.png" alt="Site : liste des versions d'un film avec qualité, taille et seeders"></td>
<td width="50%"><img src="docs/images/site-partage.png" alt="Site : torrents en partage avec ratio et temps restant"></td>
</tr>
</table>

**Automatismes**

- **Choix des torrents** : VO privilégiée, versions uniquement doublées en français rejetées, minimum de 10 seeders (réglable avec `MIN_SEEDERS`), qualité 1080p.
- **Animes** reconnus tout seuls et rangés dans `Anims` : VF > VOSTFR > multi-sous-titres > VOSTEN, avec remplacement automatique quand une meilleure version sort. Deux trackers d'anime publics (nekoBT, Nyaa.si) sont ajoutés d'office.
- **Recherche quotidienne** des films et épisodes manquants.
- **Notifications** : la personne qui fait une demande reçoit un message privé quand c'est prêt ; les autres cliquent sur **🔔 Me notifier**.
- **Discrétion** : le bot répond toujours en message visible seulement par toi (recherches, `/qb`, `/etat`, erreurs). Seule exception : l'annonce d'un nouveau téléchargement, publiée dans le salon avec le bouton **🔔 Me notifier** pour que les autres puissent s'abonner.

## Ce qui est installé

<p align="center"><img src="docs/images/architecture.png" width="800" alt="Schéma : Discord envoie la demande à arr-bot, qui pilote Radarr et Sonarr ; Jackett cherche sur les trackers, qBittorrent télécharge, les fichiers sont rangés sur le NAS et le bot prévient quand c'est prêt"></p>

| Service | Rôle | Port |
|---|---|---|
| `arr-bot` | Bot Discord + site web de gestion + configuration automatique de tout le reste | 8092 |
| `radarr` / `sonarr` | Recherche, téléchargement et rangement des films / séries | 7878 / 8989 |
| `jackett` | Interroge les trackers (IPTorrents, nekoBT, Nyaa.si) | 9117 |
| `qbittorrent` | Client torrent | 8080 |
| `init` | Prépare les dossiers et qBittorrent au démarrage, puis s'arrête | — |

## Installation

Testé sur NAS UGREEN (UGOS Pro, application Docker). Fonctionne sur toute machine avec Docker Compose.

### 1. Créer le bot Discord

1. [Portail développeur Discord](https://discord.com/developers/applications) → **New Application**.
2. Onglet **Bot** → **Reset Token** → copie le token. Laisse les trois *Privileged Gateway Intents* désactivés.
3. Onglet **OAuth2 → URL Generator** : scopes `bot` + `applications.commands`, permissions **View Channels**, **Send Messages**, **Embed Links**. Ouvre l'URL générée et invite le bot sur ton serveur.
4. Optionnel : mets `assets/logo.png` comme avatar du bot.

### 2. Préparer IPTorrents

IPTorrents a un captcha : Jackett réutilise la session de ton navigateur.

1. Sur [iptorrents.com/settings.php](https://iptorrents.com/settings.php), règle *Torrents per page* = **100**, coche *Torrents - Show files count*, *Torrents - Category column* = **Icons**.
2. Toujours connecté, ouvre les outils de développement (**F12**) → onglet **Réseau** → **F5** → première ligne → **En-têtes de requête**.
3. Copie la valeur de `cookie` (`uid=…; pass=…`) et celle de `user-agent`.
4. Ne clique jamais sur *Logout* : ça invaliderait le cookie.

### 3. Récupérer le projet et remplir le `.env`

```bash
cd /volume1/docker
git clone https://github.com/<ton-compte>/<ce-depot>.git mediatheque
cd mediatheque
cp .env.example .env
```

Pas de SSH ? Télécharge le ZIP du dépôt depuis GitHub, décompresse-le dans le dossier partagé `docker` avec l'application Fichiers, puis crée le `.env` à partir de `.env.example`.

Ouvre `.env` et remplis-le :

| Variable | Contenu |
|---|---|
| `DISCORD_TOKEN` | Token du bot (étape 1) |
| `IPT_COOKIE` / `IPT_USERAGENT` | Cookie et User-Agent IPTorrents (étape 2) |
| `CONFIG_DIR` | Dossier des réglages des applis, ex. `/volume1/docker` |
| `MEDIA_DIR` | Dossier partagé des médias : `Films`, `Séries`, `Anims`, `Téléchargements` y sont créés |
| `PUID` / `PGID` | Compte propriétaire des fichiers (commande `id` en SSH) |

Les autres variables sont optionnelles et documentées dans `.env.example`.

### 4. Déployer

- **UGOS Pro** : application **Docker** → **Projet** → **Créer**, choisis le dossier du projet (il contient `docker-compose.yml` et `.env`) → **Déployer**.
- **Ligne de commande** : `docker compose up -d` dans le dossier du projet.

Attends 5 minutes, puis tape `/etat` sur Discord : tout doit être vert.

## Où arrivent les fichiers

```
MEDIA_DIR/
├── Films/              films
├── Séries/             séries
├── Anims/              animes (films et séries)
└── Téléchargements/    torrents en cours (même disque : rangement instantané, sans copie)
```

Tous les fichiers sont nommés et accompagnés de métadonnées, ce qui les rend lisibles par Plex, Jellyfin, etc.

## Mettre à jour

**Le code du bot se met à jour tout seul.** À chaque démarrage, les conteneurs `arr-bot` et `init` récupèrent la dernière version de la branche `main` sur GitHub (dans `CONFIG_DIR/arr-bot-code`) avant de se lancer. Pour mettre à jour : redémarre le conteneur `arr-bot` (ou le projet entier). Le journal affiche une ligne `[maj]` : `code mis à jour vers …` ou `déjà à jour`.

- Sans Internet, ou si la nouvelle version est incomplète ou ne se compile pas, la version déjà installée est gardée : le bot démarre quand même.
- `MAJ_AUTO=non` dans `.env` désactive la mise à jour ; `CODE_BRANCH` permet de suivre une autre branche.
- Ce qui ne se met **pas** à jour tout seul : `docker-compose.yml` et les images (Radarr, Sonarr…). Les versions des images sont **figées** dans `docker-compose.yml` (pas de `:latest`) : un redéploiement réinstalle toujours la même version, et une mise à jour d'appli passe par un changement de numéro dans ce fichier. Pour les appliquer :

```bash
cd /volume1/docker/mediatheque
git pull
docker compose pull
docker compose up -d
```

Sur UGOS sans SSH : remplace les fichiers du dossier par ceux du nouveau ZIP (en gardant ton `.env`), puis **Projet → Redéployer**.

## Sécurité

- **Aucun secret n'est stocké dans le dépôt.** Le token Discord et le cookie IPTorrents vivent uniquement dans `.env`, ignoré par Git (`.gitignore`). Vérifie avec `git status` avant chaque `git push` : `.env` ne doit jamais apparaître.
- **Token publié par erreur ?** Régénère-le immédiatement (**Reset Token**), même si tu as supprimé le commit : l'historique Git reste lisible.
- Les interfaces web (Radarr, Sonarr, Jackett, qBittorrent) n'ont pas de mot de passe au départ. Garde-les sur ton réseau local et **n'ouvre jamais leurs ports sur ta box**. Seul le site de gestion (8092) est prévu pour Internet, avec `SITE_PASSWORD` et un tunnel. Pour un accès à distance, passe par un VPN (Tailscale, WireGuard…).
- **Sonarr doit rester en version 4.0.16.2944 ou plus récente** (faille CVE-2026-30975 : contournement de l'authentification). Vérifie dans Sonarr → **Système → État**. La version figée dans `docker-compose.yml` respecte ce minimum.
- Le mot de passe de qBittorrent est généré au premier démarrage et écrit dans `CONFIG_DIR/qbittorrent/MOT_DE_PASSE_QBITTORRENT.txt`.

## Dépannage

| Symptôme | Solution |
|---|---|
| `CONFIG_DIR manquant dans .env` au déploiement | Le fichier `.env` n'est pas à côté de `docker-compose.yml`, ou porte un autre nom (`.env.txt`, `_env`…). |
| Le bot reste hors ligne | Journal du conteneur `arr-bot` : vérifie `DISCORD_TOKEN`. |
| Le site `http://IP_DU_NAS:8092` ne s'ouvre pas | Le port 8092 vient de `docker-compose.yml`, qui ne se met pas à jour tout seul : récupère la nouvelle version du fichier puis redéploie le projet (voir **Mettre à jour**). Le site est servi par `arr-bot` : si le bot est hors ligne, le site aussi. Le journal affiche `[site] site de gestion prêt`. |
| Site : « Mot de passe incorrect » alors qu'il est bon | Docker interprète `$` et coupe ce qui suit un ` #` dans `.env` : mets la valeur entre apostrophes, `SITE_PASSWORD='…'`. Toute modification du `.env` demande un redéploiement, un redémarrage ne suffit pas. |
| Site : une recherche échoue de temps en temps | Radarr et Sonarr cherchent les titres dans une base sur Internet, qui ne répond pas toujours. Le site réessaie une fois, puis affiche la raison ; le journal de `arr-bot` la garde (lignes `[site] recherche`). |
| Site : la recherche d'un titre est longue | Radarr et Sonarr interrogent une base en ligne qui met parfois jusqu'à 30 s ou échoue. Sans réponse au bout de 5 s, le site redemande en parallèle (3 essais au plus). Un titre déjà cherché est gardé 24 h. Le journal de `arr-bot` donne les durées (`[site] recherche…`). |
| Site : le choix de la version est long | Les trackers sont interrogés en direct et le plus lent donne le rythme. La liste est ensuite gardée 20 minutes. Le journal de `arr-bot` donne les durées (`[site] versions dans…`) et celui de `jackett` la durée de chaque tracker. |
| Site : « Accès par Internet fermé » | `SITE_PASSWORD` est vide dans `.env` : remplis-le puis redéploie le projet. |
| Site : « Aucune version trouvée » | Les trackers n'ont rien pour ce titre, ou ne répondent pas : `/etat` sur Discord dit lesquels fonctionnent. |
| Pendant un téléchargement, tout plante : `/qb` et `/etat` ne répondent plus, journaux « Temporary failure in name resolution » | qBittorrent ouvrait trop de connexions et saturait le réseau du NAS. Le bot limite maintenant qBittorrent tout seul à chaque démarrage (200 connexions, TCP seulement, 3 téléchargements à la fois) : redémarre `qbittorrent` puis `arr-bot`. |
| « Hit and run » sur IPTorrents | Un torrent de tracker privé doit rester en partage un temps minimum. Le bot l'impose maintenant : qBittorrent n'arrête jamais le partage, et `/qb` refuse de retirer un torrent d'IPTorrents avant `HNR_JOURS` jours (14 par défaut) ou un ratio de `HNR_RATIO` (1 par défaut). Règle ces deux valeurs dans `.env` selon les règles du tracker. |
| `/etat` : IPTorrents refusé | Cookie expiré (déconnexion, changement de mot de passe) : recopie-le dans `.env` et redéploie. Connecte-toi au site au moins tous les 89 jours. |
| Téléchargement fini mais introuvable dans tes dossiers | `/etat` → ligne **Dossier des médias** : c'est le dossier réellement utilisé. S'il ne correspond pas au tien, `MEDIA_DIR` du `.env` est faux (Docker crée alors un dossier vide à cet endroit) : corrige-le (ex. `MEDIA_DIR=/volume1/Films & Series`), redéploie, et récupère les fichiers dans l'ancien dossier. `/qb` → **Terminés** affiche aussi l'emplacement de chaque torrent. |
| `/etat` : rangement bloqué | Droits d'écriture sur `MEDIA_DIR` pour le compte `PUID`. |
| Journal `[maj] mise à jour impossible` | GitHub injoignable depuis le NAS : le bot tourne sur la version déjà installée, rien à faire. |
| Sonarr/Radarr trouvent des releases mais n'en prennent aucune | Dans Sonarr ou Radarr, ouvre la série ou le film puis **Recherche interactive** (icône personne) : l'icône rouge de chaque release donne la raison du refus (qualité, langue, série inconnue…). |
| `/torrent` : « qBittorrent a refusé ce torrent » | Il est déjà dans qBittorrent : regarde l'onglet **Tous** de `/qb`. |
| `/torrent` : téléchargé mais pas rangé | Radarr ou Sonarr ne reconnaît pas le nom du torrent : dans son interface, **Activité → File d'attente**, puis l'icône d'import manuel. |
| `/qb` affiche « qBittorrent a répondu 204 » alors que le torrent est bien retiré | Corrigé : redémarre `arr-bot` pour mettre le bot à jour. |
| Port déjà utilisé | Change le numéro de gauche du port concerné dans `docker-compose.yml`. |

## Avertissement

Ce projet automatise des outils libres existants. Utilise-le uniquement pour des contenus que tu as le droit de télécharger. Tu es seul responsable de l'usage que tu en fais.

## Crédits

[Radarr](https://radarr.video) · [Sonarr](https://sonarr.tv) · [Jackett](https://github.com/Jackett/Jackett) · [qBittorrent](https://www.qbittorrent.org) · [discord.py](https://github.com/Rapptz/discord.py) · images [LinuxServer.io](https://www.linuxserver.io)
