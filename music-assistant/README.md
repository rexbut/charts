# music-assistant

[Music Assistant](https://music-assistant.io) server: music library and streaming to network
players (Squeezebox, Sendspin, AirPlay, Chromecast, DLNA...), with providers such as YouTube
Music. It runs with `hostNetwork` so that players find it and reach its streams.

| Port | Use |
|---|---|
| 8095 | Web interface and API |
| 8097 | Audio streams |
| 3483 TCP/UDP | Squeezebox (slimproto) players |

```yaml
nodeSelector:
  kubernetes.io/hostname: pi-kube02
ingress:
  enabled: true
  className: traefik
  hosts:
    - host: music.example.com
      paths: [{path: /, pathType: ImplementationSpecific}]
```
