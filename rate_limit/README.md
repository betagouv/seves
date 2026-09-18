# RATELIMIT

App qui :
- compte, via le cache Django, le nombre de pages vues par configurable via la fonction  (`KEY`) ;
- applique une limite globale de requêtes par heure (fenêtre glissante configurable) ;
- permet d'exclure des pages ou des groupes de pages (chemins, namespace, nom d'URL) ;
- renvoie un code HTTP dédié (429 par défaut) en cas de dépassement, pour être repérable dans les logs.

## Installation

```python
INSTALLED_APPS = [
    ...,
    "rate_limit",
]

MIDDLEWARE = [
    ...,
    "django.contrib.auth.middleware.AuthenticationMiddleware",  # doit être avant, si on a besoin de request.user
    ...,
    "rate_limit.middleware.PageViewRateLimitMiddleware",
]

```
## Réglages (`settings.RATELIMIT`)

Tous optionnels, à regrouper dans un seul dict :

```python
RATELIMIT = {
    "ENABLED": True,
    "MAX_REQUESTS_PER_HOUR": 1000,
    "WINDOW_SECONDS": 3600,
    "EXCLUDED_PATH_PREFIXES": ["/static/", "/media/"],
    "EXCLUDED_URL_NAMES": [],
    "EXCLUDED_NAMESPACES": [],
    "CACHE_ALIAS": "default",
    "CACHE_KEY_PREFIX": "RATELIMIT",
    "KEY": "rate_limit.keys.user_key",
    "STATUS_CODE": 429,
    "RESPONSE_MESSAGE": "Trop de requêtes, veuillez réessayer plus tard.",
}
```

| Clé | Rôle |
| --- | --- |
| `ENABLED` | Coupe-circuit global, sans retirer le middleware. |
| `MAX_REQUESTS_PER_HOUR` | Limite globale, tous types de pages confondus (hors exclusions), par utilisateur et par fenêtre. |
| `WINDOW_SECONDS` | Durée de la fenêtre glissante de comptage (3600s = 1h par défaut). |
| `EXCLUDED_PATH_PREFIXES` | Chemins exclus du comptage *et* du blocage (ex: statique/médias). |
| `EXCLUDED_URL_NAMES` / `EXCLUDED_NAMESPACES` | Exclusion par nom d'URL ou par groupe de pages (namespace d'`include()`). |
| `CACHE_ALIAS` | Backend de `settings.CACHES` utilisé (doit être partagé entre tous les process en prod, donc pas `LocMemCache`). |
| `KEY` | Chemin pointé vers la fonction qui dit *quoi* compter (voir ci-dessous). |
| `STATUS_CODE` | Code HTTP renvoyé en cas de dépassement (429 = "Too Many Requests", le code standard pour ça). |

## Choisir ce qui est compté (`KEY`)

La clé par défaut, `rate_limit.keys.user_key`, compte par utilisateur authentifié et renvoie `None` pour les
anonymes — c'est elle qui les laisse passer. Pour compter autre chose, écrivez la vôtre n'importe où et
pointez `KEY` dessus :

```python
# mon_app/ratelimit_keys.py
def structure_key(request):
    if not request.user.is_authenticated:
        return None
    return f"structure:{request.user.agent.structure_id}"
```

```python
RATELIMIT = {"KEY": "mon_app.ratelimit_keys.structure_key"}
```


### Si vous écrivez une clé par IP

Volontairement non fourni, parce qu'une clé par IP correcte dépend du déploiement :

- derrière un reverse proxy, `REMOTE_ADDR` est l'adresse du proxy, la même pour tout le monde : la vraie
  adresse est dans `X-Forwarded-For` ;
- cet en-tête est une liste `client, proxy1, proxy2…` dont la partie gauche est fournie par le client. Prendre
  le premier élément rend la limite contournable, et permet de faire bloquer l'IP de quelqu'un d'autre en la
  forgeant. Il faut compter les proxys de confiance et prendre l'élément correspondant depuis la fin ;
- une organisation entière peut sortir sur une seule IP : une limite par IP calibrée comme une limite par
  agent bloque tout le monde d'un coup.


## Comment la fenêtre glissante est calculée

Le temps est découpé en sous-fenêtres fixes de `WINDOW_SECONDS`, une clé de cache par sous-fenêtre
(`…:<user>:<numéro de sous-fenêtre>`). La fenêtre glissante qui finit maintenant couvre toute la
sous-fenêtre en cours, plus la fin de la précédente : on additionne donc le compteur en cours et celui de
la précédente, ce dernier au prorata de ce qui en reste dans la fenêtre.

```python
poids = 1 - (temps écoulé dans la sous-fenêtre en cours) / WINDOW_SECONDS
total = compteur_en_cours + compteur_précédent * poids
```

C'est une **approximation** : le trafic de la sous-fenêtre précédente est supposé réparti uniformément, donc
le blocage peut tomber un peu tôt ou un peu tard selon la forme réelle du trafic.

Les requêtes bloquées sont comptées elles aussi. Comme le compteur ne se remet jamais à zéro d'un coup, un
client qui continue d'envoyer des requêtes pendant son blocage entretient son propre compteur et reste
bloqué ; il faut qu'il s'arrête pour que la fenêtre se vide (de l'ordre de `WINDOW_SECONDS`).

Source : https://blog.cloudflare.com/counting-things-a-lot-of-different-things/
