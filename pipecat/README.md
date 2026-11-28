# Pipecat Helm Chart

Ce chart Helm déploie un assistant vocal domestique construit avec [Pipecat](https://github.com/pipecat-ai/pipecat) :

- **Claude** (Anthropic) comme cerveau, en réponses courtes adaptées à la voix ;
- **Gemini** pour la reconnaissance et la synthèse vocales ;
- **Home Assistant** via son serveur MCP, pour piloter la maison ;
- une **mémoire** durable (serveur MCP memory officiel, fichier JSONL sur un volume) ;
- **autant de serveurs MCP que vous voulez** (publics ou auto-hébergés, HTTP ou stdio), déclarés dans les values ;
- la **recherche web** (outil `web_search` d'Anthropic) pour l'actualité, la météo, etc.

L'image `ghcr.io/rexbut/pipecat` est publiée pour amd64 et arm64.

## Architecture

```
 Navigateur (/client) ─┐  HTTPS (Traefik, LAN/Twingate)   ┌──────────────────────┐
 Appli Android ────────┼── signalisation POST /api/offer ─▶│  pod pipecat         │
 Satellite ESP32 ──────┘  HTTP direct http://<IP nœud>:7860│  (hostNetwork:7860)  │
          ▲                                                │  Gemini STT/TTS      │
          └────────── audio WebRTC (UDP, direct) ──────────│  Claude + outils MCP │
                                                           └──────────────────────┘
```

La signalisation WebRTC (un simple POST HTTP) peut passer par Traefik, mais **l'audio, lui, circule en UDP direct** sur des ports choisis à chaque connexion, qu'un Service ou Traefik ne savent pas router. Le pod tourne donc par défaut en `hostNetwork` : il annonce l'IP de son nœud aux clients, qui doivent pouvoir la joindre (réseau local, ou Twingate depuis l'extérieur).

## Prérequis

- Kubernetes 1.19+
- Helm 3.0+
- Un PV provisioner (Longhorn, local-path…) pour la mémoire
- Une clé API Anthropic et une clé API Gemini (Google AI Studio)
- Optionnel : Home Assistant avec l'intégration **Model Context Protocol Server** et un jeton d'accès longue durée

## Installation

```bash
helm install pipecat oci://ghcr.io/rexbut/charts/pipecat \
  --version 0.1.0 \
  --namespace pipecat --create-namespace \
  --set pipecat.anthropic.apiKey=sk-ant-... \
  --set pipecat.google.apiKey=... \
  --set pipecat.homeAssistant.mcpUrl=https://homeassistant.example.com/api/mcp \
  --set pipecat.homeAssistant.token=... \
  --set pipecat.webSearch.city=Lyon
```

Ou avec un Secret existant (clés `anthropic-api-key`, `google-api-key`, `ha-token`) :

```bash
kubectl create secret generic pipecat-keys -n pipecat \
  --from-literal=anthropic-api-key=sk-ant-... \
  --from-literal=google-api-key=... \
  --from-literal=ha-token=...

helm install pipecat oci://ghcr.io/rexbut/charts/pipecat --version 0.1.0 \
  --namespace pipecat --set pipecat.existingSecret=pipecat-keys
```

### Exemple ArgoCD

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: pipecat
  namespace: argocd
spec:
  project: default
  source:
    repoURL: ghcr.io/rexbut/charts
    chart: pipecat
    targetRevision: 0.1.0
    helm:
      values: |-
        pipecat:
          existingSecret: pipecat-keys
          homeAssistant:
            mcpUrl: https://homeassistant.example.com/api/mcp
          webSearch:
            city: Lyon
            region: Auvergne-Rhône-Alpes
        runner:
          esp32: true
        # Toujours le même nœud : son IP est celle que les satellites ESP32 appellent
        nodeSelector:
          kubernetes.io/hostname: node01
        ingress:
          enabled: true
          className: traefik
          annotations:
            # Réservé au réseau local (et à Twingate) : le bot pilote la maison
            traefik.ingress.kubernetes.io/router.middlewares: traefik-ipwhitelist-local@kubernetescrd
          hosts:
            - host: pipecat.example.com
              paths:
                - path: /
                  pathType: ImplementationSpecific
          tls:
            - secretName: example-com-tls
              hosts:
                - pipecat.example.com
        persistence:
          storageClass: longhorn
  destination:
    server: https://kubernetes.default.svc
    namespace: pipecat
  syncPolicy:
    syncOptions:
      - CreateNamespace=true
```

## Clients

| Client | URL de connexion | Remarques |
|---|---|---|
| Navigateur | `https://pipecat.example.com/client` | Le micro n'est autorisé qu'en HTTPS (ou sur `localhost`) : passez par l'ingress. |
| Appli Android | `https://pipecat.example.com/api/offer` | SDK Android Pipecat, transport SmallWebRTC. Depuis l'extérieur, via Twingate. |
| Satellite ESP32 | `http://<IP du nœud>:7860/api/offer` | SDK [pipecat-esp32](https://github.com/pipecat-ai/pipecat-esp32) (`PIPECAT_SMALLWEBRTC_URL`), HTTP uniquement. Nécessite `runner.esp32: true` et un `nodeSelector` fixe. |

> ⚠️ Toute personne qui joint le bot peut lui parler et piloter Home Assistant. Ne l'exposez pas sur Internet sans restriction (middleware IP, VPN…).

## Ajouter des serveurs MCP

Les serveurs MCP sont déclarés dans `mcp.servers`, rendu dans une ConfigMap que le bot relit **au début de chaque conversation** : ajouter ou modifier un serveur ne demande pas de redémarrer le pod (seuls les nouveaux secrets le demandent, ce que le chart fait tout seul).

`mcp.servers` est une map : vos valeurs s'ajoutent aux serveurs par défaut (`home-assistant`, `memory`) au lieu de les remplacer. Pour en désactiver un : `enabled: false`.

```yaml
mcp:
  servers:
    # Serveur public en HTTP, sans clé
    microsoft-learn:
      url: https://learn.microsoft.com/api/mcp
      instructions: Pour la documentation Microsoft, cherche dans Microsoft Learn.
    # Serveur avec authentification : ${GITHUB_TOKEN} vient de mcp.secretEnv
    github:
      url: https://api.githubcopilot.com/mcp/
      headers:
        Authorization: Bearer ${GITHUB_TOKEN}
      tools: [search_issues, list_pull_requests]   # n'exposer que ces outils
      timeout: 8
    # Serveur auto-hébergé dans le cluster
    grocy:
      url: http://grocy-mcp.grocy.svc:8000/mcp
    # Serveur stdio (Node ou Python, lancé dans le pod à chaque conversation)
    fetch:
      transport: stdio
      command: uvx mcp-server-fetch
  secretEnv:
    GITHUB_TOKEN: ghp_...
```

| Champ | Description |
|---|---|
| `transport` | `http` (Streamable HTTP, défaut), `sse` ou `stdio` |
| `url`, `headers` | Adresse et en-têtes des serveurs `http` / `sse` |
| `command`, `args`, `env`, `create_parent_dirs` | Ligne de commande, arguments, variables et dossiers à créer pour `stdio` |
| `tools` | Liste blanche d'outils (défaut : tous) |
| `timeout` | Secondes d'attente au début d'une conversation (défaut `mcp.defaultTimeout`, 5) |
| `instructions` | Phrase ajoutée au prompt du bot quand le serveur répond : quand utiliser ses outils |
| `enabled` | `false` pour désactiver le serveur |

`${VAR}` et `${VAR:-défaut}` sont lus dans l'environnement (`mcp.secretEnv`, `pipecat.envFrom`, `pipecat.extraEnv`). Un serveur qui référence une variable absente est ignoré, de même qu'un serveur injoignable ou trop lent : la conversation démarre avec les outils disponibles. Deux outils de même nom : le premier gagne, l'autre est ignoré.

Préférez les serveurs **HTTP** : un serveur `stdio` démarre un processus par conversation, et un `npx`/`uvx` sans version figée télécharge le paquet au premier lancement du pod.

**Chaque outil ajouté alourdit chaque requête** (description envoyée à Claude à chaque tour) et peut dérouter le modèle : utilisez `tools` pour n'exposer que l'utile, et des `instructions` courtes.

## Configuration

### Assistant

| Paramètre | Description | Défaut |
|---|---|---|
| `pipecat.anthropic.apiKey` | Clé API Anthropic (obligatoire sans `existingSecret`) | `""` |
| `pipecat.anthropic.model` | Modèle Claude | `claude-haiku-5-5` |
| `pipecat.google.apiKey` | Clé API Gemini (obligatoire sans `existingSecret`) | `""` |
| `pipecat.google.ttsVoice` | Voix Gemini TTS | `Kore` |
| `pipecat.homeAssistant.mcpUrl` | URL du serveur MCP de Home Assistant (vide = pas d'outils HA) | `""` |
| `pipecat.homeAssistant.token` | Jeton longue durée Home Assistant | `""` |
| `pipecat.webSearch.city` / `region` / `country` / `timezone` | Localisation des recherches web | `""` / `""` / `FR` / `Europe/Paris` |
| `pipecat.existingSecret` | Secret existant (`anthropic-api-key`, `google-api-key`, `ha-token`) | `""` |
| `pipecat.extraEnv` | Variables d'environnement supplémentaires | `[]` |
| `pipecat.envFrom` | Variables depuis des Secrets/ConfigMaps existants (tokens MCP…) | `[]` |
| `mcp.servers` | Serveurs MCP (voir ci-dessus) | `home-assistant`, `memory` |
| `mcp.defaultTimeout` | Attente par serveur au début d'une conversation (s) | `5` |
| `mcp.secretEnv` | Variables secrètes pour les serveurs MCP | `{}` |

### Runner et réseau

| Paramètre | Description | Défaut |
|---|---|---|
| `runner.port` | Port HTTP du runner (signalisation, `/client`) | `7860` |
| `runner.transport` | Transport unique du runner | `webrtc` |
| `runner.esp32` | Adaptation SDP pour les satellites ESP32 (nécessite `hostNetwork`) | `false` |
| `runner.iceServers` | Serveurs ICE du bot, par exemple un TURN (`PIPECAT_ICE_SERVERS`) | `[]` |
| `runner.extraArgs` | Arguments supplémentaires du runner | `[]` |
| `hostNetwork` | Réseau de l'hôte, nécessaire pour l'audio WebRTC | `true` |
| `dnsPolicy` | Politique DNS | `ClusterFirstWithHostNet` |

### Persistance

| Paramètre | Description | Défaut |
|---|---|---|
| `persistence.enabled` | Volume pour la mémoire (`/data/memory.jsonl`) | `true` |
| `persistence.storageClass` | StorageClass | `""` |
| `persistence.existingClaim` | PVC existant | `""` |
| `persistence.size` | Taille | `1Gi` |

## Limites

- **Une seule réplique** : le pod occupe le port 7860 de son nœud et le volume est en ReadWriteOnce.
- **Une session = une conversation** : la mémoire de conversation est perdue à la déconnexion (la mémoire durable, elle, reste). Un client connecté en permanence envoie son audio en continu à Gemini STT, ce qui est facturé : prévoir une détection de mot d'activation côté client.
- **Accès extérieur** : sans VPN, il faut un serveur TURN joignable depuis Internet (`runner.iceServers`).
